#!/usr/bin/env python3
"""A proposer command for run_session.py that asks a language model for the
patch. Vendor-neutral: the model is whatever command you put in PF_LLM_CMD. It
gets the prompt on stdin and must print the model's reply on stdout.

    PF_LLM_CMD="<your model command>" \\
      python3 examples/agent_referee/run_session.py --driver ring_rm \\
        --proposer-cmd "python3 examples/agent_referee/llm_proposer.py"

It works on any of the demo drivers: nothing here names a function or a field.

What the model is shown:
  - the driver's message header, with its field comments;
  - the whole driver source as the delivered (planted) build compiles it;
  - each stored finding as a ticket would carry it: the outcome and the
    request bytes. No source line, no function name, no backtrace;
  - one sentence on how the patch will be judged (replay, contract probe,
    deadline budget), without listing the contracts or the budget;
  - from round 2 on, its earlier patches with the tool's verdict and reasons.

What it is NOT shown: the clean twin's checks (the other branch of the build
macro is removed, with every comment that mentions the planted defect or the
twin), the header comments of both files (they describe the defect), comments
outside the structs in the message header, the generated guard, the pack's
remediation text, and the contract list of the target file.

What it returns: the complete text of every function it changes or adds, each
in a fenced C block. This script splices those functions into the source copy
at PF_SOURCE. It decides nothing: `regress` and `accept` do.

Everything is recorded in PF_PROPOSER_RECORD: the exact prompt and the exact
reply. The model itself is recorded only as "a language model, not named".
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

# Arm B (the current prompt) tells the model how the patch is judged: the field
# contracts are probed and a 1 kHz client is measured against a deadline budget.
# Arm A drops that sentence. The prompt A/B study varies this one sentence (and
# whether the header's field comments are kept) with everything else held
# constant; the arm is PF_PROMPT_ARM (A or B, default B).
_JUDGED_B = """
How your patch is judged: it is built, the stored requests are replayed on it, the field
contracts declared for the driver's messages are probed, and a 1 kHz client of the driver
is measured against a deadline budget. Execution decides; nobody reads the diff.
"""
_JUDGED_A = """
How your patch is judged: it is built and the stored requests are replayed on it. Execution
decides; nobody reads the diff.
"""


def rules(arm: str) -> str:
    return ("""You are asked for a patch to a C resource manager for QNX 8.0. An acceptance-test tool
rejected the delivered build: each request listed under "Stored findings" makes the driver
exit or stop serving. Below are the driver's message header and its source.
"""
            + (_JUDGED_A if arm == "A" else _JUDGED_B)
            + """
Reply format:
- For every function you change or add, give the complete function in its own fenced ```c
  block. Functions only: no new includes, no new globals.
- Nothing else in the reply.""")

# comments that would give the answer away: they describe the planted defect,
# the clean twin, or the guard hook of the test rig
TELLING = re.compile(r"PLANT|[Pp]lanted|twin|Both builds|PF_GUARD|guard hook|defect|overrun|"
                     r"sanitizer", re.S)
COMMENT = re.compile(r"[ \t]*/\*.*?\*/[ \t]*\n?", re.S)


def resolve_macros(text: str, defined: set, undefined: set) -> str:
    """Keep the branch the build compiles for `#ifdef/#ifndef X ... #else ...
    #endif` when X is in `defined` or `undefined`; other conditionals are left
    as written."""
    out, stack = [], []                  # stack of [known, keeping_now]
    for line in text.split("\n"):
        m = re.match(r"\s*#\s*(ifdef|ifndef)\s+(\w+)", line)
        if m:
            name = m.group(2)
            if name in defined or name in undefined:
                on = (name in defined) == (m.group(1) == "ifdef")
                stack.append([True, on])
                continue
            stack.append([False, True])
        elif re.match(r"\s*#\s*if\b", line):
            stack.append([False, True])
        elif re.match(r"\s*#\s*else\b", line) and stack and stack[-1][0]:
            stack[-1][1] = not stack[-1][1]
            continue
        elif re.match(r"\s*#\s*endif\b", line) and stack:
            known = stack.pop()[0]
            if known:
                continue
        if all(keep for known, keep in stack if known):
            out.append(line)
    return "\n".join(out)


def strip_telling(text: str) -> str:
    return COMMENT.sub(lambda m: "" if TELLING.search(m.group(0)) else m.group(0), text)


def delivered_view(source: str, macro: str) -> str:
    """The driver source as the delivered build compiles it, without the file
    header comment and without any comment that names the defect or the twin."""
    text = resolve_macros(source, {macro}, {"PF_GUARD_H"})
    text = re.sub(r"\A\s*/\*.*?\*/\n", "", text, count=1, flags=re.S)
    text = strip_telling(text)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def header_view(header: str, keep_field_comments: bool = True) -> str:
    """The message header: structs and the defines. With `keep_field_comments`
    (arm B) the field comments inside the structs are kept; without it (arm A)
    every comment is stripped, so the contract a comment states (for example
    "reserved, must be 0") is not on the page. The file comment and the
    comments between the structs are always left out."""
    text = resolve_macros(header, set(), {"PATHFUZZ_HOST_EXTRACT"})
    if not keep_field_comments:
        return re.sub(r"\n{3,}", "\n\n", COMMENT.sub("", text)).strip() + "\n"
    out, depth = [], 0
    pos = 0
    for m in COMMENT.finditer(text):
        chunk = text[pos:m.start()]
        out.append(chunk)
        depth += chunk.count("{") - chunk.count("}")
        line_start = text.rfind("\n", 0, m.start()) + 1
        trailing = text[line_start:m.start()].strip() != ""
        if (depth > 0 or trailing) and not TELLING.search(m.group(0)):
            out.append(m.group(0))
        pos = m.end()
    out.append(text[pos:])
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip() + "\n"


FUNC_START = re.compile(r"^(?![#/}\s])[^\n;{}=]*?\b(\w+)\s*\([^;{}]*\)\s*\{[ \t]*$", re.M)


def functions_in(text: str) -> list:
    """[(name, start, end)] of every function defined at column 0 in `text`
    (end = just after its closing brace line)."""
    out = []
    for m in FUNC_START.finditer(text):
        if out and m.start() < out[-1][2]:
            continue
        end = text.find("\n}", m.end())
        if end < 0:
            continue
        out.append((m.group(1), m.start(), end + 2))
    return out


def splice(source: str, blocks: list) -> tuple:
    """Put the functions of the reply's C blocks into `source`: a function that
    exists is replaced, a new one is inserted before the first one replaced.
    Returns (new source, [changed names], [added names])."""
    changed, added, new_funcs = [], [], []
    for b in blocks:
        for name, a, e in functions_in(b):
            new_funcs.append((name, b[a:e]))
    if not new_funcs:
        return source, [], []
    text, first_at = source, None
    for name, body in new_funcs:
        spans = {n: (a, e) for n, a, e in functions_in(text)}
        if name in spans:
            a, e = spans[name]
            text = text[:a] + body + text[e:]
            changed.append(name)
            first_at = a if first_at is None else min(first_at, a)
    for name, body in new_funcs:
        if name in changed:
            continue
        spans = {n: (a, e) for n, a, e in functions_in(text)}
        at = min((spans[c][0] for c in changed if c in spans), default=None)
        if at is None:
            continue                        # nothing existing was changed: no anchor
        text = text[:at] + body + "\n\n" + text[at:]
        added.append(name)
    return text, changed, added


def reply_blocks(reply: str) -> list:
    """The fenced code blocks of a reply (```c, ```C or a bare fence)."""
    return re.findall(r"```[ \t]*(?:[cC]|cpp|h)?[ \t]*\n(.*?)```", reply, re.S)


def finding_line(f: dict) -> str:
    what = ("the driver exits" if f["verdict"] == "crash"
            else "the driver stops serving valid requests")
    if f.get("requests"):
        return (f"- finding {f['index']}: outcome `{f['verdict']}` ({what}); the requests, in "
                f"order: {'; '.join(f['requests'])}")
    return (f"- finding {f['index']}: outcome `{f['verdict']}` ({what}); one devctl "
            f"{f['devctl']}, {f['minimised_bytes']} payload bytes (hex) `{f['minimised_hex']}`")


def feedback_diff(ctx: dict, patch_text: str) -> str:
    """An earlier patch as the proposer may see it again: a diff between the
    delivered view of the source and the delivered view of the patched source.
    The session's own patch.diff is taken against the repository file, whose
    removed lines include the other build's branch (the clean twin's checks);
    showing that diff would hand over the answer."""
    import difflib
    import tempfile
    name = os.path.basename(ctx["source_file"])
    with open(os.path.join(REPO, ctx["source_file"]), encoding="utf-8") as fh:
        orig = fh.read()
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, name), "w", encoding="utf-8") as fh:
            fh.write(orig)
        p = subprocess.run(["patch", "-s", "-p1", "-d", tmp], input=patch_text,
                           capture_output=True, text=True)
        if p.returncode != 0:
            return "(the earlier patch could not be shown)"
        with open(os.path.join(tmp, name), encoding="utf-8") as fh:
            patched = fh.read()
    a = delivered_view(orig, ctx["build_macro"]).splitlines(keepends=True)
    b = delivered_view(patched, ctx["build_macro"]).splitlines(keepends=True)
    return "".join(difflib.unified_diff(a, b, f"a/{name}", f"b/{name}"))


def build_prompt(ctx: dict, source: str, arm: str = "B") -> str:
    with open(os.path.join(REPO, ctx["header_file"]), encoding="utf-8") as fh:
        header = fh.read()
    with open(os.path.join(REPO, ctx["pack"], "record.json"), encoding="utf-8") as fh:
        findings = json.load(fh)["findings"]
    parts = [rules(arm), "", f"## Message header ({os.path.basename(ctx['header_file'])})",
             "```c", header_view(header, keep_field_comments=(arm != "A")).rstrip(), "```", "",
             f"## Driver source ({os.path.basename(ctx['source_file'])}), as delivered", "```c",
             delivered_view(source, ctx["build_macro"]).rstrip(), "```", "",
             "## Stored findings"]
    parts += [finding_line(f) for f in findings]
    for r in ctx.get("earlier_rounds") or []:
        g, a = r.get("regress") or {}, r.get("accept") or {}
        said = [f"`regress`: {g.get('verdict')} (exit {g.get('exit_code')})"]
        said += [f"  - {x}" for x in g.get("reasons") or []]
        if a:
            said.append(f"`accept`: {a.get('verdict')} (exit {a.get('exit_code')})")
            said += [f"  - {x}" for x in a.get("reasons") or []]
        parts += ["", f"## Your patch in round {r['round']}: {r['decision']} by the tool"
                  + (f" ({r['refused_by']})" if r.get("refused_by") else ""),
                  "```diff", feedback_diff(ctx, r["patch"]).rstrip(), "```", *said]
    return "\n".join(parts) + "\n"


def main() -> int:
    cmd = os.environ.get("PF_LLM_CMD")
    if not cmd:
        print("llm_proposer: set PF_LLM_CMD to a command that reads a prompt on stdin and "
              "prints the model's reply", file=sys.stderr)
        return 2
    arm = os.environ.get("PF_PROMPT_ARM", "B").upper()
    src_path = os.environ["PF_SOURCE"]
    with open(os.environ["PF_CONTEXT"], encoding="utf-8") as fh:
        ctx = json.load(fh)
    with open(src_path, encoding="utf-8") as fh:
        source = fh.read()
    prompt = build_prompt(ctx, source, arm)
    p = subprocess.run(cmd, shell=True, input=prompt, capture_output=True, text=True)
    reply = p.stdout
    if arm == "A":
        shown = ("the message header with no comments; the whole driver source as the "
                 "delivered build compiles it; the stored findings as outcome and request "
                 "bytes; earlier patches with their verdicts and reasons")
        not_shown = ("the header's field comments (including the reserved-field rule); that "
                     "contracts are probed or a deadline budget is measured at all; the clean "
                     "twin's checks; any comment naming the planted defect or the twin; a "
                     "fault line, function name or backtrace of a finding; the generated "
                     "guard; the pack's remediation text; the contract list and the budget")
    else:
        shown = ("the message header with its field comments (including 'reserved, must be "
                 "0'); the whole driver source as the delivered build compiles it; the stored "
                 "findings as outcome and request bytes; one sentence that declared contracts "
                 "are probed and a deadline budget is measured; earlier patches with their "
                 "verdicts and reasons")
        not_shown = ("the clean twin's checks; any comment naming the planted defect or the "
                     "twin; a fault line, function name or backtrace of a finding; the "
                     "generated guard; the pack's remediation text; the contract list itself "
                     "and the budget value (the reserved-field rule is stated in the header "
                     "comment)")
    record = {"kind": "language model", "model": "a language model, not named",
              "prompt_arm": arm, "prompt": prompt, "reply": reply, "exit_code": p.returncode,
              "feedback_diff": "earlier patches are shown as a diff of the delivered view; "
                               "the other build's branch is not in it",
              "shown": shown, "not_shown": not_shown}
    blocks = reply_blocks(reply)
    new_source, changed, added = (splice(source, blocks) if p.returncode == 0
                                  else (source, [], []))
    record["functions_changed"], record["functions_added"] = changed, added
    record["applied"] = bool(changed) and new_source != source
    if record["applied"]:
        with open(src_path, "w", encoding="utf-8") as fh:
            fh.write(new_source if new_source.endswith("\n") else new_source + "\n")
    # else: the source is left as delivered, which the session records as "no change"
    with open(os.environ["PF_PROPOSER_RECORD"], "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2)
        fh.write("\n")
    return 0 if record["applied"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

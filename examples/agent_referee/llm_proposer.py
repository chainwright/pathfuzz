#!/usr/bin/env python3
"""A proposer command for run_session.py that asks a language model for the
patch. Vendor-neutral: the model is whatever command you put in PF_LLM_CMD. It
gets the prompt on stdin and must print the model's reply on stdout.

    PF_LLM_CMD="<your model command>" PF_LLM_MODEL="<its name>" \\
      python3 examples/agent_referee/run_session.py \\
        --proposer-cmd "python3 examples/agent_referee/llm_proposer.py"

What the model is shown: the message struct, the driver's state, and the
function `do_config` as the delivered (planted) build compiles it, plus each
stored finding as a ticket would carry it (outcome, request bytes, source
line when there is one) and, from round 2 on, its earlier patches with the
tool's verdict on each. It is NOT shown the clean twin's checks, the file's
header comment, the generated guard, or the remediation text of the pack:
the answer is not on the page.

What it returns: the complete new text of `do_config` in one fenced C block.
This script splices that function into the source copy at PF_SOURCE. It
decides nothing: `regress` and `accept` do.

Everything is recorded in PF_PROPOSER_RECORD: the model name as given in
PF_LLM_MODEL (or, when PF_LLM_META names a file the model command wrote, what
that file says), the exact prompt, the exact reply.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

RULES = """You are proposing a patch to a C resource manager for QNX 8.0. An acceptance-test
tool rejected the delivered build: the requests listed below make the driver exit or stop
serving. Propose a fix.

Rules:
- Change only the function do_config.
- Reply with the complete new text of do_config in one fenced ```c block, and nothing else.
- Your patch will be built and the stored requests replayed on it. The replay decides."""


def function_span(text: str) -> tuple:
    """(start, end) of `static int do_config(...) { ... }` in the source."""
    m = re.search(r"^static int do_config\(.*?\) \{\n", text, re.M | re.S)
    end = text.index("\n}\n", m.end()) + 3
    return m.start(), end


def as_compiled(func: str) -> str:
    """The function as the planted build compiles it: the `#ifndef PLANT_1`
    block (the clean twin's checks) and the comment naming the defect removed."""
    func = re.sub(r"#ifndef PLANT_1\n.*?#endif\n", "", func, flags=re.S)
    return re.sub(r" *\/\* PLANT_1:.*?\*\/\n", "", func)


def excerpt(text: str, start: str, end: str) -> str:
    a = text.index(start)
    return text[a:text.index(end, a) + len(end)]


def build_prompt(ctx: dict, source: str) -> str:
    with open(os.path.join(REPO, "drivers", "sensor_rm", "sensor_msg.h"), encoding="utf-8") as fh:
        header = fh.read()
    with open(os.path.join(REPO, ctx["pack"], "record.json"), encoding="utf-8") as fh:
        findings = json.load(fh)["findings"]
    a, b = function_span(source)
    parts = [RULES, "", "## Message layout (from the driver's header)", "```c",
             excerpt(header, "struct sensor_config {", "};"),
             "#define SENSOR_CONFIG_TYPE    0x5343u", "#define SENSOR_CONFIG_VERSION 1u", "```",
             "", "## Driver state and helper", "```c",
             excerpt(source, "static uint8_t cfg_data[64];", "} dev;"), "",
             excerpt(source, "static size_t payload_received(", "\n}\n").rstrip(), "```",
             "", "## The function to patch (sensor_rm.c)", "```c",
             as_compiled(source[a:b]).rstrip(), "```", "", "## Stored findings"]
    for f in findings:
        src = f.get("source") or {}
        parts.append(f"- finding {f['index']}: outcome `{f['verdict']}` "
                     f"({'the driver exits' if f['verdict'] == 'crash' else 'the driver stops serving valid requests'}); "
                     f"one devctl {f['devctl']}, {f['minimised_bytes']} payload bytes (hex) "
                     f"`{f['minimised_hex']}`"
                     + (f"; faults at {src['file']}:{src['line']} in {src['function']}"
                        if src else "; no source line"))
    for r in ctx.get("earlier_rounds") or []:
        g = r.get("regress") or {}
        parts += ["", f"## Your patch in round {r['round']}: {r['decision']} by the tool",
                  "```diff", r["patch"].rstrip(), "```",
                  f"`regress` verdict: {g.get('verdict')} (exit {g.get('exit_code')}). "
                  + "; ".join(f"finding {x['index']}: {x['status']} "
                              f"{x['replays_on_new_build']}" for x in g.get("findings") or [])]
    return "\n".join(parts) + "\n"


def main() -> int:
    cmd = os.environ.get("PF_LLM_CMD")
    if not cmd:
        print("llm_proposer: set PF_LLM_CMD to a command that reads a prompt on stdin and "
              "prints the model's reply", file=sys.stderr)
        return 2
    src_path = os.environ["PF_SOURCE"]
    with open(os.environ["PF_CONTEXT"], encoding="utf-8") as fh:
        ctx = json.load(fh)
    with open(src_path, encoding="utf-8") as fh:
        source = fh.read()
    prompt = build_prompt(ctx, source)
    p = subprocess.run(cmd, shell=True, input=prompt, capture_output=True, text=True)
    reply = p.stdout
    record = {"kind": "language model", "model": os.environ.get("PF_LLM_MODEL", "not stated"),
              "prompt": prompt, "reply": reply, "exit_code": p.returncode,
              "shown": "struct, driver state, do_config as the planted build compiles it, the "
                       "stored findings, earlier patches with their verdicts",
              "not_shown": "the clean twin's checks, the file header comment, the generated "
                           "guard, the pack's remediation text"}
    meta = os.environ.get("PF_LLM_META")
    if meta and os.path.isfile(meta):
        with open(meta, encoding="utf-8") as fh:
            record["model_reported_by_the_command"] = fh.read().strip()
    m = re.search(r"```c\n(.*?)```", reply, re.S)
    if p.returncode == 0 and m and "do_config" in m.group(1):
        a, b = function_span(source)
        with open(src_path, "w", encoding="utf-8") as fh:
            fh.write(source[:a] + m.group(1).rstrip() + "\n" + source[b:])
        record["applied"] = True
    else:
        record["applied"] = False          # the source is left as delivered: no patch
    with open(os.environ["PF_PROPOSER_RECORD"], "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2)
        fh.write("\n")
    return 0 if record["applied"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

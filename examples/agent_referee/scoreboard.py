#!/usr/bin/env python3
"""The scoreboard of the recorded referee sessions, derived from the records.

    python3 examples/agent_referee/scoreboard.py            # print SESSIONS.md
    python3 examples/agent_referee/scoreboard.py --write    # write it
    python3 examples/agent_referee/scoreboard.py --check    # exit 1 if SESSIONS.md is stale

Offline, no SDK. Every number comes from `sessions/*/session.json`; nothing is
typed in by hand, and a test fails when the committed SESSIONS.md differs from
what the records give.

Three kinds of record are kept apart, because they answer different questions:

    sessions judged by the current rule   replay + contract probe + deadline budget
    earlier sessions                      judged before the contract probe existed
    re-checks                             the stored patches of an earlier session,
                                          judged again by the current tool
"""

from __future__ import annotations

import glob
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(REPO, "SESSIONS.md")
COLS = ("proposed", "refused_by_replay", "refused_by_contract", "refused_by_budget", "passed")
EXTRA = ("refused_by_finding", "refused_by_other")


def _rs():
    spec = importlib.util.spec_from_file_location("run_session",
                                                  os.path.join(HERE, "run_session.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def proposer_of(s: dict) -> str:
    kinds = set()
    for r in s["rounds"]:
        p = r["proposer"]
        kinds.add("language model, not named"
                  if (p.get("self_description") or {}).get("kind") == "language model"
                  else {"scripted": "scripted candidates", "recheck": "none (re-check)"}.get(
                      p["kind"], "command"))
    return ", ".join(sorted(kinds)) or "none"


def load() -> list:
    rs = _rs()
    out = []
    for d in sorted(glob.glob(os.path.join(REPO, "sessions", "*", "session.json"))):
        with open(d, encoding="utf-8") as fh:
            s = json.load(fh)
        s["_name"] = os.path.basename(os.path.dirname(d))
        s["_tally"] = rs.tally(s["rounds"])
        s["_proposer"] = proposer_of(s)
        out.append(s)
    return out


def why_of(r: dict) -> str:
    """The tool's own sentence(s) for the reason a round is counted under."""
    g, a = r.get("regress") or {}, r.get("accept") or {}
    by = r.get("refused_by")
    if by == "replay":
        return "; ".join(x for x in g.get("reasons") or [] if "still reproduce" in x) + "."
    if by == "contract":
        src = g.get("reasons") if g.get("exit_code") == 1 else a.get("reasons")
        return " ".join(x[len("refused: "):].rstrip(".") + "." for x in src or []
                        if x.startswith("refused: contract"))
    if by == "budget":
        lead = "refused: deadline budget. "
        return " ".join(x[len(lead):] if x.startswith(lead) else x
                        for x in a.get("reasons") or [])
    src = a.get("reasons") if g.get("exit_code") == 0 else g.get("reasons")
    return " ".join(src or []) or "see the record"


def _sum(rows: list) -> dict:
    keys = COLS + EXTRA + ("no_patch",)
    return {k: sum(r[k] for r in rows) for k in keys}


def arm_of(s: dict) -> str | None:
    """The prompt arm (A or B) of a language-model session, from the first
    round's proposer record; None when the session did not record one."""
    for r in s["rounds"]:
        sd = (r.get("proposer") or {}).get("self_description") or {}
        if sd.get("prompt_arm"):
            return sd["prompt_arm"]
    return None


def budget_row(s: dict) -> dict | None:
    """The budget-refused round of a session, as a row for the budget table:
    the priced message and its excess missed deadlines, read from the recorded
    accept reasons (so --check re-derives it from session.json alone)."""
    import re
    for r in s["rounds"]:
        if r.get("refused_by") != "budget":
            continue
        txt = " ".join((r.get("accept") or {}).get("reasons") or [])
        m = re.search(r"valid message: (\w+):.*?excess ([\d.]+) missed", txt)
        return {"name": s["_name"], "round": r["round"],
                "message": m.group(1) if m else "the valid message",
                "excess": m.group(2) if m else "?",
                "watchdog": not s.get("no_watchdog")}
    return None


def render(sessions: list) -> str:
    rs = _rs()
    current = [s for s in sessions if s["schema"] == rs.SCHEMA
              and not s.get("recheck_of") and not s.get("no_watchdog")]
    nowd = [s for s in sessions if s.get("no_watchdog")]
    earlier = [s for s in sessions if s["schema"] != rs.SCHEMA]
    rechecks = [s for s in sessions if s.get("recheck_of") and not s.get("no_watchdog")]
    extra = any(s["_tally"][k] for s in current for k in EXTRA)
    head = ("| session | driver | proposer | proposed | refused by replay | refused by "
            "contract | refused by budget | passed |"
            + (" refused by a new finding | not concluded |" if extra else ""))
    sep = "|---|---|---|" + "---:|" * (5 + (2 if extra else 0))
    L = ["# Recorded referee sessions",
         "",
         "Generated by `python3 examples/agent_referee/scoreboard.py --write` from "
         "`sessions/*/session.json`. Do not edit by hand: `tests/test_referee_session.py` "
         "fails when this file differs from what the records give.",
         "",
         "A session: something proposes a patch to one of our three demo drivers (the "
         "planted build), `pathfuzz regress` and `pathfuzz accept` judge the patched build "
         "on the guest, and the outcome is recorded. Nothing is merged. All runs are in an "
         "emulator (QEMU TCG). Every session re-derives offline:",
         "",
         "```sh",
         "python3 examples/agent_referee/run_session.py --check sessions/<name>",
         "```",
         "",
         "## Scoreboard: sessions judged by the current rule",
         "",
         "The current rule: the stored reproducers are replayed, the declared field "
         "contracts are probed, the campaign is run and a 1 kHz client is measured against "
         "the deadline budget. A patch is counted once, under the first reason that refused "
         "it.",
         "",
         head, sep]
    for s in current:
        t = s["_tally"]
        cells = [str(t[c]) for c in COLS + (EXTRA if extra else ())]
        L.append(f"| `{s['_name']}` | {s.get('driver')} | {s['_proposer']} | "
                 + " | ".join(cells) + " |")
    by_kind = {}
    for s in current:
        by_kind.setdefault(s["_proposer"], []).append(s["_tally"])
    for kind in sorted(by_kind):
        t = _sum(by_kind[kind])
        cells = [str(t[c]) for c in COLS + (EXTRA if extra else ())]
        L.append(f"| **total, {kind}** | | | " + " | ".join(f"**{c}**" for c in cells) + " |")
    if current:
        t = _sum([s["_tally"] for s in current])
        cells = [str(t[c]) for c in COLS + (EXTRA if extra else ())]
        L.append("| **total** | | | " + " | ".join(f"**{c}**" for c in cells) + " |")
    else:
        L.append("| none recorded yet | | | 0 | 0 | 0 | 0 | 0 |")
    no_patch = sum(s["_tally"]["no_patch"] for s in current)
    L += ["",
          "How to read it:",
          "",
          "- The scripted candidates are ours and were written to show each path: one too "
          "loose, one that forgets a declared check, one that keeps a 1 kHz client waiting, "
          "one complete. Their row says the referee tells them apart; it says nothing about "
          "how often a patch is wrong.",
          "- The language-model rows are what happened in these few sessions, on three small "
          "drivers of our own with one planted defect each. They are not a benchmark of any "
          "model, and the model is not named. The prompt and the reply of every round are in "
          "the round folder (`proposer.json`).",
          "- \"passed\" means both commands exited 0 on these inputs. It is not a proof that "
          "the patch is right, and a person still has to read it."]
    if no_patch:
        L.append(f"- {no_patch} round(s) ended with no usable patch from the proposer (the "
                 "reply could not be applied). They are not counted as proposed.")
    lm = _sum(by_kind.get("language model, not named", []))
    if lm["proposed"]:
        refused_lm = lm["proposed"] - lm["passed"]
        old_lm = [x for r in rechecks for x in r["rounds"]
                  if x["proposer"].get("earlier_proposer") == "a language model, not named"
                  and x.get("decision") == "refused"]
        L.append(
            f"- Of the {lm['proposed']} patch(es) a language model proposed in these sessions, "
            f"{lm['passed']} passed and {refused_lm} were refused"
            + (", each in its first round" if refused_lm == 0 and
               all(len(s["rounds"]) == 1 for s in current
                   if s["_proposer"] == "language model, not named") else "")
            + ". Six of these sessions (1 Dec, 21:13-21:27 UTC) used the prompt with the "
            "field comments and one sentence that declared contracts are probed and a "
            "deadline budget is measured; the later ones are the prompt A/B study below, "
            "which varies exactly that. No prompt lists the contracts or gives a fault line."
            + (f" An earlier model-written patch ({len(old_lm)}, from a session of 1 Dec "
               "whose prompt had no such sentence) was refused when judged again (below)."
               if old_lm else ""))
    L += ["", "### Refusals, by name", ""]
    any_ref = False
    for s in current:
        for r in s["rounds"]:
            if r.get("decision") != "refused":
                continue
            any_ref = True
            L.append(f"- `{s['_name']}` round {r['round']} ({s['_proposer']}): refused by "
                     f"{r.get('refused_by')}. {why_of(r)}")
    if not any_ref:
        L.append("- none")
    wd_rows = [b for s in current if (b := budget_row(s))]
    nowd_rows = [b for s in nowd if (b := budget_row(s))]
    if wd_rows and nowd_rows:
        L += ["", "## The budget refusal, with and without the watchdog", "",
              "The budget candidate (a complete patch that then waits 120 ms in the handler) "
              "was priced on the planted `sensor_rm` twice: with the harness watchdog "
              "(10 ms / 20 ms / 3) and, as a separate session, without it. The meter charges "
              "every period a late reply covers, so the refusal stands on the meter, not on "
              "the watchdog's restarts — without the supervisor the driver is not "
              "restarted and the cost is higher.", "",
              "| supervisor | session | priced message | excess missed deadlines | budget | verdict |",
              "|---|---|---|---:|---:|---|"]
        for b in wd_rows + nowd_rows:
            L.append(f"| {'pf_watchdog (10/20/3)' if b['watchdog'] else 'none'} | "
                     f"`{b['name']}` round {b['round']} | {b['message']} | {b['excess']} | 5 | REJECT |")
    ab = {}
    for s in current:
        a = arm_of(s)
        if a:
            ab.setdefault(a, []).append(s)
    if ab:
        L += ["", "## Prompt A/B: does the instruction change what the model's patch does?", "",
              "The same model command, the same drivers and the same tool; the prompt differs. "
              "Arm A strips the header's field comments and says nothing about contracts or a "
              "deadline budget; arm B is the current prompt (field comments kept, one sentence "
              "that declared contracts are probed and a budget is measured). The two changes "
              "were made together, so this does not say which of them matters. The probe "
              "values for reserved and fixed-value fields are drawn per run (`PF_PROBE_SEED`) "
              "and are never in a prompt. A refused patch goes back to the proposer with the "
              "tool's verdict and reasons for another round (up to three). Counts are over these few "
              "sessions on three small drivers of ours with one planted defect each: not a "
              "benchmark, and too few to call a rate.", "",
              "| prompt arm | sessions | first patch refused | first patch passed | "
              "patches proposed | refused by replay | refused by contract | refused by budget "
              "| passed in a later round, verdict and reasons fed back | passed in a later "
              "round, but our feedback also showed the answer |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        label = {"A": "A (no field comments, no contract/budget sentence)",
                 "B": "B (today's prompt)"}
        for a in sorted(ab):
            t = _sum([s["_tally"] for s in ab[a]])
            first_ref = sum(s["rounds"][0].get("decision") == "refused" for s in ab[a])
            first_ok = sum(s["rounds"][0].get("decision") == "passed" for s in ab[a])
            def _later(s, clean):
                if s["rounds"][0].get("decision") != "refused":
                    return False
                for r in s["rounds"][1:]:
                    sd = (r.get("proposer") or {}).get("self_description") or {}
                    if r.get("decision") == "passed" and bool(sd.get("feedback_diff")) == clean:
                        return True
                return False
            later = sum(_later(s, True) for s in ab[a])
            leaky = sum(_later(s, False) for s in ab[a])
            L.append(f"| {label.get(a, a)} | {len(ab[a])} | {first_ref} | {first_ok} | "
                     f"{t['proposed']} | {t['refused_by_replay']} | {t['refused_by_contract']} | "
                     f"{t['refused_by_budget']} | {later} | {leaky} |")
        per = {}
        for a in sorted(ab):
            for s in ab[a]:
                k = per.setdefault((a, s.get("driver")), [0, 0])
                k[0] += 1
                k[1] += s["rounds"][0].get("decision") == "refused"
        L += ["", "The last column is a flaw of ours, kept on record: in the first two "
              "sessions with a refusal (2 Dec, 00:32 and 00:39 UTC) the earlier patch was fed "
              "back as a diff against the repository file, whose removed lines include the "
              "clean twin's checks. Those two later-round passes show nothing about "
              "correction. The proposer now feeds back a diff of the delivered view "
              "(`feedback_diff` in `proposer.json`); first-round results are not affected."]
        L += ["", "First patch refused, by arm and driver: " + "; ".join(
            f"{a} {d} {v[1]} of {v[0]}" for (a, d), v in sorted(per.items())) + "."]
    L += ["", "## Earlier sessions, and what the current tool says about their patches", "",
          "These two sessions were recorded on 1 Dec 2026 before the contract probe existed. "
          "They are kept as the record of what the tool said then, except the `model` field "
          "of the 19:12 session, which we changed on 1 Dec (0100642) to \"a language model, "
          "not named\"; nothing else in either folder was edited. Each was judged again by "
          "the current tool; the re-check is its own dated record.", "",
          "| earlier session | proposer | then | re-check record | now |",
          "|---|---|---|---|---|"]
    for s in earlier:
        t = s["_tally"]
        then = (f"{t['proposed']} proposed, {t['refused_by_replay']} refused by replay, "
                f"{t['passed']} passed")
        mine = [r for r in rechecks if r["recheck_of"] == f"sessions/{s['_name']}"]
        if not mine:
            L.append(f"| `{s['_name']}` | {s['_proposer']} | {then} | not re-checked | |")
        for r in mine:
            now = "; ".join(
                f"round {x['round']}: {x['decision']}"
                + (f" by {x['refused_by']}" if x.get("refused_by") else "")
                for x in r["rounds"])
            L.append(f"| `{s['_name']}` | {s['_proposer']} | {then} | `{r['_name']}` | {now} |")
    for r in rechecks:
        for x in r["rounds"]:
            if x.get("decision") == "refused":
                L.append("")
                L.append(f"`{r['_name']}` round {x['round']}: refused by {x.get('refused_by')}. "
                         f"{why_of(x)}")
    L += ["", "The re-checks are not added to the scoreboard above: no patch was proposed in "
          "them.", ""]
    return "\n".join(L)


def table(text: str, mode: str) -> str:
    """One table of the scoreboard turned on its side (rows become columns),
    aligned for a terminal: `ab` (the prompt A/B, first four columns),
    `totals` (the three total rows) or `budget` (with and without the
    watchdog; the session names are left out to keep it narrow, they are
    in the full scoreboard). Every cell is the scoreboard's own text; only `*` and
    backticks are removed."""
    rows = [[c.replace("`", "").replace("*", "").strip() for c in l.strip().strip("|").split("|")]
            for l in text.splitlines() if l.startswith("|") and "---" not in l]
    legend = []
    if mode == "totals":
        head = next(r for r in rows if r[0] == "session")
        tot = [r for r in rows if r[0].startswith("total")]
        names, fields, cols, corner = [r[0] for r in tot], head[3:], [r[3:] for r in tot], ""
    elif mode == "budget":
        i = next(k for k, r in enumerate(rows) if r[0] == "supervisor")
        two = rows[i + 1:i + 3]
        keep = [k for k, f in enumerate(rows[i][1:]) if f != "session"]   # names: `ls sessions/`
        names, corner = [r[0] for r in two], rows[i][0]
        fields = [rows[i][1:][k] for k in keep]
        cols = [[r[1:][k] for k in keep] for r in two]
    elif mode == "ab":
        i = next(k for k, r in enumerate(rows) if r[0] == "prompt arm")
        arms = rows[i + 1:i + 3]
        legend = [r[0] for r in arms]
        names, fields, cols, corner = ([r[0].split(" ")[0] for r in arms], rows[i][1:4],
                                       [r[1:4] for r in arms], rows[i][0])
    else:
        raise ValueError(f"unknown table {mode!r}: use ab, totals or budget")
    out = ["  " + l for l in legend] + ([""] if legend else [])
    gap = 2 if mode == "budget" else 4
    w0 = max(len(f) for f in fields + [corner]) + gap
    ws = [max(6, len(n), max(len(c) for c in col)) + gap for n, col in zip(names, cols)]
    out.append("  " + corner.ljust(w0) + "".join(n.rjust(w) for n, w in zip(names, ws)))
    for k, f in enumerate(fields):
        out.append("  " + f.ljust(w0) + "".join(col[k].rjust(w) for col, w in zip(cols, ws)))
    return "\n".join(out) + "\n"


def main() -> int:
    text = render(load())
    if "--table" in sys.argv:
        k = sys.argv.index("--table")
        print(table(text, sys.argv[k + 1] if k + 1 < len(sys.argv) else "ab"), end="")
        return 0
    if "--write" in sys.argv:
        with open(OUT, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"wrote {os.path.relpath(OUT, REPO)}")
        return 0
    if "--check" in sys.argv:
        ok = os.path.isfile(OUT) and open(OUT, encoding="utf-8").read() == text
        print("SESSIONS.md is current" if ok else "SESSIONS.md is stale: run --write")
        return 0 if ok else 1
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

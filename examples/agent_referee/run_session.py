#!/usr/bin/env python3
"""A patch proposer and the referee: one recorded session.

Something proposes a patch to a driver that an acceptance pack has rejected.
Pathfuzz decides, by execution, whether the patch holds:

    1. `pathfuzz regress --json`  replays the pack's stored reproducers on the
       patched build              (exit 1 = still affected: the patch is refused)
    2. `pathfuzz accept --json`   runs the campaign and the deadline budget on
       the patched build          (exit 0 = no finding, inside the budget)

A patch passes only when both exit 0. Nothing is merged here: the session ends
with a record a person reads before merging.

The proposer is outside the tool. Two kinds:

    --proposer scripted           the fixed candidate patches in patches/
                                  (patch_1.diff, patch_2.diff, ...), in order
    --proposer-cmd "<command>"    any program, for instance a coding agent. It
                                  is run once per round with
                                    PF_SOURCE   the source file to edit in place
                                    PF_CONTEXT  a JSON file: round, the pack's
                                                handling record, earlier verdicts
                                    PF_PROPOSER_RECORD  where it may write a JSON
                                                object about itself (model,
                                                prompt); copied into the record
                                  and must leave the patched file at PF_SOURCE.

Live (SDK container and a running guest, as for `pathfuzz accept`):

    python3 examples/agent_referee/run_session.py
    python3 examples/agent_referee/run_session.py --proposer-cmd ./my_agent.sh

Offline, no SDK: re-derive every verdict of a recorded session from its
stored replays and its stored run, and check the patch hashes:

    python3 examples/agent_referee/run_session.py --check sessions/<name>

Scope: the demo driver `sensor_rm` (planted build), its pack
`acceptance/sensor_rm`. The patch is applied to a copy of the source inside the
session folder; the repository's driver source is never edited.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SOURCE = os.path.join("drivers", "sensor_rm", "sensor_rm.c")
PACK = os.path.join("acceptance", "sensor_rm")
OUT_BIN = os.path.join("build", "out", "gcc_ntox86_64")
CFLAGS = "-Vgcc_ntox86_64 -Wall -Wextra -O1 -g -fno-omit-frame-pointer -DPLANT_1 -Idrivers/sensor_rm"
SCHEMA = "pathfuzz.referee-session/1"


def sha256(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def git(*a) -> str:
    p = subprocess.run(["git", "-C", REPO, *a], capture_output=True, text=True)
    return p.stdout.strip()


def pathfuzz(argv: list, log: list, rnd: int = 0) -> tuple:
    """Run the CLI; returns (exit code, parsed JSON from stdout, stderr text)."""
    env = dict(os.environ, PYTHONPATH=os.path.join(REPO, "src"))
    cmd = [sys.executable, "-m", "pathfuzz.cli", *argv]
    p = subprocess.run(cmd, cwd=REPO, env=env, capture_output=True, text=True)
    shown = "pathfuzz " + " ".join(argv)
    log.append({"round": rnd, "command": shown, "exit_code": p.returncode, "stdout": p.stdout,
                "stderr_tail": "\n".join(p.stderr.strip().splitlines()[-25:])})
    try:
        obj = json.loads(p.stdout)
    except ValueError:
        obj = None
    return p.returncode, obj, p.stderr


def target_json(k: int, src_rel: str) -> dict:
    """The target file of the patched build: the delivered (planted) build
    flags, the patched source, a plain and an instrumented binary."""
    plain, cov = f"sensor_rm_patch_{k}", f"sensor_rm_patch_{k}_cov"
    build = (f"make -C drivers cov && make -C drivers all && "
             f"qcc {CFLAGS} -o {OUT_BIN}/{plain} {src_rel} && "
             f"qcc {CFLAGS} -fsanitize-coverage=trace-pc -o {OUT_BIN}/{cov} {src_rel} "
             f"{OUT_BIN}/cov_rt.o")
    return {"name": f"sensor_rm_patch_{k}", "origin": "own", "licence": "Apache-2.0",
            "header": "drivers/sensor_rm/sensor_msg.h", "device_path": "/dev/sensor",
            "seeds": "drivers/sensor_rm/seeds.json",
            "dcmd_macros": {"config": "DCMD_SENSOR_CONFIG", "read": "DCMD_SENSOR_READ"},
            "build": build, "instrument": True, "driver_instrumented": cov,
            "confirm_buggy": plain, "bystander_b": "sensor_rm_noasan",
            "watchdog": {"period_ms": 10, "deadline_ms": 20, "max_miss": 3},
            "budget": {"period_us": 1000, "max_missed_per_message": 5}}


def propose(k: int, rdir: str, args, history: list) -> dict:
    """Leave the round's patched source in rdir/sensor_rm.c; return what is
    known about the proposer."""
    src = os.path.join(rdir, "sensor_rm.c")
    shutil.copyfile(os.path.join(REPO, SOURCE), src)
    if args.proposer_cmd:
        ctx = os.path.join(rdir, "context.json")
        with open(os.path.join(REPO, PACK, "handling.json"), encoding="utf-8") as fh:
            handling = json.load(fh)
        with open(ctx, "w", encoding="utf-8") as fh:
            json.dump({"round": k, "source_file": SOURCE, "pack": PACK,
                       "handling_record": handling, "earlier_rounds": history}, fh, indent=2)
        rec = os.path.join(rdir, "proposer.json")
        env = dict(os.environ, PF_SOURCE=src, PF_CONTEXT=ctx, PF_PROPOSER_RECORD=rec,
                   PF_ROUND=str(k))
        p = subprocess.run(args.proposer_cmd, shell=True, cwd=REPO, env=env)
        info = {"kind": "command", "exit_code": p.returncode}
        if os.path.isfile(rec):
            with open(rec, encoding="utf-8") as fh:
                info["self_description"] = json.load(fh)
        return info
    patch = os.path.join(HERE, "patches", f"patch_{k}.diff")
    if not os.path.isfile(patch):
        raise SystemExit(f"no scripted candidate for round {k}: {patch}")
    subprocess.run(["patch", "-s", "-p1", "-d", rdir, "-i", patch], check=True)
    return {"kind": "scripted", "candidate": os.path.relpath(patch, REPO),
            "candidate_sha256": sha256(patch)}


def write_diff(rdir: str) -> dict:
    with open(os.path.join(REPO, SOURCE), encoding="utf-8") as fh:
        a = fh.readlines()
    with open(os.path.join(rdir, "sensor_rm.c"), encoding="utf-8") as fh:
        b = fh.readlines()
    d = list(difflib.unified_diff(a, b, "a/sensor_rm.c", "b/sensor_rm.c"))
    path = os.path.join(rdir, "patch.diff")
    with open(path, "w", encoding="utf-8") as fh:
        fh.writelines(d)
    return {"file": "patch.diff", "sha256": sha256(path),
            "added": sum(l.startswith("+") and not l.startswith("+++") for l in d),
            "removed": sum(l.startswith("-") and not l.startswith("---") for l in d),
            "base": {"file": SOURCE, "sha256": sha256(os.path.join(REPO, SOURCE))}}


def run_session(args) -> int:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
    out = os.path.abspath(args.out or os.path.join(REPO, "sessions", f"referee_{stamp}"))
    os.makedirs(out)
    status = git("status", "--porcelain", "--untracked-files=no", "--", "src", "drivers",
                 "build", "targets", "examples")
    session = {"schema": SCHEMA, "started_utc": utc(), "label": "QEMU TCG, emulated",
               "tool": {"commit": git("rev-parse", "HEAD"), "dirty": bool(status)},
               "stored_pack": PACK, "driver_source": SOURCE,
               "rule": "a patch passes only when `regress` exits 0 on the stored reproducers "
                       "and, if run, `accept` exits 0 on the patched build",
               "rounds": []}
    history, log, passed = [], [], None
    for k in range(1, args.max_rounds + 1):
        rdir = os.path.join(out, f"round_{k}")
        os.makedirs(rdir)
        rel = os.path.relpath(rdir, REPO)
        rnd = {"round": k, "proposer": propose(k, rdir, args, history)}
        rnd["patch"] = write_diff(rdir)
        if not (rnd["patch"]["added"] or rnd["patch"]["removed"]):
            rnd["decision"] = "no change proposed"
            session["rounds"].append(rnd)
            break
        tj = os.path.join(rdir, "target.json")
        with open(tj, "w", encoding="utf-8") as fh:
            json.dump(target_json(k, os.path.join(rel, "sensor_rm.c")), fh, indent=2)
            fh.write("\n")
        code, rep, err = pathfuzz(["regress", "--pack", PACK, "--target",
                                   os.path.join(rel, "target.json"), "--json",
                                   "--out", os.path.join(rel, "regress")], log, k)
        rnd["regress"] = {"exit_code": code, "verdict": (rep or {}).get("verdict"),
                          "counts": (rep or {}).get("counts"),
                          "replays": (rep or {}).get("replays"),
                          "control": (rep or {}).get("control"),
                          "new_build": (rep or {}).get("new_build"),
                          "report": "regress/regress.json" if rep else None}
        if rep is None:
            rnd["regress"]["error"] = "\n".join(err.strip().splitlines()[-8:])
        ok = code == 0
        if ok and args.accept:
            code, acc, err = pathfuzz(["accept", "--target", os.path.join(rel, "target.json"),
                                       "--json", "--out", os.path.join(rel, "acceptance")],
                                      log, k)
            rnd["accept"] = {"exit_code": code, "verdict": (acc or {}).get("verdict"),
                             "findings": (acc or {}).get("findings"),
                             "executed_inputs": (acc or {}).get("executed_inputs"),
                             "budget": (acc or {}).get("budget"),
                             "reasons": (acc or {}).get("reasons"),
                             "pack": "acceptance" if acc else None}
            if acc is None:
                rnd["accept"]["error"] = "\n".join(err.strip().splitlines()[-8:])
            ok = code == 0
        rnd["decision"] = "passed" if ok else "refused"
        session["rounds"].append(rnd)
        history.append({"round": k, "patch": open(os.path.join(rdir, "patch.diff")).read(),
                        "regress": rep, "decision": rnd["decision"]})
        print(f"round {k}: regress {rnd['regress']['verdict']} (exit "
              f"{rnd['regress']['exit_code']})"
              + (f", accept {rnd['accept']['verdict']} (exit {rnd['accept']['exit_code']})"
                 if "accept" in rnd else "") + f" -> {rnd['decision']}")
        if ok:
            passed = k
            break
    n = len(session["rounds"])
    refused = sum(r.get("decision") == "refused" for r in session["rounds"])
    session.update(ended_utc=utc(), proposed=n, refused=refused, passed_round=passed,
                   outcome=(f"{n} patch(es) proposed, {refused} refused by the tool, "
                            + (f"round {passed} passed" if passed else "none passed")
                            + "; nothing was merged: a person reads this record and decides"))
    with open(os.path.join(out, "session.json"), "w", encoding="utf-8") as fh:
        json.dump(session, fh, indent=2)
        fh.write("\n")
    with open(os.path.join(out, "SESSION.md"), "w", encoding="utf-8") as fh:
        fh.write(render(session, log, out))
    print(session["outcome"])
    print(f"record -> {os.path.relpath(out, REPO)}/ (session.json, SESSION.md)")
    return 0 if passed else 1


def render(s: dict, log: list, out_dir: str) -> str:
    """SESSION.md: a plain log of what was proposed, what was run and what
    came back, in order."""
    out = [f"# Referee session, {s['started_utc']}", "",
           f"Stored pack: `{s['stored_pack']}`. Driver source: `{s['driver_source']}` "
           f"(planted build). Tool commit `{s['tool']['commit'][:7]}`"
           f"{' (dirty tree)' if s['tool']['dirty'] else ''}. {s['label']}.", "",
           f"Rule: {s['rule']}.", "", f"**Outcome: {s['outcome']}.**", ""]
    for r in s["rounds"]:
        p = r["proposer"]
        who = f"scripted candidate `{p['candidate']}`" if p["kind"] == "scripted" else \
            "the proposer command (`proposer.json` in the round folder, when it wrote one)"
        out += [f"## Round {r['round']}: {r.get('decision')}", "", f"Proposed by: {who}.",
                f"Patch: `round_{r['round']}/patch.diff` (+{r['patch']['added']} "
                f"-{r['patch']['removed']}, sha256 `{r['patch']['sha256'][:12]}`).", "",
                "```diff"]
        with open(os.path.join(out_dir, f"round_{r['round']}", "patch.diff"),
                  encoding="utf-8") as fh:
            out += [fh.read().rstrip(), "```", ""]
        for e in (x for x in log if x["round"] == r["round"]):
            out += ["```", "$ " + e["command"],
                    e["stdout"].rstrip() or "(nothing on stdout)",
                    f"[exit {e['exit_code']}]", "```", ""]
            if e["stderr_tail"]:
                out += ["Last lines on stderr:", "", "```", e["stderr_tail"], "```", ""]
    return "\n".join(out)


def check(session_dir: str) -> int:
    """Offline: every stored verdict is re-derived, every patch hash checked."""
    with open(os.path.join(session_dir, "session.json"), encoding="utf-8") as fh:
        s = json.load(fh)
    bad, log = [], []
    def dangling(o, where):              # a value that points at a field must find it
        if isinstance(o, dict):
            for k, v in o.items():
                if isinstance(v, str) and v.startswith("see ") and v[4:] not in o:
                    bad.append(f"{where}: {k} points at {v[4:]!r}, which is not in the record")
                dangling(v, where)
        elif isinstance(o, list):
            for x in o:
                dangling(x, where)
    dangling(s, "session.json")
    for r in s["rounds"]:
        pj = os.path.join(session_dir, f"round_{r['round']}", "proposer.json")
        if os.path.isfile(pj):
            with open(pj, encoding="utf-8") as fh:
                dangling(json.load(fh), f"round {r['round']} proposer.json")
        rdir = os.path.join(session_dir, f"round_{r['round']}")
        if sha256(os.path.join(rdir, "patch.diff")) != r["patch"]["sha256"]:
            bad.append(f"round {r['round']}: patch.diff is not the recorded file")
        with tempfile.TemporaryDirectory() as tmp:       # the diff yields the stored source
            shutil.copyfile(os.path.join(REPO, SOURCE), os.path.join(tmp, "sensor_rm.c"))
            if sha256(os.path.join(REPO, SOURCE)) == r["patch"]["base"]["sha256"]:
                subprocess.run(["patch", "-s", "-p1", "-d", tmp, "-i",
                                os.path.join(os.path.abspath(rdir), "patch.diff")], check=True)
                if sha256(os.path.join(tmp, "sensor_rm.c")) != \
                        sha256(os.path.join(rdir, "sensor_rm.c")):
                    bad.append(f"round {r['round']}: the patch does not give the stored source")
            else:
                print(f"round {r['round']}: the driver source changed since the session; "
                      "patch not re-applied")
        g = r.get("regress") or {}
        if g.get("report"):
            code, rep, _ = pathfuzz(["regress", "--from",
                                     os.path.join(rdir, g["report"]), "--json"], log)
            if (code, (rep or {}).get("verdict")) != (g["exit_code"], g["verdict"]):
                bad.append(f"round {r['round']}: regress recomputes to {code}")
        a = r.get("accept") or {}
        if a.get("pack"):
            with open(os.path.join(rdir, a["pack"], "record.json"), encoding="utf-8") as fh:
                run = json.load(fh)["campaign"]["run"]
            with tempfile.TemporaryDirectory() as tmp:
                code, acc, _ = pathfuzz(["accept", "--target", os.path.join(rdir, "target.json"),
                                         "--from-run", run, "--json",
                                         "--out", os.path.join(tmp, "acceptance")], log)
            if (code, (acc or {}).get("verdict")) != (a["exit_code"], a["verdict"]):
                bad.append(f"round {r['round']}: accept recomputes to {code}")
        want = "passed" if (g.get("exit_code") == 0 and a.get("exit_code", 0) == 0) else "refused"
        if r.get("decision") in ("passed", "refused") and r["decision"] != want:
            bad.append(f"round {r['round']}: decision {r['decision']} does not follow from "
                       "the exit codes")
        print(f"round {r['round']}: regress {g.get('verdict')} (exit {g.get('exit_code')})"
              + (f", accept {a.get('verdict')} (exit {a.get('exit_code')})" if a else "")
              + f" -> {r.get('decision')}")
    for b in bad:
        print("SESSION CHECK FAIL: " + b, file=sys.stderr)
    if not bad:
        print(f"SESSION OK ({s['outcome']})")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--proposer", choices=["scripted"], default="scripted")
    ap.add_argument("--proposer-cmd", help="a command that edits $PF_SOURCE in place")
    ap.add_argument("--max-rounds", type=int, default=2)
    ap.add_argument("--no-accept", dest="accept", action="store_false",
                    help="stop after regress (no campaign, no deadline budget)")
    ap.add_argument("--out", help="session folder (default sessions/referee_<utc stamp>)")
    ap.add_argument("--check", metavar="SESSION_DIR",
                    help="offline: re-derive the verdicts of a recorded session")
    args = ap.parse_args()
    if args.check:
        return check(args.check)
    return run_session(args)


if __name__ == "__main__":
    raise SystemExit(main())

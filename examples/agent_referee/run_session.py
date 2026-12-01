#!/usr/bin/env python3
"""A patch proposer and the referee: one recorded session.

Something proposes a patch to a driver that an acceptance pack has rejected.
Pathfuzz decides, by execution, whether the patch holds:

    1. `pathfuzz regress --json`  replays the pack's stored reproducers on the
       patched build and probes the contracts its target file declares
                                  (exit 1 = still affected, or a declared
                                  check was dropped: the patch is refused)
    2. `pathfuzz accept --json`   runs the campaign, the contract probe and the
       deadline budget on the patched build
                                  (exit 0 = no finding, contracts held, inside
                                  the budget)

A patch passes only when both exit 0. Nothing is merged here: the session ends
with a record a person reads before merging.

A refused patch is refused for a named reason (`refused_by` in the record):

    replay     a stored reproducer still reproduces
    contract   a declared contract is not enforced any more, or the valid
               message is no longer accepted (the reasons name the contract)
    budget     no finding, but a priced message costs our 1 kHz client more
               missed deadlines than the budget
    finding    the campaign found a message that makes the patched build exit
               or stop serving
    other      nothing was concluded (the patch did not build, a run failed)

The proposer is outside the tool. Three kinds:

    --proposer scripted           the fixed candidate patches in patches/
                                  (patch_1.diff, patch_2.diff, ...), in order;
                                  they exist for sensor_rm only
    --proposer-cmd "<command>"    any program, for instance a coding agent. It
                                  is run once per round with
                                    PF_SOURCE   the source file to edit in place
                                    PF_CONTEXT  a JSON file: round, driver,
                                                source, header, the pack, the
                                                build macro, earlier verdicts
                                    PF_PROPOSER_RECORD  where it may write a JSON
                                                object about itself (prompt,
                                                reply); copied into the record
                                  and must leave the patched file at PF_SOURCE.
    --recheck sessions/<name>     no proposer: the stored patched source of
                                  every round of an earlier session is judged
                                  again by the tool as it is now. The earlier
                                  session is not touched; the result is a new,
                                  dated record that names it.

Live (SDK container and a running guest, as for `pathfuzz accept`):

    python3 examples/agent_referee/run_session.py
    python3 examples/agent_referee/run_session.py --driver ring_rm --proposer-cmd ./my_agent.sh
    python3 examples/agent_referee/run_session.py --recheck sessions/<name>

Offline, no SDK: re-derive every verdict of a recorded session from its
stored replays, contract probes and run, and check the patch hashes:

    python3 examples/agent_referee/run_session.py --check sessions/<name>

Scope: our three demo drivers (planted builds) and their packs. The patch is
applied to a copy of the source inside the session folder; the repository's
driver source is never edited.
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
OUT_BIN = os.path.join("build", "out", "gcc_ntox86_64")
CFLAGS_BASE = "-Vgcc_ntox86_64 -Wall -Wextra -O1 -g -fno-omit-frame-pointer"
SCHEMA = "pathfuzz.referee-session/2"
SCHEMAS = ("pathfuzz.referee-session/1", SCHEMA)

# The three demo drivers: the delivered (planted) build of each, its pack, and
# the contracts its header declares in words ("reserved, must be 0", a buffer
# size, a capacity). The contracts go into the target file of every patched
# build, where `regress` and `accept` read them.
DRIVERS = {
    "sensor_rm": {
        "source": "drivers/sensor_rm/sensor_rm.c", "header": "drivers/sensor_rm/sensor_msg.h",
        "seeds": "drivers/sensor_rm/seeds.json", "pack": "acceptance/sensor_rm",
        "macro": "PLANT_1", "device_path": "/dev/sensor",
        "dcmd_macros": {"config": "DCMD_SENSOR_CONFIG", "read": "DCMD_SENSOR_READ"},
        "base_build": "make -C drivers cov && make -C drivers all",
        "bystander_b": "sensor_rm_noasan",
        "contracts": [
            {"kind": "reserved", "format": "sensor_config", "field": "zero"},
            {"kind": "max", "format": "sensor_config", "field": "nbytes", "limit": 64,
             "limit_name": "sizeof data[]"},
            {"kind": "reserved", "format": "sensor_read", "field": "reserved"}]},
    "ring_rm": {
        "source": "drivers/ring_rm/ring_rm.c", "header": "drivers/ring_rm/ring_msg.h",
        "seeds": "drivers/ring_rm/seeds.json", "pack": "acceptance/ring_rm",
        "macro": "PLANT_3", "device_path": "/dev/ring",
        "dcmd_macros": {"config": "DCMD_RING_CONFIG", "read": "DCMD_RING_READ"},
        "base_build": "make -C drivers cov && make -C drivers all && make -C drivers ring",
        "bystander_b": "ring_rm_noasan",
        "contracts": [
            {"kind": "max", "format": "ring_config", "field": "min_count", "limit": 16,
             "limit_name": "RING_CAPACITY"},
            {"kind": "reserved", "format": "ring_config", "field": "zero"},
            {"kind": "equals", "format": "ring_config", "field": "flags", "value": 0},
            {"kind": "reserved", "format": "ring_read", "field": "reserved"},
            {"kind": "equals", "format": "ring_read", "field": "flags", "value": 0}]},
    "logbuf_rm": {
        "source": "drivers/logbuf_rm/logbuf_rm.c", "header": "drivers/logbuf_rm/logbuf_msg.h",
        "seeds": "drivers/logbuf_rm/seeds.json", "pack": "acceptance/logbuf_rm",
        "macro": "PLANT_2", "device_path": "/dev/logbuf",
        "dcmd_macros": {"put": "DCMD_LOGBUF_PUT", "stat": "DCMD_LOGBUF_STAT"},
        "base_build": "make -C drivers cov && make -C drivers all && make -C drivers logbuf",
        "bystander_b": "logbuf_rm_noasan",
        "contracts": [
            {"kind": "window", "format": "logbuf_put", "offset": "offset", "length": "nbytes",
             "limit": 256, "limit_name": "LOGBUF_CAPACITY"},
            {"kind": "max", "format": "logbuf_put", "field": "nbytes", "limit": 32,
             "limit_name": "sizeof data[]"},
            {"kind": "reserved", "format": "logbuf_put", "field": "zero"},
            {"kind": "reserved", "format": "logbuf_stat", "field": "reserved"},
            {"kind": "equals", "format": "logbuf_stat", "field": "flags", "value": 0}]},
}
RULE = ("a patch passes only when `regress` exits 0 (the stored reproducers no longer "
        "reproduce and every declared contract is held) and, if run, `accept` exits 0 on the "
        "patched build (no finding, contracts held, inside the deadline budget)")
REFUSED_BY = ("replay", "contract", "budget", "finding", "other")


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


def source_name(driver: str) -> str:
    return os.path.basename(DRIVERS[driver]["source"])


def target_json(k: int, src_rel: str, driver: str = "sensor_rm",
                build_tag: str | None = None, with_watchdog: bool = True) -> dict:
    """The target file of the patched build: the delivered (planted) build
    flags, the patched source, a plain and an instrumented binary, and the
    contracts the driver's interface declares.

    `build_tag` (the session's own stamp) makes the build name unique per
    session, so two sessions never share `sensor_rm_patch_1` (r6 P1-15).
    `with_watchdog=False` drops the supervisor from the target, so the budget
    is measured on an unsupervised driver (r6 P0-4: the budget refusal stands
    on the meter, not the watchdog's restarts)."""
    d = DRIVERS[driver]
    base = f"{driver}_patch_{k}" if build_tag is None else f"{driver}_{build_tag}_{k}"
    plain, cov = base, f"{base}_cov"
    cflags = f"{CFLAGS_BASE} -D{d['macro']} -I{os.path.dirname(d['source'])}"
    build = (f"{d['base_build']} && "
             f"qcc {cflags} -o {OUT_BIN}/{plain} {src_rel} && "
             f"qcc {cflags} -fsanitize-coverage=trace-pc -o {OUT_BIN}/{cov} {src_rel} "
             f"{OUT_BIN}/cov_rt.o")
    tgt = {"name": plain, "origin": "own", "licence": "Apache-2.0",
           "header": d["header"], "device_path": d["device_path"], "seeds": d["seeds"],
           "dcmd_macros": d["dcmd_macros"],
           "build": build, "instrument": True, "driver_instrumented": cov,
           "confirm_buggy": plain, "bystander_b": d["bystander_b"],
           "contracts": d["contracts"],
           "budget": {"period_us": 1000, "max_missed_per_message": 5}}
    if with_watchdog:
        tgt["watchdog"] = {"period_ms": 10, "deadline_ms": 20, "max_miss": 3}
    return tgt


def refused_by(rnd: dict) -> str:
    """Why a refused round was refused, from its recorded exit codes and
    `refusal` lists: the first of replay, contract, budget, finding; `other`
    when nothing was concluded. Pure, so `--check` re-derives it."""
    g, a = rnd.get("regress") or {}, rnd.get("accept") or {}
    if g.get("exit_code") == 1:
        why = g.get("refusal")
        if why is None:                       # a record from before the contract probe
            why = ["replay"]
        for k in ("replay", "contract"):
            if k in why:
                return k
        return "finding" if "new finding" in why else "other"
    if g.get("exit_code") == 0 and a.get("exit_code") == 1:
        why = a.get("refusal") or []
        if "finding" in why:
            return "finding"
        if "deadline budget" in why:
            return "budget"
        if "contract" in why:
            return "contract"
    return "other"


def decision_of(rnd: dict) -> str:
    g, a = rnd.get("regress") or {}, rnd.get("accept") or {}
    return "passed" if (g.get("exit_code") == 0 and a.get("exit_code", 0) == 0) else "refused"


def propose(k: int, rdir: str, args, history: list) -> dict:
    """Leave the round's patched source in the round folder; return what is
    known about the proposer."""
    d = DRIVERS[args.driver]
    src = os.path.join(rdir, source_name(args.driver))
    shutil.copyfile(os.path.join(REPO, d["source"]), src)
    if args.proposer_cmd:
        ctx = os.path.join(rdir, "context.json")
        with open(os.path.join(REPO, d["pack"], "handling.json"), encoding="utf-8") as fh:
            handling = json.load(fh)
        with open(ctx, "w", encoding="utf-8") as fh:
            json.dump({"round": k, "driver": args.driver, "source_file": d["source"],
                       "header_file": d["header"], "pack": d["pack"],
                       "build_macro": d["macro"], "handling_record": handling,
                       "earlier_rounds": history}, fh, indent=2)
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
    if args.driver != "sensor_rm" or not os.path.isfile(patch):
        raise SystemExit(f"no scripted candidate for {args.driver} round {k}: {patch}")
    subprocess.run(["patch", "-s", "-p1", "-d", rdir, "-i", patch], check=True)
    return {"kind": "scripted", "candidate": os.path.relpath(patch, REPO),
            "candidate_sha256": sha256(patch)}


def write_diff(rdir: str, driver: str) -> dict:
    d, name = DRIVERS[driver], source_name(driver)
    with open(os.path.join(REPO, d["source"]), encoding="utf-8") as fh:
        a = fh.readlines()
    with open(os.path.join(rdir, name), encoding="utf-8") as fh:
        b = fh.readlines()
    df = list(difflib.unified_diff(a, b, f"a/{name}", f"b/{name}"))
    path = os.path.join(rdir, "patch.diff")
    with open(path, "w", encoding="utf-8") as fh:
        fh.writelines(df)
    return {"file": "patch.diff", "sha256": sha256(path),
            "added": sum(l.startswith("+") and not l.startswith("+++") for l in df),
            "removed": sum(l.startswith("-") and not l.startswith("---") for l in df),
            "base": {"file": d["source"], "sha256": sha256(os.path.join(REPO, d["source"]))}}


def judge_round(k: int, rdir: str, driver: str, rnd: dict, log: list, with_accept: bool,
                build_tag: str | None = None, with_watchdog: bool = True):
    """Write the round's target file, run `regress` and, when it exits 0,
    `accept`. Fills rnd["regress"], rnd["accept"], rnd["decision"] and
    rnd["refused_by"]; returns (regress JSON, accept JSON)."""
    rel = os.path.relpath(rdir, REPO)
    pack = DRIVERS[driver]["pack"]
    with open(os.path.join(rdir, "target.json"), "w", encoding="utf-8") as fh:
        json.dump(target_json(k, os.path.join(rel, source_name(driver)), driver, build_tag,
                              with_watchdog), fh, indent=2)
        fh.write("\n")
    code, rep, err = pathfuzz(["regress", "--pack", pack, "--target",
                               os.path.join(rel, "target.json"), "--json",
                               "--out", os.path.join(rel, "regress")], log, k)
    rep = rep or {}
    rnd["regress"] = {"exit_code": code, "verdict": rep.get("verdict"),
                      "refusal": rep.get("refusal"), "reasons": rep.get("reasons"),
                      "counts": rep.get("counts"), "contracts": rep.get("contracts"),
                      "replays": rep.get("replays"), "control": rep.get("control"),
                      "new_build": rep.get("new_build"),
                      "report": "regress/regress.json" if rep.get("findings") is not None
                      else None}
    if not rnd["regress"]["report"]:
        rnd["regress"]["error"] = "\n".join(err.strip().splitlines()[-8:])
    acc = None
    if code == 0 and with_accept:
        code, acc, err = pathfuzz(["accept", "--target", os.path.join(rel, "target.json"),
                                   "--json", "--out", os.path.join(rel, "acceptance")], log, k)
        acc = acc or {}
        has_pack = os.path.isfile(os.path.join(rdir, "acceptance", "record.json"))
        rnd["accept"] = {"exit_code": code, "verdict": acc.get("verdict"),
                         "refusal": acc.get("refusal"),
                         "findings": acc.get("findings"),
                         "executed_inputs": acc.get("executed_inputs"),
                         "budget": acc.get("budget"), "contracts": acc.get("contracts"),
                         "reasons": acc.get("reasons"),
                         "pack": "acceptance" if has_pack else None}
        if not has_pack:
            rnd["accept"]["error"] = "\n".join(err.strip().splitlines()[-8:])
    rnd["decision"] = decision_of(rnd)
    if rnd["decision"] == "refused":
        rnd["refused_by"] = refused_by(rnd)
    print(f"round {k}: regress {rnd['regress']['verdict']} (exit "
          f"{rnd['regress']['exit_code']})"
          + (f", accept {rnd['accept']['verdict']} (exit {rnd['accept']['exit_code']})"
             if "accept" in rnd else "") + f" -> {rnd['decision']}"
          + (f" by {rnd['refused_by']}" if rnd.get("refused_by") else ""))
    return rep, acc


def tally(rounds: list) -> dict:
    """The scoreboard row of one session, from its rounds."""
    t = {"proposed": 0, "passed": 0, **{f"refused_by_{k}": 0 for k in REFUSED_BY},
         "no_patch": 0}
    for r in rounds:
        if r.get("decision") == "passed":
            t["proposed"] += 1
            t["passed"] += 1
        elif r.get("decision") == "refused":
            t["proposed"] += 1
            t[f"refused_by_{r.get('refused_by') or refused_by(r)}"] += 1
        else:
            t["no_patch"] += 1
    return t


def new_session(out: str, driver: str, extra: dict) -> dict:
    os.makedirs(out)
    d = DRIVERS[driver]
    status = git("status", "--porcelain", "--untracked-files=no", "--", "src", "drivers",
                 "build", "targets", "examples")
    return {"schema": SCHEMA, "started_utc": utc(), "label": "QEMU TCG, emulated",
            "tool": {"commit": git("rev-parse", "HEAD"), "dirty": bool(status)},
            "driver": driver, "stored_pack": d["pack"], "driver_source": d["source"],
            "contracts_declared": d["contracts"], "rule": RULE, **extra, "rounds": []}


def close_session(session: dict, log: list, out: str, passed) -> None:
    t = tally(session["rounds"])
    refused = sum(t[f"refused_by_{k}"] for k in REFUSED_BY)
    why = ", ".join(f"{t[f'refused_by_{k}']} by {k}" for k in REFUSED_BY
                    if t[f"refused_by_{k}"])
    if session.get("recheck_of"):
        # nothing was proposed in a re-check: say what was judged, not "proposed"
        outcome = (f"{t['proposed']} stored patch(es) of an earlier session judged again by "
                   f"the tool as it is now: {refused} refused" + (f" ({why})" if why else "")
                   + f", {t['passed']} passed")
    else:
        outcome = (f"{t['proposed']} patch(es) proposed, {refused} refused by the tool"
                   + (f" ({why})" if why else "") + ", "
                   + (f"round {passed} passed" if passed else "none passed"))
    session.update(ended_utc=utc(), proposed=t["proposed"], refused=refused,
                   scoreboard=t, passed_round=passed,
                   outcome=outcome + "; nothing was merged: a person reads this record and "
                                     "decides")
    with open(os.path.join(out, "session.json"), "w", encoding="utf-8") as fh:
        json.dump(session, fh, indent=2)
        fh.write("\n")
    with open(os.path.join(out, "SESSION.md"), "w", encoding="utf-8") as fh:
        fh.write(render(session, log, out))
    print(session["outcome"])
    print(f"record -> {os.path.relpath(out, REPO)}/ (session.json, SESSION.md)")


def run_session(args) -> int:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
    out = os.path.abspath(args.out or os.path.join(REPO, "sessions", f"referee_{stamp}"))
    build_tag = stamp.split("-", 1)[1]           # per-session build names (P1-15)
    with_wd = not getattr(args, "no_watchdog", False)
    extra = {} if with_wd else {"no_watchdog": True,
                                "no_watchdog_note": "The target of each build omits the "
                                "watchdog, so the budget is measured on an unsupervised "
                                "driver (P0-4: the budget refusal rests on the meter)."}
    session = new_session(out, args.driver, extra)
    history, log, passed = [], [], None
    max_rounds = args.max_rounds or (3 if args.proposer_cmd else 4)
    if getattr(args, "rounds", None):
        round_nums = [int(x) for x in args.rounds.split(",")]
    else:
        round_nums = list(range(1, max_rounds + 1))
    for k in round_nums:
        rdir = os.path.join(out, f"round_{k}")
        os.makedirs(rdir)
        rnd = {"round": k, "proposer": propose(k, rdir, args, history)}
        rnd["patch"] = write_diff(rdir, args.driver)
        if not (rnd["patch"]["added"] or rnd["patch"]["removed"]):
            rnd["decision"] = "no change proposed"
            session["rounds"].append(rnd)
            break
        rep, acc = judge_round(k, rdir, args.driver, rnd, log, args.accept, build_tag, with_wd)
        session["rounds"].append(rnd)
        with open(os.path.join(rdir, "patch.diff"), encoding="utf-8") as fh:
            history.append({"round": k, "patch": fh.read(), "regress": rep, "accept": acc,
                            "decision": rnd["decision"], "refused_by": rnd.get("refused_by")})
        if rnd["decision"] == "passed":
            passed = k
            break
    close_session(session, log, out, passed)
    return 0 if passed else 1


def recheck(args) -> int:
    """Judge the stored patched source of every round of an earlier session
    again, with the tool as it is now. The earlier session is only read."""
    old_dir = os.path.abspath(args.recheck)
    with open(os.path.join(old_dir, "session.json"), encoding="utf-8") as fh:
        old = json.load(fh)
    driver = old.get("driver") or "sensor_rm"
    name = source_name(driver)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
    out = os.path.abspath(args.out or os.path.join(
        REPO, "sessions", f"recheck_{stamp}__{os.path.basename(old_dir)}"))
    build_tag = stamp.split("-", 1)[1]           # per-session build names (P1-15)
    session = new_session(out, driver, {
        "recheck_of": os.path.relpath(old_dir, REPO),
        "recheck_note": "No patch was proposed here. The patched source stored in each round "
                        "of the earlier session was built and judged again by the tool at "
                        "the commit above. The earlier session is unchanged and stays as the "
                        "record of what the tool said then.",
        "earlier": {"tool_commit": (old.get("tool") or {}).get("commit"),
                    "started_utc": old.get("started_utc"), "outcome": old.get("outcome")}})
    log, passed = [], None
    for r in old["rounds"]:
        k = r["round"]
        src_old = os.path.join(old_dir, f"round_{k}", name)
        if not os.path.isfile(src_old) or "regress" not in r:
            continue                           # that round proposed nothing
        rdir = os.path.join(out, f"round_{k}")
        os.makedirs(rdir)
        shutil.copyfile(src_old, os.path.join(rdir, name))
        shutil.copyfile(os.path.join(old_dir, f"round_{k}", "patch.diff"),
                        os.path.join(rdir, "patch.diff"))
        if sha256(os.path.join(rdir, "patch.diff")) != r["patch"]["sha256"]:
            raise SystemExit(f"round {k}: patch.diff of the earlier session is not the "
                             "recorded file; nothing was run")
        prop = r.get("proposer") or {}
        kind = ("a language model, not named"
                if (prop.get("self_description") or {}).get("kind") == "language model"
                else {"scripted": "a scripted candidate"}.get(prop.get("kind"), prop.get("kind")))
        rnd = {"round": k,
               "proposer": {"kind": "recheck", "of": f"{session['recheck_of']}/round_{k}",
                            "earlier_proposer": kind,
                            "earlier_decision": r.get("decision"),
                            "source_sha256": sha256(os.path.join(rdir, name))},
               "patch": dict(r["patch"])}
        judge_round(k, rdir, driver, rnd, log, args.accept, build_tag)
        session["rounds"].append(rnd)
        if rnd["decision"] == "passed" and passed is None:
            passed = k
    close_session(session, log, out, passed)
    return 0


def who(p: dict) -> str:
    if p["kind"] == "scripted":
        return f"scripted candidate `{p['candidate']}`"
    if p["kind"] == "recheck":
        return (f"nobody: this is the patch of `{p['of']}` "
                f"(proposed then by: {p.get('earlier_proposer')}; the tool's decision then: "
                f"{p.get('earlier_decision')})")
    if (p.get("self_description") or {}).get("kind") == "language model":
        return ("a language model, not named (the exact prompt and reply are in "
                "`proposer.json` in the round folder)")
    return "the proposer command (`proposer.json` in the round folder, when it wrote one)"


def render(s: dict, log: list, out_dir: str) -> str:
    """SESSION.md: a plain log of what was proposed, what was run and what
    came back, in order."""
    out = [f"# Referee session, {s['started_utc']}", "",
           f"Stored pack: `{s['stored_pack']}`. Driver source: `{s['driver_source']}` "
           f"(planted build). Tool commit `{s['tool']['commit'][:7]}`"
           f"{' (dirty tree)' if s['tool']['dirty'] else ''}. {s['label']}.", ""]
    if s.get("recheck_of"):
        out += [f"Re-check of `{s['recheck_of']}` (tool then: "
                f"`{(s['earlier'].get('tool_commit') or '')[:7]}`; outcome then: "
                f"{s['earlier'].get('outcome')}). {s['recheck_note']}", ""]
    out += [f"Rule: {s['rule']}.", "", f"**Outcome: {s['outcome']}.**", ""]
    for r in s["rounds"]:
        head = r.get("decision") or ""
        if r.get("refused_by"):
            head += f" by {r['refused_by']}"
        out += [f"## Round {r['round']}: {head}", "", f"Proposed by: {who(r['proposer'])}.",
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
    if s.get("schema") not in SCHEMAS:
        bad.append(f"unknown schema {s.get('schema')!r}")
    v2 = s.get("schema") == SCHEMA
    src_rel = s["driver_source"]
    name = os.path.basename(src_rel)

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
        if r["proposer"].get("kind") == "recheck":       # the same source as the earlier round
            earlier = os.path.join(REPO, r["proposer"]["of"], name)
            if not os.path.isfile(earlier) or sha256(earlier) != sha256(os.path.join(rdir, name)):
                bad.append(f"round {r['round']}: the source is not the one stored in "
                           f"{r['proposer']['of']}")
        with tempfile.TemporaryDirectory() as tmp:       # the diff yields the stored source
            shutil.copyfile(os.path.join(REPO, src_rel), os.path.join(tmp, name))
            if not (r["patch"]["added"] or r["patch"]["removed"]):
                pass
            elif sha256(os.path.join(REPO, src_rel)) == r["patch"]["base"]["sha256"]:
                subprocess.run(["patch", "-s", "-p1", "-d", tmp, "-i",
                                os.path.join(os.path.abspath(rdir), "patch.diff")], check=True)
                if sha256(os.path.join(tmp, name)) != sha256(os.path.join(rdir, name)):
                    bad.append(f"round {r['round']}: the patch does not give the stored source")
            else:
                print(f"round {r['round']}: the driver source changed since the session; "
                      "patch not re-applied")
        g = r.get("regress") or {}
        if g.get("report"):
            code, rep, _ = pathfuzz(["regress", "--from",
                                     os.path.join(rdir, g["report"]), "--json"], log)
            rep = rep or {}
            if (code, rep.get("verdict")) != (g["exit_code"], g["verdict"]):
                bad.append(f"round {r['round']}: regress recomputes to {code}")
            if v2 and rep.get("refusal") != g.get("refusal"):
                bad.append(f"round {r['round']}: regress refusal recomputes to "
                           f"{rep.get('refusal')}")
        a = r.get("accept") or {}
        if a.get("pack"):
            with open(os.path.join(rdir, a["pack"], "record.json"), encoding="utf-8") as fh:
                run = json.load(fh)["campaign"]["run"]
            with tempfile.TemporaryDirectory() as tmp:
                code, acc, _ = pathfuzz(["accept", "--target", os.path.join(rdir, "target.json"),
                                         "--from-run", run, "--json",
                                         "--out", os.path.join(tmp, "acceptance")], log)
            acc = acc or {}
            if (code, acc.get("verdict")) != (a["exit_code"], a["verdict"]):
                bad.append(f"round {r['round']}: accept recomputes to {code}")
            if v2 and acc.get("refusal") != a.get("refusal"):
                bad.append(f"round {r['round']}: accept refusal recomputes to "
                           f"{acc.get('refusal')}")
        if r.get("decision") in ("passed", "refused"):
            if r["decision"] != decision_of(r):
                bad.append(f"round {r['round']}: decision {r['decision']} does not follow from "
                           "the exit codes")
            if v2 and r["decision"] == "refused" and r.get("refused_by") != refused_by(r):
                bad.append(f"round {r['round']}: refused_by {r.get('refused_by')} does not "
                           f"follow from the record ({refused_by(r)})")
        print(f"round {r['round']}: regress {g.get('verdict')} (exit {g.get('exit_code')})"
              + (f", accept {a.get('verdict')} (exit {a.get('exit_code')})" if a else "")
              + f" -> {r.get('decision')}"
              + (f" by {r['refused_by']}" if r.get("refused_by") else ""))
    if v2 and s.get("scoreboard") != tally(s["rounds"]):
        bad.append("the scoreboard row does not follow from the rounds")
    for b in bad:
        print("SESSION CHECK FAIL: " + b, file=sys.stderr)
    if not bad:
        print(f"SESSION OK ({s['outcome']})")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--driver", choices=sorted(DRIVERS), default="sensor_rm",
                    help="which demo driver (planted build) is patched")
    ap.add_argument("--proposer", choices=["scripted"], default="scripted")
    ap.add_argument("--proposer-cmd", help="a command that edits $PF_SOURCE in place")
    ap.add_argument("--max-rounds", type=int, default=0,
                    help="default: 4 for the scripted candidates, 3 for a command")
    ap.add_argument("--rounds", help="scripted: run only these candidate rounds, e.g. '3' "
                    "(applies patch_3 as round 3). Default: 1..max-rounds in order")
    ap.add_argument("--no-watchdog", action="store_true",
                    help="drop the watchdog from each build's target (P0-4: price the "
                         "budget on an unsupervised driver)")
    ap.add_argument("--no-accept", dest="accept", action="store_false",
                    help="stop after regress (no campaign, no deadline budget)")
    ap.add_argument("--out", help="session folder (default sessions/referee_<utc stamp>)")
    ap.add_argument("--recheck", metavar="SESSION_DIR",
                    help="live: judge the stored patches of an earlier session again with "
                         "the tool as it is now; writes a new record, leaves the old one")
    ap.add_argument("--check", metavar="SESSION_DIR",
                    help="offline: re-derive the verdicts of a recorded session")
    args = ap.parse_args()
    if args.check:
        return check(args.check)
    if args.recheck:
        return recheck(args)
    return run_session(args)


if __name__ == "__main__":
    raise SystemExit(main())

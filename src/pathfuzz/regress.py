"""`pathfuzz regress`: replay the stored reproducers of an acceptance pack on a
new build of the same driver and say what happened to each finding.

    pathfuzz regress --pack acceptance/sensor_rm --target targets/sensor_rm_twin.json
    pathfuzz regress --from regress/sensor_rm__sensor_rm_twin/regress.json   # offline

Per stored finding, decided by execution (three replays of the unchanged
reproducer file from the pack, built with qcc, on a fresh driver each time):

    fixed            every replay was answered and the driver kept serving
    still affected   at least one replay made the driver exit, stop serving or
                     go silent (the outcomes are listed; a different outcome
                     than the stored one is still "still affected")
    not replayed     the pack carries no reproducer for it, or the replay
                     itself failed

A counts-only pack (`private_findings: true`) carries no reproducers at all.
`regress` stops on it before anything is built or sent, with one line and
exit 2; give it the owner bundle written beside that pack (`<pack>.owner`).

"new" findings are not found by replay: a replay only re-asks old questions.
They come from a second pack, the one `pathfuzz accept` wrote for the new
build (`--new-pack`): a finding there that is not a stored one is new. Without
`--new-pack` the report says that nothing new was looked for.

A build that no longer reproduces the stored findings can still have lost a
check its interface promises. When the target file of the new build declares
field contracts (`contracts`, see contracts.py), each one is probed on the new
build after the replays: messages that break that contract and nothing else
must get an error reply, and the valid message of the format must still be
accepted. A contract that is not enforced gives the verdict CONTRACT BROKEN
and names the contract.

Exit code: 0 every stored finding is fixed, no new one is known and every
declared contract is held; 1 at least one is still affected or new, or a
declared contract is broken; 2 inconclusive (the new build does not answer its
own valid request, nothing could be replayed, a replay failed, or a contract
probe was not delivered).

"Fixed" means these reproducers no longer reproduce. It is not a statement
about the defect class and not a proof for other inputs.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from typing import Optional

SCHEMA = "pathfuzz.regress/1"
BAD = ("crash", "hang", "timeout")
FIXED, AFFECTED, NOT_REPLAYED, NEW = "fixed", "still affected", "not replayed", "new"
LIMITS = [
    "\"fixed\" means the stored reproducers no longer reproduce in these replays. It is not a "
    "proof for other inputs and says nothing about the defect class.",
    "New findings are only known when a pack of the new build is given; a replay cannot find one.",
    "Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is "
    "`pathfuzz accept`.",
]
CONTRACT_LIMIT = ("A contract probe is a handful of messages per declared contract. A held "
                  "contract means those messages were turned down, not that the check is right "
                  "for every value; a contract nobody declared is not probed.")
CONTRACT_BROKEN = "CONTRACT BROKEN"


class PackMismatch(ValueError):
    """The pack and the new target are not the same device, or a stored
    reproducer is not the file the pack recorded."""


# --------------------------------------------------------------------------
# pure part (host, no SDK): classify and report
# --------------------------------------------------------------------------

def finding_key(f: dict) -> tuple:
    """What makes two findings the same message: the requests sent."""
    if f.get("requests"):
        return ("seq", tuple(f["requests"]))
    return ("msg", (f.get("devctl") or "").lower(), (f.get("minimised_hex") or "").lower())


def classify(replays: Optional[list]) -> str:
    if not replays:
        return NOT_REPLAYED
    if any(v in BAD for v in replays):
        return AFFECTED
    if all(v == "ok" for v in replays):
        return FIXED
    return NOT_REPLAYED                      # a harness error, not a target verdict


def rows_for(old_findings: list, replays: dict) -> list:
    """One row per stored finding. `replays` maps a finding index (as a
    string) to the list of replay verdicts on the new build."""
    rows = []
    for f in old_findings:
        if not isinstance(f, dict) or "index" not in f:
            continue
        got = replays.get(str(f["index"]))
        status = classify(got)
        row = {"index": f["index"], "stored_outcome": f.get("verdict"),
               "replays_on_new_build": got, "status": status,
               "reproducer": (f.get("reproducer") or {}).get("file"),
               "bytes": f.get("minimised_bytes")}
        if status == AFFECTED:
            seen = sorted({v for v in got if v in BAD})
            if seen != [f.get("verdict")]:
                row["note"] = "outcome on the new build: " + ", ".join(seen)
            if any(v == "ok" for v in got):
                row["note"] = (row.get("note", "") + "; " if row.get("note") else "") + \
                    f"not every replay reproduced ({sum(v in BAD for v in got)} of {len(got)})"
        elif status == NOT_REPLAYED:
            row["note"] = ("no reproducer in the pack" if not row["reproducer"] else
                           "the replay failed: " + ", ".join(got or ["not run"]))
        rows.append(row)
    return rows


def new_rows(old_findings: list, new_findings: Optional[list]) -> Optional[list]:
    """Findings of the new build's own pack that are not stored ones. None when
    no such pack was given (nothing new was looked for)."""
    if new_findings is None:
        return None
    known = {finding_key(f) for f in old_findings if isinstance(f, dict) and "index" in f}
    out = []
    for f in new_findings:
        if isinstance(f, dict) and "index" in f and finding_key(f) not in known:
            out.append({"index_in_new_pack": f["index"], "outcome": f.get("verdict"),
                        "status": NEW, "bytes": f.get("minimised_bytes"),
                        "reproducer": (f.get("reproducer") or {}).get("file")})
    return out


def decide(rows: list, new: Optional[list], control_ok: Optional[bool],
           stored_count: int, contract: Optional[dict] = None) -> dict:
    """`contract` is the recorded contract probe of the new build (None when
    its target file declares no contract): judged here, purely."""
    from .contracts import judge
    counts = {s: sum(r["status"] == s for r in rows) for s in (FIXED, AFFECTED, NOT_REPLAYED)}
    counts[NEW] = len(new) if new is not None else None
    cj = judge(contract)
    reasons, refusal = [], []
    if counts[AFFECTED]:
        refusal.append("replay")
    if new:
        refusal.append("new finding")
    if cj["broken"]:
        refusal.append("contract")
    if control_ok is False:
        verdict, code = "INCONCLUSIVE", 2
        reasons.append("the new build did not answer its own valid request; nothing is "
                       "concluded from the replays")
    elif counts[AFFECTED] or (new and len(new)):
        verdict, code = "STILL AFFECTED" if counts[AFFECTED] else "NEW FINDINGS", 1
        if counts[AFFECTED]:
            reasons.append(f"{counts[AFFECTED]} of {stored_count} stored finding(s) still "
                           f"reproduce on the new build")
        if new:
            reasons.append(f"{len(new)} finding(s) in the new build's pack are not stored ones")
    elif counts[NOT_REPLAYED] or stored_count != len(rows):
        verdict, code = "INCONCLUSIVE", 2
        reasons.append(f"{counts[NOT_REPLAYED] + stored_count - len(rows)} stored finding(s) "
                       f"could not be replayed")
    elif cj["broken"]:
        # the stored reproducers are gone, but a check the interface declares
        # is gone too: not a fix
        verdict, code = CONTRACT_BROKEN, 1
        reasons.append(f"{counts[FIXED]} of {stored_count} stored finding(s) no longer "
                       f"reproduce, but the build does not hold its declared contracts")
    elif cj["inconclusive"]:
        verdict, code = "INCONCLUSIVE", 2
    else:
        verdict, code = "FIXED", 0
        reasons.append(f"{counts[FIXED]} of {stored_count} stored finding(s) no longer "
                       f"reproduce" if stored_count else "the pack has no stored finding")
        if cj["probed"]:
            reasons.append(f"{len(cj['held'])} declared contract(s) probed and held; the "
                           "valid message(s) are still accepted")
    if control_ok is not False:
        reasons += cj["reasons"]
    if new is None:
        reasons.append("no pack of the new build was given: new findings were not looked for")
    out = {"verdict": verdict, "exit_code": code, "counts": counts, "reasons": reasons}
    if contract is not None:
        # only a report with a contract probe carries these, so a record from
        # before the probe existed recomputes to itself
        out["refusal"] = refusal if code == 1 else []
        out["contracts"] = {"probed": len(cj["rows"]), "held": cj["held"],
                            "dropped": cj["dropped"], "valid_refused": cj["valid_refused"]}
    return out


def stored_count(rec: dict) -> int:
    """Findings the pack knows of, including a counts-only (private) pack."""
    fs = rec.get("findings")
    if isinstance(fs, dict):
        return int(fs.get("count") or 0)
    return len([f for f in fs or [] if isinstance(f, dict)])


def stored_findings(rec: dict) -> list:
    fs = rec.get("findings")
    return [f for f in fs if isinstance(f, dict) and "index" in f] if isinstance(fs, list) else []


def build_report(old_rec: dict, replays: dict, control: Optional[dict], new_rec: Optional[dict],
                 old_pack: str, new_target: dict, new_pack: Optional[str] = None,
                 tool: Optional[dict] = None, generated_utc: Optional[str] = None,
                 contract_probe: Optional[dict] = None) -> dict:
    old = stored_findings(old_rec)
    rows = rows_for(old, replays)
    counts_only = new_rec is not None and isinstance(new_rec.get("findings"), dict)
    new = new_rows(old, stored_findings(new_rec)
                   if new_rec is not None and not counts_only else None)
    ctl_ok = None if control is None else control.get("verdict") == "ok"
    d = decide(rows, new, ctl_ok, stored_count(old_rec), contract_probe)
    if counts_only:
        d["reasons"][-1] = (f"the new build's pack gives counts only ({stored_count(new_rec)} "
                            f"finding(s)): it cannot be compared with the stored ones")
    extra = {}
    if contract_probe is not None:
        from .contracts import judge
        j = judge(contract_probe)
        extra = {"contract_probe": dict(contract_probe, contracts=j["rows"],
                                        controls=j["controls"])}
    return {
        "schema": SCHEMA, **d, **extra,
        "label": "QEMU TCG, emulated",
        "generated_utc": generated_utc,
        "tool": tool,
        "stored": {"pack": old_pack, "target": (old_rec.get("target") or {}).get("name"),
                   "device_path": (old_rec.get("target") or {}).get("device_path"),
                   "pack_verdict": old_rec.get("verdict"),
                   "pack_generated_utc": old_rec.get("generated_utc"),
                   "findings": stored_count(old_rec)},
        "new_build": new_target,
        "new_pack": new_pack,
        "control": control,
        "findings": rows,
        "new_findings": new,
        "replays": replays,
        "limits": LIMITS + ([CONTRACT_LIMIT] if contract_probe is not None else []),
    }


def recompute(report: dict, old_rec: Optional[dict] = None) -> dict:
    """Re-derive rows, counts, verdict and exit code of a stored report from
    its recorded replays (offline; no target)."""
    rows_in = [{"index": r["index"], "verdict": r["stored_outcome"],
                "minimised_bytes": r.get("bytes"),
                "reproducer": {"file": r["reproducer"]} if r.get("reproducer") else None}
               for r in report["findings"]]
    rows = rows_for(rows_in, report["replays"])
    ctl = report.get("control")
    cp = report.get("contract_probe")
    d = decide(rows, report.get("new_findings"),
               None if ctl is None else ctl.get("verdict") == "ok",
               report["stored"]["findings"], cp)
    out = {**report, **d, "findings": rows}
    if cp is not None:                       # statuses re-derived from the raw probe results
        from .contracts import judge
        j = judge(cp)
        out["contract_probe"] = dict(cp, contracts=j["rows"], controls=j["controls"])
    return out


def render_text(rep: dict) -> str:
    out = [f"{rep['verdict']}  (stored reproducers of {rep['stored']['pack']} replayed on "
           f"{rep['new_build'].get('driver')}; {rep['label']})"]
    for r in rep["reasons"]:
        out.append(f" - {r}")
    out.append("")
    out.append(f"stored pack: {rep['stored']['pack']} ({rep['stored']['target']}, "
               f"{rep['stored']['pack_verdict']}, {rep['stored']['findings']} finding(s))")
    nb = rep["new_build"]
    out.append(f"new build:   {nb.get('driver')} from {nb.get('target_json')}"
               + (f", sha256 {nb['sha256'][:12]}" if nb.get("sha256") else ""))
    if rep.get("control"):
        out.append(f"control:     a valid request on the new build -> {rep['control']['verdict']}")
    out.append("")
    for r in rep["findings"]:
        got = " ".join(r["replays_on_new_build"] or ["-"])
        out.append(f"finding {r['index']} (stored: {r['stored_outcome']}, {r['bytes']} bytes): "
                   f"{r['status'].upper()}  [{got}]" + (f"  {r['note']}" if r.get("note") else ""))
    if rep["new_findings"] is None:
        out.append("new findings: not looked for (give --new-pack with the new build's own pack)")
    else:
        for n in rep["new_findings"]:
            out.append(f"NEW in the new build's pack: finding {n['index_in_new_pack']} "
                       f"({n['outcome']}, {n['bytes']} bytes)")
        if not rep["new_findings"]:
            out.append(f"new findings: none in {rep['new_pack']}")
    if rep.get("contract_probe") is not None:
        from .contracts import render_text as contract_lines
        out += contract_lines(rep["contract_probe"])
    out.append("")
    out += [f"limit: {x}" for x in rep["limits"]]
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# live part (SDK container + guest)
# --------------------------------------------------------------------------

def _load_pack(pack: str) -> dict:
    with open(os.path.join(pack, "record.json"), encoding="utf-8") as fh:
        return json.load(fh)


def counts_only_reason(pack: str, rec: dict) -> Optional[str]:
    """One line when the pack cannot be replayed because it gives counts
    only; None for a pack with its findings listed."""
    fs = rec.get("findings")
    if not isinstance(fs, dict):
        return None
    bundle = fs.get("owner_bundle")
    where = (f"use its owner bundle, {os.path.join(os.path.dirname(pack.rstrip(os.sep)), bundle)}"
             if bundle else "use a pack written with private_findings: false, or its owner "
                            "bundle (<pack>.owner)")
    return (f"{pack} is a counts-only pack ({stored_count(rec)} finding(s), no reproducers), "
            f"so there is nothing to replay; {where}. Nothing was built or sent.")


def check_same_device(old_rec: dict, spec) -> None:
    old_path = (old_rec.get("target") or {}).get("device_path")
    if old_path != spec.device_path:
        raise PackMismatch(f"the pack was recorded on {old_path}, the target file names "
                           f"{spec.device_path}: not the same driver interface")


def check_reproducers(pack: str, old_rec: dict) -> dict:
    """index -> path of the stored reproducer, each checked against the hash
    the pack recorded for it."""
    from .accept import sha256_file
    out = {}
    for f in stored_findings(old_rec):
        r = f.get("reproducer") or {}
        if not r.get("file"):
            continue
        path = os.path.join(pack, r["file"])
        if sha256_file(path) != r.get("sha256"):
            raise PackMismatch(f"{path} is not the reproducer the pack recorded (SHA-256)")
        out[str(f["index"])] = path
    return out


def run_live(pack: str, target_json: str, n_replays: int = 3, log=print) -> tuple:
    """Build the new target and the stored reproducers, replay each one
    `n_replays` times on a fresh driver, then probe the contracts the target
    file declares. Returns (replays, control, new_build, stored record, tool,
    contract probe or None)."""
    from . import cov_runner as cr
    from .accept import _git, sha256_file
    from .confirm import _sh
    from .targetspec import load_target
    spec = load_target(target_json, cr.REPO)
    old_rec = _load_pack(pack)
    check_same_device(old_rec, spec)
    repro = check_reproducers(pack, old_rec)
    cfg = cr.CovConfig.from_spec(spec)
    layouts, dcmds = cr._prepare(cfg, log)
    _, _, (pkind, phex), _ = cr._seed_sequences_and_mutators(cfg, layouts, dcmds)
    tgt = cfg.target()
    driver = cfg.confirm_buggy
    ctl = tgt.single(driver, pkind, bytes.fromhex(phex) if phex not in ("", "-") else None)
    control = {"request": f"{pkind} ({len(phex) // 2 if phex != '-' else 0} bytes, the target's "
                          f"probe seed)", "verdict": ctl.verdict.value}
    log(f"control: valid request on {driver} -> {ctl.verdict.value}")
    replays = {}
    for idx, path in sorted(repro.items(), key=lambda kv: int(kv[0])):
        name = f"regress_{idx}"
        rbin = os.path.join(cr.OUT_BIN, name)
        _sh([cr.IN_CONTAINER, f"qcc -Vgcc_ntox86_64 -Wall -o {rbin} {os.path.abspath(path)}"])
        tgt.put([rbin])
        replays[idx] = [tgt.replay_bin(driver, name).verdict.value for _ in range(n_replays)]
        log(f"finding {idx}: {replays[idx]}")
    from . import contracts
    from .targetspec import load_seeds
    probe = contracts.run_probes(tgt, driver, spec.contracts, layouts, dcmds,
                                 load_seeds(cfg.seeds), log=log)
    host_bin = next((p for p in [os.path.join(cr.OUT_BIN, driver), *spec.push]
                     if os.path.isfile(p if os.path.isabs(p) else os.path.join(cr.REPO, p))), None)
    if host_bin and not os.path.isabs(host_bin):
        host_bin = os.path.join(cr.REPO, host_bin)
    new_build = {"target_json": os.path.relpath(os.path.abspath(target_json), cr.REPO),
                 "target": spec.name, "driver": driver if not spec.launch else spec.launch,
                 "binary": os.path.relpath(host_bin, cr.REPO) if host_bin else None,
                 "sha256": sha256_file(host_bin) if host_bin else None,
                 "replays_per_finding": n_replays,
                 "guest": (tgt.run("uname -a").strip().splitlines() or [None])[0]}
    return replays, control, new_build, old_rec, _git(cr.REPO), probe


def write_out(rep: dict, out: str) -> None:
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "regress.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=2)
        fh.write("\n")
    with open(os.path.join(out, "REGRESS.txt"), "w", encoding="utf-8") as fh:
        fh.write(render_text(rep))


def main(args) -> int:
    """`pathfuzz regress`. With `--json`, stdout carries exactly one JSON
    object (the report, or the reason nothing was replayed); the text form and
    all progress go to stderr."""
    import contextlib
    if not getattr(args, "json", False):
        return _main(args)[0]
    with contextlib.redirect_stdout(sys.stderr):
        code, rep, err = _main(args)
    obj = dict(rep, command="regress") if rep else {
        "schema": SCHEMA, "command": "regress", "verdict": "INCONCLUSIVE", "exit_code": code,
        "reasons": [err or "nothing was replayed"]}
    print(json.dumps(obj, indent=2))
    return code


def _main(args) -> tuple:
    """(exit code, report or None, error text or None); prints the text form."""
    if args.from_file:
        with open(args.from_file, encoding="utf-8") as fh:
            rep = recompute(json.load(fh))
        print(render_text(rep), end="")
        return rep["exit_code"], rep, None
    if not (args.pack and args.target):
        err = "give --pack and --target (live), or --from regress.json (offline)."
        print(f"regress: {err}", file=sys.stderr)
        return 2, None, err
    try:
        reason = counts_only_reason(args.pack, _load_pack(args.pack))
        new_rec = _load_pack(args.new_pack) if args.new_pack else None
    except (OSError, ValueError) as e:
        err = f"cannot read a pack record ({e}). Nothing was built or sent."
        print(f"regress: {err}", file=sys.stderr)
        return 2, None, err
    if reason:
        print(f"regress: {reason}", file=sys.stderr)
        return 2, None, reason
    try:
        replays, control, new_build, old_rec, tool, probe = run_live(args.pack, args.target,
                                                                     args.replays)
    except PackMismatch as e:
        print(f"regress: {e}", file=sys.stderr)
        return 2, None, str(e)
    rep = build_report(old_rec, replays, control, new_rec, args.pack.rstrip(os.sep), new_build,
                       new_pack=args.new_pack, tool=tool,
                       generated_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       contract_probe=probe)
    if args.out:
        write_out(rep, args.out)
    print(render_text(rep), end="")
    if args.out:
        print(f"wrote {args.out}/regress.json and REGRESS.txt")
    return rep["exit_code"], rep, None

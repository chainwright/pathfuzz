"""Acceptance pack: one command, one verdict, one folder of evidence.

    pathfuzz accept --target targets/<name>.json --budget N [--out acceptance]
    pathfuzz accept --target ... --budget N --from-run runs/cov_<stamp>   (offline)

Live, it runs the coverage-guided campaign, prices every finding and every valid
seed message against a 1 kHz bystander, emits and proves a guard for each
finding (harden.py), records the two-lane tick timelines, and then writes:

    acceptance/
      record.json      hashes, campaign, findings, bystander table, fix-proof
                       results, limits, what is not built
      report.html      the one-page report with the verdict
      reproducers/*.c  one standalone file per finding
      guards/          the generated guard header (when a guard was emitted)
      timeline/        raw per-tick logs + lanes.json
      VERDICT.txt

Exit code: 0 ACCEPT, 1 REJECT, 2 INCONCLUSIVE (nothing measured / harness error).

The verdict is about the build as delivered, against the stated budget:

    REJECT        a message made the driver exit or stop answering, or a priced
                  message cost the bystander more than the budget, or the build
                  does not hold a contract its target file declares
                  (contracts.py: the reasons name the contract);
    ACCEPT        no finding in the executed inputs, every priced message
                  stayed inside the budget and every declared contract held;
    INCONCLUSIVE  no inputs executed or no bystander cost measured.

A proved guard does not flip REJECT: it shows the fix works on these
reproducers; the delivered build has to be rebuilt and re-tested. The pack is a
test record, not a certificate, and never states conformance to any standard.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from typing import Optional

from . import html_report, timeline
from .targetspec import load_target

SCHEMA = "pathfuzz-acceptance/1"
EXIT = {"ACCEPT": 0, "REJECT": 1, "INCONCLUSIVE": 2}

BUDGET_RULE = ("per message: median missed 1 ms deadlines of the bystander with the message "
               "delivered, minus the median of the quiet baseline (same driver, no message); "
               "the result must not exceed max_missed_per_message")

LIMITS = [
    "All timing was measured in an emulator (QEMU TCG, no hardware acceleration). Absolute "
    "milliseconds will differ on hardware; the contrast with the quiet baseline is the result.",
    "A message budget is a sample, not a proof: an ACCEPT bounds what the executed inputs "
    "found and does not show the absence of defects.",
    "The verdict uses medians over the repeated runs; the full range is recorded next to "
    "every median so an outlier run is visible.",
    "Findings are execution verdicts (the driver process exited, or stopped answering a valid "
    "probe). No sanitizer report is used; a driver that stops answering has no core, so it "
    "gets no source line.",
    "The bystander sends the target's own valid probe message at 1 kHz; lane B is the same "
    "loop against an independent healthy driver instance, not an arbitrary workload.",
    "A guard is derived from the header and the finding and is proved only by replaying the "
    "listed reproducers on a driver that can be rebuilt from source. It is not a proof for "
    "all inputs.",
    "@supervisor",
    "The quiet baseline moves by a few missed deadlines from one set of runs to the next "
    "under emulation. A budget smaller than that noise cannot be resolved by this setup; "
    "the recorded ranges show how large it was in this run.",
    "The system core dumper is stopped for the campaign and the bystander measurements. "
    "With it running, a faulting driver takes longer to exit because the core is written "
    "first (tens of milliseconds on this guest), which lengthens that outage.",
    "One architecture (x86_64) and one guest image were tested.",
]

NOT_BUILT = [
    "a security-policy fragment can be generated from target.json (pathfuzz secpol), but it "
    "is not part of this pack and these measurements ran on an image without a policy (the "
    "policy image is built and checked separately: build/secpol_check.sh)",
    "sanitizer (ASan/UBSan) oracle",
    "runs against unmodified SDP services",
    "hardware timing (all numbers are emulated)",
]


SUPERVISOR_SHELL = (
    "The restart supervisor is a shell loop that restarts a process that exited. A driver "
    "that stays alive but stops answering is not restarted, so its outage lasts to the end "
    "of the measured run.")


BLOCKED_LIMIT = (
    "In these runs the driver received a request and did not answer it. On QNX the sender "
    "of such a request stays blocked until the server replies; its own timeout does not "
    "release it. The 1 kHz meter therefore runs its loop in a child process and counts "
    "every period from the blocked request until requests are answered again (or to the "
    "end of the run) as a missed deadline. Runs recorded before 27 Nov 2026 used a meter "
    "without this rule; none of them contains a blocked request.")


def _saw_blocked(result: Optional[dict]) -> bool:
    costs = []
    for f in (result or {}).get("findings", []) or []:
        costs += [f.get("rt_cost"), f.get("rt_cost_no_watchdog")]
    costs += [v.get("rt_cost") for v in (result or {}).get("valid_message_costs", []) or []]
    return any(((c or {}).get("blocked") or {}).get("runs_with_blocked_request") for c in costs)


def limits_for(env: Optional[dict], result: Optional[dict] = None) -> list:
    """The limits list, with the supervisor sentence matching what actually ran
    and, when a request was left unanswered, how that was counted."""
    sup = (env or {}).get("supervisor") or {}
    if sup.get("kind") == "pf_watchdog":
        s = ("The supervisor is the harness's own watchdog (pf_watchdog), a test fixture "
             "standing in for a system health monitor. It restarts a driver that exited, and "
             f"it sends the valid probe every {sup.get('period_ms')} ms: after "
             f"{sup.get('max_miss')} replies in a row that fail or take longer than "
             f"{sup.get('deadline_ms')} ms it kills the driver and starts it again. The "
             "recovery times therefore depend on these settings. PLMS was not used: its "
             "heartbeat has to be sent by the supervised process itself.")
    else:
        s = SUPERVISOR_SHELL
    out = [s if x == "@supervisor" else x for x in LIMITS]
    if _saw_blocked(result):
        out.insert(out.index(s) + 1, BLOCKED_LIMIT)
    return out


def check_wording(text: str) -> str:
    """The pack is a record, not a certificate: refuse conformance wording."""
    if "complian" in text.lower():
        raise ValueError("acceptance output must not claim compliance")
    return text


def sha256_file(path: str) -> Optional[str]:
    if not path or not os.path.isfile(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _hashed(path: str, repo: str) -> dict:
    rel = os.path.relpath(path, repo) if path and os.path.isabs(path) else path
    return {"file": rel, "sha256": sha256_file(path)}


# --------------------------------------------------------------------------
# verdict (pure)
# --------------------------------------------------------------------------

def bystander_rows(result: dict, budget: int) -> list:
    """One row per priced message: each finding, then each valid seed message."""
    rows = []

    def row(label, kind, c, reference=False):
        s = (c.get("stats") or {}).get("missed_deadlines")
        b = (c.get("baseline_stats") or {}).get("missed_deadlines")
        if not s:                      # run that stored ranges only
            pr = html_report._range_pair(c.get("missed_deadlines"))
            s = {"n": c.get("runs"), "median": None,
                 "min": _n(pr[0]) if pr else None, "max": _n(pr[1]) if pr else None}
        if not b:
            pr = html_report._range_pair(c.get("baseline_missed_deadlines"))
            b = {"n": c.get("runs"), "median": None,
                 "min": _n(pr[0]) if pr else None, "max": _n(pr[1]) if pr else None}
        ex = c.get("excess_missed_median")
        rows.append({"message": label, "kind": kind, "runs": c.get("runs"),
                     "missed_deadlines": s, "baseline_missed_deadlines": b,
                     "excess_median": ex,
                     "max_block_us": (c.get("stats") or {}).get("max_block_us")
                     or c.get("max_block_us"),
                     "max_outage_ms": (c.get("stats") or {}).get("max_outage_ms")
                     or c.get("max_outage_ms"),
                     "outage_ms": (c.get("stats") or {}).get("max_outage_ms"),
                     "outage_open_at_end_runs": c.get("outage_open_at_end_runs"),
                     "recovery": c.get("recovery"),
                     "late_wakeups": (c.get("stats") or {}).get("late_wakeups"),
                     "baseline_late_wakeups":
                         (c.get("baseline_stats") or {}).get("late_wakeups"),
                     "within_budget": None if ex is None else ex <= budget})
        if c.get("blocked"):           # iteration 4: requests received and not answered
            rows[-1]["blocked"] = c["blocked"]

    for i, f in enumerate(result.get("findings", []) or [], 1):
        if f.get("rt_cost"):
            row(f"finding {i} ({f.get('verdict')})", "finding", f["rt_cost"])
        if f.get("rt_cost_no_watchdog"):
            # the same message with only the restart-on-exit loop: a reference
            # for what the watchdog changes, not a second finding
            row(f"finding {i} ({f.get('verdict')}), no watchdog", "reference",
                f["rt_cost_no_watchdog"])
    for v in result.get("valid_message_costs", []) or []:
        if v.get("rt_cost"):
            row(f"valid message: {v.get('name')}", "valid", v["rt_cost"])
    return rows


TICKS_PER_RUN = 3000          # target.QemuTarget.cost: 3 s at 1 kHz

# the row a live run writes when nothing but the target's own probe could be
# delivered (no finding, no second seed message): the quiet run against itself
PROBE_ONLY = "probe requests only (nothing else delivered)"


def owner_dir(out: str) -> str:
    """Where the owner bundle of a counts-only pack goes: beside the pack,
    never inside it, so the pack can be published on its own."""
    return out.rstrip(os.sep) + ".owner"


def _priced_costs(result: dict) -> list:
    out = []
    for f in (result or {}).get("findings", []) or []:
        out += [f.get("rt_cost"), f.get("rt_cost_no_watchdog")]
    out += [v.get("rt_cost") for v in (result or {}).get("valid_message_costs", []) or []]
    return [c for c in out if c]


def timing_note(result: dict) -> dict:
    """What the deadline meter leaves out, stated next to the numbers.

    rt_client counts a period as `late_wakeups` when its own loop woke more
    than one deadline (1 ms) after the slot. The delay itself is not charged
    (a deadline is timed from issue to reply), but the same tick still issues
    its request and is a missed deadline when that request fails or is slow
    (rt_client.c: the two counters are independent). Under QEMU TCG late
    wake-ups are a large share of all ticks, so every pack says so."""
    stats = []
    for c in _priced_costs(result):
        for k in ("stats", "baseline_stats"):
            s = (c.get(k) or {}).get("late_wakeups")
            if s:
                stats.append(s)
    rule = ("A missed deadline is a request of our client that failed or took longer than "
            "1 ms from issue to reply. A period in which our client's own loop woke more than "
            "1 ms after its slot is also counted as a late wake-up (late_wakeups). The wake-up "
            "delay itself is not charged: each deadline is timed from when the request is "
            "issued. A tick that woke late still counts as missed if its request fails or is "
            "slow. The threshold for a late wake-up is one full period; smaller wake-up delays "
            "are not counted at all.")
    if not stats:
        return {"late_wakeups_per_run": None, "ticks_per_run": TICKS_PER_RUN,
                "share_of_ticks": None,
                "text": rule + " Late wake-ups were not recorded in this run."}
    import statistics
    lo, hi = min(s["min"] for s in stats), max(s["max"] for s in stats)
    med = statistics.median(s["median"] for s in stats)
    med = int(med) if float(med).is_integer() else med
    share = f"{round(100 * lo / TICKS_PER_RUN)}-{round(100 * hi / TICKS_PER_RUN)} %"
    text = (f"Under emulation (QEMU TCG) our 1 kHz client woke more than 1 ms late on {lo} to "
            f"{hi} of {TICKS_PER_RUN} ticks per run ({share} of the ticks; median of the row "
            f"medians {med}). " + rule + " So the loop is not a strictly periodic 1 kHz load "
            "in this emulator: the numbers say what one message costs the requests that were "
            "issued, not what it costs a hard periodic schedule.")
    return {"late_wakeups_per_run": {"min": lo, "max": hi, "median_of_row_medians": med,
                                     "rows": len(stats)},
            "ticks_per_run": TICKS_PER_RUN, "share_of_ticks": share, "text": text}


def timing_note_from_stats(record: dict) -> dict:
    """The timing note a pack record should carry today, recomputed from the
    late wake-up statistics stored in that record (used to check that a
    committed pack has the current wording; nothing is measured)."""
    stored = (record.get("timing_note") or {}).get("late_wakeups_per_run")
    if not stored:
        return timing_note({})
    s = {"min": stored["min"], "max": stored["max"],
         "median": stored["median_of_row_medians"]}
    return timing_note({"valid_message_costs": [{"rt_cost": {"stats": {"late_wakeups": s}}}]})


def _n(x):
    try:
        v = float(x)
        return int(v) if v.is_integer() else v
    except (TypeError, ValueError):
        return None


REFUSAL_FINDING, REFUSAL_BUDGET, REFUSAL_CONTRACT = "finding", "deadline budget", "contract"


def decide(result: dict, budget: int, proofs: Optional[list] = None) -> dict:
    """The verdict, its reasons and, for a REJECT, why (`refusal`): any of
    "finding" (a message made the driver exit or stop answering), "deadline
    budget" (a priced message cost our 1 kHz client more than the budget) and
    "contract" (a declared contract is not enforced, `result["contract_probe"]`)."""
    from .contracts import judge
    findings = result.get("findings", []) or []
    meta = result.get("meta", {}) or {}
    execs = meta.get("execs")
    if execs is None:
        execs = max([t.get("sent", 0) for t in (result.get("targets") or {}).values()] or [0])
    rows = bystander_rows(result, budget)
    over = [r for r in rows if r["within_budget"] is False and r["kind"] != "reference"]
    measured = [r for r in rows if r["within_budget"] is not None and r["kind"] != "reference"]
    cj = judge(result.get("contract_probe"))
    reasons = []
    proved_all = bool(proofs) and bool(findings) and \
        {p.get("finding") for p in proofs if p.get("proved")} >= set(range(1, len(findings) + 1))

    if findings:
        verdict = "REJECT"
        reasons.append(f"{len(findings)} message(s) made the driver exit or stop answering "
                       f"(build as delivered, {execs} executed inputs).")
    elif not execs or not measured:
        verdict = "INCONCLUSIVE"
        reasons.append("No verdict: " + ("no inputs were executed." if not execs else
                                         "no bystander cost was measured."))
    elif over:
        verdict = "REJECT"
        # no finding: the build survives every executed input and is refused
        # for what one message costs the client
        reasons.append(f"refused: deadline budget. 0 findings in {execs} executed inputs, but "
                       f"{len(over)} priced message(s) cost our 1 kHz client more than the "
                       f"budget of {budget} missed deadlines.")
    elif cj["broken"]:
        verdict = "REJECT"
    elif cj["inconclusive"]:
        verdict = "INCONCLUSIVE"
    elif all(r["message"].endswith(PROBE_ONLY) for r in measured):
        # nothing was delivered but the probe itself: the row is the quiet run
        # against itself, so "inside the budget" would say nothing
        verdict = "ACCEPT"
        reasons.append(f"0 findings in {execs} executed inputs; only the probe was priced (no "
                       "finding to price). This bounds the run; it is not a proof of absence.")
    else:
        verdict = "ACCEPT"
        reasons.append(f"0 findings in {execs} executed inputs, and every priced message kept "
                       f"the 1 kHz bystander inside the budget of {budget} missed deadlines. "
                       "This bounds the run; it is not a proof of absence.")
    for r in over:
        reasons.append(f"{r['message']}: bystander median excess {r['excess_median']} missed "
                       f"deadlines is over the budget of {budget}.")
    if verdict != "INCONCLUSIVE" or cj["inconclusive"]:
        reasons += cj["reasons"]
    if verdict == "ACCEPT" and cj["probed"]:
        reasons.append(f"{len(cj['held'])} declared contract(s) probed and held; the valid "
                       "message(s) are still accepted.")
    if findings and proofs:
        if proved_all:
            reasons.append(f"With the generated guard compiled in, all {len(findings)} "
                           "reproducer(s) are rejected, valid messages are still accepted and "
                           "the bystander stays inside the budget. The delivered build remains "
                           "REJECT until it is rebuilt with a fix and re-tested.")
        else:
            n = sum(1 for p in proofs if p.get("proved"))
            reasons.append(f"A guard was proved for {n} of {len(findings)} finding(s).")
    refusal = []
    if verdict == "REJECT":
        refusal = ([REFUSAL_FINDING] if findings else []) + \
                  ([REFUSAL_BUDGET] if over else []) + \
                  ([REFUSAL_CONTRACT] if cj["broken"] else [])
    return {"verdict": verdict, "exit_code": EXIT[verdict], "reasons": reasons,
            "budget": budget, "guard_proved_for_all_findings": proved_all,
            "refusal": refusal}


def refusal_of(rec: dict) -> list:
    """Why a pack record is a REJECT, read from the record itself (so a pack
    written before the field existed answers too): "finding", "deadline
    budget", "contract". Empty for ACCEPT and INCONCLUSIVE."""
    from .contracts import judge
    if rec.get("verdict") != "REJECT":
        return []
    fs = rec.get("findings")
    n = fs.get("count") if isinstance(fs, dict) else len(fs or [])
    over = any(r.get("within_budget") is False and r.get("kind") != "reference"
               for r in rec.get("bystander_table") or [])
    return ([REFUSAL_FINDING] if n else []) + ([REFUSAL_BUDGET] if over else []) + \
           ([REFUSAL_CONTRACT] if judge(rec.get("contract_probe"))["broken"] else [])


# --------------------------------------------------------------------------
# pack
# --------------------------------------------------------------------------

def _git(repo: str) -> dict:
    def run(*a):
        try:
            p = subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, timeout=10)
            return p.stdout.strip() if p.returncode == 0 else None
        except Exception:
            return None
    # "dirty" = uncommitted changes to the tool or the target sources (tracked
    # files under these paths); evidence folders being rewritten do not count.
    st = run("status", "--porcelain", "--untracked-files=no", "--",
             "src", "drivers", "build", "targets")
    return {"commit": run("rev-parse", "HEAD"), "dirty": bool(st) if st is not None else None,
            "dirty_scope": "src drivers build targets"}


def _load(path: str, default):
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return default


def _prepare_out(out: str) -> None:
    """Never delete: a previous pack is moved aside; anything else is refused."""
    if os.path.isdir(out) and os.listdir(out):
        if not os.path.isfile(os.path.join(out, "record.json")):
            raise FileExistsError(f"{out} exists and is not an acceptance pack; not touching it")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
        os.rename(out, f"{out.rstrip(os.sep)}.prev-{stamp}")
    os.makedirs(out, exist_ok=True)


OWNER_NOTE = ("Owner bundle: the full record and the reproducers of a pack that is published "
              "with counts only. It is for the owner of the code. Do not publish it.")


class RunMismatch(ValueError):
    """The recorded run does not belong to the target file it is packed with."""


def resolve_budget(cli_budget: Optional[int], spec) -> tuple:
    """(budget, where it came from): `--budget` wins, else the target file."""
    if cli_budget is not None:
        return cli_budget, "--budget"
    return spec.budget.max_missed_per_message, "target.json"


def run_inputs(spec, repo: str) -> dict:
    """Hashes of what defines the target, taken when a live run starts."""
    out = {"target_json": _hashed(spec.source_path, repo), "seeds": _hashed(spec.seeds, repo)}
    if spec.header:
        out["header"] = _hashed(spec.header, repo)
    return out


def check_run_matches(result: dict, env: dict, spec, repo: str,
                      allow_changed: bool = False) -> str:
    """Refuse to pack one driver's evidence under another's name. The run must
    name this target, and where the run recorded the hashes of its header,
    seeds and target file they must be the files given now. Returns a note for
    the record."""
    ran = (result.get("meta") or {}).get("target")
    if ran and ran != spec.name:
        raise RunMismatch(f"the run is of target {ran!r} and does not match the target file "
                          f"{spec.name!r} ({os.path.relpath(spec.source_path, repo)})")
    recorded = (env or {}).get("inputs")
    if not recorded:
        return "inputs at run time not recorded; matched by target name only"
    now = run_inputs(spec, repo)
    changed = [k for k, v in recorded.items()
               if (now.get(k) or {}).get("sha256") != (v or {}).get("sha256")]
    contracts_note = ""
    if "target_json" in changed:
        found = contracts_only_change(spec.source_path,
                                      (recorded["target_json"] or {}).get("sha256"), repo)
        if found:
            changed.remove("target_json")
            contracts_note = (f"target file changed since the run only in its declared contracts "
                              f"(the run's version is commit {found[:7]} in git history)")
    if changed and not allow_changed:
        raise RunMismatch("the run does not match the files given now: " + ", ".join(
            f"{k} ({(recorded[k] or {}).get('file')}) changed since the run" for k in changed)
            + "; pass --allow-changed-inputs to pack anyway (the record will say so)")
    if changed:
        return "changed since the run: " + ", ".join(changed) + \
            (f"; {contracts_note}" if contracts_note else "")
    if contracts_note:
        return "header and seeds are the ones the run used (SHA-256); " + contracts_note
    return "header, seeds and target file are the ones the run used (SHA-256)"


def contracts_only_change(path: str, recorded_sha: Optional[str], repo: str) -> Optional[str]:
    """When the target file's hash differs from the run's, look for the run's
    version in git history. Return that commit if it differs from today's file
    only in the `contracts` key (declared field contracts, which a recorded run
    does not use), else None. Without git, or if the old version is not found,
    return None and the caller refuses as before."""
    if not recorded_sha or not path:
        return None
    rel = os.path.relpath(os.path.abspath(path), os.path.abspath(repo))
    try:
        log = subprocess.run(["git", "-C", repo, "log", "--format=%H", "--", rel],
                             capture_output=True, text=True, timeout=20)
        if log.returncode != 0:
            return None
        with open(path, encoding="utf-8") as fh:
            current = json.load(fh)
        for commit in log.stdout.split():
            blob = subprocess.run(["git", "-C", repo, "show", f"{commit}:{rel}"],
                                  capture_output=True, timeout=20)
            if blob.returncode != 0 or hashlib.sha256(blob.stdout).hexdigest() != recorded_sha:
                continue
            old = json.loads(blob.stdout.decode("utf-8"))
            keys = (set(old) | set(current)) - {"contracts"}
            return commit if all(old.get(k) == current.get(k) for k in keys) else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return None


def pack_from_run(run_dir: str, target_json: str, budget: int, out: str,
                  repo: Optional[str] = None, allow_changed: bool = False,
                  budget_source: str = "--budget") -> dict:
    """Build the acceptance pack from the evidence recorded in `run_dir`
    (results.json, and proofs.json / lanes.json / environment.json when a live
    `accept` wrote them). No target is contacted. Returns the record.

    A target with `private_findings: true` gets a counts-only pack in `out`.
    When that run has findings, the full pack (reproducers, findings, prices)
    is written as well, to the owner bundle `<out>.owner`, and the counts-only
    pack names it: the bundle is what goes to the owner of the code, and what
    `pathfuzz regress --pack` replays on their next build."""
    repo = repo or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    spec = load_target(target_json, repo)
    result = _load(os.path.join(run_dir, "results.json"), None)
    if result is None:
        raise FileNotFoundError(f"no results.json in {run_dir}")
    bundle = None
    if spec.private_findings and result.get("findings"):
        bundle = owner_dir(out)
        _write_pack(run_dir, target_json, budget, bundle, repo, allow_changed, budget_source,
                    private=False, public_pack=out)
    return _write_pack(run_dir, target_json, budget, out, repo, allow_changed, budget_source,
                       private=spec.private_findings, bundle=bundle)


def _write_pack(run_dir: str, target_json: str, budget: int, out: str, repo: str,
                allow_changed: bool, budget_source: str, private: bool,
                bundle: Optional[str] = None, public_pack: Optional[str] = None) -> dict:
    """One pack folder. `private`: counts only (`bundle` = its owner bundle,
    when one was written). `public_pack`: this folder is the owner bundle of
    that counts-only pack."""
    spec = load_target(target_json, repo)
    result = _load(os.path.join(run_dir, "results.json"), None)
    proofs = _load(os.path.join(run_dir, "proofs.json"), [])
    env = _load(os.path.join(run_dir, "environment.json"), {})
    inputs_note = check_run_matches(result, env, spec, repo, allow_changed)
    lanes_json = os.path.join(run_dir, "lanes.json")
    label = (result.get("meta") or {}).get("label") or html_report.LABEL_DEFAULT

    verdict = decide(result, budget, proofs)
    _prepare_out(out)

    # reproducers: one standalone .c per finding, hashed
    findings_rec, shown = [], json.loads(json.dumps(result))
    if not private and result.get("findings"):
        os.makedirs(os.path.join(out, "reproducers"), exist_ok=True)
    for i, f in enumerate(result.get("findings", []) or [], 1):
        src = os.path.join(repo, f.get("reproducer") or "")
        rel = f"reproducers/repro_{i}.c"
        text = None
        if not private and os.path.isfile(src):
            shutil.copyfile(src, os.path.join(out, rel))
            with open(src, encoding="utf-8") as fh:
                text = fh.read()
        site = f.get("source")
        if not site:
            s = html_report.source_site(f.get("backtrace"))
            site = {"file": s[0], "line": s[1], "function": s[2]} if s else None
        findings_rec.append({
            "index": i, "verdict": f.get("verdict"), "message_format": f.get("format_name"),
            "devctl": f.get("dcmd"), "requests": f.get("sequence"),
            "minimised_bytes": f.get("min_bytes"),
            "minimised_hex": f.get("min_hex"),
            "source": {k: site[k] for k in ("file", "line", "function")} if site else None,
            "replay_on_target": f.get("replay_target"), "replay_on_clean_twin": f.get("replay_twin"),
            "reproducer": {"file": rel, "sha256": sha256_file(os.path.join(out, rel))}})
        shown["findings"][i - 1]["reproducer"] = rel
        shown["findings"][i - 1]["reproducer_c"] = text

    # guards
    guard_rec = None
    gsrc = os.path.join(run_dir, "guards", "pf_guard.h")
    if os.path.isfile(gsrc) and not private:
        os.makedirs(os.path.join(out, "guards"), exist_ok=True)
        shutil.copyfile(gsrc, os.path.join(out, "guards", "pf_guard.h"))
        guard_rec = {"file": "guards/pf_guard.h",
                     "sha256": sha256_file(os.path.join(out, "guards", "pf_guard.h"))}
    proof_rec, proofs_shown = [], []
    for p in proofs:
        q = {k: p.get(k) for k in ("finding", "replay_guarded", "valid_seeds_ok", "proved",
                                   "reasons", "budget")}
        c = p.get("rt_cost") or {}
        q["bystander"] = {"runs": c.get("runs"),
                          "missed_deadlines": (c.get("stats") or {}).get("missed_deadlines"),
                          "baseline_missed_deadlines":
                              (c.get("baseline_stats") or {}).get("missed_deadlines"),
                          "excess_median": c.get("excess_missed_median")}
        q["guard"] = guard_rec if p.get("guard_file") else None
        proof_rec.append(q)
        ps = dict(p)
        ps["guard_file"] = "guards/pf_guard.h" if p.get("guard_file") else None
        proofs_shown.append(ps)

    # timelines: raw tick logs travel with the pack
    timeline_html, timeline_rec = "", []
    if os.path.isfile(lanes_json):
        os.makedirs(os.path.join(out, "timeline"), exist_ok=True)
        lj = _load(lanes_json, {})
        for e in lj.get("panels", []):
            for l in e.get("lanes", []):
                shutil.copyfile(os.path.join(run_dir, l["log"]),
                                os.path.join(out, "timeline", l["log"]))
                l["sha256"] = sha256_file(os.path.join(out, "timeline", l["log"]))
            timeline_rec.append({k: e.get(k) for k in ("tag", "title", "event_ns",
                                                       "driver_exits", "lanes")})
        with open(os.path.join(out, "timeline", "lanes.json"), "w", encoding="utf-8") as fh:
            json.dump(lj, fh, indent=2)
        timeline_html = timeline.render_html(timeline.load_panels(lanes_json), label)

    if private:
        n = len(findings_rec)
        findings_out = {"count": n, "disclosure": "private"}
        shown["findings"] = []
        proofs_shown = []
        if n:                       # timelines of a finding show when it happened
            timeline_html = ""
            verdict["reasons"].append(
                f"{n} finding(s) in third-party code: counts only. Details go to the owner "
                "of the code first.")
            if bundle:
                findings_out["owner_bundle"] = os.path.basename(bundle)
                verdict["reasons"].append(
                    f"Owner bundle: {os.path.basename(bundle)}/, written beside this pack "
                    "(reproducers and the full record). It is for the owner of the code and "
                    "is what `pathfuzz regress --pack` replays on their next build. Do not "
                    "publish it.")
        else:
            verdict["reasons"].append("Third-party code: this pack would give counts only; "
                                      "there is nothing to disclose, and no owner bundle "
                                      "was written.")
    else:
        findings_out = findings_rec

    meta = result.get("meta", {}) or {}
    record = {
        "schema": SCHEMA,
        "verdict": verdict["verdict"], "exit_code": verdict["exit_code"],
        "reasons": verdict["reasons"],
        "guard_proved_for_all_findings": verdict["guard_proved_for_all_findings"],
        "budget": {"period_us": spec.budget.period_us, "deadline_us": spec.budget.period_us,
                   "max_missed_per_message": budget, "from": budget_source,
                   "rule": BUDGET_RULE},
        "label": label,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tool": dict({"name": "pathfuzz"}, **_git(repo)),
        "environment": env,
        "target": {"name": spec.name, "device_path": spec.device_path,
                   "origin": spec.origin or None, "licence": spec.licence or None,
                   "upstream": spec.upstream,
                   "target_json": _hashed(os.path.abspath(target_json), repo),
                   "header": _hashed(spec.header, repo) if spec.header else None,
                   "seeds": _hashed(spec.seeds, repo),
                   "inputs_at_run": env.get("inputs"), "inputs_check": inputs_note,
                   "binaries": env.get("binaries", {})},
        "campaign": {"run": os.path.relpath(run_dir, repo), "meta": meta,
                     "operations_by_path": meta.get("ops_by_kind"),
                     "targets": result.get("targets"),
                     "negative_controls": result.get("negative_controls"),
                     "coverage_curve_exec_edges":
                         (result.get("coverage") or {}).get("curve_exec_edges")},
        "findings": findings_out,
        "disclosure": ({"kind": "owner bundle",
                        "public_pack": os.path.basename(public_pack.rstrip(os.sep)),
                        "text": OWNER_NOTE} if public_pack else None),
        "timing_note": timing_note(result),
        # a private pack keeps the rows that say nothing about a finding
        "bystander_table": [r for r in bystander_rows(result, budget)
                            if not private or r["kind"] == "valid"],
        "fix_proof": [] if private else proof_rec,
        "timeline": [] if (private and findings_rec) else timeline_rec,
        "limits": limits_for(env, result),
        "not_built": NOT_BUILT,
    }
    if result.get("contract_probe") is not None:
        # only a run that probed declared contracts carries this, so a pack
        # re-packed from an earlier run is unchanged
        from .contracts import judge
        from .regress import CONTRACT_LIMIT
        cj = judge(result["contract_probe"])
        record["contract_probe"] = dict(result["contract_probe"], contracts=cj["rows"],
                                        controls=cj["controls"])
        record["limits"] = record["limits"] + [CONTRACT_LIMIT]
    page = html_report.render_html(shown, repo=None, budget=budget, timeline_html=timeline_html,
                                   proofs=proofs_shown, verdict=verdict, limits=limits_for(env, result),
                                   title="Pathfuzz acceptance record" + (
                                       " (owner bundle, not for publication)"
                                       if public_pack else ""))
    vtxt = (f"{verdict['verdict']}\n\ntarget: {spec.name}\nbudget: {budget} missed 1 ms "
            f"deadlines per message ({label})\n\n" + "\n".join("- " + r for r in verdict["reasons"])
            + ("\n\n" + OWNER_NOTE if public_pack else "")
            + "\n\nTiming: " + timing_note(result)["text"]
            + "\n\nThis is a test record against a stated budget, not a certificate.\n")
    # machine-readable views (SARIF, JUnit, handling record), derived from the
    # record as it stands; their hashes go into the record afterwards
    from . import exports
    record["exports"] = exports.write_all(record, out)
    for e in record["exports"].values():
        with open(os.path.join(out, e["file"]), encoding="utf-8") as fh:
            check_wording(fh.read())
    with open(os.path.join(out, "record.json"), "w", encoding="utf-8") as fh:
        fh.write(check_wording(json.dumps(record, indent=2)))
    with open(os.path.join(out, "report.html"), "w", encoding="utf-8") as fh:
        fh.write(check_wording(page))
    with open(os.path.join(out, "VERDICT.txt"), "w", encoding="utf-8") as fh:
        fh.write(check_wording(vtxt))
    return record


# --------------------------------------------------------------------------
# live orchestration (needs the SDK container + a running guest)
# --------------------------------------------------------------------------

def run_live(target_json: str, budget: int, execs: int, rt_runs: int, log=print) -> str:
    """Campaign -> price valid messages -> guard + proof -> timelines. Returns
    the run directory holding all evidence (then feed it to pack_from_run)."""
    import argparse
    from . import confirm, cov_runner, harden
    from .target import QemuTarget, REPO

    ns = argparse.Namespace(execs=execs, seconds=0.0, seed=0, respawn_every=1,
                            target=target_json, rt_runs=rt_runs)
    run = cov_runner.run_campaign(ns, log=log)
    spec = load_target(target_json, REPO)
    cfg, result, run_dir = run.cfg, run.result, run.run_dir
    wd = spec.watchdog.arg() if spec.watchdog else None
    tgt = cfg.target(watchdog=wd)
    findings = result["findings"]
    # lane B is a second instance on its own path; a launch target has none
    lane_b = None if cfg.launchers else (spec.bystander_b or cfg.confirm_twin
                                         or cfg.confirm_buggy)

    def msg_of(f):
        """(dcmd, bytes, sender) to deliver a finding again."""
        if f.get("sequence"):
            return None, None, f.get("sender")
        return int(f["dcmd"], 16), bytes.fromhex(f["min_hex"]), None

    # valid seed messages, priced against one shared quiet baseline
    from .targetspec import load_seeds
    raw_seeds = load_seeds(cfg.seeds)
    non_probe = [(n, d, b) for n, d, b in run.seeds if not raw_seeds[n].get("probe")]
    base = [tgt.cost(cfg.confirm_buggy, None, None) for _ in range(rt_runs)]
    result["valid_message_costs"] = []
    for name, dcmd, data in non_probe:
        c = confirm.price(tgt, cfg.confirm_buggy, dcmd, data, rt_runs=rt_runs, baseline=base)
        result["valid_message_costs"].append({"name": name, "dcmd": f"0x{dcmd:08x}",
                                              "rt_cost": c})
        log(f"valid message {name}: excess {c.get('excess_missed_median')}")

    # a finding the watchdog recovers from: price the same message once more
    # with only the restart-on-exit loop, as the reference for what it changes
    if wd:
        for f in findings:
            if f["verdict"] != "hang":
                continue
            dcmd, raw, sender = msg_of(f)
            b0 = [tgt.cost(cfg.confirm_buggy, None, None, watchdog=None) for _ in range(rt_runs)]
            r0 = [tgt.cost(cfg.confirm_buggy, dcmd, raw, watchdog=None, sender=sender)
                  for _ in range(rt_runs)]
            from . import report as _report
            f["rt_cost_no_watchdog"] = _report.rt_cost_summary(r0, b0)
            log(f"reference without watchdog: excess "
                f"{f['rt_cost_no_watchdog'].get('excess_missed_median')}")

    # declared contracts, probed on the build as delivered (contracts.py)
    if spec.contracts:
        from . import contracts
        result["contract_probe"] = contracts.run_probes(
            tgt, cfg.confirm_buggy, spec.contracts, run.layouts, run.dcmds, raw_seeds, log=log)

    panels, proofs = [], []
    inputs = [harden.GuardInput(i, f["verdict"], f["format_name"], int(f["dcmd"], 16),
                                bytes.fromhex(f["min_hex"]))
              for i, f in enumerate(findings, 1) if not f.get("sequence")]
    for i, f in enumerate(findings, 1):
        dcmd, raw, sender = msg_of(f)
        d = tgt.lanes(cfg.confirm_buggy, dcmd, raw, lane_b, sender=sender)
        panels.append(timeline.save_panel(
            run_dir, f"before_{i}",
            f"Finding {i} ({f['verdict']}) — build as delivered", d,
            caption="One malformed message is delivered to the driver under test at the "
                    "dashed line."))
    if not findings and not non_probe:
        # nothing to deliver (no finding, no second seed): the quiet run itself
        d = tgt.lanes(cfg.confirm_buggy, None, None, lane_b)
        panels.append(timeline.save_panel(
            run_dir, "quiet", "No message — build as delivered", d,
            caption="No message is delivered; the 1 kHz client runs alone."))
        base = [tgt.cost(cfg.confirm_buggy, None, None) for _ in range(rt_runs)]
        from . import report as _rep
        result["valid_message_costs"].append({
            "name": PROBE_ONLY, "dcmd": None,
            "rt_cost": _rep.rt_cost_summary(base, base)})
    if not findings and non_probe:
        name, dcmd, data = non_probe[0]
        d = tgt.lanes(cfg.confirm_buggy, dcmd, data, lane_b)
        panels.append(timeline.save_panel(
            run_dir, "valid", f"Valid message ({name}) — build as delivered", d,
            caption="A valid message is delivered at the dashed line."))

    if inputs and spec.guard_build and spec.guard_binary:
        guard = harden.emit_guard(run.layouts, inputs, target=spec.name,
                                  run=os.path.basename(run_dir), contracts=spec.contracts,
                                  macros=harden.header_macros(spec.header))
        gpath = harden.build_guarded(guard, run_dir, spec.guard_build, spec.guard_binary,
                                     cov_runner.OUT_BIN, cov_runner.IN_CONTAINER, tgt)
        proofs = harden.prove(tgt, guard, gpath, spec.guard_binary, findings, inputs,
                              run.seeds, budget, rt_runs, run_dir, cov_runner.OUT_BIN,
                              cov_runner.IN_CONTAINER, REPO, log=log)
        for gi in inputs:
            if gi.finding in guard.covered:
                d = tgt.lanes(spec.guard_binary, gi.dcmd, gi.raw, lane_b)
                panels.append(timeline.save_panel(
                    run_dir, f"after_{gi.finding}",
                    f"Finding {gi.finding} — same message, after the guard", d,
                    caption="The unchanged reproducer message is delivered to the guarded "
                            "build at the dashed line; it gets an error reply."))
    elif inputs:
        log("no guard build configured in target.json: fix proof skipped")

    env = {"tool_at_run": _git(REPO), "inputs": run_inputs(spec, REPO),
           "supervisor": (spec.watchdog.as_dict() if spec.watchdog
                          else {"kind": "restart-on-exit shell loop"}),
           "guest": tgt.run("uname -a").strip(),
           "toolchain": _first_line(cov_runner.IN_CONTAINER, "qcc -V 2>&1 | grep -m1 gcc_ntox86_64 ; "
                                                             "ntox86_64-gcc --version | head -1"),
           "image": {"ifs.bin": sha256_file(_ifs_path())},
           "binaries": {}}
    for b in sorted({cfg.driver, cfg.confirm_buggy, cfg.confirm_twin, lane_b or "",
                     spec.guard_binary if proofs else "", "rt_client", "pf_send", "pf_agent",
                     "pf_watchdog" if wd else ""}):
        if b and b not in cfg.launchers:
            env["binaries"][b] = sha256_file(os.path.join(cov_runner.OUT_BIN, b))
    for f in cfg.push:                      # the target's own files, as pushed
        env["binaries"][os.path.basename(f)] = sha256_file(f)
    for name, text in cfg.launchers.items():
        env.setdefault("launchers", {})[name] = text

    with open(os.path.join(run_dir, "results.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    with open(os.path.join(run_dir, "proofs.json"), "w", encoding="utf-8") as fh:
        json.dump(proofs, fh, indent=2)
    with open(os.path.join(run_dir, "environment.json"), "w", encoding="utf-8") as fh:
        json.dump(env, fh, indent=2)
    if panels:
        timeline.write_lanes_json(run_dir, panels)
    return run_dir


def _first_line(in_container: str, cmd: str) -> str:
    try:
        p = subprocess.run([in_container, cmd], capture_output=True, text=True, timeout=120)
        return " | ".join(x.strip() for x in p.stdout.splitlines() if x.strip())[:300]
    except Exception:
        return ""


def _ifs_path() -> str:
    from .target import REPO
    tdir = os.environ.get("PF_TARGET_DIR") or os.path.join(REPO, "qemu-target")
    return os.path.join(tdir, "vm-x86_64", "output", "ifs.bin")


VERDICT_SCHEMA = "pathfuzz.verdict/1"


def _contracts_brief(cp: Optional[dict]) -> Optional[dict]:
    """Names of the declared contracts by outcome; None when none was probed."""
    from .contracts import judge
    j = judge(cp)
    if not j["probed"]:
        return None
    return {"probed": len(j["rows"]), "held": j["held"], "dropped": j["dropped"],
            "valid_refused": j["valid_refused"]}


def verdict_json(rec: dict, out: str) -> dict:
    """The one object `accept --json` prints: what a script or a coding agent
    needs to act on the verdict, with the paths of the evidence behind it."""
    fs = rec["findings"]
    private = isinstance(fs, dict)
    return {"schema": VERDICT_SCHEMA, "command": "accept",
            "verdict": rec["verdict"], "exit_code": rec["exit_code"],
            # why a REJECT: "finding", "deadline budget", "contract" (any of them)
            "refusal": refusal_of(rec),
            "reasons": rec["reasons"], "label": rec["label"],
            "target": rec["target"]["name"],
            "contracts": _contracts_brief(rec.get("contract_probe")),
            "budget": {k: rec["budget"][k] for k in ("max_missed_per_message", "from")},
            "executed_inputs": (rec["campaign"]["meta"] or {}).get("execs"),
            "findings": fs.get("count") if private else len(fs),
            "findings_disclosure": "counts only" if private else "in the pack",
            "guard_proved_for_all_findings": rec["guard_proved_for_all_findings"],
            "pack": out, "record": os.path.join(out, "record.json"),
            "owner_bundle": owner_dir(out) if private and fs.get("owner_bundle") else None,
            "tool": rec["tool"]}


def main(args) -> int:
    """`pathfuzz accept`. With `--json`, stdout carries exactly one JSON object
    (`verdict_json`); everything else, progress included, goes to stderr."""
    import contextlib
    import sys
    as_json = getattr(args, "json", False)
    if not as_json:
        return _main(args)[0]
    with contextlib.redirect_stdout(sys.stderr):
        code, rec, err = _main(args)
    obj = verdict_json(rec, args.out) if rec else {
        "schema": VERDICT_SCHEMA, "command": "accept", "verdict": "INCONCLUSIVE",
        "exit_code": code, "reasons": [err or "no pack was written"]}
    print(json.dumps(obj, indent=2))
    return code


def _main(args) -> tuple:
    """(exit code, record or None, error text or None); prints the human form."""
    import sys
    from .target import REPO
    spec = load_target(args.target, REPO)
    for w in spec.warnings:
        print(f"target.json: {w}", file=sys.stderr)
    budget, source = resolve_budget(args.budget, spec)
    if args.from_run:
        run_dir = args.from_run
        if os.path.isfile(run_dir):
            run_dir = os.path.dirname(run_dir)
    else:
        run_dir = run_live(args.target, budget, args.execs, args.rt_runs)
    try:
        rec = pack_from_run(os.path.abspath(run_dir), args.target, budget, args.out, repo=REPO,
                            allow_changed=getattr(args, "allow_changed_inputs", False),
                            budget_source=source)
    except RunMismatch as e:
        print(f"accept: {e}", file=sys.stderr)
        return 2, None, str(e)
    print(f"{rec['verdict']}  (budget {budget} missed deadlines / message, from {source}; "
          f"{rec['label']})")
    for r in rec["reasons"]:
        print(" - " + r)
    print(f"pack -> {args.out}/ (record.json, report.html, reproducers/, pathfuzz.sarif, "
          "junit.xml, handling.json)")
    if isinstance(rec["findings"], dict) and rec["findings"].get("owner_bundle"):
        print(f"owner bundle -> {owner_dir(args.out)}/ (reproducers and the full record, for "
              "the owner of the code; not for publication)")
    return rec["exit_code"], rec, None

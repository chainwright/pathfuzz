"""Report generator.

Turns a campaign run into the honest results report the repo publishes: one row
per target, how many messages were sent, how many findings (crash / hang /
timeout), whether each finding has a one-message reproducer, the negative
controls (valid seeds OK, clean twin at zero), and the real-time cost per
finding where it was measured.

The report is published even when the result is zero findings on a target
(PLAN §2: "the table is published even when the result is 0"). Nothing here
decides a finding: it only renders verdicts that execution produced.

Two entry points:
    - `summarise` / `render_text`        per-target counts (unit-tested);
    - `render_report` / `write_report`   the full honest report (targets +
      negative controls + findings + real-time cost), used by runner.py;
    - `load_results_json`                build summaries + findings from a
      spike/campaign results.json so `python3 -m pathfuzz.cli report` renders
      a real run with no SDK.

The one-page HTML renderer lives in html_report.py. This module has no SDK
dependency and is unit-testable on synthetic results.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field as dc_field
from typing import Optional

from .campaign import CaseResult, TargetRun, Verdict


@dataclass
class TargetSummary:
    target: str                 # repo + commit, or "planted driver"
    licence: str                # licence of the target, for the honest table
    sent: int = 0
    crashes: int = 0
    hangs: int = 0
    timeouts: int = 0
    with_reproducer: int = 0

    @property
    def findings(self) -> int:
        return self.crashes + self.hangs + self.timeouts


def summarise(target: str, licence: str, results: list[CaseResult],
              reproduced_ids: set[int] | None = None) -> TargetSummary:
    reproduced_ids = reproduced_ids or set()
    s = TargetSummary(target=target, licence=licence, sent=len(results))
    for i, r in enumerate(results):
        if r.verdict is Verdict.CRASH:
            s.crashes += 1
        elif r.verdict is Verdict.HANG:
            s.hangs += 1
        elif r.verdict is Verdict.TIMEOUT:
            s.timeouts += 1
        if i in reproduced_ids:
            s.with_reproducer += 1
    return s


def summarise_run(target: str, licence: str, run: TargetRun) -> TargetSummary:
    """Build a `TargetSummary` from a live `TargetRun` (campaign.run_target).

    `with_reproducer` is left at 0 here: a finding counts as reproduced only
    once a standalone one-message reproducer has actually been built for it. The
    caller sets the honest count after it emits the reproducers.
    """
    return summarise(target, licence, run.case_results)


def render_text(summaries: list[TargetSummary]) -> str:
    lines = [
        "Pathfuzz results (robustness testing of resource managers by message path)",
        "",
        f"{'target':<34} {'licence':<12} {'sent':>6} {'find':>5} "
        f"{'crash':>6} {'hang':>5} {'t/o':>4} {'repro':>6}",
        "-" * 90,
    ]
    for s in summaries:
        lines.append(
            f"{s.target:<34} {s.licence:<12} {s.sent:>6} {s.findings:>5} "
            f"{s.crashes:>6} {s.hangs:>5} {s.timeouts:>4} {s.with_reproducer:>6}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Full honest report: targets + negative controls + findings + real-time cost.
# ---------------------------------------------------------------------------

@dataclass
class Finding:
    """One reported finding: a verdict reached by execution, with a minimised
    one-message reproducer and (optionally) its real-time cost."""
    target: str
    format_name: str
    mutation: str
    verdict: str
    orig_bytes: int
    min_bytes: int
    min_hex: str
    dcmd: Optional[str] = None
    reproducer: Optional[str] = None       # path to the standalone .c
    replay_target: Optional[list] = None   # verdicts replaying on the buggy target
    replay_twin: Optional[list] = None     # verdicts replaying on the clean twin
    rt_cost: Optional[dict] = None         # compact summary, see rt_cost_summary
    backtrace: Optional[list] = None       # top gdb frames (core via QNX dumper)
    sequence: Optional[list] = None        # op lines, for a finding that is not one devctl
    sender: Optional[str] = None           # reproducer binary that delivers such a finding

    @property
    def has_reproducer(self) -> bool:
        return bool(self.reproducer)


def _rng(vals: list) -> str:
    vals = [v for v in vals if v is not None]
    if not vals:
        return "-"
    lo, hi = min(vals), max(vals)
    return str(lo) if lo == hi else f"{lo}-{hi}"


def _num(x):
    return int(x) if float(x).is_integer() else round(float(x), 3)


def _stat(vals: list) -> Optional[dict]:
    """n / median / min / max of the per-run values (None when nothing ran)."""
    import statistics
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return {"n": len(vals), "median": _num(statistics.median(vals)),
            "min": _num(min(vals)), "max": _num(max(vals))}


def _recovery(finding_runs: list, baseline_runs: Optional[list]) -> Optional[dict]:
    """Supervisor statistics over the repeated runs (None when no watchdog ran).

    detect_ms: message -> driver declared stuck. restart_ms: driver gone ->
    answering again. restore_ms: message -> answering again. All from the
    watchdog's own event log; median and range, nothing averaged away."""
    wds = [r.get("watchdog") for r in (finding_runs or [])]
    if not any(w is not None for w in wds):
        return None
    wds = [w or {} for w in wds]
    base = [(r.get("watchdog") or {}) for r in (baseline_runs or [])]
    return {
        "runs": len(wds),
        "runs_restarted": sum(1 for w in wds if w.get("restarts")),
        "runs_still_out_at_end": sum(
            1 for r in finding_runs if (r.get("rt_client") or {}).get("outage_open_at_end")),
        "cause": sorted({w["cause"] for w in wds if w.get("cause")}),
        # errno values the failed heartbeats returned (260 = timed out): shows
        # whether the driver was silent or answering valid requests with errors
        "heartbeat_errnos": sorted({e for w in wds for e in (w.get("miss_rc") or [])}),
        "detect_ms": _stat([w.get("detect_ms") for w in wds]),
        "restart_ms": _stat([w.get("restart_ms") for w in wds]),
        "restore_ms": _stat([w.get("restore_ms") for w in wds]),
        "false_alarms_before_message": sum(w.get("restarts_before_message", 0) for w in wds),
        "baseline_restarts": sum(w.get("restarts", 0) + w.get("restarts_before_message", 0)
                                 for w in base),
        "config": next((w.get("config") for w in wds if w.get("config")), None),
    }


def rt_cost_summary(finding_runs: list, baseline_runs: Optional[list] = None) -> dict:
    """Compact per-finding real-time cost from the raw `cost` runs.

    `finding_runs` / `baseline_runs` are lists of per-run dicts, each with an
    `rt_client` dict (target.QemuTarget.cost output). Ranges are reported across
    the runs; nothing is averaged away.
    """
    def pick(runs, key):
        return [((r.get("rt_client") or {}).get(key)) for r in (runs or [])]

    out = {
        "runs": len(finding_runs or []),
        "missed_deadlines": _rng(pick(finding_runs, "missed_deadlines")),
        "failed_requests": _rng(pick(finding_runs, "failed")),
        "max_block_us": _rng(pick(finding_runs, "max_block_us")),
        "max_outage_ms": _rng(pick(finding_runs, "max_outage_ms")),
        "driver_exits": sorted({e for r in (finding_runs or [])
                                for e in (r.get("driver_exits") or [])}),
    }
    keys = ("missed_deadlines", "failed", "max_block_us", "max_outage_ms", "late_wakeups")
    out["stats"] = {k: _stat(pick(finding_runs, k)) for k in keys}
    out["outage_open_at_end_runs"] = sum(
        1 for r in (finding_runs or []) if (r.get("rt_client") or {}).get("outage_open_at_end"))
    # iteration 4: requests the driver received and did not answer (rt_client's
    # blocked_ticks / blocked_at_end). Absent for runs of the earlier client.
    bt = pick(finding_runs, "blocked_ticks")
    if any(v is not None for v in bt):
        out["blocked"] = {
            "ticks": _stat(bt),
            "runs_with_blocked_request": sum(1 for v in bt if v),
            "blocked_at_end_runs": sum(
                1 for r in (finding_runs or [])
                if (r.get("rt_client") or {}).get("blocked_at_end")),
        }
    out["recovery"] = _recovery(finding_runs, baseline_runs)
    if baseline_runs is not None:
        out["baseline_missed_deadlines"] = _rng(pick(baseline_runs, "missed_deadlines"))
        out["baseline_stats"] = {k: _stat(pick(baseline_runs, k)) for k in keys}
        m = out["stats"]["missed_deadlines"]
        b = out["baseline_stats"]["missed_deadlines"]
        if m and b:
            # The budget is charged on the median excess over the quiet baseline,
            # so emulator noise present in both is not billed to the message.
            out["excess_missed_median"] = max(0, _num(m["median"] - b["median"]))
    return out


def _tally(items) -> str:
    """`hang ×3` instead of a Python list."""
    out, seen = [], []
    for x in items or []:
        if x not in seen:
            seen.append(x)
    for x in seen:
        out.append(f"{x} ×{list(items).count(x)}")
    return ", ".join(out) or "none"


def render_report(summaries: list[TargetSummary], findings: list[Finding],
                  meta: Optional[dict] = None,
                  negative_controls: Optional[dict] = None) -> str:
    """The honest Markdown report: header, per-target table, negative controls,
    then one block per finding with its reproducer and real-time cost."""
    meta = meta or {}
    lines = [
        "# Pathfuzz results",
        "",
        "Robustness testing of QNX 8.0 resource managers by message path. "
        "Every verdict below was decided by executing the target, not by a "
        "field label. A finding is only listed once it has a one-message "
        "reproducer.",
        "",
    ]
    if meta:
        lines.append("| key | value |")
        lines.append("|---|---|")
        for k, v in meta.items():
            lines.append(f"| {k} | {v} |")
        lines.append("")

    lines += [
        "## Targets",
        "",
        "| target | origin (licence) | sent | findings | driver exits | stops serving or goes silent | timeout | with reproducer |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for s in summaries:
        lines.append(
            f"| {s.target} | {s.licence} | {s.sent} | {s.findings} | "
            f"{s.crashes} | {s.hangs} | {s.timeouts} | {s.with_reproducer} |")
    lines.append("")

    if negative_controls:
        lines += ["## Negative controls", ""]
        for k, v in negative_controls.items():
            mark = "PASS" if v is True else ("FAIL" if v is False else v)
            lines.append(f"- {k}: {mark}")
        lines.append("")

    lines += ["## Findings", ""]
    if not findings:
        lines.append("None reported (no candidate produced a reproducible "
                     "finding on a target under test).")
        return "\n".join(lines) + "\n"

    for i, f in enumerate(findings, 1):
        lines.append(f"### {i}. {f.target}: {f.format_name} / {f.mutation}")
        lines.append("")
        lines.append(f"- verdict: {f.verdict}")
        if f.dcmd:
            lines.append(f"- devctl: {f.dcmd}")
        lines.append(f"- minimised: {f.orig_bytes} -> {f.min_bytes} bytes "
                     f"(`{f.min_hex}`)")
        if f.reproducer:
            lines.append(f"- reproducer: `{f.reproducer}` (one message, builds with qcc)")
        if f.sequence:
            lines.append("- requests: " + "; ".join(f"`{x}`" for x in f.sequence))
        if f.replay_target:
            lines.append(f"- replays on the target: {_tally(f.replay_target)}")
        if f.replay_twin:
            lines.append(f"- same message on the clean twin: {_tally(f.replay_twin)}")
        if f.backtrace:
            lines.append("- backtrace (core via QNX dumper, ntox86_64-gdb):")
            for fr in f.backtrace:
                lines.append(f"    {fr}")
        if f.rt_cost:
            c = f.rt_cost
            base = c.get("baseline_missed_deadlines")
            cost = (f"{c.get('missed_deadlines')} missed 1 ms deadlines over "
                    f"{c.get('runs')} runs")
            if base is not None:
                cost += f" (baseline {base})"
            lines.append(f"- real-time cost of one message: {cost}; "
                         f"max block {c.get('max_block_us')} us, "
                         f"max outage {c.get('max_outage_ms')} ms; "
                         f"driver exits: {', '.join(c.get('driver_exits') or []) or 'none'}")
            lw = (c.get("stats") or {}).get("late_wakeups")
            if lw:
                lines.append(f"- late wake-ups of our 1 kHz client (woke more than 1 ms "
                             f"after its slot; the delay itself is not charged, the tick's "
                             f"request still is if it fails or is slow): median "
                             f"{lw['median']} of 3000 ticks per run (range {lw['min']}-{lw['max']})")
        lines.append("")
    return "\n".join(lines) + "\n"


def write_report(path: str, text: str) -> str:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


# origin of the demo binaries, for runs recorded before the label was stored
_LICENCES = {"sensor_rm_p1_noasan": "planted (Apache-2.0)",
             "sensor_rm_p1": "planted (Apache-2.0)",
             "sensor_rm_noasan": "clean twin (Apache-2.0)",
             "sensor_rm": "clean twin (Apache-2.0)",
             "logbuf_rm_p2_noasan": "planted (Apache-2.0)",
             "logbuf_rm_noasan": "clean twin (Apache-2.0)",
             "ring_rm_p3_noasan": "planted (Apache-2.0)",
             "ring_rm_noasan": "clean twin (Apache-2.0)"}


def load_results_json(path: str) -> tuple[list[TargetSummary], list[Finding], dict]:
    """Rebuild summaries, findings and meta from a spike/campaign results.json.

    Two on-disk schemas are read:

    - the **spike** schema (`src/pathfuzz/spike.py`), with everything under
      `steps.*` (`steps.campaign` is a target -> per-message-row map);
    - the **campaign** schema (`src/pathfuzz/runner.py`), with top-level
      `targets` (a target -> counts map), `negative_controls` and `findings`.

    `pathfuzz.cli report <results.json>` renders either with no SDK. The
    campaign schema is detected first (it is what the live tool writes);
    otherwise the spike loader runs. Licences come from a small map; unknown
    targets are tagged "unknown".
    """
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    if "targets" in d and "steps" not in d:
        return _load_campaign_schema(d)
    return _load_spike_schema(d)


def _load_campaign_schema(d: dict) -> tuple[list[TargetSummary], list[Finding], dict]:
    """Loader for the runner.py (live campaign) results.json schema."""
    summaries = []
    for drv, c in d.get("targets", {}).items():
        summaries.append(TargetSummary(
            target=drv, licence=c.get("label") or _LICENCES.get(drv, "unknown"),
            sent=c.get("sent", 0), crashes=c.get("crash", 0),
            hangs=c.get("hang", 0), timeouts=c.get("timeout", 0),
            with_reproducer=c.get("with_reproducer", 0)))

    findings: list[Finding] = []
    for f in d.get("findings", []):
        rc = f.get("rt_cost")
        findings.append(Finding(
            target=f.get("target", "?"), format_name=f.get("format_name", "?"),
            mutation=f.get("mutation", "?"), verdict=f.get("verdict", "?"),
            orig_bytes=f.get("orig_bytes", 0), min_bytes=f.get("min_bytes", 0),
            min_hex=f.get("min_hex", ""), dcmd=f.get("dcmd"),
            reproducer=f.get("reproducer"),
            replay_target=f.get("replay_target"),
            replay_twin=f.get("replay_twin"), rt_cost=rc,
            backtrace=f.get("backtrace")))

    meta = {}
    m = d.get("meta", {})
    for k in ("started_utc", "target", "guest", "messages_per_build"):
        if k in m:
            meta[k] = m[k]
    return summaries, findings, meta


def _load_spike_schema(d: dict) -> tuple[list[TargetSummary], list[Finding], dict]:
    """Loader for the spike.py results.json schema (everything under steps.*)."""
    licences = _LICENCES
    camp = d.get("steps", {}).get("campaign", {})
    counts = d.get("steps", {}).get("campaign_counts", {})
    summaries = []
    for drv, rows in camp.items():
        s = TargetSummary(target=drv, licence=licences.get(drv, "unknown"),
                          sent=len(rows))
        for r in rows:
            v = r.get("verdict")
            if v == "crash":
                s.crashes += 1
            elif v == "hang":
                s.hangs += 1
            elif v == "timeout":
                s.timeouts += 1
        summaries.append(s)

    findings: list[Finding] = []
    fjson = d.get("steps", {}).get("finding")
    planted = next((drv for drv in camp if "p1" in drv), None)
    if fjson:
        mini = fjson.get("minimised", {})
        msg = fjson.get("message", {})
        cost = d.get("steps", {}).get("rt_cost", {})
        rc = None
        if cost.get("planted_with_reproducer"):
            rc = rt_cost_summary(cost["planted_with_reproducer"],
                                 cost.get("baseline_planted_no_message"))
        findings.append(Finding(
            target=planted, format_name=msg.get("format", "?"),
            mutation=msg.get("mutation", "?"), verdict=fjson.get("verdict", "?"),
            orig_bytes=msg.get("bytes", 0), min_bytes=mini.get("bytes", 0),
            min_hex=mini.get("hex", ""), dcmd=msg.get("dcmd"),
            reproducer=fjson.get("reproducer_c"),
            replay_target=[o.get("verdict") for o in fjson.get("replay_planted", [])],
            replay_twin=[o.get("verdict") for o in fjson.get("replay_twin", [])],
            rt_cost=rc))

    # Honest reproducer count: only findings that actually have a standalone
    # reproducer in this run (the spike minimises its first finding).
    for s in summaries:
        s.with_reproducer = sum(1 for f in findings
                                if f.target == s.target and f.has_reproducer)

    meta = {}
    for k in ("started_utc", "verdict"):
        if k in d:
            meta[k] = d[k]
    if "versions" in d:
        meta["guest"] = d["versions"].get("guest", "")
    meta["findings_per_build"] = counts.get("findings", {})
    return summaries, findings, meta

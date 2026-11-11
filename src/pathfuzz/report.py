"""Report generator.

Turns a list of campaign results into the honest results table that the repo
publishes: one row per target, how many messages were sent, how many findings
(crash / hang / timeout), whether each finding has a one-message reproducer, and
the real-time cost numbers where they were measured.

The report is published even when the result is zero findings on a target
(PLAN §2: "the table is published even when the result is 0"). Every number is
tagged reproducible / live / not-claimed to match CLAIMS.md.

Day 0 status: the summary shape and a plain-text renderer are implemented so the
format is fixed; the HTML renderer (PLAN §03-05.12) comes later. This module has
no SDK dependency and is unit-testable on synthetic CaseResults.
"""

from __future__ import annotations

from dataclasses import dataclass, field as dc_field

from .campaign import CaseResult, Verdict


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

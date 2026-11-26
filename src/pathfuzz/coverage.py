"""Host-side coverage bookkeeping for the coverage-guided loop.

The target-side agent (`pf_agent`, built from `drivers/common/`) holds the
cumulative edge hit-map in shared memory (see `drivers/common/cov_rt.c`) and, for
each input it executes, reports two numbers: how many *new* edge buckets that
input reached (`new_edges`) and the cumulative distinct-bucket total afterwards
(`total_edges`). The host does not need the individual bucket ids to run the
loop — "did this input reach something new" is the feedback that decides corpus
membership — so the transport stays a couple of integers per execution rather
than a 64 KiB map.

`CoverageTracker` records that stream and exposes the edges-covered-over-time
curve used by the report (goal 4). It decides nothing about verdicts; a finding
is always an execution verdict (crash/hang), never a coverage event.
"""

from __future__ import annotations

from dataclasses import dataclass, field as dc_field


@dataclass
class CoveragePoint:
    exec_index: int        # 1-based count of executions so far
    total_edges: int       # distinct edge buckets hit cumulatively
    new_edges: int         # buckets this execution reached for the first time


class CoverageTracker:
    """Cumulative edge coverage over a campaign, with the growth curve."""

    def __init__(self) -> None:
        self._total = 0
        self._execs = 0
        self.curve: list[CoveragePoint] = []

    @property
    def total_edges(self) -> int:
        return self._total

    @property
    def execs(self) -> int:
        return self._execs

    def observe(self, new_edges: int, total_edges: int) -> bool:
        """Record one execution's feedback. Returns True if it reached new edges.

        `total_edges` is the agent's authoritative cumulative count; we trust it
        and keep `new_edges` for the curve and for corpus decisions. A point is
        appended only when coverage grew, so the curve stays compact on long
        runs but still captures every increase.
        """
        self._execs += 1
        grew = new_edges > 0 and total_edges > self._total
        if total_edges > self._total:
            self._total = total_edges
        if grew:
            self.curve.append(CoveragePoint(self._execs, self._total, new_edges))
        return grew

    def as_dict(self) -> dict:
        return {
            "execs": self._execs,
            "total_edges": self._total,
            "curve": [[p.exec_index, p.total_edges] for p in self.curve],
        }

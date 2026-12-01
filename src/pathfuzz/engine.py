"""Host-side coverage-guided loop.

Ties the tested host pieces together: a `Corpus` (favoured selection), a
`CoverageTracker` (edges over time), the field-aware `Mutator` and the
`SequenceMutator`. Execution happens through an `AgentTransport` — the live one
(`cov_runner.GuestAgent`) batches inputs to `pf_agent` on the QEMU guest; a stub
drives the unit tests with no target.

The loop decides nothing by field label. An input that reaches a new edge joins
the corpus; an input whose execution verdict is crash/hang is recorded as a
finding (and never added to the corpus). Mutation is seeded, so a run is
reproducible given the same seeds and budget.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field as dc_field
from typing import Optional

from .corpus import Corpus
from .coverage import CoverageTracker
from .mutator import Mutator
from .sequence import Op, Sequence, SequenceMutator


@dataclass
class AgentResult:
    idx: int
    verdict: str            # "ok" | "crash" | "hang"
    new_edges: int
    total_edges: int
    raw: int = 0
    exit_sig: Optional[int] = None
    # reply status per request of the sequence, in the order sent, and of the
    # valid probe after it (pf_agent.c): "a" accepted, "e<errno>" error reply,
    # "t" no reply in time, "g<errno>" server gone. Empty / None from an agent
    # that does not report it. The verdict classes above do not depend on it.
    replies: tuple = ()
    probe_reply: Optional[str] = None


REPLY_CLASSES = {"a": "accepted", "e": "error reply", "t": "no reply", "g": "server gone"}


def reply_class(status: Optional[str]) -> Optional[str]:
    """"accepted" / "error reply" / "no reply" / "server gone" for one reply
    status of pf_agent; None for "-" (nothing sent) or an unknown token."""
    return REPLY_CLASSES.get((status or "")[:1])


def reply_counts(results) -> Optional[dict]:
    """How the requests of a set of executed inputs were answered. None when
    the agent reported no reply status at all (a run from before it did)."""
    counts = {v: 0 for v in REPLY_CLASSES.values()}
    probe_error, seen = 0, False
    for r in results:
        for st in r.replies:
            c = reply_class(st)
            if c:
                counts[c] += 1
                seen = True
        if r.probe_reply is not None:
            seen = True
            probe_error += reply_class(r.probe_reply) == "error reply"
    if not seen:
        return None
    return {"requests": sum(counts.values()), **counts,
            "valid_probe_error_replies": probe_error}


class AgentTransport:
    """Runs a batch of sequences on the target, in order, and returns one
    AgentResult per sequence (same order). Abstract so the loop is testable."""

    def run_batch(self, seqs: list[Sequence]) -> list[AgentResult]:  # pragma: no cover
        raise NotImplementedError


@dataclass
class Finding:
    sequence: Sequence
    verdict: str
    exit_sig: Optional[int] = None
    first_exec: int = 0


BAD = ("crash", "hang")


@dataclass
class CovLoop:
    transport: AgentTransport
    seeds: list[Sequence]                 # valid starting sequences
    mutate_seq: SequenceMutator
    field_mutators: list[Mutator] = dc_field(default_factory=list)
    corpus: Corpus = dc_field(default_factory=Corpus)
    tracker: CoverageTracker = dc_field(default_factory=CoverageTracker)
    rng: random.Random = dc_field(default_factory=lambda: random.Random(0))
    batch_size: int = 16
    findings: list[Finding] = dc_field(default_factory=list)

    def _next_input(self) -> Sequence:
        """A seed (field-level havoc on a valid message), or a mutated corpus
        entry. Field havoc explores one message deeply; sequence mutation
        explores interactions. Both feed the same coverage signal."""
        if self.field_mutators and self.rng.random() < 0.5:
            fm = self.rng.choice(self.field_mutators)
            m = fm.mutate()
            return Sequence([Op("D", 0, dcmd=m.dcmd, data=m.raw)])
        entry = self.corpus.select()
        base = entry.data if entry else self.rng.choice(self.seeds)
        return self.mutate_seq.mutate(base)

    def _record(self, seq: Sequence, r: AgentResult) -> None:
        self.tracker.observe(r.new_edges, r.total_edges)
        if r.verdict in BAD:
            self.findings.append(Finding(seq, r.verdict, r.exit_sig, self.tracker.execs))
        elif r.new_edges > 0:
            self.corpus.add(seq, r.new_edges, seq.size)

    def seed_run(self) -> None:
        """Run the valid seeds once to prime the corpus/coverage."""
        res = self.transport.run_batch(self.seeds)
        for s, r in zip(self.seeds, res):
            self._record(s, r)

    def run(self, max_execs: int) -> dict:
        """Run until `max_execs` executions (seeds included). Returns a summary."""
        self.seed_run()
        while self.tracker.execs < max_execs:
            n = min(self.batch_size, max_execs - self.tracker.execs)
            batch = [self._next_input() for _ in range(n)]
            for s, r in zip(batch, self.transport.run_batch(batch)):
                self._record(s, r)
        return {
            "execs": self.tracker.execs,
            "edges": self.tracker.total_edges,
            "corpus": len(self.corpus),
            "findings": len(self.findings),
            "coverage_curve": self.tracker.as_dict()["curve"],
        }

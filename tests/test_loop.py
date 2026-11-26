"""Unit tests for the coverage-guided loop orchestration (no target).

A stub AgentTransport mimics a driver: a sequence whose first D-op payload has a
length byte over a threshold "crashes"; otherwise it awards new edges the first
time it sees a given payload length, so coverage climbs then plateaus. The loop
must grow the corpus on new coverage, record crashes as findings (never add them
to the corpus), and keep an increasing edges-over-time curve.
"""

import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz.engine import AgentResult, AgentTransport, CovLoop  # noqa: E402
from pathfuzz.extractor import extract_formats  # noqa: E402
from pathfuzz.layout import compute_layout  # noqa: E402
from pathfuzz.mutator import Mutator  # noqa: E402
from pathfuzz.sequence import Op, Sequence, SequenceMutator  # noqa: E402

_HDR = """
struct sensor_config {
    uint16_t type; uint16_t version; uint32_t dcmd; uint32_t nbytes;
    uint32_t zero; uint8_t data[64];
};
"""
_SEED = {"type": 0x5343, "version": 1, "dcmd": 0, "nbytes": 4, "zero": 0,
         "data": b"\x01\x02\x03\x04"}


class StubAgent(AgentTransport):
    """nbytes field (offset 8, 4 bytes LE) drives the behaviour: > 64 => crash;
    otherwise the (capped) nbytes value is an 'edge' awarded once."""

    def __init__(self):
        self.seen = set()
        self.total = 0

    def _nbytes(self, seq):
        for op in seq.ops:
            if op.kind == "D" and len(op.data) >= 12:
                return int.from_bytes(op.data[8:12], "little")
        return 0

    def run_batch(self, seqs):
        out = []
        for i, s in enumerate(seqs):
            nb = self._nbytes(s)
            if nb > 64:
                out.append(AgentResult(i, "crash", 0, self.total, raw=1, exit_sig=11))
                continue
            key = min(nb, 64)
            new = 0
            if key not in self.seen:
                self.seen.add(key)
                self.total += 1
                new = 1
            out.append(AgentResult(i, "ok", new, self.total, raw=1))
        return out


def _loop(max_execs=400, seed=1):
    lay = compute_layout(extract_formats(_HDR)[0])
    seedseq = Sequence([Op("D", 0, dcmd=0x80500551, data=lay.pack(_SEED))])
    rng = random.Random(seed)
    fm = Mutator(lay, _SEED, rng=random.Random(seed + 9), dcmd=0x80500551)
    loop = CovLoop(transport=StubAgent(), seeds=[seedseq],
                   mutate_seq=SequenceMutator(rng=random.Random(seed + 1)),
                   field_mutators=[fm], rng=rng, batch_size=16)
    return loop, loop.run(max_execs)


class CovLoopTests(unittest.TestCase):
    def test_finds_crashes_and_grows_coverage(self):
        loop, summary = _loop()
        self.assertEqual(summary["execs"], 400)
        self.assertGreater(summary["edges"], 1)          # coverage climbed
        self.assertGreater(summary["findings"], 0)       # the over-length crash was hit
        # the curve is monoted non-decreasing in total edges
        totals = [t for _, t in summary["coverage_curve"]]
        self.assertEqual(totals, sorted(totals))

    def test_crashers_never_enter_the_corpus(self):
        loop, _ = _loop()
        agent = loop.transport
        for e in loop.corpus.entries:
            self.assertLessEqual(agent._nbytes(e.data), 64)   # no crasher in corpus

    def test_reproducible_for_a_fixed_seed(self):
        _, a = _loop(seed=42)
        _, b = _loop(seed=42)
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main(verbosity=2)

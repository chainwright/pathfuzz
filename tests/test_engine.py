"""Unit tests for the coverage-guided engine's host-side pieces (no SDK).

coverage.CoverageTracker and corpus.Corpus are pure host logic: they decide
corpus membership and the favoured set from the agent's (new_edges, total_edges)
feedback, and build the edges-over-time curve. No target, no QEMU.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz.coverage import CoverageTracker  # noqa: E402
from pathfuzz.corpus import Corpus  # noqa: E402


class CoverageTrackerTests(unittest.TestCase):
    def test_curve_grows_only_on_new_edges(self):
        t = CoverageTracker()
        self.assertTrue(t.observe(new_edges=10, total_edges=10))
        self.assertFalse(t.observe(new_edges=0, total_edges=10))   # no growth
        self.assertTrue(t.observe(new_edges=3, total_edges=13))
        self.assertEqual(t.total_edges, 13)
        self.assertEqual(t.execs, 3)
        # one point per growth event, carrying the cumulative total
        self.assertEqual([(p.exec_index, p.total_edges) for p in t.curve],
                         [(1, 10), (3, 13)])

    def test_total_never_decreases(self):
        t = CoverageTracker()
        t.observe(5, 5)
        t.observe(0, 5)
        t.observe(0, 5)
        self.assertEqual(t.total_edges, 5)
        d = t.as_dict()
        self.assertEqual(d["execs"], 3)
        self.assertEqual(d["total_edges"], 5)


class CorpusTests(unittest.TestCase):
    def test_only_new_coverage_is_admitted(self):
        c = Corpus()
        self.assertIsNotNone(c.add("a", new_edges=4, size=16))
        self.assertIsNone(c.add("b", new_edges=0, size=8))   # no new edges -> rejected
        self.assertEqual(len(c), 1)

    def test_favoured_prefers_smaller_for_same_coverage(self):
        c = Corpus()
        c.add("big", new_edges=3, size=80)
        c.add("small", new_edges=3, size=16)   # dominates big (same edges, smaller)
        fav = {e.data for e in c.favoured()}
        self.assertIn("small", fav)
        self.assertNotIn("big", fav)

    def test_both_favoured_when_neither_dominates(self):
        c = Corpus()
        c.add("wide", new_edges=9, size=80)    # more edges, bigger
        c.add("tight", new_edges=2, size=8)    # fewer edges, smaller
        fav = {e.data for e in c.favoured()}
        self.assertEqual(fav, {"wide", "tight"})

    def test_select_is_lru_within_favoured(self):
        c = Corpus()
        c.add("wide", new_edges=9, size=80)
        c.add("tight", new_edges=2, size=8)
        picks = [c.select().data for _ in range(4)]
        # both favoured entries are mutated before either repeats
        self.assertEqual(set(picks[:2]), {"wide", "tight"})
        self.assertEqual(picks[0], picks[2])  # LRU cycles back round

    def test_non_favoured_not_starved(self):
        c = Corpus(favoured_ratio=3)
        c.add("wide", new_edges=9, size=80)
        c.add("tight", new_edges=2, size=8)
        c.add("dominated", new_edges=2, size=80)   # dominated by tight -> not favoured
        self.assertNotIn("dominated", {e.data for e in c.favoured()})
        picks = [c.select().data for _ in range(12)]
        self.assertIn("dominated", picks)          # the ratio reaches it


import random  # noqa: E402

from pathfuzz.extractor import extract_formats  # noqa: E402
from pathfuzz.layout import compute_layout  # noqa: E402
from pathfuzz.mutator import Mutator  # noqa: E402
from pathfuzz.sequence import Op, Sequence, SequenceMutator, parse_wire  # noqa: E402

_HDR = """
struct sensor_config {
    uint16_t type; uint16_t version; uint32_t dcmd; uint32_t nbytes;
    uint32_t zero; uint8_t data[64];
};
"""
_SEED = {"type": 0x5343, "version": 1, "dcmd": 0, "nbytes": 4, "zero": 0,
         "data": b"\x01\x02\x03\x04"}


def _layout():
    return compute_layout(extract_formats(_HDR)[0])


class MutatorTests(unittest.TestCase):
    def test_output_is_always_a_valid_struct_image(self):
        lay = _layout()
        m = Mutator(lay, _SEED, rng=random.Random(1), dcmd=0x80500551)
        for _ in range(200):
            msg = m.mutate()
            # every havoc output packs to exactly the struct size, so it is a
            # well-formed image on the wire (only field *values* are malformed)
            self.assertEqual(len(msg.raw), lay.size)
            self.assertEqual(msg.dcmd, 0x80500551)
            self.assertTrue(msg.mutation.startswith("havoc["))

    def test_seeded_runs_are_reproducible(self):
        lay = _layout()
        a = [Mutator(lay, _SEED, rng=random.Random(7)).mutate().raw for _ in range(20)]
        b = [Mutator(lay, _SEED, rng=random.Random(7)).mutate().raw for _ in range(20)]
        self.assertEqual(a, b)

    def test_it_actually_changes_bytes(self):
        lay = _layout()
        base = lay.pack(_SEED)
        m = Mutator(lay, _SEED, rng=random.Random(3))
        self.assertTrue(any(m.mutate().raw != base for _ in range(20)))


class SequenceTests(unittest.TestCase):
    def test_wire_round_trip(self):
        seq = Sequence([
            Op("O", 0, path="/dev/sensor"),
            Op("D", 0, dcmd=0x80500551, data=bytes.fromhex("43530100")),
            Op("W", 0, offset=1, data=b"\xaa\xbb"),
            Op("R", 0, nbytes=64, offset=0),
            Op("C", 0),
        ])
        wire = seq.to_wire()
        self.assertTrue(wire.endswith(".\n"))
        back = parse_wire(wire)
        self.assertEqual(back.to_wire(), wire)
        self.assertEqual(back.ops[1].dcmd, 0x80500551)
        self.assertEqual(back.ops[2].data, b"\xaa\xbb")

    def test_empty_payload_uses_dash(self):
        seq = Sequence([Op("D", 1, dcmd=0x10, data=b"")])
        self.assertIn("D 1 00000010 -", seq.to_wire())
        self.assertEqual(parse_wire(seq.to_wire()).ops[0].data, b"")

    def test_mutator_keeps_it_parseable_and_changes_it(self):
        base = Sequence([
            Op("O", 0, path="/dev/sensor"),
            Op("D", 0, dcmd=0x80500551, data=bytes.fromhex("4353010000000000")),
            Op("R", 0, nbytes=64, offset=0),
        ])
        sm = SequenceMutator(rng=random.Random(5))
        changed = 0
        for _ in range(50):
            mut = sm.mutate(base)
            parse_wire(mut.to_wire())            # stays valid wire
            self.assertEqual(base.ops[0].path, "/dev/sensor")  # original untouched
            if mut.to_wire() != base.to_wire():
                changed += 1
        self.assertGreater(changed, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

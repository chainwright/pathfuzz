"""Host-side campaign runner, minimiser orchestration and full report.

No SDK and no QEMU: the campaign is driven through a stub transport that mimics
the planted driver (an nbytes length past the 64-byte buffer faults) and the
clean twin (never faults). The last test renders the real committed spike
results.json so the report path is exercised on live data.
"""

import glob
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz.campaign import (  # noqa: E402
    Campaign, CaseResult, Generator, Message, SeedSpec, Transport, Verdict)
from pathfuzz.extractor import extract_formats  # noqa: E402
from pathfuzz.layout import compute_layout  # noqa: E402
from pathfuzz.minimiser import Minimiser  # noqa: E402
from pathfuzz import report  # noqa: E402

HDR = """
struct sensor_config {
    uint16_t type; uint16_t version; uint32_t dcmd; uint32_t nbytes;
    uint32_t zero; uint8_t data[64];
};
"""
SEED = {"type": 0x5343, "version": 1, "dcmd": 0, "nbytes": 4, "zero": 0,
        "data": b"\x01\x02\x03\x04"}


def _nbytes_of(mutation):
    # mutation looks like "nbytes(length)=0x41"
    return int(mutation.split("=")[-1], 16)


class StubTransport(Transport):
    """Planted driver: an nbytes length > the 64-byte buffer faults, and the
    fault needs at least the 16-byte fixed part present. Twin: never faults."""

    def __init__(self, driver_is_buggy):
        self.is_buggy = driver_is_buggy
        self.calls = 0

    def run_message(self, driver, msg):
        self.calls += 1
        v = Verdict.OK
        if self.is_buggy and "nbytes(length)=" in msg.mutation:
            if _nbytes_of(msg.mutation) > 64 and len(msg.raw) >= 16:
                v = Verdict.CRASH
        return CaseResult(msg, v)


def _campaign():
    layout = compute_layout(extract_formats(HDR)[0])
    seeds = {"sensor_config": SeedSpec("sensor_config", 0x80500551, dict(SEED))}
    return Campaign({"sensor_config": layout}, seeds, Generator())


class CampaignTests(unittest.TestCase):
    def test_buggy_finds_clean_twin_does_not(self):
        camp = _campaign()
        buggy = camp.run_target(StubTransport(True), "p1")
        twin = camp.run_target(StubTransport(False), "twin")
        # the valid seed is the negative control on both
        self.assertTrue(buggy.seeds_ok)
        self.assertTrue(twin.seeds_ok)
        # planted faults (nbytes 0x41/0x80/0x10000/0x7fffffff/0xffffffff), twin 0
        self.assertEqual(buggy.crashes, 5)
        self.assertEqual(buggy.findings, 5)
        self.assertEqual(twin.findings, 0)
        self.assertEqual(twin.harness_errors, 0)
        # every candidate was actually executed, nothing decided by a label
        self.assertEqual(len(buggy.case_results), len(list(camp.candidates())))
        self.assertTrue(buggy.finding_indices())

    def test_first_finding_is_the_smallest_overflowing_length(self):
        camp = _campaign()
        buggy = camp.run_target(StubTransport(True), "p1")
        first = buggy.case_results[buggy.finding_indices()[0]]
        self.assertEqual(_nbytes_of(first.message.mutation), 0x41)


class MinimiserTests(unittest.TestCase):
    def test_truncates_to_16_bytes(self):
        camp = _campaign()
        buggy = camp.run_target(StubTransport(True), "p1")
        m0 = buggy.case_results[buggy.finding_indices()[0]].message
        self.assertEqual(len(m0.raw), 80)
        # a fresh stub per replay, same rule as the live driver
        stub = StubTransport(True)
        mini = Minimiser(replay=lambda m: stub.run_message("p1", m).verdict,
                         target_verdict=Verdict.CRASH)
        m1, log = mini.minimise(m0)
        self.assertEqual(len(m1.raw), 16)
        self.assertTrue(any("16" in step for step in log))

    def test_reproducer_c_is_standalone_and_names_the_bytes(self):
        msg = Message("sensor_config", 0x80500551,
                      bytes.fromhex("43530100000000004100000000000000"),
                      "nbytes(length)=0x41 (truncated 80->16 bytes)")
        c = Minimiser(replay=lambda m: Verdict.CRASH,
                      target_verdict=Verdict.CRASH).emit_reproducer_c(msg, "t")
        self.assertIn("devctl(", c)
        self.assertIn("0x80500551u", c)
        self.assertIn("#define PAYLOAD_BYTES 16u", c)
        self.assertEqual(c.count("int main"), 1)


class ReportTests(unittest.TestCase):
    def test_render_report_has_targets_controls_and_finding(self):
        camp = _campaign()
        buggy = camp.run_target(StubTransport(True), "sensor_rm_p1")
        twin = camp.run_target(StubTransport(False), "sensor_rm_twin")
        summaries = [report.summarise_run("sensor_rm_p1", "Apache-2.0", buggy),
                     report.summarise_run("sensor_rm_twin", "Apache-2.0", twin)]
        f = report.Finding(
            target="sensor_rm_p1", format_name="sensor_config",
            mutation="nbytes(length)=0x41", verdict="crash", orig_bytes=80,
            min_bytes=16, min_hex="43530100000000004100000000000000",
            dcmd="0x80500551", reproducer="runs/x/repro_1.c",
            replay_target=["crash"] * 3, replay_twin=["ok"] * 3,
            rt_cost={"runs": 3, "missed_deadlines": "54-69",
                     "baseline_missed_deadlines": "0-14", "failed_requests": "51-66",
                     "max_block_us": "37500-45100", "max_outage_ms": "13.0-19.3",
                     "driver_exits": ["exit=139"]})
        out = report.render_report(summaries, [f],
                                   meta={"target": "sensor_rm"},
                                   negative_controls={"clean twin: 0 findings": True})
        self.assertIn("sensor_rm_p1", out)
        self.assertIn("| sensor_rm_twin |", out)
        self.assertIn("reproducer: `runs/x/repro_1.c`", out)
        self.assertIn("54-69 missed 1 ms deadlines", out)
        self.assertIn("PASS", out)

    def test_rt_cost_summary_ranges(self):
        runs = [{"rt_client": {"missed_deadlines": 54, "failed": 51,
                               "max_block_us": 45100, "max_outage_ms": 19.3},
                 "driver_exits": ["exit=139"]},
                {"rt_client": {"missed_deadlines": 69, "failed": 66,
                               "max_block_us": 37500, "max_outage_ms": 13.0},
                 "driver_exits": ["exit=139"]}]
        base = [{"rt_client": {"missed_deadlines": 0}},
                {"rt_client": {"missed_deadlines": 14}}]
        s = report.rt_cost_summary(runs, base)
        self.assertEqual(s["missed_deadlines"], "54-69")
        self.assertEqual(s["baseline_missed_deadlines"], "0-14")
        self.assertEqual(s["driver_exits"], ["exit=139"])

    def test_loads_committed_spike_results(self):
        repo = os.path.join(os.path.dirname(__file__), "..")
        hits = sorted(glob.glob(os.path.join(repo, "runs", "spike_*", "results.json")))
        if not hits:
            self.skipTest("no committed spike results.json")
        summaries, findings, meta = report.load_results_json(hits[-1])
        names = {s.target for s in summaries}
        self.assertIn("sensor_rm_p1_noasan", names)
        self.assertIn("sensor_rm_noasan", names)
        twin = next(s for s in summaries if s.target == "sensor_rm_noasan")
        self.assertEqual(twin.findings, 0)   # clean twin stays at zero
        self.assertEqual(len(findings), 1)
        self.assertTrue(findings[0].has_reproducer)
        self.assertEqual(findings[0].min_bytes, 16)
        # honest reproducer count: 5 crashes, exactly 1 standalone reproducer
        planted = next(s for s in summaries if s.target == "sensor_rm_p1_noasan")
        self.assertEqual(planted.findings, 5)
        self.assertEqual(planted.with_reproducer, 1)
        # the report renders without error on the real run
        self.assertIn("Pathfuzz results", report.render_report(summaries, findings, meta))


class GeneratorArrayLengthTests(unittest.TestCase):
    """Regression for the r3 generator defect (SUMMARY §4, §6 P1-8): the name
    heuristic labels a member literally named `bytes` a length, but `bytes` is
    an array arm of a union. A scalar length/offset/count boundary cannot be
    written into an array (`layout.pack` turns an int into zero bytes), so the
    candidate came out byte-identical to the seed. Those no-ops must not be
    emitted, while scalar role fields keep mutating."""

    def _can_tx(self):
        fixture = os.path.join(os.path.dirname(__file__), "fixtures", "can_msg.h")
        with open(fixture) as fh:
            fmts = {f.name: f for f in extract_formats(fh.read())}
        fmt = fmts["can_tx"]
        layout = compute_layout(fmt)
        # the `bytes` arm is an array the heuristic flags as a length
        self.assertTrue(any(f.name == "bytes" and f.role.value == "length"
                            and f.is_array for f in layout.fmt.fields))
        seed = {"count": 1, "bytes": b"\x00\x00\x00\x00"}
        return layout, seed

    def test_array_length_field_emits_no_noop_candidates(self):
        layout, seed = self._can_tx()
        seed_bytes = layout.pack(seed)
        cands = list(Generator().candidates(layout, seed, dcmd=0x1))
        # not a single candidate repeats the seed bytes
        self.assertFalse([c for c in cands if c.raw == seed_bytes])
        # the array `bytes` field is skipped, not mutated into no-ops
        self.assertFalse([c for c in cands if c.mutation.startswith("bytes(")])

    def test_scalar_role_field_still_mutates(self):
        layout, seed = self._can_tx()
        cands = list(Generator().candidates(layout, seed, dcmd=0x1))
        # the scalar `count` field is untouched by the fix and still varies
        count_cands = [c for c in cands if c.mutation.startswith("count(count)=")]
        self.assertTrue(count_cands)
        self.assertTrue(all(c.raw != layout.pack(seed) for c in count_cands))


if __name__ == "__main__":
    unittest.main(verbosity=2)

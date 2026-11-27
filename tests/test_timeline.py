"""Unit tests for the per-tick deadline timeline (host renderer; no SDK)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
START = 5_000_000_000


def make_log(lane="A", ticks=3000, fail=range(0), late=(), start_ns=START, period=1000):
    """A tick log exactly as rt_client writes it."""
    rows = [f"# pf-ticks v1 lane={lane} path=/dev/pf_sensor period_us={period} "
            f"deadline_us=1000 ticks={ticks} start_ns={start_ns}"]
    for i in range(ticks):
        code, lat = "o", 180
        if i in fail:
            code, lat = "f", 950
        elif i in late:
            code, lat = "l", 1400
        rows.append(f"{i} {(i + 1) * period} {code} {lat} 0")
    return "\n".join(rows) + "\n"


class ParseTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import timeline
        self.t = timeline

    def test_parse_header_and_ticks(self):
        lane = self.t.parse_ticklog(make_log(fail=range(1000, 1025), late=(7, 2000)))
        self.assertEqual((lane.name, lane.period_us, lane.deadline_us), ("A", 1000, 1000))
        self.assertEqual(lane.start_ns, START)
        self.assertEqual(len(lane.ticks), 3000)
        self.assertEqual(lane.counts(), {"ok": 2973, "late": 2, "fail": 25})
        self.assertEqual(lane.missed, 27)

    def test_rejects_unknown_format(self):
        with self.assertRaises(ValueError):
            self.t.parse_ticklog("0 1000 o 100 0\n")
        with self.assertRaises(ValueError):
            self.t.parse_ticklog(make_log(ticks=3).replace(" o ", " z "))

    def test_c_emitter_and_parser_agree_on_the_format_tag(self):
        with open(os.path.join(REPO, "drivers", "common", "rt_client.c")) as fh:
            self.assertIn("# pf-ticks v1 lane=%s", fh.read())

    def test_outage_recovers_after_restart(self):
        lane = self.t.parse_ticklog(make_log(fail=range(1000, 1025)))
        ev = START + 1_000_500_000                       # message at t = 1000.5 ms
        o = self.t.outage_after(lane, ev)
        self.assertTrue(o["broke"])
        self.assertTrue(o["recovered"])
        self.assertEqual(o["failed_ticks"], 25)
        self.assertAlmostEqual(o["outage_ms"], 25.0, places=1)

    def test_outage_open_at_end_is_not_called_recovered(self):
        lane = self.t.parse_ticklog(make_log(fail=range(1000, 3000)))
        o = self.t.outage_after(lane, START + 1_000_500_000)
        self.assertTrue(o["broke"])
        self.assertFalse(o["recovered"])

    def test_healthy_lane_does_not_break(self):
        lane = self.t.parse_ticklog(make_log(lane="B", late=(5,)))
        o = self.t.outage_after(lane, START + 1_000_500_000)
        self.assertFalse(o["broke"])
        self.assertEqual(o["failed_ticks"], 0)


class StripTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import timeline
        self.t = timeline
        self.a = timeline.parse_ticklog(make_log("A", fail=range(1000, 1025)))
        self.b = timeline.parse_ticklog(make_log("B"))
        self.ev = START + 1_000_500_000

    def test_ascii_strip_shows_the_break_in_lane_a_only(self):
        s = self.t.render_strip([self.a, self.b], event_ns=self.ev, width=60, color=False)
        rows = {ln.split("|")[0].strip(): ln.split("|")[1] for ln in s.splitlines()
                if ln.count("|") == 2}
        self.assertEqual(len(rows["A"]), 60)
        self.assertIn("X", rows["A"])
        self.assertEqual(rows["A"].index("X"), 20)       # 1000 ms of 3000 -> column 20
        self.assertEqual(set(rows["B"]), {"."})
        self.assertIn("v", s)                             # event marker row
        self.assertNotIn("\x1b[", s)

    def test_no_phantom_columns_past_the_last_tick(self):
        out_to_end = self.t.parse_ticklog(make_log("A", fail=range(1000, 3000)))
        s = self.t.render_strip([out_to_end], event_ns=self.ev, width=96, color=False)
        row = next(ln for ln in s.splitlines() if ln.startswith("A")).split("|")[1]
        self.assertTrue(row.endswith("X"))

    def test_colour_strip_uses_ansi(self):
        s = self.t.render_strip([self.a], event_ns=self.ev, width=60, color=True)
        self.assertIn("\x1b[", s)

    def test_zoom_is_one_column_per_tick(self):
        z = self.t.render_zoom([self.a, self.b], event_ns=self.ev, before=10, after=50,
                               color=False)
        row_a = next(ln for ln in z.splitlines() if ln.startswith("A")).split("|")[1]
        self.assertEqual(len(row_a), 60)
        self.assertEqual(row_a.count("X"), 25)


class HtmlTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import timeline
        self.t = timeline
        ev = START + 1_000_500_000
        before = timeline.Panel("Before the guard",
                                [timeline.parse_ticklog(make_log("A", fail=range(1000, 1025))),
                                 timeline.parse_ticklog(make_log("B"))], ev)
        after = timeline.Panel("After the guard",
                               [timeline.parse_ticklog(make_log("A")),
                                timeline.parse_ticklog(make_log("B"))], ev)
        self.html = timeline.render_html([before, after])

    def test_two_panels_two_lanes(self):
        self.assertIn("Before the guard", self.html)
        self.assertIn("After the guard", self.html)
        self.assertEqual(self.html.count("<svg"), 2)
        self.assertIn("Lane A", self.html)
        self.assertIn("Lane B", self.html)

    def test_label_legend_and_no_network(self):
        self.assertIn("QEMU TCG, emulated", self.html)
        for word in ("on time", "late", "failed"):
            self.assertIn(word, self.html)
        for needle in ("http://", "https://", "<script"):
            self.assertNotIn(needle, self.html)

    def test_summary_numbers_are_the_measured_ones(self):
        self.assertIn("25 failed", self.html)
        self.assertIn("recovered after 25.0 ms", self.html)

    def test_standalone_page(self):
        page = self.t.render_page([self.t.Panel("x", [self.t.parse_ticklog(make_log())], None)])
        self.assertTrue(page.startswith("<!DOCTYPE html>"))


class LanesOutputTests(unittest.TestCase):
    def test_guest_output_is_split_into_records_and_tick_logs(self):
        from pathfuzz.target import parse_lanes_output
        from pathfuzz import timeline
        out = ('SEND_RC=30\nSEND={"result":"server_gone","t0_ns":6000500000}\n'
               'RT={"missed_deadlines":27}\nRT_B={"missed_deadlines":1}\n'
               'DRIVER_EXITS_DURING_RUN=exit=139 \n'
               "@@TICKS A\n" + make_log("A", ticks=5) + "@@TICKS B\n" + make_log("B", ticks=5)
               + "@@END\n")
        d = parse_lanes_output(out)
        self.assertEqual(d["send"]["t0_ns"], 6000500000)
        self.assertEqual(d["rt_client_b"]["missed_deadlines"], 1)
        self.assertEqual(d["driver_exits"], ["exit=139"])
        self.assertEqual(len(timeline.parse_ticklog(d["ticks"]["B"]).ticks), 5)


class EvidenceRoundTripTests(unittest.TestCase):
    def test_save_then_load_renders_the_same_ticks(self):
        import json, tempfile
        from pathfuzz import timeline
        out = {"ticks": {"A": make_log("A", fail=range(1000, 1025)), "B": make_log("B")},
               "send": {"t0_ns": START + 1_000_500_000}, "driver_exits": ["exit=139"]}
        with tempfile.TemporaryDirectory() as d:
            e = timeline.save_panel(d, "before_1", "Before the guard", out)
            self.assertEqual(e["lanes"][0]["summary"]["failed_ticks"], 25)
            self.assertFalse(e["lanes"][1]["summary"]["broke"])
            path = timeline.write_lanes_json(d, [e])
            self.assertEqual(json.load(open(path))["label"], "QEMU TCG, emulated")
            panels = timeline.load_panels(path)
            self.assertEqual(panels[0].lanes[0].counts()["fail"], 25)
            term = timeline.render_terminal(panels, color=False)
            self.assertIn("recovered after 25.0 ms", term)

    def test_cli_timeline(self):
        import tempfile
        from pathfuzz import timeline
        from pathfuzz.cli import main
        out = {"ticks": {"A": make_log("A"), "B": make_log("B")},
               "send": {"t0_ns": START + 1_000_500_000}}
        with tempfile.TemporaryDirectory() as d:
            path = timeline.write_lanes_json(d, [timeline.save_panel(d, "x", "A run", out)])
            dest = os.path.join(d, "t.html")
            self.assertEqual(main(["timeline", path, "--html", dest, "--no-color"]), 0)
            self.assertIn("<svg", open(dest).read())


if __name__ == "__main__":
    unittest.main(verbosity=2)

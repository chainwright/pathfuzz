"""Unit tests for the one-page HTML report (no SDK needed)."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz.report import rt_cost_summary  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
COV_RUN = os.path.join(REPO, "runs", "cov_20261126-195528Z", "results.json")


def _runs(missed):
    return [{"rt_client": {"missed_deadlines": m, "failed": m, "max_block_us": 100 + m,
                           "max_outage_ms": float(m)}, "driver_exits": []}
            for m in missed]


class MedianStatsTests(unittest.TestCase):
    def test_summary_carries_median_and_range(self):
        c = rt_cost_summary(_runs([20, 30, 25, 18, 32]), _runs([2, 4, 3]))
        self.assertEqual(c["missed_deadlines"], "18-32")          # old key kept
        self.assertEqual(c["stats"]["missed_deadlines"],
                         {"n": 5, "median": 25, "min": 18, "max": 32})
        self.assertEqual(c["baseline_stats"]["missed_deadlines"]["median"], 3)
        self.assertEqual(c["excess_missed_median"], 22)

    def test_excess_never_negative(self):
        c = rt_cost_summary(_runs([1, 2, 1]), _runs([5, 6, 7]))
        self.assertEqual(c["excess_missed_median"], 0)


class HtmlReportTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import html_report
        self.h = html_report
        with open(COV_RUN) as fh:
            self.result = json.load(fh)

    def test_one_self_contained_page(self):
        out = self.h.render_html(self.result, repo=REPO)
        self.assertTrue(out.lstrip().startswith("<!DOCTYPE html>"))
        self.assertEqual(out.count("<html"), 1)
        for needle in ("<script src", "<link ", "http://", "https://"):
            self.assertNotIn(needle, out)       # nothing fetched: works offline

    def test_campaign_summary_and_label(self):
        out = self.h.render_html(self.result, repo=REPO)
        self.assertIn("QEMU TCG, emulated", out)
        self.assertIn("15.9", out)               # execs/s
        self.assertIn("sensor_rm_p1_noasan", out)
        self.assertIn("sensor_rm_noasan", out)   # the zero-finding twin is listed

    def test_coverage_over_time_chart(self):
        out = self.h.render_html(self.result, repo=REPO)
        self.assertIn("<svg", out)
        self.assertIn("Coverage over time", out)
        pts = self.h.coverage_points(self.result)
        self.assertEqual(pts[0], (1, 23))
        self.assertEqual(pts[-1][1], 42)
        self.assertEqual(pts[-1][0], 300)        # curve is extended to the last exec

    def test_findings_have_reproducer_and_source_line(self):
        out = self.h.render_html(self.result, repo=REPO)
        self.assertIn("sensor_rm.c:75", out)
        self.assertIn("memcpy(cfg_data, cfg-&gt;data, cfg-&gt;nbytes);", out)  # the line itself
        self.assertIn("static unsigned char msg[]", out)       # reproducer inlined
        self.assertIn("4353010000000000ffffff7f00000000", out)
        self.assertEqual(self.h.source_site(self.result["findings"][1]["backtrace"]),
                         ("sensor_rm/sensor_rm.c", 75, "do_config"))
        self.assertIsNone(self.h.source_site(None))

    def test_bystander_table_median_and_range(self):
        out = self.h.render_html(self.result, repo=REPO)
        self.assertIn("Bystander cost", out)
        self.assertIn("1965", out)               # range of the committed run
        self.assertIn("range only", out)         # that run stored no per-run values
        r2 = json.loads(json.dumps(self.result))
        r2["findings"][1]["rt_cost"] = rt_cost_summary(_runs([20, 30, 25]), _runs([2, 4, 3]))
        out2 = self.h.render_html(r2, repo=REPO)
        self.assertIn(">25<", out2)              # the median cell

    def test_valid_messages_are_priced_in_the_same_table(self):
        r2 = json.loads(json.dumps(self.result))
        r2["valid_message_costs"] = [{"name": "sensor_config",
                                      "rt_cost": rt_cost_summary(_runs([3, 4, 5]), _runs([4, 4, 4]))}]
        out = self.h.render_html(r2, repo=REPO, budget=5)
        self.assertIn("valid message <code>sensor_config</code>", out)
        self.assertIn("inside budget (5)", out)

    def test_proof_outcomes_are_tallied(self):
        self.assertEqual(self.h._tally(["a", "a", "a"]), "3/3 a")
        self.assertEqual(self.h._tally(["a", "b", "a"]), "2/3 a; 1/3 b")
        self.assertEqual(self.h._tally([]), "–")

    def test_text_is_escaped(self):
        r2 = json.loads(json.dumps(self.result))
        r2["findings"][0]["mutation"] = "<script>alert(1)</script>"
        out = self.h.render_html(r2, repo=REPO)
        self.assertNotIn("<script>alert(1)", out)

    def test_zero_findings_still_renders(self):
        r2 = json.loads(json.dumps(self.result))
        r2["findings"] = []
        out = self.h.render_html(r2, repo=REPO)
        self.assertIn("No findings", out)

    def test_never_says_compliant(self):
        out = self.h.render_html(self.result, repo=REPO)
        self.assertNotIn("complian", out.lower())

    def test_cli_report_html(self):
        from pathfuzz.cli import main
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "r.html")
            self.assertEqual(main(["report", COV_RUN, "--html", dest]), 0)
            with open(dest) as fh:
                self.assertIn("<svg", fh.read())


if __name__ == "__main__":
    unittest.main(verbosity=2)

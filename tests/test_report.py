"""Unit tests for the report summariser (no SDK needed)."""

import glob
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz.campaign import CaseResult, Message, Verdict  # noqa: E402
from pathfuzz.report import (  # noqa: E402
    summarise, render_text, load_results_json, render_report)


def _r(verdict):
    return CaseResult(message=Message("fmt", None, b"", ""), verdict=verdict)


class TestSummarise(unittest.TestCase):
    def test_counts(self):
        results = [
            _r(Verdict.OK),
            _r(Verdict.CRASH),
            _r(Verdict.HANG),
            _r(Verdict.TIMEOUT),
            _r(Verdict.CRASH),
        ]
        s = summarise("planted driver", "Apache-2.0", results,
                      reproduced_ids={1, 4})
        self.assertEqual(s.sent, 5)
        self.assertEqual(s.crashes, 2)
        self.assertEqual(s.hangs, 1)
        self.assertEqual(s.timeouts, 1)
        self.assertEqual(s.findings, 4)
        self.assertEqual(s.with_reproducer, 2)

    def test_zero_findings_still_renders(self):
        s = summarise("epoll-mgr", "Apache-2.0", [_r(Verdict.OK)])
        out = render_text([s])
        self.assertIn("epoll-mgr", out)
        self.assertEqual(s.findings, 0)


class LoadCampaignSchemaTests(unittest.TestCase):
    """P0 #4: `report` must read the campaign schema, not only the spike one.

    A committed campaign run (runs/campaign_*/results.json) has top-level
    `targets` and `findings`; the loader used to read only the spike schema
    (`steps.campaign`), so it rendered an empty table and "None reported" for a
    run that has a finding.
    """

    def _campaign_json(self):
        repo = os.path.join(os.path.dirname(__file__), "..")
        hits = sorted(glob.glob(
            os.path.join(repo, "runs", "campaign_*", "results.json")))
        if not hits:
            self.skipTest("no committed campaign results.json")
        return hits[-1]

    def test_campaign_run_loads_targets_and_finding(self):
        summaries, findings, meta = load_results_json(self._campaign_json())
        names = {s.target for s in summaries}
        self.assertIn("sensor_rm_p1_noasan", names)
        self.assertIn("sensor_rm_noasan", names)
        planted = next(s for s in summaries if s.target == "sensor_rm_p1_noasan")
        self.assertEqual(planted.findings, 5)
        self.assertEqual(planted.with_reproducer, 1)
        twin = next(s for s in summaries if s.target == "sensor_rm_noasan")
        self.assertEqual(twin.findings, 0)
        self.assertEqual(len(findings), 1)
        self.assertTrue(findings[0].has_reproducer)
        self.assertEqual(findings[0].min_bytes, 16)

    def test_campaign_report_is_not_empty(self):
        summaries, findings, meta = load_results_json(self._campaign_json())
        out = render_report(summaries, findings, meta)
        self.assertIn("sensor_rm_p1_noasan", out)
        self.assertNotIn("None reported", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)

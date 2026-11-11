"""Unit tests for the report summariser (no SDK needed)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz.campaign import CaseResult, Message, Verdict  # noqa: E402
from pathfuzz.report import summarise, render_text  # noqa: E402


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


if __name__ == "__main__":
    unittest.main(verbosity=2)

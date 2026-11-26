"""Unit tests for target.json loading (no SDK)."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz.targetspec import load_target, TargetSpec  # noqa: E402

REPO = os.path.join(os.path.dirname(__file__), "..")


class TargetSpecTests(unittest.TestCase):
    def test_committed_example_loads(self):
        spec = load_target(os.path.join(REPO, "targets", "sensor_rm.json"), REPO)
        self.assertEqual(spec.name, "sensor_rm")
        self.assertTrue(spec.header.endswith("sensor_msg.h"))
        self.assertTrue(os.path.isabs(spec.header))     # resolved against repo
        self.assertTrue(spec.instrument)
        self.assertEqual(spec.driver_instrumented, "sensor_rm_p1_cov")
        self.assertTrue(spec.has_twin)
        self.assertEqual(spec.budget.period_us, 1000)
        self.assertEqual(spec.budget.max_missed_per_message, 50)

    def _write(self, d):
        fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(d, fh)
        fh.close()
        return fh.name

    def test_missing_required_field_rejected(self):
        p = self._write({"name": "x", "header": "h.h", "device_path": "/dev/x"})
        with self.assertRaises(ValueError):
            load_target(p, REPO)       # no seeds

    def test_instrumented_needs_driver_binary(self):
        p = self._write({"name": "x", "header": "h.h", "device_path": "/dev/x",
                         "seeds": "s.json", "instrument": True})
        with self.assertRaises(ValueError):
            load_target(p, REPO)

    def test_binary_only_needs_launch(self):
        p = self._write({"name": "pty", "header": "h.h", "device_path": "/dev/x",
                         "seeds": "s.json", "instrument": False})
        with self.assertRaises(ValueError):
            load_target(p, REPO)       # no launch

    def test_binary_only_ok_with_launch(self):
        p = self._write({"name": "pty", "header": "h.h", "device_path": "/dev/ptyp0",
                         "seeds": "s.json", "instrument": False,
                         "launch": "devc-pty", "read_only": True,
                         "private_findings": True})
        spec = load_target(p, REPO)
        self.assertFalse(spec.instrument)
        self.assertFalse(spec.has_twin)
        self.assertTrue(spec.read_only)
        self.assertTrue(spec.private_findings)


if __name__ == "__main__":
    unittest.main(verbosity=2)

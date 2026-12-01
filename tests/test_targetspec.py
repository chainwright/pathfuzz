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
        self.assertEqual(spec.budget.max_missed_per_message, 5)

    def _write(self, d):
        fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(d, fh)
        fh.close()
        return fh.name

    def test_relative_paths_are_looked_up_beside_the_target_file_first(self):
        # r4 P1-20: a target kept in the user's own tree names its files
        # relative to itself; the committed targets keep working
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "vendor"))
            for f in ("vendor/amp.h", "vendor/amp.seeds.json"):
                with open(os.path.join(d, f), "w") as fh:
                    fh.write("{}" if f.endswith(".json") else "struct amp { int n; };\n")
            p = os.path.join(d, "amp0.json")
            with open(p, "w") as fh:
                json.dump({"name": "amp0", "device_path": "/dev/amp0",
                           "header": "vendor/amp.h", "seeds": "vendor/amp.seeds.json",
                           "instrument": False, "launch": "./amp_drv",
                           "push": ["vendor/amp_drv"]}, fh)
            spec = load_target(p, REPO)
            real = os.path.realpath(d)
            self.assertEqual(os.path.realpath(spec.header), os.path.join(real, "vendor/amp.h"))
            self.assertEqual(os.path.realpath(spec.seeds),
                             os.path.join(real, "vendor/amp.seeds.json"))
            # not built yet: expected beside a target that lives outside the tool
            self.assertEqual(os.path.realpath(os.path.dirname(spec.push[0])),
                             os.path.join(real, "vendor"))
        spec = load_target(os.path.join(REPO, "targets", "sensor_rm.json"), REPO)
        self.assertEqual(os.path.realpath(spec.header),
                         os.path.realpath(os.path.join(REPO, "drivers", "sensor_rm",
                                                       "sensor_msg.h")))
        spec = load_target(os.path.join(REPO, "targets", "sensor_bin.json"), REPO)
        self.assertEqual(os.path.realpath(spec.push[0]),      # may not exist: tool folder
                         os.path.realpath(os.path.join(REPO, "build", "out", "sensor_bin")))

    def test_a_missing_or_broken_target_file_is_named(self):
        import tempfile
        with self.assertRaisesRegex(ValueError, "target file not found"):
            load_target("/nonexistent/t.json", REPO)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.json")
            with open(p, "w") as fh:
                fh.write("{not json")
            with self.assertRaisesRegex(ValueError, "not valid JSON"):
                load_target(p, REPO)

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

"""Host checks for the security-policy work (no SDK, no guest).

The confinement itself is proved live by build/secpol_check.sh against the
enforcing image; these tests keep the committed policy fragment, the check
script and the recorded evidence consistent with what the docs say."""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
POLICY = os.path.join(REPO, "build", "secpol", "pathfuzz.secpol")
BASE = os.path.join(REPO, "build", "secpol", "base_generated.secpol")
EVID = os.path.join(REPO, "docs", "secpol_evidence_2026-11-26")
CHECKS = ["(a)", "(b)", "(c)", "(d)", "(d2)", "(e)", "(f1)", "(f2)", "(g)", "(h)"]


def rules(path):
    with open(path) as fh:
        text = "\n".join(ln.split("#", 1)[0] for ln in fh.read().splitlines())
    return re.sub(r"\s+", " ", text)


class PolicyFragmentTests(unittest.TestCase):
    def setUp(self):
        self.p = rules(POLICY)

    def test_types(self):
        for t in ("pf_driver_t", "pf_driver_b_t", "pf_client_t", "pf_other_t"):
            self.assertIn(f"type {t};", self.p)

    def test_driver_may_attach_only_its_own_path(self):
        m = re.search(r"allow_attach pf_driver_t \{([^}]*)\}", self.p)
        self.assertEqual(m.group(1).split(), ["/dev/pf_sensor"])

    def test_only_the_client_type_may_connect_to_the_driver(self):
        connect = re.findall(r"allow (\w+) (\{[^}]*\}|\w+):channel connect;", self.p)
        to_driver = [src for src, dst in connect if "pf_driver_t" in dst]
        self.assertEqual(to_driver, ["pf_client_t"])

    def test_driver_type_has_no_connect_rule_and_few_abilities(self):
        self.assertNotRegex(self.p, r"allow pf_driver_t [^;]*:channel connect")
        m = re.search(r"allow pf_driver_t self:ability \{([^}]*)\}", self.p)
        self.assertEqual(sorted(m.group(1).split()),
                         ["map_fixed", "pathspace", "prot_exec", "public_channel"])

    def test_generated_base_carries_no_pf_rules(self):
        self.assertNotIn("pf_", rules(BASE))


class EvidenceTests(unittest.TestCase):
    def _host(self, name):
        with open(os.path.join(EVID, name)) as fh:
            return fh.read()

    def test_last_recorded_run_passes_every_check(self):
        log = self._host("09_rerun_with_reproducer_host.log")
        for c in CHECKS:
            self.assertRegex(log, r"(?m)^PASS " + re.escape(c) + " ")
        self.assertNotRegex(log, r"(?m)^FAIL ")
        self.assertIn("exit=0", log)
        self.assertIn("(immutable)", log)

    def test_the_same_script_fails_without_enforcement(self):
        # negative control: on the generation image the refusals do not happen
        log = self._host("07_same_check_on_develop_image_host.log")
        for c in ("(a)", "(d)", "(e)"):
            self.assertRegex(log, r"(?m)^FAIL " + re.escape(c) + " ")

    def test_check_script_decides_every_check_it_reports(self):
        with open(os.path.join(REPO, "build", "secpol_check.sh")) as fh:
            sh = fh.read()
        for c in CHECKS:
            self.assertIn(f'"{c} ', sh)

    def test_pack_wording_matches(self):
        from pathfuzz import accept
        text = " ".join(accept.NOT_BUILT)
        self.assertIn("not generated", text)
        self.assertIn("secpol_check.sh", text)


if __name__ == "__main__":
    unittest.main()

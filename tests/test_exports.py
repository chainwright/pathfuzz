"""Judge round 2, P0-7: the acceptance pack carries SARIF 2.1.0, JUnit XML and a
per-finding handling record. Built from the record alone, no SDK."""

import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def record(name):
    with open(os.path.join(REPO, "acceptance", name, "record.json")) as fh:
        return json.load(fh)


class Sarif(unittest.TestCase):
    def setUp(self):
        from pathfuzz import exports
        self.x = exports
        self.rec = record("sensor_rm")
        self.s = exports.sarif(self.rec)

    def test_envelope(self):
        self.assertEqual(self.s["version"], "2.1.0")
        self.assertIn("sarif-schema-2.1.0.json", self.s["$schema"])
        run = self.s["runs"][0]
        self.assertEqual(run["tool"]["driver"]["name"], "pathfuzz")
        self.assertTrue(run["invocations"][0]["executionSuccessful"])
        self.assertEqual(run["properties"]["verdict"], "REJECT")

    def test_one_result_per_finding_with_a_declared_rule(self):
        run = self.s["runs"][0]
        rules = {r["id"] for r in run["tool"]["driver"]["rules"]}
        res = [r for r in run["results"] if r["ruleId"] != "PF100"]
        self.assertEqual(len(res), len(self.rec["findings"]))
        for r in run["results"]:
            self.assertIn(r["ruleId"], rules)
            self.assertIn(r["level"], ("error", "warning", "note"))
            self.assertTrue(r["message"]["text"])
            loc = r["locations"][0]["physicalLocation"]
            self.assertFalse(loc["artifactLocation"]["uri"].startswith("/"))
            self.assertTrue(r["partialFingerprints"])

    def test_crash_points_at_the_source_line_and_names_the_reproducer(self):
        crash = [r for r in self.s["runs"][0]["results"] if r["ruleId"] == "PF001"][0]
        loc = crash["locations"][0]["physicalLocation"]
        self.assertTrue(loc["artifactLocation"]["uri"].endswith("sensor_rm.c"))
        self.assertEqual(loc["region"]["startLine"], 75)
        self.assertTrue(crash["properties"]["reproducer"].endswith(".c"))
        self.assertIn("missed", crash["message"]["text"])

    def test_clean_pack_has_no_error_results(self):
        s = self.x.sarif(record("sensor_rm_twin"))
        self.assertFalse([r for r in s["runs"][0]["results"] if r["level"] == "error"])
        self.assertEqual(s["runs"][0]["properties"]["verdict"], "ACCEPT")

    def test_private_pack_gives_counts_only(self):
        rec = dict(self.rec, findings={"count": 2, "disclosure": "private"},
                   bystander_table=[], fix_proof=[])
        s = self.x.sarif(rec)
        text = json.dumps(s)
        self.assertNotIn("minimised_hex", text)
        self.assertNotIn(self.rec["findings"][0]["minimised_hex"], text)
        self.assertEqual(len(s["runs"][0]["results"]), 1)
        self.assertIn("2 finding", s["runs"][0]["results"][0]["message"]["text"])

    def test_the_metric_names_the_client_of_the_driver(self):
        # r4 P1-13: the priced client is a client of the driver under test
        s = json.dumps(self.x.sarif(record("sensor_rm")))
        self.assertNotIn("neighbour", s)
        self.assertNotIn("neighbour", json.dumps(self.x.handling_record(record("sensor_rm"))))

    def test_validates_against_the_schema_when_one_is_given(self):
        schema = os.environ.get("PF_SARIF_SCHEMA")
        if not schema or not os.path.isfile(schema):
            self.skipTest("set PF_SARIF_SCHEMA to a local sarif-schema-2.1.0.json")
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema not installed")
        with open(schema) as fh:
            sch = json.load(fh)
        for name in ("sensor_rm", "sensor_rm_twin", "ring_rm", "ring_rm_twin", "logbuf_rm",
                     "logbuf_rm_twin", "sensor_bin", "devnow"):
            jsonschema.validate(self.x.sarif(record(name)), sch)
            with open(os.path.join(REPO, "acceptance", name, "pathfuzz.sarif")) as fh:
                jsonschema.validate(json.load(fh), sch)      # the committed file itself


class JUnit(unittest.TestCase):
    def test_reject_has_failures_and_accept_has_none(self):
        from pathfuzz import exports
        bad = ET.fromstring(exports.junit(record("sensor_rm")))
        good = ET.fromstring(exports.junit(record("sensor_rm_twin")))
        self.assertEqual(bad.tag, "testsuite")
        self.assertEqual(int(bad.get("failures")), len(bad.findall("testcase/failure")))
        self.assertGreaterEqual(int(bad.get("failures")), 2)
        self.assertEqual(int(bad.get("tests")), len(bad.findall("testcase")))
        self.assertEqual(int(good.get("failures")), 0)
        self.assertGreaterEqual(int(good.get("tests")), 2)
        names = [t.get("name") for t in bad.findall("testcase")]
        self.assertTrue(any("budget" in n for n in names))


class HandlingRecord(unittest.TestCase):
    def setUp(self):
        from pathfuzz import exports
        self.h = exports.handling_record(record("sensor_rm"))

    def test_one_entry_per_finding_with_status_impact_and_fix(self):
        rec = record("sensor_rm")
        self.assertEqual(len(self.h["findings"]), len(rec["findings"]))
        f = self.h["findings"][0]
        for k in ("id", "status", "outcome", "impact", "reproducer", "remediation", "product"):
            self.assertIn(k, f)
        self.assertEqual(f["status"], "affected")
        self.assertIn("budget", f["impact"])
        self.assertIn("sha256", f["reproducer"])
        self.assertEqual(f["remediation"]["state"], "guard proved by replay; delivered build "
                                                    "not rebuilt")

    def test_it_says_what_it_is_not(self):
        text = json.dumps(self.h).lower()
        self.assertNotIn("complian", text)
        self.assertIn("not a csaf", text)
        self.assertIn("no statement about any standard", text)

    def test_clean_pack_has_an_empty_list_and_says_so(self):
        from pathfuzz import exports
        h = exports.handling_record(record("sensor_rm_twin"))
        self.assertEqual(h["findings"], [])
        self.assertIn("0 findings", h["summary"])


class InThePack(unittest.TestCase):
    def test_offline_pack_writes_the_three_files(self):
        from pathfuzz import accept
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "o")
            rec = record("ring_rm")
            accept.pack_from_run(os.path.join(REPO, rec["campaign"]["run"]),
                                 os.path.join(REPO, "targets", "ring_rm.json"), 5, out,
                                 repo=REPO, allow_changed=True)
            for f in ("pathfuzz.sarif", "junit.xml", "handling.json"):
                self.assertTrue(os.path.isfile(os.path.join(out, f)), f)
            with open(os.path.join(out, "record.json")) as fh:
                r2 = json.load(fh)
            self.assertEqual(sorted(r2["exports"]), ["handling", "junit", "sarif"])
            self.assertRegex(r2["exports"]["sarif"]["sha256"], "^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()

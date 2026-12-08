"""Unit tests for the acceptance pack (pure parts + offline re-evaluation; no SDK)."""

import json
import os
import re
import sys
import tempfile
import subprocess
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
RUN = os.path.join(REPO, "runs", "cov_20261126-195528Z")
TARGET = os.path.join(REPO, "targets", "sensor_rm.json")
SHA = re.compile(r"^[0-9a-f]{64}$")


def cost(median, base, n=10):
    return {"runs": n, "excess_missed_median": max(0, median - base),
            "stats": {"missed_deadlines": {"n": n, "median": median, "min": median - 1,
                                           "max": median + 2}},
            "baseline_stats": {"missed_deadlines": {"n": n, "median": base, "min": base,
                                                    "max": base + 3}}}


def clean_result(valid_costs):
    return {"meta": {"target": "twin", "execs": 300, "label": "QEMU TCG, emulated"},
            "targets": {"sensor_rm_noasan": {"sent": 300, "findings": 0}},
            "findings": [], "valid_message_costs": valid_costs}


class DecideTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import accept
        self.a = accept
        with open(os.path.join(RUN, "results.json")) as fh:
            self.planted = json.load(fh)

    def test_findings_reject(self):
        v = self.a.decide(self.planted, budget=5)
        self.assertEqual((v["verdict"], v["exit_code"]), ("REJECT", 1))
        self.assertTrue(any("2 message" in r for r in v["reasons"]))

    def test_clean_target_inside_budget_accepts(self):
        r = clean_result([{"name": "sensor_config", "rt_cost": cost(6, 5)}])
        v = self.a.decide(r, budget=5)
        self.assertEqual((v["verdict"], v["exit_code"]), ("ACCEPT", 0))

    def test_valid_message_over_budget_rejects(self):
        r = clean_result([{"name": "sensor_config", "rt_cost": cost(40, 5)}])
        v = self.a.decide(r, budget=5)
        self.assertEqual(v["verdict"], "REJECT")
        self.assertTrue(any("over the budget" in x for x in v["reasons"]))

    def test_probe_only_accept_says_only_the_probe_was_priced(self):
        r = clean_result([{"name": self.a.PROBE_ONLY, "rt_cost": cost(3, 3)}])
        v = self.a.decide(r, budget=5)
        self.assertEqual((v["verdict"], v["exit_code"]), ("ACCEPT", 0))
        self.assertIn("0 findings in 300 executed inputs; only the probe was priced",
                      v["reasons"][0])
        r = clean_result([{"name": "sensor_config", "rt_cost": cost(6, 5)}])
        self.assertIn("every priced message", self.a.decide(r, budget=5)["reasons"][0])

    def test_nothing_measured_is_not_an_accept(self):
        v = self.a.decide(clean_result([]), budget=5)
        self.assertEqual((v["verdict"], v["exit_code"]), ("INCONCLUSIVE", 2))

    def test_zero_messages_is_not_an_accept(self):
        r = clean_result([{"name": "x", "rt_cost": cost(5, 5)}])
        r["meta"]["execs"] = 0
        self.assertEqual(self.a.decide(r, budget=5)["verdict"], "INCONCLUSIVE")

    def test_proved_guard_does_not_flip_the_delivered_build(self):
        proofs = [{"finding": 1, "proved": True}, {"finding": 2, "proved": True}]
        v = self.a.decide(self.planted, budget=5, proofs=proofs)
        self.assertEqual(v["verdict"], "REJECT")
        self.assertTrue(v["guard_proved_for_all_findings"])
        self.assertTrue(any("guard" in r for r in v["reasons"]))


class PackTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import accept
        self.a = accept
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "acceptance")

    def tearDown(self):
        self.tmp.cleanup()

    def _pack(self, budget=5):
        return self.a.pack_from_run(RUN, TARGET, budget, self.out, repo=REPO, allow_changed=True)

    def test_pack_layout_and_exit_code(self):
        rec = self._pack()
        self.assertEqual(rec["exit_code"], 1)
        for name in ("record.json", "report.html", "VERDICT.txt"):
            self.assertTrue(os.path.isfile(os.path.join(self.out, name)), name)
        repros = sorted(os.listdir(os.path.join(self.out, "reproducers")))
        self.assertEqual(repros, ["repro_1.c", "repro_2.c"])   # one per distinct finding
        self.assertFalse(os.path.exists(os.path.join(self.out, "secpol")))  # not built

    def test_record_has_hashes_findings_table_and_limits(self):
        self._pack()
        with open(os.path.join(self.out, "record.json")) as fh:
            rec = json.load(fh)
        self.assertEqual(rec["schema"], "pathfuzz-acceptance/1")
        self.assertEqual(rec["verdict"], "REJECT")
        self.assertEqual(rec["budget"]["max_missed_per_message"], 5)
        self.assertEqual(rec["label"], "QEMU TCG, emulated")
        self.assertRegex(rec["target"]["header"]["sha256"], SHA)
        self.assertRegex(rec["target"]["target_json"]["sha256"], SHA)
        self.assertEqual(len(rec["findings"]), 2)
        for f in rec["findings"]:
            self.assertRegex(f["reproducer"]["sha256"], SHA)
            path = os.path.join(self.out, f["reproducer"]["file"])
            self.assertEqual(self.a.sha256_file(path), f["reproducer"]["sha256"])
        self.assertEqual(rec["findings"][1]["source"]["line"], 75)
        self.assertEqual(len(rec["bystander_table"]), 2)
        self.assertEqual(rec["bystander_table"][0]["missed_deadlines"]["min"], 1965)
        self.assertIsNone(rec["bystander_table"][0]["missed_deadlines"]["median"])
        self.assertEqual(rec["fix_proof"], [])                  # that run had no proof step
        self.assertGreaterEqual(len(rec["limits"]), 5)
        self.assertTrue(any("secpol" in x for x in rec["not_built"]))

    def test_never_says_compliant(self):
        self._pack()
        for name in ("record.json", "report.html", "VERDICT.txt"):
            with open(os.path.join(self.out, name)) as fh:
                self.assertNotIn("complian", fh.read().lower(), name)
        with self.assertRaises(ValueError):
            self.a.check_wording("This driver is compliant.")

    def test_report_shows_the_verdict(self):
        self._pack()
        with open(os.path.join(self.out, "report.html")) as fh:
            page = fh.read()
        self.assertIn("REJECT", page)
        self.assertIn("not a certificate", page)

    def test_refuses_to_overwrite_a_foreign_directory(self):
        os.makedirs(self.out)
        with open(os.path.join(self.out, "notes.txt"), "w") as fh:
            fh.write("mine")
        with self.assertRaises(FileExistsError):
            self._pack()

    def _private_target(self):
        with open(TARGET) as fh:
            spec = json.load(fh)
        spec["private_findings"] = True
        tj = os.path.join(self.tmp.name, "vendor.json")
        with open(tj, "w") as fh:
            json.dump(spec, fh)
        return tj

    def test_private_findings_give_counts_only(self):
        rec = self.a.pack_from_run(RUN, self._private_target(), 5, self.out, repo=REPO)
        self.assertEqual(rec["findings"], {"count": 2, "disclosure": "private",
                                           "owner_bundle": "acceptance.owner"})
        self.assertFalse(os.path.exists(os.path.join(self.out, "reproducers")))
        self.assertFalse([r for r in rec["bystander_table"] if r["kind"] != "valid"])
        self.assertEqual(rec["timeline"], [])
        for f in os.listdir(self.out):
            p = os.path.join(self.out, f)
            if os.path.isfile(p):
                with open(p) as fh:
                    self.assertNotIn("4353010000000000ffffff7f", fh.read(), f)

    def test_a_private_pack_writes_an_owner_bundle_and_names_it(self):
        # r4 P0-7: the supplier ticket needs the reproducers; the counts-only
        # pack says where they are
        self.a.pack_from_run(RUN, self._private_target(), 5, self.out, repo=REPO)
        bundle = self.out + ".owner"
        with open(os.path.join(self.out, "VERDICT.txt")) as fh:
            self.assertIn("Owner bundle: acceptance.owner/", fh.read())
        with open(os.path.join(bundle, "record.json")) as fh:
            owner = json.load(fh)
        self.assertEqual(owner["disclosure"]["kind"], "owner bundle")
        self.assertEqual(owner["disclosure"]["public_pack"], "acceptance")
        self.assertEqual(len(owner["findings"]), 2)
        self.assertEqual(sorted(os.listdir(os.path.join(bundle, "reproducers"))),
                         ["repro_1.c", "repro_2.c"])
        with open(os.path.join(bundle, "VERDICT.txt")) as fh:
            text = fh.read()
        self.assertTrue(text.startswith("REJECT"))
        self.assertIn("Do not publish it", text)
        # the bundle is a pack `regress` can replay: files match their hashes
        from pathfuzz import regress
        self.assertIsNone(regress.counts_only_reason(bundle, owner))
        self.assertEqual(sorted(regress.check_reproducers(bundle, owner)), ["1", "2"])

    def test_a_public_pack_writes_no_owner_bundle(self):
        self._pack()
        self.assertFalse(os.path.exists(self.out + ".owner"))

    def test_a_private_pack_without_findings_writes_no_owner_bundle(self):
        import shutil
        run = os.path.join(self.tmp.name, "run")
        os.makedirs(run)
        with open(os.path.join(RUN, "results.json")) as fh:
            res = json.load(fh)
        res["findings"] = []
        res["valid_message_costs"] = [{"name": self.a.PROBE_ONLY, "rt_cost": cost(3, 3)}]
        with open(os.path.join(run, "results.json"), "w") as fh:
            json.dump(res, fh)
        rec = self.a.pack_from_run(run, self._private_target(), 5, self.out, repo=REPO)
        self.assertEqual(rec["verdict"], "ACCEPT")
        self.assertEqual(rec["findings"], {"count": 0, "disclosure": "private"})
        self.assertFalse(os.path.exists(self.out + ".owner"))
        self.assertIn("no owner bundle was written", " ".join(rec["reasons"]))
        # r4 P1-25: when only the probe was priced, the verdict says so
        self.assertIn("only the probe was priced (no finding to price)", rec["reasons"][0])
        self.assertNotIn("every priced message", " ".join(rec["reasons"]))

    def test_cli_exit_codes(self):
        from pathfuzz.cli import main
        rc = main(["accept", "--target", TARGET, "--budget", "5", "--from-run", RUN,
                   "--allow-changed-inputs",
                   "--out", self.out])
        self.assertEqual(rc, 1)


def _shallow_clone(repo):
    """True in a --depth 1 checkout (the default on GitHub Actions): the run's
    version of the target file is not in history there, so accept refuses the
    pack and says to pass --allow-changed-inputs."""
    try:
        out = subprocess.run(["git", "-C", repo, "rev-parse", "--is-shallow-repository"],
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip() == "true"
    except (OSError, subprocess.SubprocessError):
        return False


class ContractsOnlyChangeTests(unittest.TestCase):
    """A target file that gained declared contracts after a run still matches
    that run (the README's check command must REJECT, exit 1, without a flag);
    any other change to the target file is still refused."""

    def setUp(self):
        sys.path.insert(0, os.path.join(REPO, "src"))
        from pathfuzz import accept, targetspec
        self.a = accept
        self.spec = targetspec.load_target(TARGET, REPO)
        run = os.path.join(REPO, "runs", "cov_20261127-084359Z")
        with open(os.path.join(run, "environment.json"), encoding="utf-8") as fh:
            self.env = json.load(fh)
        with open(os.path.join(run, "results.json"), encoding="utf-8") as fh:
            self.result = json.load(fh)

    @unittest.skipIf(_shallow_clone(REPO), "needs git history: a shallow clone has no earlier version of the target file")
    def test_contracts_only_change_matches(self):
        note = self.a.check_run_matches(self.result, self.env, self.spec, REPO, allow_changed=False)
        self.assertIn("only in its declared contracts", note)

    def test_other_change_still_refused(self):
        env = json.loads(json.dumps(self.env))
        env["inputs"]["target_json"]["sha256"] = "0" * 64      # a version git does not have
        with self.assertRaises(self.a.RunMismatch):
            self.a.check_run_matches(self.result, env, self.spec, REPO, allow_changed=False)

    def test_unknown_version_returns_none(self):
        self.assertIsNone(self.a.contracts_only_change(TARGET, "0" * 64, REPO))


if __name__ == "__main__":
    unittest.main(verbosity=2)

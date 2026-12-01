"""The committed acceptance packs carry what the current tool writes (judge
round 2: four packs were stale against the code)."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PACKS = ("sensor_rm", "logbuf_rm", "ring_rm", "sensor_rm_twin", "logbuf_rm_twin",
         "ring_rm_twin")
ALL_PACKS = PACKS + ("sensor_bin", "devnow")


class CommittedPacks(unittest.TestCase):
    def test_committed_packs_carry_the_note(self):
        for name in PACKS:
            with open(os.path.join(REPO, "acceptance", name, "record.json")) as fh:
                rec = json.load(fh)
            self.assertTrue("timing_note" in rec, name)
            self.assertIsNotNone(rec["timing_note"]["late_wakeups_per_run"], name)
            with open(os.path.join(REPO, "acceptance", name, "VERDICT.txt")) as fh:
                self.assertIn("woke", fh.read(), name)

    def test_every_pack_carries_the_corrected_late_wakeup_rule(self):
        # r4 P0-2: "late ticks are not counted as missed" was false about our
        # own client; every generated file of every pack has the current text
        from pathfuzz import accept
        for name in ALL_PACKS:
            d = os.path.join(REPO, "acceptance", name)
            with open(os.path.join(d, "record.json")) as fh:
                rec = json.load(fh)
            self.assertEqual(rec["timing_note"]["text"],
                             accept.timing_note_from_stats(rec)["text"], name)
            for f in ("VERDICT.txt", "report.html", "record.json", "pathfuzz.sarif",
                      "handling.json", "junit.xml"):
                with open(os.path.join(d, f)) as fh:
                    text = fh.read()
                self.assertNotIn("not counted as missed", text, f"{name}/{f}")
                self.assertNotIn("neighbour", text, f"{name}/{f}")
            for f in ("VERDICT.txt", "report.html"):
                with open(os.path.join(d, f)) as fh:
                    text = fh.read()
                self.assertIn("The wake-up delay itself is not charged", text, f"{name}/{f}")
                self.assertIn("still counts as missed if its request fails or is slow", text,
                              f"{name}/{f}")
                self.assertIn("our 1 kHz client", text, f"{name}/{f}")

    def test_the_read_only_third_party_pack_says_only_the_probe_was_priced(self):
        with open(os.path.join(REPO, "acceptance", "devnow", "VERDICT.txt")) as fh:
            text = fh.read()
        self.assertIn("0 findings in 300 executed inputs; only the probe was priced", text)
        self.assertNotIn("every priced message", text)



    def test_not_built_text_is_the_current_one(self):
        from pathfuzz import accept
        for name in PACKS:
            with open(os.path.join(REPO, "acceptance", name, "record.json")) as fh:
                rec = json.load(fh)
            self.assertEqual(rec["not_built"], accept.NOT_BUILT, name)

    def test_committed_packs_carry_them(self):
        for name in PACKS:
            for f in ("pathfuzz.sarif", "junit.xml", "handling.json"):
                self.assertTrue(os.path.isfile(os.path.join(REPO, "acceptance", name, f)),
                                f"{name}/{f}")


    def test_all_packs_share_one_tool_commit_and_one_meter(self):
        commits, dirty = set(), set()
        for name in PACKS:
            with open(os.path.join(REPO, "acceptance", name, "record.json")) as fh:
                rec = json.load(fh)
            commits.add(rec["environment"]["tool_at_run"]["commit"])
            dirty.add(rec["environment"]["tool_at_run"]["dirty"])
            for row in rec["bystander_table"]:
                self.assertTrue("blocked" in row, f"{name}: a row from the earlier meter")
            self.assertEqual(rec["campaign"]["meta"]["layout_check"]["checked_by"],
                             "qcc -c (_Static_assert)", name)
        self.assertEqual(len(commits), 1)
        self.assertEqual(dirty, {False})


# Measured on 1 Dec 2026: a binary-only run of our own stripped driver and one
# third-party open-source target. Neither is instrumented and neither has a
# header, so they carry no layout check.
PACKS_BLIND = ("sensor_bin", "devnow")


class BlindPacks(unittest.TestCase):
    def _rec(self, name):
        with open(os.path.join(REPO, "acceptance", name, "record.json")) as fh:
            return json.load(fh)

    def test_they_say_no_coverage_and_no_header(self):
        for name in PACKS_BLIND:
            meta = self._rec(name)["campaign"]["meta"]
            self.assertIn("without coverage feedback", meta["mode"], name)
            self.assertIn("no header", meta["header_read"], name)
            self.assertIsNone(meta["edges_covered"], name)

    def test_clean_tree_one_commit_current_text_and_exports(self):
        from pathfuzz import accept
        commits = set()
        for name in PACKS_BLIND:
            rec = self._rec(name)
            commits.add(rec["environment"]["tool_at_run"]["commit"])
            self.assertFalse(rec["environment"]["tool_at_run"]["dirty"], name)
            self.assertEqual(rec["not_built"], accept.NOT_BUILT, name)
            self.assertIsNotNone(rec["timing_note"]["late_wakeups_per_run"], name)
            for f in ("pathfuzz.sarif", "junit.xml", "handling.json", "VERDICT.txt"):
                self.assertTrue(os.path.isfile(os.path.join(REPO, "acceptance", name, f)),
                                f"{name}/{f}")
        self.assertEqual(len(commits), 1)

    def test_recorded_results(self):
        blind = self._rec("sensor_bin")
        self.assertEqual((blind["verdict"], blind["campaign"]["meta"]["execs"],
                          blind["campaign"]["meta"]["distinct_defects"]), ("REJECT", 300, 2))
        self.assertEqual(blind["target"]["origin"], "own")
        self.assertIsNone(blind["target"]["header"])
        third = self._rec("devnow")
        self.assertEqual((third["verdict"], third["campaign"]["meta"]["execs"],
                          third["campaign"]["meta"]["distinct_defects"]), ("ACCEPT", 300, 0))
        up = third["target"]["upstream"]
        self.assertEqual(third["target"]["licence"], "BSD-2-Clause")
        self.assertFalse(up["modified"])
        self.assertEqual(len(up["commit"]), 40)


class ThirdPartyPack(unittest.TestCase):
    def test_the_open_source_target_results_are_not_published(self):
        # Held back until the organisers answer whether BlackBerry-published
        # code counts as QNX-provided software (forum answer, 27 Nov).
        self.assertFalse(os.path.exists(os.path.join(REPO, "acceptance", "eventfd_mgr")))
        self.assertFalse(os.path.exists(os.path.join(REPO, "runs", "cov_20261127-091602Z")))

    def test_no_third_party_source_is_in_the_repository(self):
        import subprocess
        out = subprocess.run(["git", "-C", REPO, "ls-files"], capture_output=True,
                             text=True).stdout.split()
        if not out:
            self.skipTest("not a git checkout")
        self.assertFalse([f for f in out if "eventfd-mgr" in f or "shim-demo" in f])
        self.assertFalse([f for f in out if f.endswith("devnow.c") or "third_party/" in f])


if __name__ == "__main__":
    unittest.main()

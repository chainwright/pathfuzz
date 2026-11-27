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


class CommittedPacks(unittest.TestCase):
    def test_committed_packs_carry_the_note(self):
        for name in PACKS:
            with open(os.path.join(REPO, "acceptance", name, "record.json")) as fh:
                rec = json.load(fh)
            self.assertTrue("timing_note" in rec, name)
            self.assertIsNotNone(rec["timing_note"]["late_wakeups_per_run"], name)
            with open(os.path.join(REPO, "acceptance", name, "report.html")) as fh:
                self.assertIn("not counted as missed", fh.read(), name)
            with open(os.path.join(REPO, "acceptance", name, "VERDICT.txt")) as fh:
                self.assertIn("woke", fh.read(), name)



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


class ThirdPartyPack(unittest.TestCase):
    def test_the_open_source_target_is_published_with_its_provenance(self):
        with open(os.path.join(REPO, "acceptance", "eventfd_mgr", "record.json")) as fh:
            rec = json.load(fh)
        t = rec["target"]
        self.assertEqual(t["origin"], "third-party")
        self.assertEqual(t["licence"], "Apache-2.0")
        self.assertRegex(t["upstream"]["commit"], "^[0-9a-f]{40}$")
        self.assertFalse(t["upstream"]["modified"])
        self.assertEqual(rec["findings"], {"count": 0, "disclosure": "private"})
        self.assertEqual(rec["campaign"]["meta"]["execs"], 300)
        self.assertIn("without coverage feedback", rec["campaign"]["meta"]["mode"])
        self.assertFalse(rec["environment"]["tool_at_run"]["dirty"])
        self.assertTrue(rec["bystander_table"])           # the quiet row is public
        self.assertFalse(os.path.exists(os.path.join(REPO, "acceptance", "eventfd_mgr",
                                                     "reproducers")))

    def test_no_third_party_source_is_in_the_repository(self):
        import subprocess
        out = subprocess.run(["git", "-C", REPO, "ls-files"], capture_output=True,
                             text=True).stdout.split()
        if not out:
            self.skipTest("not a git checkout")
        self.assertFalse([f for f in out if "eventfd-mgr" in f or "shim-demo" in f])


if __name__ == "__main__":
    unittest.main()

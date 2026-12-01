"""The published text stays inside the organisers' forum answer of 27 Nov 2026:
no performance or functional evaluation of QNX-provided software. Measurements
of our own drivers and clients are allowed. Host only, no SDK.

These pins keep three wordings out of the public docs once removed: a cause
for our client's late wake-ups attributed to QNX's timer, a timing comparison
between QNX images, and guest observations about kernel behaviour.
"""

import glob
import os
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

PUBLIC = ["README.md", "CLAIMS.md", "JUDGES.md", "EVIDENCE.md"] + sorted(
    os.path.relpath(p, REPO) for p in glob.glob(os.path.join(REPO, "docs", "**", "*.md"), recursive=True))


def flat(path):
    with open(os.path.join(REPO, path)) as fh:
        return " ".join(fh.read().split()).lower()


class RulesTextTests(unittest.TestCase):
    def test_no_timer_tick_attribution(self):
        for p in PUBLIC:
            t = flat(p)
            self.assertNotIn("timer tick", t, p)
            self.assertNotIn("default 1 ms", t, p)

    def test_no_timing_comparison_between_images(self):
        for p in PUBLIC:
            t = flat(p)
            self.assertNotIn("bystander on three images", t, p)
            self.assertNotIn("cost of enforcement", t, p)
            self.assertNotIn("does enforcement cost", t, p)

    def test_no_kernel_behaviour_observations(self):
        for p in PUBLIC:
            t = flat(p)
            self.assertNotIn("cannot be killed", t, p)
            self.assertNotIn("not found in the pages we read", t, p)
            self.assertNotIn("not found in the documentation pages we read", t, p)

    def test_late_wakeup_range_names_its_rows(self):
        # the headline range must not be the watchdog rows' range on its own
        for p in ("README.md", "CLAIMS.md", "JUDGES.md", "EVIDENCE.md", os.path.join("docs", "DETAILS.md")):
            t = flat(p)
            self.assertIn("15 to 69 %", t, p)
            self.assertNotIn("39 to 69 % of its ticks", t, p)


    def test_late_wakeups_are_not_said_to_be_excluded_from_missed(self):
        # r4 P0-2: rt_client.c counts a late wake-up and still times that
        # tick's request, so no public text may say late ticks are not missed
        for p in PUBLIC + [os.path.join("targets", "README.md")]:
            t = flat(p)
            for gone in ("are not missed deadlines", "not counted as missed",
                         "excluded from missed"):
                if p == "EVIDENCE.md" and gone == "not counted as missed":
                    continue        # quoted there once, as the corrected sentence
                self.assertNotIn(gone, t, p)

    def test_the_priced_client_is_not_called_a_neighbour(self):
        # r4 P1-13: lane A is a client of the driver under test
        for p in ("README.md", "JUDGES.md", "CLAIMS.md", "EVIDENCE.md", "AGENTS.md"):
            if os.path.isfile(os.path.join(REPO, p)):
                self.assertNotIn("neighbour", flat(p), p)

    def test_the_third_party_wording_never_puts_the_vendor_next_to_the_author(self):
        # r4 section 6: one wording for devnow everywhere, nothing about its author
        for p in PUBLIC + [os.path.join("targets", "README.md")]:
            t = flat(p)
            self.assertNotIn("qnx engineer", t, p)
            self.assertNotIn("qnx specialist", t, p)
            self.assertNotIn("probe requests only, 3", t, p)


if __name__ == "__main__":
    unittest.main()

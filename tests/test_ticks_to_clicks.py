"""tools/ticks_to_clicks.py: one click per deadline met, a low click per late reply, silence for a failed request."""
import csv
import importlib.util
import os
import tempfile
import unittest
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
_spec = importlib.util.spec_from_file_location("ticks_to_clicks", os.path.join(REPO, "tools", "ticks_to_clicks.py"))
T2C = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T2C)

LIVE = os.path.join(REPO, "live", "accept_20261203-090635Z__sensor_rm_patch_3", "timeline", "ticks_valid_A.log")


def _log(rows):
    fd, p = tempfile.mkstemp(suffix=".log")
    with os.fdopen(fd, "w") as fh:
        fh.write("# pf-ticks v1 lane=A path=/dev/sensor period_us=1000 deadline_us=1000 ticks=%d start_ns=1\n" % len(rows))
        for r in rows:
            fh.write(" ".join(str(x) for x in r) + "\n")
    return p


class Rule(unittest.TestCase):
    def test_one_cue_per_answered_tick_none_for_failed(self):
        p = _log([(0, 1000, "o", 50, 0), (1, 2000, "l", 1500, 0), (2, 3000, "f", 0, 0), (3, 4000, "f", 0, 0), (4, 5000, "o", 40, 0)])
        try:
            _, ticks = T2C.read_ticks(p)
            cl = T2C.cues(ticks, from_ms=0.0, slow=10)
        finally:
            os.remove(p)
        self.assertEqual([(c[1], c[3]) for c in cl], [(0, "click"), (1, "late"), (4, "click")])
        self.assertEqual([c[0] for c in cl], [0.01, 0.02, 0.05])        # 1 ms of issue time = 10 ms of sound at 10x

    def test_window_and_slow(self):
        p = _log([(k, 1000 * k, "o", 30, 0) for k in range(10)])
        try:
            _, ticks = T2C.read_ticks(p)
        finally:
            os.remove(p)
        cl = T2C.cues(ticks, from_ms=3.0, to_ms=6.0, slow=1, start_s=2.0)
        self.assertEqual([c[1] for c in cl], [4, 5, 6])
        self.assertEqual([c[0] for c in cl], [2.001, 2.002, 2.003])

    def test_bad_log_refused(self):
        p = _log([(0, 1000, "x", 1, 0)])
        try:
            with self.assertRaises(ValueError):
                T2C.read_ticks(p)
        finally:
            os.remove(p)


class LiveLog(unittest.TestCase):
    """The committed live run of our fix 3 (3 Dec): the film's split frame plays this log."""

    def test_counts_match_the_log_and_the_lane_summary(self):
        head, ticks = T2C.read_ticks(LIVE)
        self.assertEqual(head["lane"], "A")
        cl = T2C.cues(ticks)
        n = {c: sum(1 for t in ticks if t[2] == c) for c in "olf"}
        self.assertEqual(n, {"o": 2876, "l": 8, "f": 116})          # timeline/lanes.json, lane A summary
        self.assertEqual(len(cl), n["o"] + n["l"])
        failed = {t[0] for t in ticks if t[2] == "f"}
        self.assertFalse(failed & {c[1] for c in cl})
        self.assertEqual([c[0] for c in cl], sorted(c[0] for c in cl))

    def test_cli_writes_csv_and_wav(self):
        d = tempfile.mkdtemp()
        out_csv, out_wav = os.path.join(d, "c.csv"), os.path.join(d, "c.wav")
        self.assertEqual(T2C.main([LIVE, "--from-ms", "1000", "--to-ms", "1200", "--csv", out_csv, "--wav", out_wav]), 0)
        with open(out_csv) as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(rows[0], ["time_s", "tick", "code", "cue"])
        _, ticks = T2C.read_ticks(LIVE)
        win = [t for t in ticks if 1000 < t[1] / 1000 <= 1200]
        self.assertEqual(len(rows) - 1, sum(1 for t in win if t[2] != "f"))
        with wave.open(out_wav) as w:
            self.assertEqual((w.getnchannels(), w.getframerate()), (1, 48000))


if __name__ == "__main__":
    unittest.main()

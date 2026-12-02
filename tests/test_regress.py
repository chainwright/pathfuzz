"""`pathfuzz regress`: the classification of stored reproducers replayed on a
new build. Host only, no SDK: the replay verdicts are given, the way a live
run records them in regress.json."""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz import regress  # noqa: E402
from pathfuzz.cli import main as cli_main  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _f(i, verdict, hexs, devctl="0x80500551", requests=None):
    return {"index": i, "verdict": verdict, "devctl": devctl, "minimised_hex": hexs,
            "minimised_bytes": len(hexs) // 2, "requests": requests,
            "reproducer": {"file": f"reproducers/repro_{i}.c", "sha256": "x"}}


OLD = {"verdict": "REJECT", "generated_utc": "t0",
       "target": {"name": "drv", "device_path": "/dev/drv"},
       "findings": [_f(1, "hang", "aa01"), _f(2, "crash", "bb02")]}
NEW_BUILD = {"driver": "drv_v2", "target_json": "targets/drv_v2.json", "sha256": "ab" * 32}
OK_CTL = {"request": "probe", "verdict": "ok"}


def _report(replays, control=OK_CTL, new_rec=None, old=OLD):
    return regress.build_report(old, replays, control, new_rec, "acceptance/drv", NEW_BUILD,
                                new_pack="acceptance/drv_v2" if new_rec is not None else None)


class Classify(unittest.TestCase):
    def test_three_statuses(self):
        self.assertEqual(regress.classify(["ok", "ok", "ok"]), regress.FIXED)
        self.assertEqual(regress.classify(["hang", "hang", "hang"]), regress.AFFECTED)
        self.assertEqual(regress.classify(["ok", "crash", "ok"]), regress.AFFECTED)
        self.assertEqual(regress.classify(None), regress.NOT_REPLAYED)
        self.assertEqual(regress.classify([]), regress.NOT_REPLAYED)
        # a harness error is not a target verdict: it is never "fixed"
        self.assertEqual(regress.classify(["ok", "error", "ok"]), regress.NOT_REPLAYED)

    def test_a_changed_outcome_is_still_affected_and_named(self):
        rep = _report({"1": ["crash"] * 3, "2": ["crash"] * 3})
        r1 = rep["findings"][0]
        self.assertEqual(r1["status"], regress.AFFECTED)
        self.assertIn("crash", r1["note"])
        self.assertNotIn("note", rep["findings"][1])

    def test_a_flaky_replay_is_counted_not_hidden(self):
        rep = _report({"1": ["ok", "hang", "ok"], "2": ["ok"] * 3})
        self.assertIn("1 of 3", rep["findings"][0]["note"])
        self.assertEqual(rep["exit_code"], 1)


class Decide(unittest.TestCase):
    def test_all_fixed_exits_0_and_says_new_was_not_looked_for(self):
        rep = _report({"1": ["ok"] * 3, "2": ["ok"] * 3})
        self.assertEqual((rep["verdict"], rep["exit_code"]), ("FIXED", 0))
        self.assertEqual(rep["counts"][regress.FIXED], 2)
        self.assertIsNone(rep["counts"][regress.NEW])
        self.assertIsNone(rep["new_findings"])
        self.assertIn("not looked for", " ".join(rep["reasons"]))

    def test_one_still_affected_exits_1(self):
        rep = _report({"1": ["hang"] * 3, "2": ["ok"] * 3})
        self.assertEqual((rep["verdict"], rep["exit_code"]), ("STILL AFFECTED", 1))
        self.assertEqual(rep["counts"][regress.AFFECTED], 1)
        self.assertEqual(rep["counts"][regress.FIXED], 1)

    def test_a_missing_replay_is_inconclusive_not_fixed(self):
        rep = _report({"1": ["ok"] * 3})
        self.assertEqual((rep["verdict"], rep["exit_code"]), ("INCONCLUSIVE", 2))
        self.assertEqual(rep["findings"][1]["status"], regress.NOT_REPLAYED)

    def test_a_dead_new_build_is_inconclusive_whatever_the_replays_say(self):
        rep = _report({"1": ["ok"] * 3, "2": ["ok"] * 3},
                      control={"request": "probe", "verdict": "hang"})
        self.assertEqual(rep["exit_code"], 2)
        self.assertIn("valid request", rep["reasons"][0])

    def test_a_counts_only_pack_cannot_be_called_fixed(self):
        old = dict(OLD, findings={"count": 2, "disclosure": "private"})
        rep = _report({}, old=old)
        self.assertEqual(rep["stored"]["findings"], 2)
        self.assertEqual(rep["exit_code"], 2)

    def test_a_pack_with_no_finding_is_fixed_trivially_and_says_so(self):
        rep = _report({}, old=dict(OLD, findings=[]))
        self.assertEqual(rep["exit_code"], 0)
        self.assertIn("no stored finding", rep["reasons"][0])


class NewFindings(unittest.TestCase):
    def test_a_finding_of_the_new_pack_that_is_not_stored_is_new(self):
        new_rec = {"findings": [_f(1, "hang", "AA01"),          # the same message, other case
                                _f(2, "crash", "cc03")]}        # not a stored one
        rep = _report({"1": ["ok"] * 3, "2": ["ok"] * 3}, new_rec=new_rec)
        self.assertEqual(len(rep["new_findings"]), 1)
        self.assertEqual(rep["new_findings"][0]["index_in_new_pack"], 2)
        self.assertEqual((rep["verdict"], rep["exit_code"]), ("NEW FINDINGS", 1))
        self.assertEqual(rep["counts"][regress.NEW], 1)

    def test_no_new_finding_keeps_exit_0(self):
        rep = _report({"1": ["ok"] * 3, "2": ["ok"] * 3}, new_rec={"findings": []})
        self.assertEqual(rep["new_findings"], [])
        self.assertEqual(rep["exit_code"], 0)
        self.assertNotIn("not looked for", " ".join(rep["reasons"]))

    def test_sequences_are_compared_by_their_requests(self):
        a = _f(1, "hang", "", devctl=None, requests=["D 0 1 aa", "R 0 8 0"])
        b = _f(1, "hang", "", devctl=None, requests=["D 0 1 aa", "R 0 8 0"])
        c = _f(2, "hang", "", devctl=None, requests=["D 0 1 aa", "R 0 9 0"])
        self.assertEqual(regress.finding_key(a), regress.finding_key(b))
        self.assertEqual(len(regress.new_rows([a], [b, c])), 1)

    def test_a_counts_only_new_pack_is_not_compared(self):
        rep = _report({"1": ["ok"] * 3, "2": ["ok"] * 3},
                      new_rec={"findings": {"count": 1, "disclosure": "private"}})
        self.assertIsNone(rep["new_findings"])
        self.assertIn("counts only", " ".join(rep["reasons"]))


class Guards(unittest.TestCase):
    def test_another_device_is_refused(self):
        class Spec:
            device_path = "/dev/other"
        with self.assertRaises(regress.PackMismatch):
            regress.check_same_device(OLD, Spec())

    def test_a_changed_reproducer_file_is_refused(self):
        src = os.path.join(REPO, "acceptance", "sensor_rm")
        tmp = tempfile.mkdtemp()
        try:
            pack = os.path.join(tmp, "pack")
            shutil.copytree(src, pack)
            rec = regress._load_pack(pack)
            self.assertEqual(sorted(regress.check_reproducers(pack, rec)), ["1", "2"])
            with open(os.path.join(pack, "reproducers", "repro_1.c"), "a") as fh:
                fh.write("/* edited */\n")
            with self.assertRaises(regress.PackMismatch):
                regress.check_reproducers(pack, rec)
        finally:
            shutil.rmtree(tmp)


class TextAndOffline(unittest.TestCase):
    def test_text_names_each_finding_and_the_limit(self):
        txt = regress.render_text(_report({"1": ["hang"] * 3, "2": ["ok"] * 3}))
        self.assertTrue(txt.startswith("STILL AFFECTED"))
        self.assertIn("finding 1 (stored: hang, 2 bytes): STILL AFFECTED", txt)
        self.assertIn("finding 2 (stored: crash, 2 bytes): FIXED", txt)
        self.assertIn("not a proof for other inputs", txt)
        self.assertNotIn("complian", txt.lower())

    def test_a_stored_report_is_recomputed_from_its_replays(self):
        rep = _report({"1": ["ok"] * 3, "2": ["ok"] * 3})
        tampered = dict(rep, verdict="STILL AFFECTED", exit_code=1)
        again = regress.recompute(tampered)
        self.assertEqual((again["verdict"], again["exit_code"]), ("FIXED", 0))
        tmp = tempfile.mkdtemp()
        try:
            regress.write_out(rep, tmp)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli_main(["regress", "--from", os.path.join(tmp, "regress.json")])
            self.assertEqual(rc, 0)
            self.assertTrue(buf.getvalue().startswith("FIXED"))
            with open(os.path.join(tmp, "REGRESS.txt")) as fh:
                self.assertEqual(fh.read(), buf.getvalue())
        finally:
            shutil.rmtree(tmp)

    def test_cli_without_inputs_exits_2(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli_main(["regress"]), 2)


class CountsOnlyPack(unittest.TestCase):
    """r4 P0-7: a counts-only pack has nothing to replay. `regress` says so in
    one line and exits 2 before the SDK or the guest is touched."""

    def _pack(self, tmp, findings):
        pack = os.path.join(tmp, "acceptance")
        os.makedirs(pack)
        with open(os.path.join(pack, "record.json"), "w") as fh:
            json.dump(dict(OLD, findings=findings), fh)
        return pack

    def _run(self, argv):
        from unittest import mock
        err = io.StringIO()
        with mock.patch.object(regress, "run_live",
                               side_effect=AssertionError("the guest was reached")), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = cli_main(argv)
        return rc, err.getvalue()

    def test_it_stops_before_the_guest_with_one_line_and_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            pack = self._pack(tmp, {"count": 2, "disclosure": "private",
                                    "owner_bundle": "acceptance.owner"})
            rc, err = self._run(["regress", "--pack", pack, "--target",
                                 os.path.join(REPO, "targets", "sensor_rm_twin.json")])
        self.assertEqual(rc, 2)
        self.assertEqual(len(err.strip().splitlines()), 1)
        self.assertIn("counts-only pack (2 finding(s), no reproducers)", err)
        self.assertIn(os.path.join(tmp, "acceptance.owner"), err)
        self.assertIn("Nothing was built or sent", err)

    def test_an_older_counts_only_pack_without_a_bundle_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            pack = self._pack(tmp, {"count": 1, "disclosure": "private"})
            rc, err = self._run(["regress", "--pack", pack, "--target",
                                 os.path.join(REPO, "targets", "sensor_rm_twin.json")])
        self.assertEqual(rc, 2)
        self.assertIn("private_findings: false", err)

    def test_a_missing_pack_is_one_line_not_a_traceback(self):
        rc, err = self._run(["regress", "--pack", "/nonexistent/pack", "--target",
                             os.path.join(REPO, "targets", "sensor_rm_twin.json")])
        self.assertEqual(rc, 2)
        self.assertEqual(len(err.strip().splitlines()), 1)

    def test_help_says_so(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            cli_main(["regress", "--help"])
        text = " ".join(out.getvalue().split())
        self.assertIn("counts-only pack", text)
        self.assertIn("exits 2", text)
        self.assertIn(".owner", text)

    def test_the_documented_binary_only_template_keeps_its_reproducers(self):
        with open(os.path.join(REPO, "targets", "README.md")) as fh:
            doc = fh.read()
        block = doc[doc.index('"name": "amp0"'):]
        block = block[:block.index("```")]
        self.assertIn('"private_findings": false', block)
        self.assertIn("`private_findings: true`", doc)
        self.assertIn(".owner", doc)


class JsonOutput(unittest.TestCase):
    """r4 P0-8: `--json` gives a script or a coding agent one object on
    stdout; the exit code is the same as without it."""

    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli_main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_regress_json_is_one_object_with_the_same_exit_code(self):
        for name, verdict, code in (("sensor_rm__sensor_rm", "STILL AFFECTED", 1),
                                    ("sensor_rm__sensor_rm_twin", "FIXED", 0)):
            path = os.path.join(REPO, "regress", name, "regress.json")
            rc, out, err = self._run(["regress", "--from", path, "--json"])
            obj = json.loads(out)                  # nothing but JSON on stdout
            self.assertEqual((rc, obj["exit_code"], obj["verdict"]), (code, code, verdict))
            self.assertEqual(obj["command"], "regress")
            self.assertEqual([r["status"] for r in obj["findings"]],
                             [regress.AFFECTED if code else regress.FIXED] * 2)
            self.assertTrue(err.startswith(verdict))   # the text form moved to stderr

    def test_regress_json_on_a_counts_only_pack_says_why(self):
        with tempfile.TemporaryDirectory() as tmp:
            pack = os.path.join(tmp, "acceptance")
            os.makedirs(pack)
            with open(os.path.join(pack, "record.json"), "w") as fh:
                json.dump(dict(OLD, findings={"count": 2, "disclosure": "private"}), fh)
            rc, out, _ = self._run(["regress", "--pack", pack, "--json", "--target",
                                    os.path.join(REPO, "targets", "sensor_rm_twin.json")])
        obj = json.loads(out)
        self.assertEqual((rc, obj["exit_code"], obj["verdict"]), (2, 2, "INCONCLUSIVE"))
        self.assertIn("counts-only pack", obj["reasons"][0])

    def test_accept_json_is_one_object_with_the_same_exit_code(self):
        for target, run, verdict, code, n in (
                ("sensor_rm", "cov_20261127-084359Z", "REJECT", 1, 2),
                ("sensor_rm_twin", "cov_20261127-085517Z", "ACCEPT", 0, 0)):
            with tempfile.TemporaryDirectory() as tmp:
                out_dir = os.path.join(tmp, "acceptance")
                rc, out, err = self._run([
                    "accept", "--target", os.path.join(REPO, "targets", target + ".json"),
                    "--from-run", os.path.join(REPO, "runs", run), "--out", out_dir,
                    "--allow-changed-inputs", "--json"])
                obj = json.loads(out)
                self.assertTrue(os.path.isfile(obj["record"]))
            self.assertEqual((rc, obj["exit_code"], obj["verdict"]), (code, code, verdict))
            self.assertEqual((obj["command"], obj["findings"], obj["executed_inputs"]),
                             ("accept", n, 300))
            self.assertEqual(obj["budget"]["max_missed_per_message"], 5)
            self.assertIsNone(obj["owner_bundle"])
            self.assertIn(verdict, err)

    def test_accept_json_refusal_is_inconclusive_with_the_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc, out, _ = self._run([
                "accept", "--target", os.path.join(REPO, "targets", "sensor_rm_twin.json"),
                "--from-run", os.path.join(REPO, "runs", "cov_20261127-084359Z"),
                "--out", os.path.join(tmp, "acceptance"), "--json"])
        obj = json.loads(out)
        self.assertEqual((rc, obj["verdict"]), (2, "INCONCLUSIVE"))
        self.assertIn("does not match", obj["reasons"][0])


class CommittedDemo(unittest.TestCase):
    """The demo recorded on the guest: the reproducers of the planted
    `sensor_rm` pack replayed on its clean twin and on the planted build."""

    def _load(self, name):
        path = os.path.join(REPO, "regress", name, "regress.json")
        if not os.path.isfile(path):
            self.skipTest("no committed regress demo")
        with open(path) as fh:
            return json.load(fh)

    def test_fixed_twin(self):
        rep = self._load("sensor_rm__sensor_rm_twin")
        again = regress.recompute(rep)
        self.assertEqual((rep["verdict"], rep["exit_code"]), ("FIXED", 0))
        self.assertEqual((again["verdict"], again["exit_code"]), ("FIXED", 0))
        self.assertEqual(rep["control"]["verdict"], "ok")
        self.assertEqual(rep["counts"][regress.FIXED], rep["stored"]["findings"])
        self.assertFalse(rep["tool"]["dirty"])

    def test_same_planted_build(self):
        rep = self._load("sensor_rm__sensor_rm")
        self.assertEqual((rep["verdict"], rep["exit_code"]), ("STILL AFFECTED", 1))
        self.assertEqual(rep["counts"][regress.AFFECTED], rep["stored"]["findings"])
        self.assertEqual(regress.recompute(rep)["exit_code"], 1)


if __name__ == "__main__":
    unittest.main()

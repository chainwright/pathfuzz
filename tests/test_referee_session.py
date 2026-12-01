"""The agent's referee (judge round 4, P0-8): a patch proposer outside the
tool, `regress` and `accept` deciding. Host only: the recorded sessions are
re-derived from their stored replays and runs; nothing is built or sent."""

import contextlib
import glob
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = os.path.join(REPO, "examples", "agent_referee", "run_session.py")


def load_script():
    spec = importlib.util.spec_from_file_location("run_session", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Candidates(unittest.TestCase):
    def test_both_scripted_candidates_apply_to_the_delivered_source(self):
        if not shutil.which("patch"):
            self.skipTest("no patch(1) on this host")
        for k in (1, 2):
            with tempfile.TemporaryDirectory() as tmp:
                shutil.copyfile(os.path.join(REPO, "drivers", "sensor_rm", "sensor_rm.c"),
                                os.path.join(tmp, "sensor_rm.c"))
                diff = os.path.join(REPO, "examples", "agent_referee", "patches",
                                    f"patch_{k}.diff")
                subprocess.run(["patch", "-s", "-p1", "-d", tmp, "-i", diff], check=True)
                with open(os.path.join(tmp, "sensor_rm.c")) as fh:
                    self.assertIn("return EINVAL;", fh.read())

    def test_the_patched_build_keeps_the_delivered_flags(self):
        t = load_script().target_json(1, "sessions/x/round_1/sensor_rm.c")
        self.assertIn("-DPLANT_1", t["build"])              # the patch is what differs
        self.assertEqual(t["device_path"], "/dev/sensor")
        self.assertEqual(t["budget"]["max_missed_per_message"], 5)
        self.assertNotIn("private_findings", t)


class RecordedSessions(unittest.TestCase):
    def setUp(self):
        self.sessions = sorted(glob.glob(os.path.join(REPO, "sessions", "referee_*")))
        if not self.sessions:
            self.skipTest("no recorded session")

    def test_every_recorded_session_recomputes_offline(self):
        if not shutil.which("patch"):
            self.skipTest("no patch(1) on this host")
        mod = load_script()
        for s in self.sessions:
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                rc = mod.check(s)
            self.assertEqual(rc, 0, f"{s}\n{out.getvalue()}")
            self.assertIn("SESSION OK", out.getvalue())

    def test_the_scripted_session_shows_a_refusal_and_then_a_pass(self):
        scripted = []
        for s in self.sessions:
            with open(os.path.join(s, "session.json")) as fh:
                rec = json.load(fh)
            if rec["rounds"] and rec["rounds"][0]["proposer"]["kind"] == "scripted":
                scripted.append(rec)
        self.assertTrue(scripted, "no scripted session recorded")
        rec = scripted[0]
        self.assertFalse(rec["tool"]["dirty"])
        first, last = rec["rounds"][0], rec["rounds"][-1]
        self.assertEqual((first["regress"]["verdict"], first["regress"]["exit_code"],
                          first["decision"]), ("STILL AFFECTED", 1, "refused"))
        self.assertNotIn("accept", first)                  # a refused patch is not priced
        self.assertEqual((last["regress"]["verdict"], last["regress"]["exit_code"]),
                         ("FIXED", 0))
        self.assertEqual((last["accept"]["verdict"], last["accept"]["exit_code"],
                          last["accept"]["findings"]), ("ACCEPT", 0, 0))
        self.assertEqual((rec["proposed"], rec["refused"], rec["passed_round"]), (2, 1, 2))
        self.assertIn("nothing was merged", rec["outcome"])

    def test_a_model_proposed_session_records_model_prompt_and_diff(self):
        seen = 0
        for s in self.sessions:
            with open(os.path.join(s, "session.json")) as fh:
                rec = json.load(fh)
            for r in rec["rounds"]:
                if r["proposer"]["kind"] != "command":
                    continue
                seen += 1
                rdir = os.path.join(s, f"round_{r['round']}")
                with open(os.path.join(rdir, "proposer.json")) as fh:
                    p = json.load(fh)
                self.assertTrue(p.get("model"))
                self.assertFalse(str(p.get("model")).startswith("see "))  # no dangling pointer
                self.assertIn("Stored findings", p["prompt"])
                self.assertIn("do_config", p["reply"])
                # the answer was not on the page
                self.assertNotIn("PLANT_1", p["prompt"])
                self.assertNotIn("sizeof(cfg_data)", p["prompt"])
                self.assertTrue(os.path.getsize(os.path.join(rdir, "patch.diff")) > 0)
        if not seen:
            self.skipTest("no model-proposed session recorded")

    def test_the_prompt_leaves_out_the_clean_twin_checks(self):
        spec = importlib.util.spec_from_file_location(
            "llm_proposer", os.path.join(REPO, "examples", "agent_referee", "llm_proposer.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with open(os.path.join(REPO, "drivers", "sensor_rm", "sensor_rm.c")) as fh:
            src = fh.read()
        prompt = mod.build_prompt({"pack": "acceptance/sensor_rm", "earlier_rounds": []}, src)
        self.assertNotIn("PLANT_1", prompt)
        self.assertNotIn("sizeof(cfg_data)", prompt)
        self.assertIn("43530100ffffffff0404000081000000", prompt)
        a, b = mod.function_span(src)
        self.assertTrue(src[a:b].startswith("static int do_config("))
        self.assertTrue(src[a:b].rstrip().endswith("}"))

    def test_no_session_names_a_merge(self):
        for s in self.sessions:
            with open(os.path.join(s, "SESSION.md")) as fh:
                text = fh.read()
            self.assertIn("nothing was merged", text)


if __name__ == "__main__":
    unittest.main()

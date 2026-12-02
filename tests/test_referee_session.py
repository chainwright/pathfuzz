"""The agent's referee (judge round 4, P0-8; round 5, P0-4): a patch proposer
outside the tool, `regress` and `accept` deciding, and a refusal that says
why (replay, contract, budget). Host only: the recorded sessions are
re-derived from their stored replays, contract probes and runs; nothing is
built or sent."""

import codecs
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


def load_script(name="run_session"):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(REPO, "examples", "agent_referee", name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# Words that would name a model or its vendor; none may appear in a record.
# Kept ROT13-encoded so that this list does not itself put them in the tree.
NAMES = tuple(codecs.decode(w, "rot13") for w in (
    "pynhqr", "naguebcvp", "fbaarg", "bchf", "unvxh", "bcranv",
    "pungtcg", "tcg-", "trzvav", "yynzn", "zvfgeny", "pbcvybg"))


class Candidates(unittest.TestCase):
    def test_the_scripted_candidates_apply_to_the_delivered_source(self):
        if not shutil.which("patch"):
            self.skipTest("no patch(1) on this host")
        for k in (1, 2, 3, 4):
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

    def test_every_patched_build_declares_the_contracts_of_its_driver(self):
        sys.path.insert(0, os.path.join(REPO, "src"))
        from pathfuzz import contracts
        mod = load_script()
        want = {"sensor_rm": "PLANT_1", "ring_rm": "PLANT_3", "logbuf_rm": "PLANT_2"}
        for driver, macro in want.items():
            t = mod.target_json(2, f"sessions/x/round_2/{driver}.c", driver)
            self.assertIn(f"-D{macro}", t["build"])
            self.assertEqual(t["confirm_buggy"], f"{driver}_patch_2")
            self.assertTrue(t["contracts"])
            for c in t["contracts"]:
                contracts.validate(c)
            self.assertTrue(os.path.isfile(os.path.join(REPO, mod.DRIVERS[driver]["pack"],
                                                        "record.json")))
        names = [contracts.name(c) for c in mod.target_json(1, "x.c")["contracts"]]
        self.assertIn("sensor_config.zero must be 0 (reserved)", names)
        self.assertIn("sensor_config.nbytes <= 64 (sizeof data[])", names)

    def test_only_the_last_candidate_checks_everything_and_one_waits(self):
        d = os.path.join(REPO, "examples", "agent_referee", "patches")
        text = {}
        for k in (1, 2, 3, 4):
            with open(os.path.join(d, f"patch_{k}.diff")) as fh:
                text[k] = fh.read()
        self.assertNotIn("zero", text[2])                 # forgets the reserved field
        self.assertIn("cfg->zero != 0", text[3])
        self.assertIn("usleep(", text[3])                 # correct, and slow
        self.assertIn("cfg->zero != 0", text[4])
        self.assertNotIn("usleep(", text[4])


class RefusalReasons(unittest.TestCase):
    """Why a round was refused follows from its record, nothing else."""

    def setUp(self):
        self.m = load_script()

    def test_refused_by(self):
        f = self.m.refused_by
        self.assertEqual(f({"regress": {"exit_code": 1, "refusal": ["replay", "contract"]}}),
                         "replay")
        self.assertEqual(f({"regress": {"exit_code": 1, "refusal": ["contract"]}}), "contract")
        self.assertEqual(f({"regress": {"exit_code": 1}}), "replay")      # an earlier record
        self.assertEqual(f({"regress": {"exit_code": 0},
                            "accept": {"exit_code": 1, "refusal": ["deadline budget"]}}),
                         "budget")
        self.assertEqual(f({"regress": {"exit_code": 0},
                            "accept": {"exit_code": 1, "refusal": ["finding",
                                                                   "deadline budget"]}}),
                         "finding")
        self.assertEqual(f({"regress": {"exit_code": 0},
                            "accept": {"exit_code": 1, "refusal": ["contract"]}}), "contract")
        self.assertEqual(f({"regress": {"exit_code": 2}}), "other")       # nothing concluded
        self.assertEqual(f({"regress": {"exit_code": 0}, "accept": {"exit_code": 2}}), "other")

    def test_tally_counts_each_patch_once(self):
        rounds = [{"decision": "refused", "regress": {"exit_code": 1, "refusal": ["replay"]}},
                  {"decision": "refused", "refused_by": "contract"},
                  {"decision": "refused", "refused_by": "budget"},
                  {"decision": "no change proposed"},
                  {"decision": "passed"}]
        t = self.m.tally(rounds)
        self.assertEqual((t["proposed"], t["refused_by_replay"], t["refused_by_contract"],
                          t["refused_by_budget"], t["passed"], t["no_patch"]),
                         (4, 1, 1, 1, 1, 1))
        self.assertEqual(t["proposed"], t["passed"] + sum(
            t[f"refused_by_{k}"] for k in self.m.REFUSED_BY))


class RecordedSessions(unittest.TestCase):
    def setUp(self):
        self.sessions = [os.path.dirname(x) for x in sorted(
            glob.glob(os.path.join(REPO, "sessions", "*", "session.json")))]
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
                self.assertEqual(p.get("model"), "a language model, not named")
                self.assertIn("Stored findings", p["prompt"])
                # the answer was not on the page
                if r["round"] > 1 and not p.get("feedback_diff"):
                    # A flaw of ours, kept on record: until the proposer was
                    # fixed, a later round was shown the earlier patch as a
                    # diff against the repository file, whose removed lines
                    # include the clean twin's checks. Only these sessions.
                    self.assertIn(os.path.basename(s), ("referee_20261202-003205Z",
                                                        "referee_20261202-003921Z"))
                    self.assertIn("PLANT", p["prompt"])
                else:
                    self.assertNotIn("PLANT", p["prompt"])
                    self.assertNotIn("twin", p["prompt"])
                    if r["round"] == 1:      # later: the model's own patch may say it
                        self.assertNotIn("sizeof(cfg_data)", p["prompt"])
                if rec["schema"].endswith("/1"):
                    self.assertIn("do_config", p["reply"])
                else:                                   # the less leading prompt: no fault line
                    self.assertNotIn("faults at", p["prompt"])
                    self.assertNotIn(".c:", p["prompt"])
                if r.get("decision") in ("passed", "refused"):
                    self.assertTrue(os.path.getsize(os.path.join(rdir, "patch.diff")) > 0)
        if not seen:
            self.skipTest("no model-proposed session recorded")

    def test_no_record_names_a_model_or_a_vendor(self):
        for s in sorted(glob.glob(os.path.join(REPO, "sessions", "*"))):
            for root, _, files in os.walk(s):
                for f in files:
                    if not f.endswith((".json", ".md", ".txt", ".diff", ".c")):
                        continue
                    with open(os.path.join(root, f), encoding="utf-8", errors="replace") as fh:
                        low = fh.read().lower()
                    for w in NAMES:
                        self.assertNotIn(w, low, f"{os.path.join(root, f)} names {w!r}")

    def test_no_tracked_text_names_a_model_or_a_vendor(self):
        out = subprocess.run(["git", "-C", REPO, "ls-files"], capture_output=True,
                             text=True).stdout.split("\n")
        if not any(out):
            self.skipTest("not a git checkout")
        for f in out:
            if not f.endswith((".md", ".py", ".c", ".h", ".sh", ".json", ".txt", ".yml",
                               ".diff", ".html", ".xml", ".sarif", ".toml")):
                continue
            path = os.path.join(REPO, f)
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8", errors="replace") as fh:
                low = fh.read().lower()
            for w in NAMES:
                self.assertNotIn(w, low, f"{f} names {w!r}")

    def test_the_current_rule_scripted_session_shows_each_refusal_and_a_pass(self):
        mine = []
        for s in self.sessions:
            with open(os.path.join(s, "session.json")) as fh:
                rec = json.load(fh)
            if rec["schema"].endswith("/2") and rec["rounds"] and \
                    rec["rounds"][0]["proposer"]["kind"] == "scripted" and \
                    not rec.get("no_watchdog") and len(rec["rounds"]) == 4:
                mine.append(rec)
        if not mine:
            self.skipTest("no scripted session under the current rule recorded")
        rec = mine[-1]
        self.assertFalse(rec["tool"]["dirty"])
        r1, r2, r3, r4 = rec["rounds"]
        self.assertEqual((r1["regress"]["verdict"], r1["refused_by"]),
                         ("STILL AFFECTED", "replay"))
        self.assertEqual((r2["regress"]["verdict"], r2["regress"]["exit_code"],
                          r2["refused_by"]), ("CONTRACT BROKEN", 1, "contract"))
        self.assertTrue(any("sensor_config.zero must be 0 (reserved)" in x
                            for x in r2["regress"]["reasons"]))
        self.assertNotIn("accept", r2)                    # refused before it was priced
        self.assertEqual((r3["regress"]["verdict"], r3["regress"]["exit_code"]), ("FIXED", 0))
        self.assertEqual((r3["accept"]["verdict"], r3["accept"]["exit_code"],
                          r3["accept"]["refusal"], r3["accept"]["findings"],
                          r3["refused_by"]), ("REJECT", 1, ["deadline budget"], 0, "budget"))
        self.assertTrue(r3["accept"]["reasons"][0].startswith("refused: deadline budget."))
        self.assertEqual((r4["regress"]["exit_code"], r4["accept"]["verdict"],
                          r4["accept"]["exit_code"], r4["decision"]), (0, "ACCEPT", 0, "passed"))
        self.assertEqual(rec["passed_round"], 4)

    def test_the_budget_candidate_is_refused_without_the_watchdog(self):
        # P0-4: the budget refusal stands on the meter, not the watchdog. The
        # budget candidate (patch_3) was re-run as a session whose target omits
        # the watchdog; it must still be REJECT by budget.
        found = None
        for s in self.sessions:
            with open(os.path.join(s, "session.json")) as fh:
                rec = json.load(fh)
            if rec.get("no_watchdog"):
                found = (s, rec)
        if not found:
            self.skipTest("no no-watchdog budget session recorded")
        sdir, rec = found
        self.assertFalse(rec["tool"]["dirty"])
        r = rec["rounds"][-1]
        self.assertEqual((r["regress"]["verdict"], r["regress"]["exit_code"]), ("FIXED", 0))
        self.assertEqual((r["accept"]["verdict"], r["accept"]["exit_code"],
                          r["accept"]["refusal"], r["refused_by"]),
                         ("REJECT", 1, ["deadline budget"], "budget"))
        with open(os.path.join(sdir, "round_%d" % r["round"], "target.json")) as fh:
            self.assertIsNone(json.load(fh).get("watchdog"))

    def test_the_earlier_sessions_were_judged_again_and_are_untouched(self):
        rechecks = {}
        for s in sorted(glob.glob(os.path.join(REPO, "sessions", "recheck_*"))):
            with open(os.path.join(s, "session.json")) as fh:
                rec = json.load(fh)
            rechecks[rec["recheck_of"]] = rec
        if not rechecks:
            self.skipTest("no re-check recorded")
        model = rechecks.get("sessions/referee_20261201-191248Z")
        self.assertIsNotNone(model, "the model session was not re-checked")
        r = model["rounds"][0]
        self.assertEqual((r["proposer"]["kind"], r["proposer"]["earlier_decision"]),
                         ("recheck", "passed"))
        self.assertEqual((r["decision"], r["refused_by"]), ("refused", "contract"))
        self.assertTrue(any("sensor_config.zero must be 0 (reserved)" in x
                            for x in r["regress"]["reasons"]))
        with open(os.path.join(REPO, "sessions", "referee_20261201-191248Z",
                               "session.json")) as fh:
            old = json.load(fh)
        self.assertEqual((old["schema"], old["rounds"][0]["decision"], old["refused"]),
                         ("pathfuzz.referee-session/1", "passed", 0))

    def test_the_prompt_leaves_out_the_checks_and_the_fault_line(self):
        mod, rs = load_script("llm_proposer"), load_script()
        gone = {"sensor_rm": ("sizeof(cfg_data)", "cfg->zero"),
                "ring_rm": ("min_count > RING_CAPACITY", "min_count == 0"),
                "logbuf_rm": ("LOGBUF_CAPACITY - put->offset", "put->offset > LOGBUF_CAPACITY")}
        for driver, d in rs.DRIVERS.items():
            with open(os.path.join(REPO, d["source"])) as fh:
                src = fh.read()
            prompt = mod.build_prompt({"header_file": d["header"], "source_file": d["source"],
                                       "pack": d["pack"], "build_macro": d["macro"],
                                       "earlier_rounds": []}, src)
            for word in ("PLANT", "lanted", "twin", "faults at", "backtrace", ".c:",
                         "do_config`", "PF_GUARD") + gone[driver]:
                self.assertNotIn(word, prompt, f"{driver}: {word}")
            self.assertIn("must be 0", prompt)             # the header's field comments stay
            self.assertIn("Stored findings", prompt)
            with open(os.path.join(REPO, d["pack"], "record.json")) as fh:
                for f in json.load(fh)["findings"]:
                    self.assertIn(f["minimised_hex"], prompt)
            self.assertNotIn("do_config", mod.rules("B"))   # not tied to one function
            low = prompt.lower()
            for w in NAMES:
                self.assertNotIn(w, low)

    def test_arm_a_strips_the_field_comments_and_the_contract_sentence(self):
        mod = load_script("llm_proposer")
        d = {"header_file": "drivers/sensor_rm/sensor_msg.h",
             "source_file": "drivers/sensor_rm/sensor_rm.c",
             "pack": "acceptance/sensor_rm", "build_macro": "PLANT_1", "earlier_rounds": []}
        with open(os.path.join(REPO, d["source_file"])) as fh:
            src = fh.read()
        a = mod.build_prompt(d, src, "A")
        b = mod.build_prompt(d, src, "B")
        self.assertNotIn("must be 0", a)                 # no field comment in arm A
        self.assertNotIn("contracts declared", a)        # no contract/budget sentence
        self.assertNotIn("deadline budget", a)
        self.assertIn("must be 0", b)                    # arm B keeps them
        self.assertIn("contracts declared", b)
        self.assertIn("Stored findings", a)              # everything else held constant

    def test_an_earlier_patch_is_fed_back_without_the_other_builds_branch(self):
        mod = load_script("llm_proposer")
        ctx = {"source_file": "drivers/sensor_rm/sensor_rm.c", "build_macro": "PLANT_1"}
        with open(os.path.join(REPO, "examples", "agent_referee", "patches",
                               "patch_1.diff")) as fh:
            raw = fh.read()
        d = mod.feedback_diff(ctx, raw)
        self.assertIn("4096", d)                         # the patch itself is there
        for word in ("PLANT", "twin", "cfg->zero"):
            self.assertNotIn(word, d)

    def test_a_reply_is_spliced_by_function_name_into_any_driver(self):
        mod, rs = load_script("llm_proposer"), load_script()
        for driver, fn in (("sensor_rm", "do_config"), ("ring_rm", "do_read"),
                           ("logbuf_rm", "do_put")):
            with open(os.path.join(REPO, rs.DRIVERS[driver]["source"])) as fh:
                src = fh.read()
            names = [n for n, _, _ in mod.functions_in(src)]
            self.assertIn(fn, names)
            self.assertIn("main", names)
            body = (f"static int {fn}(resmgr_context_t *ctp, io_devctl_t *msg) {{\n"
                    "    (void)ctp; (void)msg;\n    return helper_x();\n}")
            helper = "static int helper_x(void) {\n    return EINVAL;\n}"
            new, changed, added = mod.splice(src, [helper, body])
            self.assertEqual((changed, added), ([fn], ["helper_x"]))
            self.assertLess(new.index("helper_x(void)"), new.index(f"static int {fn}("))
            self.assertEqual(new.count(f"static int {fn}("), 1)
            self.assertEqual([n for n, _, _ in mod.functions_in(new)].count("main"), 1)
            # a reply with no function leaves the source alone
            self.assertEqual(mod.splice(src, ["int x = 1;"]), (src, [], []))
        self.assertEqual(mod.reply_blocks("x\n```c\nA\n```\ny\n```\nB\n```\n``` C\nD\n```"),
                         ["A\n", "B\n", "D\n"])


class Scoreboard(unittest.TestCase):
    def test_sessions_md_is_what_the_records_give(self):
        sb = load_script("scoreboard")
        path = os.path.join(REPO, "SESSIONS.md")
        if not os.path.isfile(path):
            self.skipTest("no SESSIONS.md yet")
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), sb.render(sb.load()),
                             "SESSIONS.md is stale: examples/agent_referee/scoreboard.py --write")

    def test_side_tables_reuse_the_scoreboard_cells(self):
        sb = load_script("scoreboard")
        text = sb.render(sb.load())
        cells = {c.replace("`", "").replace("*", "").strip()
                 for l in text.splitlines() if l.startswith("|") for c in l.strip("|").split("|")}
        for mode in ("ab", "totals", "budget"):
            out = sb.table(text, mode)
            self.assertTrue(out.strip(), mode)
            for line in out.splitlines():
                for tok in line.split("  "):     # every value printed is a cell of the scoreboard
                    tok = tok.strip()
                    if tok and tok not in ("A", "B"):
                        self.assertIn(tok, cells, f"{mode}: {tok!r} is not a scoreboard cell")
        with self.assertRaises(ValueError):
            sb.table(text, "nope")

    def test_the_columns_add_up(self):
        sb, rs = load_script("scoreboard"), load_script()
        for s in sb.load():
            t = s["_tally"]
            self.assertEqual(t["proposed"], t["passed"] + sum(
                t[f"refused_by_{k}"] for k in rs.REFUSED_BY), s["_name"])
            if s["schema"] == rs.SCHEMA:
                self.assertEqual(s["scoreboard"], t, s["_name"])


class RecordedSessionsTail(unittest.TestCase):
    def setUp(self):
        self.sessions = sorted(glob.glob(os.path.join(REPO, "sessions", "*", "session.json")))
        self.sessions = [os.path.dirname(x) for x in self.sessions]
        if not self.sessions:
            self.skipTest("no recorded session")

    def test_no_session_names_a_merge(self):
        for s in self.sessions:
            with open(os.path.join(s, "SESSION.md")) as fh:
                text = fh.read()
            self.assertIn("nothing was merged", text)


if __name__ == "__main__":
    unittest.main()

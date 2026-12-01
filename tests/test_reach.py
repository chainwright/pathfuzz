"""Judge round 2, P0-6: every target.json key that is read is used; a
binary-only target reaches the campaign; nothing on the guest side assumes the
demo drivers; a dry run stays dry. No SDK: guest and container calls are
observed, not made."""

import contextlib
import io
import json
import os
import random
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
AMP = os.path.join(REPO, "tests", "fixtures", "targets", "amp0.json")
SENSOR = os.path.join(REPO, "targets", "sensor_rm.json")


def load(path):
    from pathfuzz.targetspec import load_target
    return load_target(path, REPO)


class TargetKeys(unittest.TestCase):
    def test_binary_only_target_loads_without_a_header(self):
        s = load(AMP)
        self.assertFalse(s.instrument)
        self.assertEqual(s.header, "")
        self.assertEqual(s.launch, "./amp_drv -v")
        self.assertEqual(s.budget.max_missed_per_message, 7)
        self.assertEqual([os.path.basename(p) for p in s.push], ["amp_drv"])

    def test_unknown_keys_are_reported_not_swallowed(self):
        s = load(AMP)
        self.assertTrue(any("colour" in w for w in s.warnings), s.warnings)
        self.assertEqual(load(SENSOR).warnings, [])

    def test_header_is_required_when_a_seed_names_fields(self):
        from pathfuzz.targetspec import load_target
        with tempfile.TemporaryDirectory() as d:
            seeds = os.path.join(d, "s.json")
            json.dump({"cfg": {"dcmd": "cfg", "values": {"a": 1}}}, open(seeds, "w"))
            t = os.path.join(d, "t.json")
            json.dump({"name": "x", "device_path": "/dev/x", "seeds": seeds,
                       "instrument": False, "launch": "./x"}, open(t, "w"))
            with self.assertRaises(ValueError) as cm:
                load_target(t, REPO)
            self.assertIn("header", str(cm.exception))

    def test_read_only_refuses_a_seed_that_writes(self):
        from pathfuzz.targetspec import load_target
        with tempfile.TemporaryDirectory() as d:
            seeds = os.path.join(d, "s.json")
            json.dump({"w": {"probe": True, "ops": ["W 0 0 00"]}}, open(seeds, "w"))
            t = os.path.join(d, "t.json")
            json.dump({"name": "x", "device_path": "/dev/x", "seeds": seeds,
                       "instrument": False, "launch": "./x", "read_only": True}, open(t, "w"))
            with self.assertRaises(ValueError) as cm:
                load_target(t, REPO)
            self.assertIn("read_only", str(cm.exception))

    def test_committed_targets_state_the_budget_the_docs_use(self):
        for n in ("sensor_rm", "sensor_rm_twin", "logbuf_rm", "logbuf_rm_twin", "ring_rm",
                  "ring_rm_twin"):
            s = load(os.path.join(REPO, "targets", n + ".json"))
            self.assertEqual(s.budget.max_missed_per_message, 5, n)
            self.assertEqual(s.warnings, [], n)


class BinaryOnlyWiring(unittest.TestCase):
    def test_config_uses_a_launcher_and_no_coverage(self):
        from pathfuzz import cov_runner
        cfg = cov_runner.CovConfig.from_spec(load(AMP))
        self.assertEqual(cfg.driver, "pf_launch_amp0")
        self.assertEqual(cfg.confirm_buggy, "pf_launch_amp0")
        self.assertEqual(cfg.confirm_twin, "")
        self.assertEqual(cfg.path, "/dev/amp0")
        self.assertFalse(cfg.instrument)
        self.assertTrue(cfg.read_only)
        self.assertIn("amp_drv", cfg.procs)
        self.assertEqual(cfg.launchers["pf_launch_amp0"], "#!/bin/sh\nexec ./amp_drv -v\n")

    def test_launch_may_name_the_device_path(self):
        from pathfuzz import cov_runner
        s = load(AMP)
        s.launch = "./amp_drv -p {device_path}"
        cfg = cov_runner.CovConfig.from_spec(s)
        self.assertIn("exec ./amp_drv -p /dev/amp0\n", cfg.launchers["pf_launch_amp0"])

    def test_source_target_is_unchanged_and_takes_its_own_path(self):
        from pathfuzz import cov_runner
        cfg = cov_runner.CovConfig.from_spec(load(SENSOR))
        self.assertEqual(cfg.driver, "sensor_rm_p1_cov")
        self.assertEqual(cfg.path, "/dev/sensor")
        self.assertTrue(cfg.instrument)
        self.assertEqual(cfg.launchers, {})
        self.assertIn("sensor_rm_p1_noasan", cfg.procs)

    def test_agent_command_carries_path_and_plain_spawn(self):
        from pathfuzz import cov_runner
        seen = {}

        class P:
            stdin = stdout = None

        with mock.patch.object(cov_runner.subprocess, "Popen",
                               lambda a, **k: seen.setdefault("a", a) and P()):
            cov_runner.GuestAgent("pf_launch_amp0", "/dev/amp0", "r8", "-", plain_spawn=True)
        cmd = seen["a"][-1]
        self.assertIn("PF_PLAIN_SPAWN=1", cmd)
        self.assertIn("./pf_agent ./pf_launch_amp0 /dev/amp0 - r8 -", cmd)

    def test_trial_commands_carry_device_path_and_process_names(self):
        from pathfuzz.target import QemuTarget
        t = QemuTarget(device_path="/dev/amp0", procs=["amp_drv", "pf_launch_amp0"])
        calls = []
        with mock.patch.object(QemuTarget, "run", lambda self, c, timeout=None: calls.append(c) or ""):
            t.single("pf_launch_amp0", "r8", None)
            t.cost("pf_launch_amp0", None, None)
            t.cost("pf_launch_amp0", None, None, sender="repro_1")
            t.lanes("pf_launch_amp0", "w", b"\x01", None)
        for c in calls:
            self.assertIn("PF_DEV=/dev/amp0", c)
            self.assertIn("PF_PROCS='amp_drv pf_launch_amp0'", c)
        self.assertIn("single pf_launch_amp0 r8 -", calls[0])
        self.assertIn("cost pf_launch_amp0 @repro_1 -", calls[2])
        self.assertIn(" w 01 3.0 1.0 - ", calls[3])          # no lane B

    def test_guest_scripts_name_no_device_and_no_demo_driver(self):
        for f in ("pf_trial.sh",):
            with open(os.path.join(REPO, "build", "guest", f)) as fh:
                body = "\n".join(l for l in fh if not l.lstrip().startswith("#"))
            import re
            self.assertIsNone(re.search(r"/dev/(?!null)", body), f)
            for word in ("sensor_rm_noasan", "logbuf_rm", "ring_rm"):
                self.assertNotIn(word, body, f)

    def test_read_only_generates_no_write(self):
        from pathfuzz.sequence import Op, Sequence, SequenceMutator
        m = SequenceMutator(rng=random.Random(3), allow_write=False)
        seq = Sequence([Op("R", 0, nbytes=8)])
        for _ in range(400):
            seq2 = m.mutate(seq)
            self.assertFalse([o for o in seq2.ops if o.kind == "W"])


class SeedsAsSequences(unittest.TestCase):
    def test_probe_forms(self):
        from pathfuzz.cov_runner import probe_of
        from pathfuzz.sequence import Op
        self.assertEqual(probe_of([Op("R", 0, nbytes=8)]), ("r8", "-"))
        self.assertEqual(probe_of([Op("W", 0, data=b"\x01\x00")]), ("w", "0100"))
        self.assertEqual(probe_of([Op("D", 0, dcmd=0x1234, data=b"\xaa")]), ("00001234", "aa"))
        with self.assertRaises(ValueError):
            probe_of([Op("O", 0), Op("C", 0)])

    def test_headerless_seeds_load(self):
        from pathfuzz.cov_runner import CovConfig, _seed_sequences_and_mutators
        cfg = CovConfig.from_spec(load(AMP))
        seeds, fmuts, probe, named = _seed_sequences_and_mutators(cfg, {}, {})
        self.assertEqual(len(seeds), 2)
        self.assertEqual(fmuts, [])
        self.assertEqual(probe, ("r8", "-"))
        self.assertEqual(named, [])


class FindingsKept(unittest.TestCase):
    def _findings(self):
        from pathfuzz.engine import Finding
        from pathfuzz.sequence import Op, Sequence
        d = Op("D", 0, dcmd=0x10, data=b"\x01\x02")
        return [Finding(Sequence([d]), "crash"), Finding(Sequence([Op("D", 0, dcmd=0x10, data=b"\x01\x02")]), "crash"),
                Finding(Sequence([Op("W", 0, offset=0, data=b"\xff" * 4)]), "hang"),
                Finding(Sequence([Op("D", 0, dcmd=0x10, data=b"\x00"), Op("R", 1, nbytes=4)]), "hang")]

    def test_non_devctl_and_multi_message_findings_are_candidates(self):
        from pathfuzz.cov_runner import distinct_candidates
        singles, seqs = distinct_candidates(self._findings(), {0x10: "cfg"})
        self.assertEqual(len(singles), 1)
        self.assertEqual(singles[0].format_name, "cfg")
        self.assertEqual(len(seqs), 2)
        self.assertEqual([o.kind for o in seqs[1].ops], ["D", "R"])

    def test_sequence_minimiser_drops_ops_and_bytes_that_do_not_matter(self):
        from pathfuzz.minimiser import minimise_sequence
        from pathfuzz.sequence import Op, Sequence
        seq = Sequence([Op("O", 0, path="/dev/x"), Op("R", 0, nbytes=4),
                        Op("W", 0, data=b"\x09\x09\x09\x09\x09\x09"), Op("C", 0),
                        Op("R", 1, nbytes=8)])

        def bad(s):      # reproduces while a write of >= 2 bytes is followed by a read on slot 1
            ks = [(o.kind, o.slot) for o in s.ops]
            w = [i for i, o in enumerate(s.ops) if o.kind == "W" and len(o.data) >= 2]
            return bool(w) and ("R", 1) in ks[w[0]:]

        out = minimise_sequence(bad, seq)
        self.assertEqual([o.kind for o in out.ops], ["W", "R"])
        self.assertEqual(len(out.ops[0].data), 2)

    def test_reproducer_takes_the_device_path_and_checks_the_driver_after(self):
        from pathfuzz.minimiser import emit_reproducer_c
        from pathfuzz.sequence import Op
        src = emit_reproducer_c([Op("D", 0, dcmd=0x40100551, data=b"\x01\x02")],
                                device_path="/dev/ring", probe=("40080552", "00000000"),
                                title="ring_rm")
        self.assertIn('"/dev/ring"', src)
        self.assertNotIn("/dev/sensor", src)
        self.assertIn("fork()", src)                       # cannot be held by the driver
        self.assertIn("after", src)
        self.assertIn("0x40100551", src)
        seq = emit_reproducer_c([Op("W", 0, data=b"\x01"), Op("R", 1, nbytes=8)],
                                device_path="/dev/eventfd", probe=("w", "01"), title="t")
        self.assertIn("'W'", seq)
        self.assertIn("'R'", seq)


class DryRunStaysDry(unittest.TestCase):
    def _run(self, argv):
        from pathfuzz import cli
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_dry_run_with_target_never_starts_a_campaign(self):
        from pathfuzz import cov_runner, target
        boom = mock.Mock(side_effect=AssertionError("live call during a dry run"))
        with mock.patch.object(cov_runner, "main", boom), \
                mock.patch.object(cov_runner, "run_campaign", boom), \
                mock.patch.object(cov_runner, "_sh", boom), \
                mock.patch.object(target.QemuTarget, "run", boom), \
                mock.patch.object(cov_runner.subprocess, "Popen", boom), \
                mock.patch.object(cov_runner.subprocess, "run", boom):
            rc, out, _ = self._run(["campaign", "--dry-run", "--target", AMP])
            rc2, out2, _ = self._run(["campaign", "--target", SENSOR, "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertEqual(rc2, 0)
        self.assertFalse(boom.called)
        for needle in ("dry run", "/dev/amp0", "pf_launch_amp0", "exec ./amp_drv -v",
                       "no coverage feedback", "read_only", "budget: 7", "colour",
                       "nothing was built, pushed or sent"):
            self.assertIn(needle, out)
        self.assertIn("sensor_rm_p1_cov", out2)
        self.assertIn("/dev/sensor", out2)
        self.assertIn("candidate messages", out2)      # a self-contained header is listed

    def test_target_without_run_or_dry_run_is_refused(self):
        # r6 P1-22: a bare `campaign --target X` must not go live.
        from pathfuzz import cov_runner
        boom = mock.Mock(side_effect=AssertionError("live call without --run"))
        with mock.patch.object(cov_runner, "main", boom):
            rc, _, err = self._run(["campaign", "--target", SENSOR])
        self.assertEqual(rc, 2)
        self.assertFalse(boom.called)
        self.assertIn("--run", err)
        self.assertIn("Nothing was started", err)

    def test_dry_run_with_run_is_refused(self):
        from pathfuzz import runner
        boom = mock.Mock(side_effect=AssertionError("live"))
        with mock.patch.object(runner, "main", boom):
            rc, _, err = self._run(["campaign", "--run"])
            self.assertEqual(rc, 2)                 # r4 P1-20: never our demo driver by default
            self.assertIn("give --target", err)
            self.assertIn("Nothing was started", err)
            rc, _, err = self._run(["campaign", "--dry-run", "--target", "/nonexistent/t.json"])
            self.assertEqual(rc, 2)
            self.assertEqual(len(err.strip().splitlines()), 1)     # one line, no traceback
            self.assertIn("target file not found", err)
            rc, _, err = self._run(["campaign", "--dry-run", "--run"])
        self.assertEqual(rc, 2)
        self.assertIn("--dry-run", err)
        self.assertFalse(boom.called)


class AcceptChecks(unittest.TestCase):
    RUN = os.path.join(REPO, "runs", "cov_20261127-060024Z")       # a ring_rm run

    def test_budget_defaults_to_target_json(self):
        from pathfuzz import cli
        args = cli.build_parser().parse_args(["accept", "--target", AMP])
        self.assertIsNone(args.budget)
        from pathfuzz import accept
        self.assertEqual(accept.resolve_budget(args.budget, load(AMP)), (7, "target.json"))
        self.assertEqual(accept.resolve_budget(3, load(AMP)), (3, "--budget"))

    def test_from_run_refuses_another_targets_run(self):
        from pathfuzz import accept
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(accept.RunMismatch) as cm:
                accept.pack_from_run(self.RUN, SENSOR, 5, os.path.join(d, "o"), repo=REPO)
            self.assertIn("ring_rm", str(cm.exception))
            self.assertIn("sensor_rm", str(cm.exception))
            self.assertFalse(os.path.exists(os.path.join(d, "o", "record.json")))

    def test_cli_exits_2_on_a_mismatch(self):
        from pathfuzz import cli
        with tempfile.TemporaryDirectory() as d:
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                rc = cli.main(["accept", "--target", SENSOR, "--budget", "5",
                               "--from-run", self.RUN, "--out", os.path.join(d, "o")])
        self.assertEqual(rc, 2)
        self.assertIn("does not match", err.getvalue())

    def test_changed_inputs_are_refused_when_the_run_recorded_them(self):
        from pathfuzz import accept
        env = {"inputs": {"header": {"file": "drivers/ring_rm/ring_msg.h", "sha256": "0" * 64}}}
        spec = load(os.path.join(REPO, "targets", "ring_rm.json"))
        with self.assertRaises(accept.RunMismatch):
            accept.check_run_matches({"meta": {"target": "ring_rm"}}, env, spec, REPO)
        # a run that recorded nothing can only be matched by name
        self.assertEqual(accept.check_run_matches({"meta": {"target": "ring_rm"}}, {}, spec, REPO),
                         "inputs at run time not recorded; matched by target name only")


class ExtractWithoutAGuard(unittest.TestCase):
    def test_script_no_longer_needs_the_guard_and_takes_include_dirs(self):
        with open(os.path.join(REPO, "build", "extract_header.sh")) as fh:
            s = fh.read()
        self.assertIn("-I", s)
        self.assertIn("PF_INCLUDE_DIRS", s)
        self.assertIn("structs_full.i", s)

    def test_prepare_passes_include_dirs(self):
        from pathfuzz import cov_runner
        self.assertIn("include_dirs", cov_runner.CovConfig.__dataclass_fields__)


if __name__ == "__main__":
    unittest.main()

"""Unit tests for harden-and-prove: guard emission and the proof verdict (no SDK).

The emitted guard is plain C, so where a host C compiler exists the test also
compiles it and runs it against the committed reproducer bytes and a valid seed.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz.extractor import extract_formats  # noqa: E402
from pathfuzz.layout import compute_layout  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HEADER = os.path.join(REPO, "drivers", "sensor_rm", "sensor_msg.h")
DCMD_CONFIG = 0x80500551
CRASH = bytes.fromhex("4353010000000000ffffff7f00000000")   # committed run, finding 2
HANG = bytes.fromhex("43530100ffffffff0404000081000000")    # committed run, finding 1
VALID = bytes.fromhex("4353010000000000" "04000000" "00000000" "01020304") + bytes(60)


# Host C compilers for the guard compile test: PF_GUARD_CC="gcc:clang" picks them
# explicitly; otherwise every one of cc / gcc / clang that is installed.
COMPILERS = [c for c in (os.environ.get("PF_GUARD_CC", "").split(":") if
                         os.environ.get("PF_GUARD_CC") else ("cc", "gcc", "clang"))
             if c and shutil.which(c)]


def layouts():
    with open(HEADER) as fh:
        src = "\n".join(ln for ln in fh.read().splitlines() if not ln.lstrip().startswith("#"))
    return {f.name: compute_layout(f) for f in extract_formats(src)}


class ViolationTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import harden
        self.h = harden
        self.lay = layouts()["sensor_config"]

    def test_over_length_message_breaks_the_length_contract(self):
        v = self.h.violations(self.lay, CRASH)
        self.assertEqual([(x["field"], x["governs"]) for x in v], [("nbytes", "data")])
        self.assertEqual(v[0]["value"], 0x7FFFFFFF)
        self.assertEqual(v[0]["governed_size"], 64)
        self.assertIn("exceeds_governed", v[0]["kinds"])
        self.assertIn("exceeds_received", v[0]["kinds"])

    def test_second_reproducer_same_field(self):
        v = self.h.violations(self.lay, HANG)
        self.assertEqual(v[0]["field"], "nbytes")
        self.assertEqual(v[0]["value"], 0x404)

    def test_valid_message_breaks_nothing(self):
        self.assertEqual(self.h.violations(self.lay, VALID), [])

    def test_length_inside_buffer_but_beyond_received_bytes(self):
        short = VALID[:16] + b"\x01\x02"          # claims 4 bytes, only 2 arrived
        v = self.h.violations(self.lay, short)
        self.assertEqual(v[0]["kinds"], ["exceeds_received"])


class EmitGuardTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import harden
        self.h = harden
        self.g = harden.emit_guard(layouts(), [
            harden.GuardInput(1, "hang", "sensor_config", DCMD_CONFIG, HANG),
            harden.GuardInput(2, "crash", "sensor_config", DCMD_CONFIG, CRASH)],
            target="sensor_rm", run="test")

    def test_guard_text(self):
        t = self.g.text
        self.assertIn("static inline int pf_guard_sensor_config(", t)
        self.assertIn("if (m->nbytes > sizeof(m->data))", t)
        self.assertIn("received - offsetof(struct sensor_config, data)", t)
        self.assertIn("case 0x80500551u:", t)
        self.assertIn("pf_guard_devctl(", t)
        self.assertIn("finding 1", t)
        self.assertIn("finding 2", t)
        self.assertEqual(self.g.covered, [1, 2])
        self.assertEqual(self.g.uncovered, [])

    def test_finding_without_a_derivable_contract_is_not_covered(self):
        g = self.h.emit_guard(layouts(), [
            self.h.GuardInput(1, "crash", "sensor_config", DCMD_CONFIG, VALID)],
            target="t", run="r")
        self.assertEqual(g.covered, [])
        self.assertEqual(g.uncovered, [1])
        self.assertIn("default:", g.text)       # still a well-formed, pass-through guard

    @unittest.skipUnless(COMPILERS, "no host C compiler")
    def test_guard_compiles_and_rejects_the_reproducers(self):
        """Compiled and run with every host compiler found (cc, gcc, clang), or
        the ones named in PF_GUARD_CC, so a GCC-only CI and a Clang-only laptop
        check the same thing."""
        prog = r'''
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
#ifndef EOK
#define EOK 0
#endif
#define PATHFUZZ_HOST_EXTRACT
#include "%s"
#include "pf_guard.h"
static int run(const char *hex_name, const unsigned char *b, size_t n) {
    unsigned char buf[256] = {0};
    for (size_t i = 0; i < n; i++) buf[i] = b[i];
    int rc = pf_guard_devctl(0x80500551u, buf, n);
    printf("%%s=%%d\n", hex_name, rc == EINVAL ? 1 : rc == EOK ? 0 : -1);
    return rc;
}
int main(void) {
    static const unsigned char crash[] = {%s};
    static const unsigned char hang[] = {%s};
    static const unsigned char valid[] = {%s};
    run("crash", crash, sizeof crash); run("hang", hang, sizeof hang);
    run("valid", valid, sizeof valid);
    return pf_guard_devctl(0x1234u, valid, sizeof valid);   /* unknown dcmd passes */
}
''' % (HEADER, *(", ".join(str(b) for b in x) for x in (CRASH, HANG, VALID)))
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "pf_guard.h"), "w") as fh:
                fh.write(self.g.text)
            with open(os.path.join(d, "t.c"), "w") as fh:
                fh.write(prog)
            for cc in COMPILERS:
                with self.subTest(compiler=cc):
                    exe = os.path.join(d, "t_" + os.path.basename(cc))
                    subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-o", exe,
                                    os.path.join(d, "t.c")], check=True, cwd=d)
                    p = subprocess.run([exe], capture_output=True, text=True)
                    self.assertEqual(p.returncode, 0)
                    self.assertEqual(p.stdout.split(), ["crash=1", "hang=1", "valid=0"])


class DriverHookTests(unittest.TestCase):
    def test_planted_driver_has_the_opt_in_hook_and_a_guarded_build(self):
        with open(os.path.join(REPO, "drivers", "sensor_rm", "sensor_rm.c")) as fh:
            src = fh.read()
        self.assertIn("#ifdef PF_GUARD_H", src)
        self.assertIn("pf_guard_devctl(", src)
        # the committed run attributes the crash to line 75: the hook must not move it
        self.assertIn("memcpy(cfg_data, cfg->data, cfg->nbytes);", src.splitlines()[74])
        with open(os.path.join(REPO, "drivers", "Makefile")) as fh:
            self.assertIn("sensor_rm_p1_guarded", fh.read())

    def test_target_json_names_the_guarded_build(self):
        from pathfuzz.targetspec import load_target
        spec = load_target(os.path.join(REPO, "targets", "sensor_rm.json"), REPO)
        self.assertEqual(spec.guard_binary, "sensor_rm_p1_guarded")
        self.assertIn("{guard_h}", spec.guard_build)


class ProofVerdictTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import harden
        self.h = harden
        self.rej = [{"verdict": "ok", "send_result": "error_reply", "send_errno": 22}] * 3
        self.seeds = [{"name": "sensor_config", "verdict": "ok", "send_result": "ok"},
                      {"name": "sensor_read", "verdict": "ok", "send_result": "ok"}]
        self.cost = {"runs": 10, "excess_missed_median": 1,
                     "stats": {"missed_deadlines": {"n": 10, "median": 5, "min": 2, "max": 9}}}

    def test_proved(self):
        p = self.h.judge_proof(2, self.rej, self.seeds, self.cost, budget=5)
        self.assertTrue(p["proved"])
        self.assertEqual(p["valid_seeds_ok"], "2/2")
        self.assertEqual(p["replay_guarded"], ["rejected (errno 22), driver answering"] * 3)

    def test_not_proved_when_the_message_is_accepted(self):
        bad = [{"verdict": "ok", "send_result": "ok", "send_errno": 0}] * 3
        p = self.h.judge_proof(2, bad, self.seeds, self.cost, budget=5)
        self.assertFalse(p["proved"])
        self.assertTrue(any("not rejected" in r for r in p["reasons"]))

    def test_not_proved_when_the_driver_still_dies(self):
        bad = [{"verdict": "crash", "send_result": "server_gone", "send_errno": 3}] * 3
        self.assertFalse(self.h.judge_proof(2, bad, self.seeds, self.cost, 5)["proved"])

    def test_not_proved_when_the_guard_breaks_valid_traffic(self):
        seeds = [dict(self.seeds[0], send_result="error_reply"), self.seeds[1]]
        p = self.h.judge_proof(2, self.rej, seeds, self.cost, budget=5)
        self.assertFalse(p["proved"])
        self.assertEqual(p["valid_seeds_ok"], "1/2")

    def test_not_proved_when_over_budget_or_unmeasured(self):
        over = dict(self.cost, excess_missed_median=9)
        self.assertFalse(self.h.judge_proof(2, self.rej, self.seeds, over, 5)["proved"])
        self.assertFalse(self.h.judge_proof(2, self.rej, self.seeds, None, 5)["proved"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

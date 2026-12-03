"""Unit tests for the second planted defect class: an offset+length window whose
bound check is done in 32 bits and wraps (drivers/logbuf_rm). Host only.

The message's own length field is honest here, so no length contract is broken;
the contract that breaks is the window "offset + nbytes <= capacity", which the
header's struct layout cannot express. target.json names it once (`contracts`),
and the guard generator checks it without overflow.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz.extractor import Role, extract_formats  # noqa: E402
from pathfuzz.layout import compute_layout  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HEADER = os.path.join(REPO, "drivers", "logbuf_rm", "logbuf_msg.h")
SOURCE = os.path.join(REPO, "drivers", "logbuf_rm", "logbuf_rm.c")
TARGET = os.path.join(REPO, "targets", "logbuf_rm.json")
TWIN = os.path.join(REPO, "targets", "logbuf_rm_twin.json")
DCMD_PUT = 0x80300561        # __DIOT(_DCMD_MISC, 0x61, struct logbuf_put), 48 bytes
CONTRACT = {"format": "logbuf_put", "kind": "window", "offset": "offset",
            "length": "nbytes", "limit": 256, "limit_name": "LOGBUF_CAPACITY"}


def put(offset, nbytes, data=b"\x01\x02\x03\x04"):
    head = bytes.fromhex("4c500100") + offset.to_bytes(4, "little") + \
        nbytes.to_bytes(4, "little") + bytes(4)
    return head + data


WRAP = put(0xFFFFFFFF, 4)          # 0xFFFFFFFF + 4 wraps to 3 in 32 bits
PAST_END = put(250, 10, bytes(10))  # no wrap, simply past the end
VALID = put(16, 4)
LAST_BYTE = put(255, 1, b"\x07")
COMPILERS = [c for c in (os.environ.get("PF_GUARD_CC", "").split(":") if
                         os.environ.get("PF_GUARD_CC") else ("cc", "gcc", "clang"))
             if c and shutil.which(c)]


def layouts():
    with open(HEADER) as fh:
        src = "\n".join(ln for ln in fh.read().splitlines() if not ln.lstrip().startswith("#"))
    return {f.name: compute_layout(f) for f in extract_formats(src)}


class HeaderTests(unittest.TestCase):
    def test_layout_and_roles(self):
        lay = layouts()["logbuf_put"]
        self.assertEqual(lay.size, 48)
        names = [f.field.name for f in lay.fields]
        self.assertEqual(names, ["type", "version", "offset", "nbytes", "zero", "data"])
        self.assertIs(lay.field("offset").field.role, Role.OFFSET)
        self.assertIs(lay.field("nbytes").field.role, Role.LENGTH)
        self.assertEqual(lay.field("offset").offset, 4)

    def test_seeds_pack_from_the_layout(self):
        lays = layouts()
        with open(os.path.join(REPO, "drivers", "logbuf_rm", "seeds.json")) as fh:
            seeds = {k: v for k, v in json.load(fh).items() if not k.startswith("_")}
        self.assertEqual(sum(1 for s in seeds.values() if s.get("probe")), 1)
        for name, s in seeds.items():
            vals = {k: (bytes.fromhex(v) if isinstance(v, str) else v)
                    for k, v in s["values"].items()}
            self.assertEqual(len(lays[name].pack(vals)), lays[name].size)


class WindowViolationTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import harden
        self.h = harden
        self.lay = layouts()["logbuf_put"]

    def test_no_length_contract_is_broken(self):
        # the defect is not the length field: the iteration-2 check finds nothing here
        self.assertEqual(self.h.violations(self.lay, WRAP), [])

    def test_wrapping_window_is_a_violation(self):
        v = self.h.window_violations(self.lay, WRAP, [CONTRACT])
        self.assertEqual(len(v), 1)
        self.assertEqual((v[0]["offset_field"], v[0]["length_field"]), ("offset", "nbytes"))
        self.assertEqual((v[0]["offset"], v[0]["length"], v[0]["limit"]), (0xFFFFFFFF, 4, 256))
        self.assertTrue(v[0]["wraps_32bit"])        # why a 32-bit sum check lets it through

    def test_past_the_end_without_wrap(self):
        v = self.h.window_violations(self.lay, PAST_END, [CONTRACT])
        self.assertEqual(len(v), 1)
        self.assertFalse(v[0]["wraps_32bit"])

    def test_valid_windows_break_nothing(self):
        for m in (VALID, LAST_BYTE, put(256, 0, b"")):
            self.assertEqual(self.h.window_violations(self.lay, m, [CONTRACT]), [])

    def test_contract_for_another_format_is_ignored(self):
        other = dict(CONTRACT, format="something_else")
        self.assertEqual(self.h.window_violations(self.lay, WRAP, [other]), [])

    def test_unknown_field_in_a_contract_is_an_error(self):
        with self.assertRaises(ValueError):
            self.h.window_violations(self.lay, WRAP, [dict(CONTRACT, offset="nope")])


class WindowGuardTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import harden
        self.h = harden
        gi = harden.GuardInput(1, "crash", "logbuf_put", DCMD_PUT, WRAP)
        self.g = harden.emit_guard(layouts(), [gi], target="logbuf_rm", run="unit",
                                   contracts=[CONTRACT], macros=harden.header_macros(HEADER))

    def test_guard_text(self):
        t = self.g.text
        self.assertEqual(self.g.covered, [1])
        self.assertIn("m->offset > LOGBUF_CAPACITY", t)
        self.assertIn("m->nbytes > LOGBUF_CAPACITY - m->offset", t)
        self.assertIn("_Static_assert(LOGBUF_CAPACITY == 256", t)
        self.assertNotIn("m->offset + m->nbytes", t)      # never the sum that can wrap
        self.assertIn(f"case 0x{DCMD_PUT:08x}u", t)
        self.assertTrue(any("window" in c for c in self.g.checks))

    def test_without_the_contract_the_finding_is_not_covered(self):
        gi = self.h.GuardInput(1, "crash", "logbuf_put", DCMD_PUT, WRAP)
        g = self.h.emit_guard(layouts(), [gi])
        self.assertEqual((g.covered, g.uncovered), ([], [1]))

    def test_week2_guard_is_unchanged_by_the_new_argument(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from test_harden import CRASH, DCMD_CONFIG, layouts as sensor_layouts
        gi = self.h.GuardInput(1, "crash", "sensor_config", DCMD_CONFIG, CRASH)
        a = self.h.emit_guard(sensor_layouts(), [gi], target="t", run="r")
        b = self.h.emit_guard(sensor_layouts(), [gi], target="t", run="r", contracts=[])
        self.assertEqual(a.text, b.text)

    @unittest.skipUnless(COMPILERS, "no host C compiler")
    def test_guard_compiles_and_rejects_the_reproducer_with_every_host_compiler(self):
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
static void run(const char *name, const unsigned char *b, size_t n) {
    unsigned char buf[256] = {0};
    for (size_t i = 0; i < n; i++) buf[i] = b[i];
    int rc = pf_guard_devctl(0x%08xu, buf, n);
    printf("%%s=%%d\n", name, rc == EINVAL ? 1 : rc == EOK ? 0 : -1);
}
int main(void) {
    static const unsigned char wrap[] = {%s};
    static const unsigned char past[] = {%s};
    static const unsigned char valid[] = {%s};
    static const unsigned char last[] = {%s};
    run("wrap", wrap, sizeof wrap); run("past", past, sizeof past);
    run("valid", valid, sizeof valid); run("last", last, sizeof last);
    return 0;
}
''' % (HEADER, DCMD_PUT, *(", ".join(str(b) for b in x)
                             for x in (WRAP, PAST_END, VALID, LAST_BYTE)))
        for cc in COMPILERS:
            with self.subTest(compiler=cc), tempfile.TemporaryDirectory() as d:
                with open(os.path.join(d, "pf_guard.h"), "w") as fh:
                    fh.write(self.g.text)
                with open(os.path.join(d, "t.c"), "w") as fh:
                    fh.write(prog)
                subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-o",
                                os.path.join(d, "t"), os.path.join(d, "t.c")],
                               check=True, cwd=d)
                p = subprocess.run([os.path.join(d, "t")], capture_output=True, text=True)
                self.assertEqual(p.stdout.split(), ["wrap=1", "past=1", "valid=0", "last=0"])


class DriverAndTargetTests(unittest.TestCase):
    def test_driver_has_the_planted_window_check_the_clean_one_and_the_hook(self):
        with open(SOURCE) as fh:
            src = fh.read()
        self.assertIn("#ifdef PLANT_2", src)
        self.assertIn("put->offset + put->nbytes", src)                   # planted: 32-bit sum
        self.assertIn("put->nbytes > LOGBUF_CAPACITY - put->offset", src)  # clean twin
        self.assertIn("#ifdef PF_GUARD_H", src)
        self.assertIn("pf_guard_devctl(", src)

    def test_makefile_builds_both_variants_and_the_guarded_one(self):
        with open(os.path.join(REPO, "drivers", "Makefile")) as fh:
            mk = fh.read()
        for name in ("logbuf_rm_noasan", "logbuf_rm_p2_noasan", "logbuf_rm_cov",
                     "logbuf_rm_p2_cov", "logbuf_rm_p2_guarded"):
            self.assertIn(name, mk)

    def test_target_files(self):
        from pathfuzz.targetspec import load_target
        spec = load_target(TARGET, REPO)
        self.assertEqual(spec.driver_instrumented, "logbuf_rm_p2_cov")
        self.assertEqual(spec.confirm_buggy, "logbuf_rm_p2_noasan")
        self.assertEqual(spec.confirm_twin, "logbuf_rm_noasan")
        self.assertEqual(spec.guard_binary, "logbuf_rm_p2_guarded")
        self.assertIn(CONTRACT, spec.contracts)
        self.assertEqual(len(spec.contracts), 5)
        self.assertIsNotNone(spec.watchdog)
        twin = load_target(TWIN, REPO)
        self.assertEqual(twin.driver_instrumented, "logbuf_rm_cov")
        self.assertEqual(twin.confirm_twin, "")

    def test_bad_contract_is_refused_at_load(self):
        from pathfuzz.targetspec import load_target
        with open(TARGET) as fh:
            d = json.load(fh)
        d["contracts"] = [{"format": "logbuf_put", "kind": "window", "offset": "offset"}]
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "t.json")
            with open(p, "w") as fh:
                json.dump(d, fh)
            with self.assertRaises(ValueError):
                load_target(p, REPO)

    def test_the_target_file_names_the_binaries_the_guest_clears(self):
        # the guest script no longer lists any driver; the target file does
        from pathfuzz.cov_runner import CovConfig
        from pathfuzz.targetspec import load_target
        cfg = CovConfig.from_spec(load_target(os.path.join(REPO, "targets", "logbuf_rm.json"), REPO))
        self.assertIn("logbuf_rm_p2_noasan", cfg.procs)
        self.assertIn("logbuf_rm_p2_guarded", cfg.procs)


if __name__ == "__main__":
    unittest.main()

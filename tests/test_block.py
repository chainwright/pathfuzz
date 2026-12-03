"""Unit tests for the third planted case: a driver that goes silent
(drivers/ring_rm). Host only.

`ring_rm` answers a read once `min_count` samples are buffered. The planted
build stores `min_count` unchecked; a value above the ring's capacity can never
be met, so the next valid read is received and never answered. No length or
window contract is broken: the contract is an upper bound on one field, which
the header cannot express. target.json names it (`contracts`, kind "max").

The second half covers the client side: a request that is already REPLY-blocked
is not released by the client's own kernel timeout (docs/REPLY_BLOCK_NOTE), so
the harness clients must stay inside their budget by construction.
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
HEADER = os.path.join(REPO, "drivers", "ring_rm", "ring_msg.h")
SOURCE = os.path.join(REPO, "drivers", "ring_rm", "ring_rm.c")
TARGET = os.path.join(REPO, "targets", "ring_rm.json")
TWIN = os.path.join(REPO, "targets", "ring_rm_twin.json")
COMMON = os.path.join(REPO, "drivers", "common")
DCMD_CONFIG = 0x80100571     # __DIOT(_DCMD_MISC, 0x71, struct ring_config), 16 bytes
CONTRACT = {"format": "ring_config", "kind": "max", "field": "min_count",
            "limit": 16, "limit_name": "RING_CAPACITY"}


def config(min_count):
    return bytes.fromhex("43520100") + min_count.to_bytes(4, "little") + bytes(8)


OVER = config(17)
HUGE = config(0xFFFFFFFF)
VALID = config(4)
FULL = config(16)
COMPILERS = [c for c in (os.environ.get("PF_GUARD_CC", "").split(":") if
                         os.environ.get("PF_GUARD_CC") else ("cc", "gcc", "clang"))
             if c and shutil.which(c)]


def layouts():
    with open(HEADER) as fh:
        src = "\n".join(ln for ln in fh.read().splitlines() if not ln.lstrip().startswith("#"))
    return {f.name: compute_layout(f) for f in extract_formats(src)}


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class HeaderTests(unittest.TestCase):
    def test_layout_and_roles(self):
        lay = layouts()["ring_config"]
        self.assertEqual(lay.size, 16)
        self.assertEqual([f.field.name for f in lay.fields],
                         ["type", "version", "min_count", "zero", "flags"])
        self.assertIs(lay.field("min_count").field.role, Role.COUNT)
        self.assertEqual(lay.field("min_count").offset, 4)

    def test_seeds_pack_from_the_layout(self):
        lays = layouts()
        seeds = {k: v for k, v in json.loads(read(os.path.join(
            REPO, "drivers", "ring_rm", "seeds.json"))).items() if not k.startswith("_")}
        self.assertEqual(sum(1 for s in seeds.values() if s.get("probe")), 1)
        for name, s in seeds.items():
            vals = {k: (bytes.fromhex(v) if isinstance(v, str) else v)
                    for k, v in s["values"].items()}
            self.assertEqual(len(lays[name].pack(vals)), lays[name].size)
        self.assertEqual(lays["ring_config"].pack(seeds["ring_config"]["values"]), VALID)


class BoundViolationTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import harden
        self.h = harden
        self.lay = layouts()["ring_config"]

    def test_no_length_or_window_contract_is_broken(self):
        self.assertEqual(self.h.violations(self.lay, HUGE), [])
        self.assertEqual(self.h.window_violations(self.lay, HUGE, [CONTRACT]), [])

    def test_value_over_the_limit_is_a_violation(self):
        for m, value in ((OVER, 17), (HUGE, 0xFFFFFFFF)):
            v = self.h.bound_violations(self.lay, m, [CONTRACT])
            self.assertEqual(len(v), 1)
            self.assertEqual((v[0]["field"], v[0]["value"], v[0]["limit"],
                              v[0]["limit_name"]), ("min_count", value, 16, "RING_CAPACITY"))

    def test_values_inside_the_limit_break_nothing(self):
        for m in (VALID, FULL, config(0)):
            self.assertEqual(self.h.bound_violations(self.lay, m, [CONTRACT]), [])

    def test_field_that_did_not_arrive_is_not_judged(self):
        self.assertEqual(self.h.bound_violations(self.lay, OVER[:6], [CONTRACT]), [])

    def test_other_format_and_other_kind_are_ignored(self):
        self.assertEqual(self.h.bound_violations(
            self.lay, OVER, [dict(CONTRACT, format="something_else")]), [])
        window = {"format": "ring_config", "kind": "window", "offset": "zero",
                  "length": "flags", "limit": 4}
        self.assertEqual(self.h.bound_violations(self.lay, OVER, [window]), [])

    def test_unknown_field_in_a_contract_is_an_error(self):
        with self.assertRaises(ValueError):
            self.h.bound_violations(self.lay, OVER, [dict(CONTRACT, field="nope")])


class BoundGuardTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import harden
        self.h = harden
        gi = harden.GuardInput(1, "hang", "ring_config", DCMD_CONFIG, OVER)
        self.g = harden.emit_guard(layouts(), [gi], target="ring_rm", run="unit",
                                   contracts=[CONTRACT], macros=harden.header_macros(HEADER))

    def test_guard_text(self):
        t = self.g.text
        self.assertEqual((self.g.covered, self.g.uncovered), ([1], []))
        self.assertIn("m->min_count > RING_CAPACITY", t)
        self.assertIn("_Static_assert(RING_CAPACITY == 16", t)
        self.assertIn(f"case 0x{DCMD_CONFIG:08x}u", t)
        self.assertIn("finding 1 (hang): min_count = 17", t)
        self.assertTrue(any("min_count <= RING_CAPACITY" in c for c in self.g.checks))

    def test_without_the_contract_the_finding_is_not_covered(self):
        gi = self.h.GuardInput(1, "hang", "ring_config", DCMD_CONFIG, OVER)
        g = self.h.emit_guard(layouts(), [gi])
        self.assertEqual((g.covered, g.uncovered), ([], [1]))

    def test_earlier_guards_are_unchanged(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import test_window as tw
        gi = self.h.GuardInput(1, "crash", "logbuf_put", tw.DCMD_PUT, tw.WRAP)
        g = self.h.emit_guard(tw.layouts(), [gi], target="logbuf_rm", run="unit",
                              contracts=[tw.CONTRACT], macros=self.h.header_macros(tw.HEADER))
        self.assertNotIn("min_count", g.text)
        self.assertIn("m->nbytes > LOGBUF_CAPACITY - m->offset", g.text)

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
    unsigned char buf[64] = {0};
    for (size_t i = 0; i < n; i++) buf[i] = b[i];
    int rc = pf_guard_devctl(0x%08xu, buf, n);
    printf("%%s=%%d\n", name, rc == EINVAL ? 1 : rc == EOK ? 0 : -1);
}
int main(void) {
    static const unsigned char over[] = {%s};
    static const unsigned char huge[] = {%s};
    static const unsigned char valid[] = {%s};
    static const unsigned char full[] = {%s};
    run("over", over, sizeof over); run("huge", huge, sizeof huge);
    run("valid", valid, sizeof valid); run("full", full, sizeof full);
    run("short", over, 6);
    return 0;
}
''' % (HEADER, DCMD_CONFIG, *(", ".join(str(b) for b in x)
                                for x in (OVER, HUGE, VALID, FULL)))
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
                self.assertEqual(p.stdout.split(),
                                 ["over=1", "huge=1", "valid=0", "full=0", "short=1"])


class DriverAndTargetTests(unittest.TestCase):
    def test_driver_has_the_planted_path_the_clean_check_and_the_hook(self):
        src = read(SOURCE)
        self.assertIn("#ifdef PLANT_3", src)
        self.assertIn("cfg->min_count > RING_CAPACITY", src)      # clean twin's check
        self.assertIn("pthread_cond_wait(", src)                  # the wait both builds have
        self.assertIn("#ifdef PF_GUARD_H", src)
        self.assertIn("pf_guard_devctl(", src)

    def test_makefile_builds_both_variants_and_the_guarded_one(self):
        mk = read(os.path.join(REPO, "drivers", "Makefile"))
        for name in ("ring_rm_noasan", "ring_rm_p3_noasan", "ring_rm_cov",
                     "ring_rm_p3_cov", "ring_rm_p3_guarded"):
            self.assertIn(name, mk)

    def test_target_files(self):
        from pathfuzz.targetspec import load_target
        spec = load_target(TARGET, REPO)
        self.assertEqual(spec.driver_instrumented, "ring_rm_p3_cov")
        self.assertEqual(spec.confirm_buggy, "ring_rm_p3_noasan")
        self.assertEqual(spec.confirm_twin, "ring_rm_noasan")
        self.assertEqual(spec.guard_binary, "ring_rm_p3_guarded")
        self.assertIn(CONTRACT, spec.contracts)
        self.assertEqual(len(spec.contracts), 5)
        self.assertIsNotNone(spec.watchdog)
        self.assertEqual(spec.budget.max_missed_per_message, 5)
        twin = load_target(TWIN, REPO)
        self.assertEqual(twin.driver_instrumented, "ring_rm_cov")
        self.assertEqual(twin.confirm_twin, "")

    def test_bad_max_contract_is_refused_at_load(self):
        from pathfuzz.targetspec import load_target
        d = json.loads(read(TARGET))
        for bad in ({"format": "ring_config", "kind": "max", "field": "min_count"},
                    {"format": "ring_config", "kind": "max", "limit": 16},
                    {"format": "ring_config", "kind": "atmost", "field": "min_count",
                     "limit": 16}):
            d["contracts"] = [bad]
            with tempfile.TemporaryDirectory() as td:
                p = os.path.join(td, "t.json")
                with open(p, "w") as fh:
                    json.dump(d, fh)
                with self.assertRaises(ValueError):
                    load_target(p, REPO)

    def test_the_target_file_names_the_binaries_the_guest_clears(self):
        from pathfuzz.cov_runner import CovConfig
        from pathfuzz.targetspec import load_target
        cfg = CovConfig.from_spec(load_target(os.path.join(REPO, "targets", "ring_rm.json"), REPO))
        self.assertIn("ring_rm_p3_noasan", cfg.procs)
        self.assertEqual(cfg.path, "/dev/ring")


class ClientTests(unittest.TestCase):
    """The harness clients must not depend on the kernel timeout to come back."""

    def test_rt_client_runs_the_loop_in_a_child_and_reports_from_the_parent(self):
        src = read(os.path.join(COMMON, "rt_client.c"))
        self.assertIn("fork()", src)
        self.assertIn("MAP_SHARED | MAP_ANON", src)
        self.assertIn('\\"blocked_at_end\\":%s', src)
        self.assertIn('\\"blocked_ticks\\":%llu', src)
        self.assertIn("_NTO_CHF_UNBLOCK", src)            # the reason is written down
        main = src[src.index("int main("):]
        parent = main[main.index("/* Parent:"):]
        for call in ("open(", "devctl(", "close("):       # the parent holds no connection
            self.assertNotIn(call, parent.replace("fopen(", "").replace("fclose(", ""))

    def test_pf_send_reports_a_blocked_request_instead_of_waiting(self):
        src = read(os.path.join(COMMON, "pf_send.c"))
        self.assertIn("fork()", src)
        self.assertIn('\\"blocked\\":true', src)
        parent = src[src.index("uint64_t t_start"):]
        for call in ("open(", "devctl(", "close("):
            self.assertNotIn(call, parent)

    def test_agent_kills_a_driver_that_holds_a_call(self):
        src = read(os.path.join(COMMON, "pf_agent.c"))
        self.assertIn("stuck_watch", src)
        self.assertIn("call_begin();", src)
        body = src[src.index("static void run_op("):]
        # no call into the driver outside the watched helpers
        self.assertNotIn(" open(g_path", body)
        self.assertNotIn("close(fd);", body.replace("dev_close(fd);", ""))

    def test_note_records_the_sources_and_makes_no_claim_beyond_them(self):
        doc = read(os.path.join(REPO, "docs", "SILENT_DRIVER_2026-11-27.md"))
        for url in ("lib_ref/topic/t/timertimeout.html", "lib_ref/topic/c/channelcreate.html",
                    "lib_ref/topic/c/connectdetach.html",
                    "resmgr/topic/signals_HANDLING_UNBLOCKING.html",
                    "getting_started/topic/s1_msg_ntochfunblock.html"):
            self.assertIn(url, doc)
        self.assertIn("_NTO_CHF_UNBLOCK", doc)
        # Forum answer of 27 Nov 2026: the note is about our harness, not an
        # evaluation of QNX; no guest observations beyond the quoted pages.
        self.assertIn("make no statement about QNX beyond the pages quoted", " ".join(doc.split()))
        self.assertNotIn("## What we measured", doc)
        self.assertNotIn("cannot be killed", doc)


class SelfCheckTests(unittest.TestCase):
    def test_script_builds_the_week3_client_from_history_and_decides_each_fact(self):
        sh = read(os.path.join(REPO, "build", "silent_selfcheck.sh"))
        self.assertIn("git", sh)
        self.assertIn("c2c37a1:drivers/common/rt_client.c", sh)
        self.assertGreaterEqual(sh.count("verdict("), 9)
        guest = read(os.path.join(REPO, "build", "guest", "pf_silentcheck.sh"))
        self.assertIn("rt_client_w3", guest)
        self.assertIn("pf_watchdog", guest)

    def test_recorded_run_passes_every_check(self):
        doc = read(os.path.join(REPO, "docs", "SILENT_DRIVER_2026-11-27.md"))
        lines = [ln for ln in doc.splitlines() if ln.startswith(("PASS ", "FAIL "))]
        self.assertGreaterEqual(len(lines), 9)
        self.assertEqual([ln for ln in lines if ln.startswith("FAIL ")], [])
        self.assertIn("silent_selfcheck: all checks passed", doc)

    def test_meter_comparison_is_recorded_with_both_meters_and_both_conditions(self):
        self.assertIn("c2c37a1:drivers/common/rt_client.c",
                      read(os.path.join(REPO, "build", "meter_ab.sh")))
        doc = read(os.path.join(REPO, "docs", "SILENT_DRIVER_2026-11-27.md"))
        for cond in ("quiet", "stops"):
            for meter in ("iteration-3 meter", "current meter"):
                self.assertRegex(doc, r"(?m)^%s +%s +runs 10 " % (cond, meter))


class CommittedPackTests(unittest.TestCase):
    def rec(self, name):
        with open(os.path.join(REPO, "acceptance", name, "record.json")) as fh:
            return json.load(fh)

    def test_planted_build_is_rejected_with_one_silent_finding(self):
        r = self.rec("ring_rm")
        self.assertEqual((r["verdict"], r["exit_code"]), ("REJECT", 1))
        self.assertFalse(r["tool"]["dirty"])
        self.assertEqual([f["verdict"] for f in r["findings"]], ["hang"])
        f = r["findings"][0]
        self.assertEqual(f["replay_on_target"], ["hang"] * 3)
        self.assertEqual(f["replay_on_clean_twin"], ["ok"] * 3)
        rows = {x["message"]: x for x in r["bystander_table"]}
        wd, ref = rows["finding 1 (hang)"], rows["finding 1 (hang), no watchdog"]
        self.assertEqual(wd["runs"], 10)
        self.assertEqual(wd["recovery"]["runs_restarted"], 10)
        self.assertEqual(wd["blocked"]["runs_with_blocked_request"], 10)
        self.assertEqual(wd["blocked"]["blocked_at_end_runs"], 0)
        self.assertEqual(ref["blocked"]["blocked_at_end_runs"], 10)
        self.assertEqual(ref["outage_open_at_end_runs"], 10)
        self.assertTrue(r["fix_proof"][0]["proved"])
        self.assertIn("did not answer it", " ".join(r["limits"]))

    def test_message_in_the_pack_breaks_the_named_limit(self):
        from pathfuzz import harden
        f = self.rec("ring_rm")["findings"][0]
        v = harden.bound_violations(layouts()["ring_config"], bytes.fromhex(f["minimised_hex"]),
                                    [CONTRACT])
        self.assertEqual(len(v), 1)
        self.assertGreater(v[0]["value"], 16)

    def test_clean_twin_is_accepted_with_no_finding(self):
        r = self.rec("ring_rm_twin")
        self.assertEqual((r["verdict"], r["exit_code"]), ("ACCEPT", 0))
        self.assertEqual(r["findings"], [])
        self.assertEqual(r["campaign"]["meta"]["raw_findings"], 0)


class CostSummaryTests(unittest.TestCase):
    def rt(self, missed, blocked_ticks=None, at_end=None):
        d = {"missed_deadlines": missed, "failed": missed, "max_block_us": 100,
             "max_outage_ms": 1.0, "late_wakeups": 0, "outage_open_at_end": bool(at_end)}
        if blocked_ticks is not None:
            d.update(blocked_ticks=blocked_ticks, blocked_at_end=bool(at_end))
        return {"rt_client": d}

    def test_blocked_requests_are_summarised(self):
        from pathfuzz import report
        s = report.rt_cost_summary([self.rt(108, 98), self.rt(104, 95), self.rt(1970, 1968, True)],
                                   [self.rt(4, 0), self.rt(2, 0), self.rt(3, 0)])
        self.assertEqual(s["blocked"]["blocked_at_end_runs"], 1)
        self.assertEqual(s["blocked"]["runs_with_blocked_request"], 3)
        self.assertEqual(s["blocked"]["ticks"]["median"], 98)

    def test_runs_of_the_earlier_client_get_no_blocked_entry(self):
        from pathfuzz import report
        s = report.rt_cost_summary([self.rt(15), self.rt(12)], [self.rt(4), self.rt(2)])
        self.assertNotIn("blocked", s)

    def test_committed_week3_records_are_unchanged_by_the_new_field(self):
        with open(os.path.join(REPO, "acceptance", "sensor_rm", "record.json")) as fh:
            rec = json.load(fh)
        self.assertTrue(all("blocked" not in (r.get("rt_cost") or {})
                            for r in rec.get("findings", [])))


class AcceptTests(unittest.TestCase):
    def result(self, blocked):
        c = {"runs": 3, "stats": {"missed_deadlines": {"n": 3, "median": 108, "min": 104, "max": 110}},
             "baseline_stats": {"missed_deadlines": {"n": 3, "median": 3, "min": 2, "max": 4}},
             "excess_missed_median": 105}
        if blocked:
            c["blocked"] = {"ticks": {"n": 3, "median": 98, "min": 95, "max": 100},
                            "runs_with_blocked_request": 3, "blocked_at_end_runs": 0}
        return {"findings": [{"verdict": "hang", "rt_cost": c}]}

    def test_row_carries_the_blocked_summary_only_when_measured(self):
        from pathfuzz import accept
        self.assertEqual(accept.bystander_rows(self.result(True), 5)[0]["blocked"]
                         ["runs_with_blocked_request"], 3)
        self.assertNotIn("blocked", accept.bystander_rows(self.result(False), 5)[0])

    def test_limits_explain_how_a_blocked_request_is_counted(self):
        from pathfuzz import accept
        with_b = " ".join(accept.limits_for({}, self.result(True)))
        self.assertIn("did not answer it", with_b)
        self.assertIn("every period", with_b)
        without = accept.limits_for({}, self.result(False))
        self.assertEqual(without, accept.limits_for({}))
        self.assertNotIn("did not answer it", " ".join(without))


if __name__ == "__main__":
    unittest.main()

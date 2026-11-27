"""Unit tests for hang recovery: the watchdog event log, the recovery summary,
and how the supervisor shows up in the cost table, the timeline and the pack.
Host only; the on-target supervisor (drivers/common/pf_watchdog.c) is tested live."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
T0 = 9_000_000_000            # CLOCK_MONOTONIC ns of the first event
MS = 1_000_000

HANG_LOG = "\n".join([
    "# pf-wdog v1 path=/dev/pf_sensor period_ms=10 deadline_ms=20 max_miss=3",
    f"{T0} spawn pid=101",
    f"{T0 + 30 * MS} up",
    f"{T0 + 1012 * MS} miss n=1 rc=22",
    f"{T0 + 1022 * MS} miss n=2 rc=22",
    f"{T0 + 1032 * MS} miss n=3 rc=22",
    f"{T0 + 1032 * MS + 1000} hang_detected misses=3",
    f"{T0 + 1032 * MS + 2000} kill pid=101",
    f"{T0 + 1034 * MS} exit pid=101 status=137 cause=watchdog",
    f"{T0 + 1034 * MS + 5000} spawn pid=102",
    f"{T0 + 1050 * MS} up",
]) + "\n"

CRASH_LOG = "\n".join([
    "# pf-wdog v1 path=/dev/pf_sensor period_ms=10 deadline_ms=20 max_miss=3",
    f"{T0} spawn pid=201",
    f"{T0 + 25 * MS} up",
    f"{T0 + 1003 * MS} exit pid=201 status=139 cause=exit",
    f"{T0 + 1003 * MS + 9000} spawn pid=202",
    f"{T0 + 1019 * MS} up",
]) + "\n"

QUIET_LOG = "\n".join([
    "# pf-wdog v1 path=/dev/pf_sensor period_ms=10 deadline_ms=20 max_miss=3",
    f"{T0} spawn pid=301",
    f"{T0 + 25 * MS} up",
    f"{T0 + 700 * MS} miss n=1 rc=260",
]) + "\n"

EVENT = T0 + 1000 * MS        # the message was sent 1000 ms after the first spawn


class EventLogTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import watchdog
        self.w = watchdog

    def test_parse_header_and_events(self):
        p = self.w.parse_events(HANG_LOG)
        self.assertEqual(p["config"], {"path": "/dev/pf_sensor", "period_ms": 10,
                                       "deadline_ms": 20, "max_miss": 3})
        self.assertEqual([e["event"] for e in p["events"]][:3], ["spawn", "up", "miss"])
        self.assertEqual(p["events"][2]["kv"], {"n": "1", "rc": "22"})
        self.assertEqual(p["events"][0]["t_ns"], T0)

    def test_rejects_other_text(self):
        with self.assertRaises(ValueError):
            self.w.parse_events("hello\n")

    def test_compact_form_round_trips(self):
        # pf_trial.sh prints the log on one WDOG= line, events separated by '|'
        compact = HANG_LOG.strip().replace("\n", "|")
        self.assertEqual(self.w.parse_events(compact), self.w.parse_events(HANG_LOG))

    def test_c_emitter_and_parser_agree_on_the_format_tag(self):
        with open(os.path.join(REPO, "drivers", "common", "pf_watchdog.c")) as fh:
            src = fh.read()
        self.assertIn("# pf-wdog v1 path=%s", src)
        for word in ("hang_detected", "cause=watchdog", "cause=exit", "spawn pid=", " up"):
            self.assertIn(word, src)

    def test_hang_recovery_is_measured_from_the_message(self):
        s = self.w.recovery_summary(self.w.parse_events(HANG_LOG), EVENT)
        self.assertEqual(s["restarts"], 1)
        self.assertEqual(s["cause"], "watchdog")
        self.assertAlmostEqual(s["detect_ms"], 32.0, places=1)     # message -> hang_detected
        self.assertAlmostEqual(s["restore_ms"], 50.0, places=1)    # message -> answering again
        self.assertAlmostEqual(s["restart_ms"], 18.0, places=1)    # kill -> answering again
        self.assertEqual(s["misses_before_kill"], 3)
        self.assertEqual(s["miss_rc"], [22])

    def test_blocked_heartbeat_call_is_reported_as_such(self):
        log = HANG_LOG.replace("\n".join(HANG_LOG.split("\n")[3:6]) + "\n", "").replace(
            "hang_detected misses=3", "hang_detected misses=0 blocked=1")
        s = self.w.recovery_summary(self.w.parse_events(log), EVENT)
        self.assertEqual((s["cause"], s["blocked_call"], s["misses_before_kill"]),
                         ("watchdog", True, None))
        self.assertEqual(s["miss_rc"], [])
        self.assertIn("did not return", self.w.describe(s))

    def test_exit_recovery_has_no_detection_phase(self):
        s = self.w.recovery_summary(self.w.parse_events(CRASH_LOG), EVENT)
        self.assertEqual((s["restarts"], s["cause"]), (1, "exit"))
        self.assertIsNone(s["detect_ms"])
        self.assertAlmostEqual(s["restore_ms"], 19.0, places=1)
        self.assertEqual(s["exit_status"], [139])

    def test_quiet_run_has_no_restart(self):
        s = self.w.recovery_summary(self.w.parse_events(QUIET_LOG), EVENT)
        self.assertEqual(s["restarts"], 0)
        self.assertIsNone(s["restore_ms"])
        self.assertEqual(s["stray_misses"], 1)       # one late heartbeat, no kill

    def test_restart_before_the_message_is_a_false_alarm(self):
        s = self.w.recovery_summary(self.w.parse_events(HANG_LOG), T0 + 2000 * MS)
        self.assertEqual(s["restarts"], 0)
        self.assertEqual(s["restarts_before_message"], 1)

    def test_still_down_at_end_is_not_called_restored(self):
        cut = "\n".join(HANG_LOG.strip().split("\n")[:-1]) + "\n"      # no final 'up'
        s = self.w.recovery_summary(self.w.parse_events(cut), EVENT)
        self.assertEqual(s["restarts"], 1)
        self.assertIsNone(s["restore_ms"])


class SpecAndTransportTests(unittest.TestCase):
    def test_target_json_watchdog_block(self):
        from pathfuzz.targetspec import load_target
        spec = load_target(os.path.join(REPO, "targets", "sensor_rm.json"), REPO)
        self.assertEqual((spec.watchdog.period_ms, spec.watchdog.deadline_ms,
                          spec.watchdog.max_miss), (10, 20, 3))
        self.assertEqual(spec.watchdog.arg(), "10:20:3")

    def test_watchdog_is_optional(self):
        from pathfuzz.targetspec import load_target
        d = {"name": "x", "header": "h.h", "device_path": "/dev/x", "seeds": "s.json",
             "driver_instrumented": "x_cov"}
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "t.json")
            with open(p, "w") as fh:
                json.dump(d, fh)
            self.assertIsNone(load_target(p, REPO).watchdog)

    def test_bad_watchdog_values_are_refused(self):
        from pathfuzz.targetspec import load_target
        d = {"name": "x", "header": "h.h", "device_path": "/dev/x", "seeds": "s.json",
             "driver_instrumented": "x_cov",
             "watchdog": {"period_ms": 0, "deadline_ms": 20, "max_miss": 3}}
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "t.json")
            with open(p, "w") as fh:
                json.dump(d, fh)
            with self.assertRaises(ValueError):
                load_target(p, REPO)

    def _target(self, out, watchdog):
        from pathfuzz.target import QemuTarget
        cmds = []
        t = QemuTarget(watchdog=watchdog)
        t.run = lambda cmd, timeout=None: (cmds.append(cmd), out)[1]
        return t, cmds

    def test_cost_passes_the_watchdog_and_returns_its_summary(self):
        compact = HANG_LOG.strip().replace("\n", "|")
        out = ('SEND={"result":"ok","errno":0,"t0_ns":%d}\n'
               'RT={"ticks":3000,"missed_deadlines":55,"max_outage_ms":49.5,'
               '"outage_open_at_end":false}\nWDOG=%s\n' % (EVENT, compact))
        t, cmds = self._target(out, "10:20:3")
        r = t.cost("drv_noasan", 0x1234, b"\x01\x02")
        self.assertTrue(cmds[0].rstrip().endswith(" 10:20:3"))
        self.assertEqual(r["watchdog"]["restarts"], 1)
        self.assertAlmostEqual(r["watchdog"]["restore_ms"], 50.0, places=1)

    def test_cost_without_watchdog_keeps_the_old_command(self):
        t, cmds = self._target('RT={"ticks":3000}\n', None)
        r = t.cost("drv_noasan", None, None)
        self.assertTrue(cmds[0].rstrip().endswith(" -"))
        self.assertIsNone(r["watchdog"])

    def test_lanes_output_carries_the_watchdog_log(self):
        from pathfuzz.target import parse_lanes_output
        compact = CRASH_LOG.strip().replace("\n", "|")
        out = ('SEND={"result":"server_gone","errno":3,"t0_ns":%d}\nRT={"ticks":3}\n'
               'RT_B={"ticks":3}\nWDOG=%s\n@@TICKS A\n# pf-ticks v1 lane=A\n@@TICKS B\n'
               '# pf-ticks v1 lane=B\n@@END\n' % (EVENT, compact))
        d = parse_lanes_output(out)
        self.assertEqual(d["watchdog"]["cause"], "exit")
        self.assertEqual(d["driver_exits"], ["exit=139"])

    def test_guest_script_uses_the_supervisor(self):
        with open(os.path.join(REPO, "build", "guest", "pf_trial.sh")) as fh:
            sh = fh.read()
        self.assertIn("pf_watchdog", sh)
        self.assertIn("WDOG=", sh)


class CostSummaryTests(unittest.TestCase):
    def test_recovery_stats_median_and_range(self):
        from pathfuzz import report
        runs = []
        for k in range(10):
            runs.append({"rt_client": {"missed_deadlines": 50 + k, "failed": 45 + k,
                                       "max_block_us": 900, "max_outage_ms": 48.0 + k,
                                       "late_wakeups": 3, "outage_open_at_end": False},
                         "driver_exits": [],
                         "watchdog": {"restarts": 1, "cause": "watchdog",
                                      "detect_ms": 30.0 + k, "restart_ms": 17.0,
                                      "miss_rc": [2, 25] if k % 2 else [25],
                                      "restore_ms": 47.0 + k, "restarts_before_message": 0}})
        base = [{"rt_client": {"missed_deadlines": 4, "failed": 0, "max_block_us": 800,
                               "max_outage_ms": 0.0, "late_wakeups": 2,
                               "outage_open_at_end": False},
                 "watchdog": {"restarts": 0, "restarts_before_message": 0}}
                for _ in range(10)]
        c = report.rt_cost_summary(runs, base)
        rec = c["recovery"]
        self.assertEqual(rec["runs_restarted"], 10)
        self.assertEqual(rec["runs_still_out_at_end"], 0)
        self.assertEqual(rec["cause"], ["watchdog"])
        self.assertEqual(rec["restore_ms"], {"n": 10, "median": 51.5, "min": 47, "max": 56})
        self.assertEqual(rec["detect_ms"]["median"], 34.5)
        self.assertEqual(rec["baseline_restarts"], 0)
        self.assertEqual(rec["heartbeat_errnos"], [2, 25])

    def test_no_watchdog_no_recovery_block(self):
        from pathfuzz import report
        runs = [{"rt_client": {"missed_deadlines": 1971, "failed": 1968, "max_block_us": 1,
                               "max_outage_ms": 1965.0, "late_wakeups": 1,
                               "outage_open_at_end": True}, "watchdog": None}]
        c = report.rt_cost_summary(runs, runs)
        self.assertIsNone(c.get("recovery"))
        self.assertEqual(c["outage_open_at_end_runs"], 1)


def make_log(lane, fail=range(0), ticks=3000, start_ns=T0):
    rows = [f"# pf-ticks v1 lane={lane} path=/dev/pf_sensor period_us=1000 "
            f"deadline_us=1000 ticks={ticks} start_ns={start_ns}"]
    for i in range(ticks):
        rows.append(f"{i} {(i + 1) * 1000} {'f' if i in fail else 'o'} 200 0")
    return "\n".join(rows) + "\n"


class TimelineTests(unittest.TestCase):
    def setUp(self):
        from pathfuzz import timeline, watchdog
        self.t, self.w = timeline, watchdog
        self.lanes_out = {
            "ticks": {"A": make_log("A", fail=range(1000, 1050)), "B": make_log("B")},
            "send": {"result": "ok", "t0_ns": EVENT}, "driver_exits": [],
            "watchdog": watchdog.recovery_summary(watchdog.parse_events(HANG_LOG), EVENT)}

    def test_panel_records_the_supervisor_and_lane_a_recovers(self):
        with tempfile.TemporaryDirectory() as td:
            e = self.t.save_panel(td, "before_1", "Finding 1 (hang)", self.lanes_out)
            self.assertEqual(e["supervisor"]["cause"], "watchdog")
            a = e["lanes"][0]["summary"]
            self.assertTrue(a["broke"] and a["recovered"])
            self.assertAlmostEqual(a["outage_ms"], 50.0, places=0)
            self.t.write_lanes_json(td, [e])
            panels = self.t.load_panels(os.path.join(td, "lanes.json"))
        self.assertEqual(panels[0].restart_ns, [T0 + 1034 * MS + 5000])
        text = self.t.render_terminal(panels, color=False)
        self.assertIn("r = driver restarted", text)
        self.assertIn("watchdog", text)
        self.assertIn("recovered after", text)
        html = self.t.render_html(panels)
        self.assertIn("driver restarted", html)

    def test_panel_without_supervisor_is_unchanged(self):
        d = dict(self.lanes_out)
        d.pop("watchdog")
        with tempfile.TemporaryDirectory() as td:
            e = self.t.save_panel(td, "x", "t", d)
            self.assertIsNone(e.get("supervisor"))
            self.t.write_lanes_json(td, [e])
            text = self.t.render_terminal(self.t.load_panels(os.path.join(td, "lanes.json")),
                                          color=False)
        self.assertNotIn("r = driver restarted", text)

    def test_committed_week2_timeline_still_renders(self):
        p = self.t.load_panels(os.path.join(REPO, "runs", "cov_20261127-032543Z", "lanes.json"))
        self.assertIn("still out at the end", self.t.render_terminal(p, color=False))


class AcceptTests(unittest.TestCase):
    def _result(self):
        rec = {"runs_restarted": 10, "runs_still_out_at_end": 0, "cause": ["watchdog"],
               "restore_ms": {"n": 10, "median": 51.5, "min": 47, "max": 56},
               "detect_ms": {"n": 10, "median": 34.5, "min": 30, "max": 39},
               "restart_ms": {"n": 10, "median": 17, "min": 17, "max": 17},
               "baseline_restarts": 0}
        st = {"missed_deadlines": {"n": 10, "median": 55, "min": 50, "max": 60},
              "max_outage_ms": {"n": 10, "median": 52.0, "min": 48.0, "max": 57.0}}
        bst = {"missed_deadlines": {"n": 10, "median": 4, "min": 1, "max": 9}}
        open_st = {"missed_deadlines": {"n": 10, "median": 1971, "min": 1966, "max": 1984},
                   "max_outage_ms": {"n": 10, "median": 1965.0, "min": 1960.0, "max": 1970.0}}
        return {"meta": {"target": "t", "execs": 300, "label": "QEMU TCG, emulated"},
                "targets": {"d": {"sent": 300, "findings": 1}},
                "findings": [{"verdict": "hang", "format_name": "f", "dcmd": "0x1",
                              "min_hex": "00", "min_bytes": 1,
                              "rt_cost": {"runs": 10, "excess_missed_median": 51,
                                          "stats": st, "baseline_stats": bst, "recovery": rec,
                                          "outage_open_at_end_runs": 0},
                              "rt_cost_no_watchdog": {
                                  "runs": 10, "excess_missed_median": 1967, "stats": open_st,
                                  "baseline_stats": bst, "outage_open_at_end_runs": 10}}]}

    def test_rows_show_recovery_and_the_unsupervised_reference(self):
        from pathfuzz import accept
        rows = accept.bystander_rows(self._result(), budget=5)
        self.assertEqual([r["kind"] for r in rows], ["finding", "reference"])
        self.assertEqual(rows[0]["recovery"]["restore_ms"]["median"], 51.5)
        self.assertEqual(rows[0]["outage_open_at_end_runs"], 0)
        self.assertEqual(rows[1]["outage_open_at_end_runs"], 10)
        self.assertIn("no watchdog", rows[1]["message"])

    def test_reference_row_adds_no_verdict_reason(self):
        from pathfuzz import accept
        v = accept.decide(self._result(), budget=5)
        self.assertEqual(v["verdict"], "REJECT")
        self.assertFalse(any("no watchdog" in r for r in v["reasons"]))

    def test_limits_describe_the_supervisor_that_ran(self):
        from pathfuzz import accept
        with_wd = " ".join(accept.limits_for({"supervisor": {
            "kind": "pf_watchdog", "period_ms": 10, "deadline_ms": 20, "max_miss": 3}}))
        self.assertIn("watchdog", with_wd)
        self.assertIn("3 ", with_wd)
        self.assertNotIn("is not restarted", with_wd)
        without = " ".join(accept.limits_for({}))
        self.assertIn("is not restarted", without)

    def test_html_report_has_a_recovery_table(self):
        from pathfuzz import html_report
        page = html_report.render_html(self._result(), repo=None, budget=5)
        self.assertIn("Recovery", page)
        self.assertIn("51.5", page)
        self.assertIn("no watchdog", page)


if __name__ == "__main__":
    unittest.main()

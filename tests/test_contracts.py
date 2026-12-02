"""Declared field contracts and the probe that checks a build still enforces
them (judge round 5, P0-4a). Host only: probe messages are built from the
headers, and recorded probe results are judged the way `regress --from` and
`accept --from-run` judge them. Nothing is built or sent."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz import accept, contracts, regress  # noqa: E402
from pathfuzz.engine import AgentResult, reply_class, reply_counts  # noqa: E402
from pathfuzz.extractor import extract_formats  # noqa: E402
from pathfuzz.layout import compute_layout  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def layouts(driver, header):
    with open(os.path.join(REPO, "drivers", driver, header)) as fh:
        src = "\n".join(ln for ln in fh.read().splitlines() if not ln.lstrip().startswith("#"))
    return {f.name: compute_layout(f) for f in extract_formats(src)}


def seed(driver, fmt):
    with open(os.path.join(REPO, "drivers", driver, "seeds.json")) as fh:
        vals = json.load(fh)[fmt]["values"]
    return {k: (bytes.fromhex(v) if isinstance(v, str) else v) for k, v in vals.items()}


RESERVED = {"kind": "reserved", "format": "sensor_config", "field": "zero"}
MAXLEN = {"kind": "max", "format": "sensor_config", "field": "nbytes", "limit": 64,
          "limit_name": "sizeof data[]"}
WINDOW = {"kind": "window", "format": "logbuf_put", "offset": "offset", "length": "nbytes",
          "limit": 256, "limit_name": "LOGBUF_CAPACITY"}
EQUALS = {"kind": "equals", "format": "ring_config", "field": "flags", "value": 0}

REJ = {"verdict": "ok", "send_result": "error_reply", "send_errno": 22}
ACC = {"verdict": "ok", "send_result": "ok", "send_errno": 0}
CRASH = {"verdict": "crash", "send_result": "server_gone", "send_errno": 3}
HANG_AFTER_OK = {"verdict": "hang", "send_result": "ok", "send_errno": 0}


def probe(rows, controls=None):
    return {"driver": "drv_patch_1",
            "contracts": [{"contract": c, "name": contracts.name(c),
                           "probes": [dict(p, what=f"m{i}") for i, p in enumerate(ps)]}
                          for c, ps in rows],
            "controls": controls if controls is not None
            else [dict(ACC, format="sensor_config")]}


class Names(unittest.TestCase):
    def test_a_refusal_can_name_the_contract(self):
        self.assertEqual(contracts.name(RESERVED), "sensor_config.zero must be 0 (reserved)")
        self.assertEqual(contracts.name(MAXLEN), "sensor_config.nbytes <= 64 (sizeof data[])")
        self.assertEqual(contracts.name(WINDOW),
                         "logbuf_put.offset + logbuf_put.nbytes <= 256 (LOGBUF_CAPACITY)")
        self.assertEqual(contracts.name(EQUALS), "ring_config.flags must be 0")

    def test_validation(self):
        for good in (RESERVED, MAXLEN, WINDOW, EQUALS):
            contracts.validate(good)
        for bad in ({"kind": "reserved", "format": "x"}, {"kind": "max", "format": "x",
                    "field": "f", "limit": "64"}, {"kind": "equals", "format": "x",
                    "field": "f"}, {"kind": "nope"}, "reserved"):
            with self.assertRaises(ValueError):
                contracts.validate(bad)


class ProbeMessages(unittest.TestCase):
    """Each probe breaks its own contract and nothing else."""

    def test_reserved_changes_only_that_field(self):
        lay = layouts("sensor_rm", "sensor_msg.h")["sensor_config"]
        vals = seed("sensor_rm", "sensor_config")
        valid = lay.pack(vals)
        msgs = contracts.probe_messages(RESERVED, lay, vals)
        self.assertEqual(len(msgs), 2)
        z = lay.field("zero")
        for m in msgs:
            self.assertEqual(len(m["raw"]), len(valid))
            self.assertNotEqual(m["raw"][z.offset:z.offset + 4], bytes(4))
            self.assertEqual(m["raw"][:z.offset], valid[:z.offset])
            self.assertEqual(m["raw"][z.offset + 4:], valid[z.offset + 4:])

    def test_one_over_the_buffer_arrives_with_as_many_bytes_as_it_claims(self):
        # otherwise a build that only compares the claim with the bytes that
        # arrived would refuse it and look as if it knew the buffer size
        lay = layouts("sensor_rm", "sensor_msg.h")["sensor_config"]
        msgs = contracts.probe_messages(MAXLEN, lay, seed("sensor_rm", "sensor_config"))
        over = msgs[0]["raw"]
        n = lay.field("nbytes")
        self.assertEqual(int.from_bytes(over[n.offset:n.offset + 4], "little"), 65)
        self.assertEqual(len(over), lay.field("data").offset + 65)
        self.assertEqual(int.from_bytes(msgs[1]["raw"][n.offset:n.offset + 4], "little"),
                         0xFFFFFFFF)

    def test_window_one_past_the_end_and_the_32_bit_wrap(self):
        lay = layouts("logbuf_rm", "logbuf_msg.h")["logbuf_put"]
        msgs = contracts.probe_messages(WINDOW, lay, seed("logbuf_rm", "logbuf_put"))
        o, n = lay.field("offset"), lay.field("nbytes")
        got = [(int.from_bytes(m["raw"][o.offset:o.offset + 4], "little"),
                int.from_bytes(m["raw"][n.offset:n.offset + 4], "little")) for m in msgs]
        self.assertEqual(got, [(253, 4), (0xFFFFFFFC, 4)])
        self.assertEqual((got[1][0] + got[1][1]) & 0xFFFFFFFF, 0)     # the planted defect's road

    def test_equals_and_a_plain_max(self):
        lay = layouts("ring_rm", "ring_msg.h")["ring_config"]
        vals = seed("ring_rm", "ring_config")
        self.assertEqual(len(contracts.probe_messages(EQUALS, lay, vals)), 2)
        cap = {"kind": "max", "format": "ring_config", "field": "min_count", "limit": 16}
        m = contracts.probe_messages(cap, lay, vals)
        f = lay.field("min_count")
        self.assertEqual([int.from_bytes(x["raw"][f.offset:f.offset + 4], "little") for x in m],
                         [17, 0xFFFFFFFF])
        self.assertEqual(len(m[0]["raw"]), lay.size)                  # nothing to pad

    def test_held_out_probe_value_with_a_seed(self):
        # PF_PROBE_SEED draws the reserved/equals violating value at random
        # (never the forbidden value), held out from the prompt. Without it the
        # probe is deterministic (want + 1).
        import os
        lay = layouts("sensor_rm", "sensor_msg.h")["sensor_config"]
        vals = seed("sensor_rm", "sensor_config")
        z = lay.field("zero")

        def first_value(seedval):
            saved = os.environ.get("PF_PROBE_SEED")
            if seedval is None:
                os.environ.pop("PF_PROBE_SEED", None)
            else:
                os.environ["PF_PROBE_SEED"] = seedval
            try:
                m = contracts.probe_messages(RESERVED, lay, vals)
                return int.from_bytes(m[0]["raw"][z.offset:z.offset + 4], "little")
            finally:
                if saved is None:
                    os.environ.pop("PF_PROBE_SEED", None)
                else:
                    os.environ["PF_PROBE_SEED"] = saved

        self.assertEqual(first_value(None), 1)                  # want + 1, deterministic
        v1, v2 = first_value("run-1"), first_value("run-2")
        self.assertNotEqual(v1, 0)                              # never the reserved value
        self.assertNotEqual(v2, 0)
        self.assertEqual(first_value("run-1"), v1)              # a seed is reproducible
        self.assertTrue(v1 != 1 or v2 != 1)                     # at least one is held out


class Judge(unittest.TestCase):
    def test_held_only_when_every_probe_got_an_error_reply(self):
        j = contracts.judge(probe([(RESERVED, [REJ, REJ])]))
        self.assertEqual((j["probed"], j["broken"], j["held"]),
                         (True, False, ["sensor_config.zero must be 0 (reserved)"]))

    def test_an_accepted_probe_drops_the_contract_and_the_reason_names_it(self):
        j = contracts.judge(probe([(RESERVED, [ACC, ACC]), (MAXLEN, [REJ, REJ])]))
        self.assertTrue(j["broken"])
        self.assertEqual(j["dropped"], ["sensor_config.zero must be 0 (reserved)"])
        self.assertEqual(len(j["reasons"]), 1)
        self.assertTrue(j["reasons"][0].startswith(
            "refused: contract `sensor_config.zero must be 0 (reserved)` is not enforced"))
        self.assertIn("2 of 2 message(s) that break it were accepted", j["reasons"][0])

    def test_a_driver_that_dies_or_stops_on_a_probe_also_drops_it(self):
        self.assertTrue(contracts.judge(probe([(MAXLEN, [REJ, CRASH])]))["broken"])
        j = contracts.judge(probe([(MAXLEN, [HANG_AFTER_OK, REJ])]))
        self.assertEqual(j["dropped"], ["sensor_config.nbytes <= 64 (sizeof data[])"])

    def test_a_build_that_refuses_everything_fails_the_control(self):
        j = contracts.judge(probe([(RESERVED, [REJ, REJ])],
                                  controls=[dict(REJ, format="sensor_config")]))
        self.assertTrue(j["broken"])
        self.assertEqual(j["valid_refused"], ["sensor_config"])
        self.assertIn("the valid `sensor_config` message is no longer accepted",
                      j["reasons"][0])

    def test_an_undelivered_probe_is_inconclusive_not_held(self):
        j = contracts.judge(probe([(RESERVED, [REJ, {"verdict": "error"}])]))
        self.assertFalse(j["broken"])
        self.assertTrue(j["inconclusive"])

    def test_stored_statuses_are_not_trusted(self):
        cp = probe([(RESERVED, [dict(ACC, status="rejected")])])
        cp["contracts"][0]["status"] = "held"
        self.assertTrue(contracts.judge(cp)["broken"])

    def test_nothing_declared_nothing_judged(self):
        self.assertFalse(contracts.judge(None)["probed"])


OLD = {"verdict": "REJECT", "generated_utc": "t0",
       "target": {"name": "drv", "device_path": "/dev/drv"},
       "findings": [{"index": 1, "verdict": "crash", "devctl": "0x1", "minimised_hex": "aa",
                     "minimised_bytes": 1, "requests": None,
                     "reproducer": {"file": "reproducers/repro_1.c", "sha256": "x"}}]}
NEW_BUILD = {"driver": "drv_patch_1", "target_json": "t.json", "sha256": "ab" * 32}
CTL = {"request": "probe", "verdict": "ok"}


def regress_report(replays, cp):
    return regress.build_report(OLD, replays, CTL, None, "acceptance/drv", NEW_BUILD,
                                contract_probe=cp)


class RegressWithContracts(unittest.TestCase):
    def test_fixed_replays_but_a_dropped_check_is_refused_and_named(self):
        rep = regress_report({"1": ["ok"] * 3}, probe([(RESERVED, [ACC, ACC])]))
        self.assertEqual((rep["verdict"], rep["exit_code"], rep["refusal"]),
                         ("CONTRACT BROKEN", 1, ["contract"]))
        self.assertTrue(any("sensor_config.zero must be 0 (reserved)" in r
                            for r in rep["reasons"]))
        self.assertEqual(rep["contracts"]["dropped"], ["sensor_config.zero must be 0 (reserved)"])
        text = regress.render_text(rep)
        self.assertTrue(text.startswith("CONTRACT BROKEN"))
        self.assertIn("contract sensor_config.zero must be 0 (reserved): DROPPED", text)

    def test_all_held_is_fixed_and_says_so(self):
        rep = regress_report({"1": ["ok"] * 3}, probe([(RESERVED, [REJ, REJ])]))
        self.assertEqual((rep["verdict"], rep["exit_code"], rep["refusal"]), ("FIXED", 0, []))
        self.assertTrue(any("1 declared contract(s) probed and held" in r
                            for r in rep["reasons"]))

    def test_still_affected_wins_and_both_reasons_are_given(self):
        rep = regress_report({"1": ["crash"] * 3}, probe([(RESERVED, [ACC, ACC])]))
        self.assertEqual((rep["verdict"], rep["refusal"]),
                         ("STILL AFFECTED", ["replay", "contract"]))

    def test_an_undelivered_probe_is_inconclusive(self):
        rep = regress_report({"1": ["ok"] * 3}, probe([(RESERVED, [{"verdict": "error"}])]))
        self.assertEqual((rep["verdict"], rep["exit_code"]), ("INCONCLUSIVE", 2))

    def test_recompute_re_derives_from_the_raw_probe_results(self):
        rep = regress_report({"1": ["ok"] * 3}, probe([(RESERVED, [ACC, ACC])]))
        stored = json.loads(json.dumps(rep))
        stored["verdict"], stored["exit_code"], stored["refusal"] = "FIXED", 0, []
        stored["contract_probe"]["contracts"][0]["status"] = "held"
        again = regress.recompute(stored)
        self.assertEqual((again["verdict"], again["exit_code"], again["refusal"]),
                         ("CONTRACT BROKEN", 1, ["contract"]))
        self.assertEqual(again["contract_probe"]["contracts"][0]["status"], "dropped")

    def test_a_record_without_a_probe_recomputes_to_itself(self):
        # the two committed regress records were made before the probe existed
        for name in ("sensor_rm__sensor_rm", "sensor_rm__sensor_rm_twin"):
            with open(os.path.join(REPO, "regress", name, "regress.json")) as fh:
                stored = json.load(fh)
            again = regress.recompute(stored)
            self.assertEqual(json.dumps(again, sort_keys=True),
                             json.dumps(stored, sort_keys=True), name)


def cost(median, base, n=10):
    return {"runs": n, "excess_missed_median": max(0, median - base),
            "stats": {"missed_deadlines": {"n": n, "median": median, "min": median - 1,
                                           "max": median + 2}},
            "baseline_stats": {"missed_deadlines": {"n": n, "median": base, "min": base,
                                                    "max": base + 3}}}


def clean_result(median, cp=None):
    r = {"meta": {"target": "drv_patch_1", "execs": 300, "label": "QEMU TCG, emulated"},
         "targets": {"drv_patch_1": {"sent": 300, "findings": 0}}, "findings": [],
         "valid_message_costs": [{"name": "sensor_config", "rt_cost": cost(median, 5)}]}
    if cp is not None:
        r["contract_probe"] = cp
    return r


class AcceptRefusals(unittest.TestCase):
    """A REJECT says why: finding, deadline budget, contract."""

    def test_no_finding_but_over_the_budget_is_its_own_refusal(self):
        v = accept.decide(clean_result(105), budget=5)
        self.assertEqual((v["verdict"], v["exit_code"], v["refusal"]),
                         ("REJECT", 1, ["deadline budget"]))
        self.assertTrue(v["reasons"][0].startswith("refused: deadline budget."))
        self.assertIn("0 findings in 300 executed inputs", v["reasons"][0])
        self.assertTrue(any("median excess 100" in r and "over the budget of 5" in r
                            for r in v["reasons"]))

    def test_inside_the_budget_with_contracts_held_accepts(self):
        v = accept.decide(clean_result(6, probe([(RESERVED, [REJ, REJ])])), budget=5)
        self.assertEqual((v["verdict"], v["refusal"]), ("ACCEPT", []))
        self.assertTrue(any("1 declared contract(s) probed and held" in r for r in v["reasons"]))

    def test_inside_the_budget_but_a_dropped_contract_rejects_and_names_it(self):
        v = accept.decide(clean_result(6, probe([(RESERVED, [ACC, ACC])])), budget=5)
        self.assertEqual((v["verdict"], v["exit_code"], v["refusal"]),
                         ("REJECT", 1, ["contract"]))
        self.assertTrue(any(r.startswith("refused: contract `sensor_config.zero must be 0")
                            for r in v["reasons"]))

    def test_a_planted_run_is_refused_for_findings_and_budget(self):
        with open(os.path.join(REPO, "runs", "cov_20261127-084359Z", "results.json")) as fh:
            v = accept.decide(json.load(fh), budget=5)
        self.assertEqual(v["refusal"], ["finding", "deadline budget"])
        self.assertFalse(any(r.startswith("refused:") for r in v["reasons"]))  # text unchanged

    def test_the_json_verdict_of_a_committed_pack_carries_the_refusal(self):
        for name, want in (("sensor_rm", ["finding", "deadline budget"]), ("sensor_rm_twin", []),
                           ("devnow", [])):
            with open(os.path.join(REPO, "acceptance", name, "record.json")) as fh:
                rec = json.load(fh)
            self.assertEqual(accept.verdict_json(rec, "x")["refusal"], want, name)
            self.assertIsNone(accept.verdict_json(rec, "x")["contracts"], name)


class ReplyStatus(unittest.TestCase):
    """pf_agent reports how each request was answered; the verdict classes
    stay as they were."""

    def test_the_agent_line_is_parsed(self):
        from pathfuzz.cov_runner import GuestAgent
        r = GuestAgent._parse("R 3 verdict=ok new=2 total=41 raw=17 replies=a,e22,t probe=a", 3)
        self.assertEqual((r.verdict, r.new_edges, r.total_edges, r.raw), ("ok", 2, 41, 17))
        self.assertEqual((r.replies, r.probe_reply), (("a", "e22", "t"), "a"))
        c = GuestAgent._parse("R 4 verdict=crash new=0 total=41 raw=9 exit=11 "
                              "replies=g3 probe=-", 4)
        self.assertEqual((c.verdict, c.exit_sig, c.replies, c.probe_reply),
                         ("crash", 11, ("g3",), "-"))

    def test_a_line_from_the_earlier_agent_still_parses(self):
        from pathfuzz.cov_runner import GuestAgent
        r = GuestAgent._parse("R 0 verdict=hang new=0 total=12 raw=3", 0)
        self.assertEqual((r.verdict, r.replies, r.probe_reply), ("hang", (), None))

    def test_classes_and_counts(self):
        self.assertEqual([reply_class(x) for x in ("a", "e22", "t", "g3", "-", None)],
                         ["accepted", "error reply", "no reply", "server gone", None, None])
        res = [AgentResult(0, "ok", 0, 0, replies=("a", "e22"), probe_reply="a"),
               AgentResult(1, "ok", 0, 0, replies=("e22",), probe_reply="e22"),
               AgentResult(2, "crash", 0, 0, replies=("g3",), probe_reply="-")]
        self.assertEqual(reply_counts(res), {"requests": 4, "accepted": 1, "error reply": 2,
                                             "no reply": 0, "server gone": 1,
                                             "valid_probe_error_replies": 1})
        self.assertIsNone(reply_counts([AgentResult(0, "ok", 0, 0)]))

    def test_the_agent_source_keeps_the_verdict_classes_and_adds_the_status(self):
        with open(os.path.join(REPO, "drivers", "common", "pf_agent.c")) as fh:
            src = fh.read()
        self.assertIn("replies=%s probe=%s", src)
        self.assertIn('return "ok";                         /* an error reply', src)
        for v in ('"ok"', '"hang"', '"crash"', '"held"'):
            self.assertIn(v, src)


if __name__ == "__main__":
    unittest.main()

"""Machine-readable views of an acceptance record.

    pathfuzz.sarif   SARIF 2.1.0: one result per finding and per priced message
                     over the budget, for code-scanning and review tools
    junit.xml        JUnit XML: the same verdict as test cases, for CI systems
    handling.json    one entry per finding in the shape of a vulnerability-
                     handling note (product, status, impact, reproducer, fix
                     state), for the person who files it with the supplier

All three are derived from `record.json` alone, so they can be regenerated
offline. They are test records. The handling file borrows field names from
CSAF/VEX so it is easy to map; it is not a CSAF document and none of the three
makes a statement about any standard.
"""

from __future__ import annotations

import hashlib
import json
from typing import Optional
from xml.sax.saxutils import escape, quoteattr

SARIF_SCHEMA = ("https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/"
                "sarif-schema-2.1.0.json")
SARIF_SCHEMA_OASIS = ("https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/"
                      "sarif-schema-2.1.0.json")

RULES = {
    "PF001": ("driver-exits", "One request made the driver process exit.",
              "The resource manager process ended on a signal after a single malformed "
              "request. Clients of the device lose service until it is restarted."),
    "PF002": ("driver-stops-serving", "One request left the driver unable to serve valid requests.",
              "After a single malformed request the process stays alive but a valid request "
              "is answered with an error or not at all."),
    "PF003": ("driver-goes-silent", "After one request the driver received a valid request "
              "and never answered it.",
              "The sender of the unanswered request stays blocked until the driver is "
              "restarted; its own timeout does not release it."),
    "PF010": ("bystander-budget-exceeded", "One request cost a 1 kHz client of the driver more "
              "missed deadlines than the budget allows.",
              "Median missed 1 ms deadlines with the request, minus the quiet baseline, is "
              "over the stated budget."),
    "PF100": ("third-party-findings-count", "Findings in third-party code: count only.",
              "Details are disclosed privately to the owner of the code."),
}
_OUTCOME = {"crash": "driver exits", "hang": "driver stops serving", "timeout": "driver stops serving"}


def _rule_for(finding: dict, row: Optional[dict]) -> str:
    if finding.get("verdict") == "crash":
        return "PF001"
    blocked = ((row or {}).get("blocked") or {}).get("runs_with_blocked_request")
    return "PF003" if blocked else "PF002"


def _rows(rec: dict) -> dict:
    """finding index -> its bystander row (the one with the supervisor)."""
    out = {}
    for r in rec.get("bystander_table") or []:
        if r.get("kind") == "finding":
            try:
                out[int(r["message"].split()[1])] = r
            except (ValueError, IndexError):
                pass
    return out


def _cost_text(row: Optional[dict], budget) -> str:
    if not row:
        return "Bystander cost: not measured."
    m, b = row.get("missed_deadlines") or {}, row.get("baseline_missed_deadlines") or {}
    return (f"Bystander cost: median {m.get('median')} missed 1 ms deadlines "
            f"(range {m.get('min')}-{m.get('max')}) against a quiet baseline of "
            f"{b.get('median')}; excess {row.get('excess_median')}, budget {budget}.")


def _fingerprint(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:32]


def _private(rec: dict) -> Optional[int]:
    f = rec.get("findings")
    return f.get("count") if isinstance(f, dict) else None


def sarif(rec: dict) -> dict:
    target = (rec.get("target") or {}).get("name", "target")
    budget = (rec.get("budget") or {}).get("max_missed_per_message")
    label = rec.get("label", "")
    rows = _rows(rec)
    results = []
    tj = ((rec.get("target") or {}).get("target_json") or {}).get("file") or "target.json"
    n_private = _private(rec)
    if n_private is not None:
        results.append({
            "ruleId": "PF100", "level": "error" if n_private else "note", "kind": "fail" if n_private else "pass",
            "message": {"text": f"{n_private} finding(s) in third-party code. Counts only; "
                                "details are disclosed privately."},
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": tj}}}],
            "partialFingerprints": {"pathfuzz/v1": _fingerprint(target, "private", n_private)}})
    else:
        for f in rec.get("findings") or []:
            i = f["index"]
            row = rows.get(i)
            rule = _rule_for(f, row)
            src = f.get("source") or {}
            repro = (f.get("reproducer") or {}).get("file")
            if src.get("file"):
                uri = src["file"] if src["file"].startswith("drivers/") else "drivers/" + src["file"]
                loc = {"artifactLocation": {"uri": uri},
                       "region": {"startLine": int(src.get("line") or 1)}}
            else:
                loc = {"artifactLocation": {"uri": repro or tj}}
            proof = next((p for p in rec.get("fix_proof") or [] if p.get("finding") == i), None)
            results.append({
                "ruleId": rule, "level": "error", "kind": "fail",
                "message": {"text": f"{RULES[rule][1]} Target {target}, finding {i} "
                                    f"({label}). {_cost_text(row, budget)} Replays on the "
                                    f"delivered build: {len(f.get('replay_on_target') or [])} of "
                                    f"{len(f.get('replay_on_target') or [])}."},
                "locations": [{"physicalLocation": loc}],
                "partialFingerprints": {"pathfuzz/v1": _fingerprint(
                    target, rule, f.get("devctl"), f.get("minimised_hex"), f.get("requests"))},
                "properties": {
                    "reproducer": repro,
                    "reproducerSha256": (f.get("reproducer") or {}).get("sha256"),
                    "requestFormat": f.get("message_format"), "requestBytes": f.get("minimised_bytes"),
                    "bystander": {k: (row or {}).get(k) for k in
                                  ("missed_deadlines", "baseline_missed_deadlines",
                                   "excess_median", "within_budget", "late_wakeups")},
                    "guardProvedByReplay": bool(proof and proof.get("proved")),
                    "measuredOn": label}})
        for r in rec.get("bystander_table") or []:
            if r.get("kind") == "valid" and r.get("within_budget") is False:
                results.append({
                    "ruleId": "PF010", "level": "error", "kind": "fail",
                    "message": {"text": f"{r['message']} on target {target} ({label}). "
                                        + _cost_text(r, budget)},
                    "locations": [{"physicalLocation": {"artifactLocation": {"uri": tj}}}],
                    "partialFingerprints": {"pathfuzz/v1": _fingerprint(target, "PF010",
                                                                        r["message"])}})
    tool = rec.get("tool") or {}
    return {
        "$schema": SARIF_SCHEMA, "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "pathfuzz", "semanticVersion": "0.0.0",
                "version": (tool.get("commit") or "unknown")[:12],
                "rules": [{"id": k, "name": v[0], "shortDescription": {"text": v[1]},
                           "fullDescription": {"text": v[2]},
                           "defaultConfiguration": {"level": "note" if k == "PF100" else "error"}}
                          for k, v in RULES.items()]}},
            "automationDetails": {"id": f"pathfuzz/{target}/"
                                        f"{(rec.get('campaign') or {}).get('run', '')}"},
            "invocations": [{"executionSuccessful": rec.get("verdict") != "INCONCLUSIVE",
                             "endTimeUtc": rec.get("generated_utc")}],
            "results": results,
            "properties": {"verdict": rec.get("verdict"), "exitCode": rec.get("exit_code"),
                           "budget": budget, "measuredOn": label,
                           "timingNote": (rec.get("timing_note") or {}).get("text"),
                           "executedInputs": ((rec.get("campaign") or {}).get("meta") or {}).get("execs"),
                           "note": "A test record against a stated budget; not a certificate."},
        }]}


def junit(rec: dict) -> str:
    target = (rec.get("target") or {}).get("name", "target")
    budget = (rec.get("budget") or {}).get("max_missed_per_message")
    execs = ((rec.get("campaign") or {}).get("meta") or {}).get("execs")
    cases = []          # (name, failure message or None, detail)
    n_private = _private(rec)
    findings = [] if n_private is not None else (rec.get("findings") or [])
    rows = _rows(rec)
    if n_private is not None:
        cases.append((f"no finding in {execs} executed inputs",
                      f"{n_private} finding(s); details disclosed privately" if n_private else None, ""))
    elif not findings:
        cases.append((f"no finding in {execs} executed inputs", None, ""))
    for f in findings:
        i = f["index"]
        cases.append((f"finding {i}: {_OUTCOME.get(f.get('verdict'), f.get('verdict'))}",
                      RULES[_rule_for(f, rows.get(i))][1],
                      f"reproducer {(f.get('reproducer') or {}).get('file')}; "
                      + _cost_text(rows.get(i), budget)))
    for r in rec.get("bystander_table") or []:
        if r.get("kind") == "reference":
            continue
        ok = r.get("within_budget")
        cases.append((f"{r['message']}: bystander inside the budget of {budget}",
                      None if ok else ("not measured" if ok is None else
                                       f"excess {r.get('excess_median')} over budget {budget}"),
                      _cost_text(r, budget)))
    for p in rec.get("fix_proof") or []:
        cases.append((f"finding {p.get('finding')}: guard proved by replay",
                      None if p.get("proved") else "guard not proved: " + "; ".join(p.get("reasons") or []),
                      f"replay on the guarded build: {p.get('replay_guarded')}; valid seeds "
                      f"{p.get('valid_seeds_ok')}"))
    if rec.get("contract_probe") is not None:      # declared contracts, probed by execution
        from .contracts import judge
        cj = judge(rec["contract_probe"])
        for row in cj["rows"]:
            got = "; ".join(f"{p['what']}: {p['status']}" for p in row["probes"])
            cases.append((f"contract held: {row.get('name')}",
                          None if row["status"] == "held" else f"contract {row['status']}", got))
        for c in cj["controls"]:
            cases.append((f"valid {c.get('format')} message still accepted",
                          None if c["status"] == "accepted" else f"valid message {c['status']}",
                          ""))
    if rec.get("verdict") == "INCONCLUSIVE":
        cases.append(("verdict", "INCONCLUSIVE: " + " ".join(rec.get("reasons") or []), ""))
    fails = sum(1 for c in cases if c[1])
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           f'<testsuite name={quoteattr("pathfuzz." + target)} tests="{len(cases)}" '
           f'failures="{fails}" errors="0" skipped="0" '
           f'timestamp={quoteattr(rec.get("generated_utc") or "")}>',
           "  <properties>",
           f'    <property name="verdict" value={quoteattr(str(rec.get("verdict")))}/>',
           f'    <property name="budget" value={quoteattr(str(budget))}/>',
           f'    <property name="measured_on" value={quoteattr(rec.get("label") or "")}/>',
           "  </properties>"]
    for name, fail, detail in cases:
        head = f'  <testcase classname={quoteattr("pathfuzz." + target)} name={quoteattr(name)}'
        if fail:
            out += [head + ">", f"    <failure message={quoteattr(fail)}>{escape(detail)}</failure>",
                    "  </testcase>"]
        elif detail:
            out += [head + ">", f"    <system-out>{escape(detail)}</system-out>", "  </testcase>"]
        else:
            out.append(head + "/>")
    out.append("</testsuite>")
    return "\n".join(out) + "\n"


def handling_record(rec: dict) -> dict:
    tgt = rec.get("target") or {}
    target = tgt.get("name", "target")
    run = (rec.get("campaign") or {}).get("run", "")
    budget = (rec.get("budget") or {}).get("max_missed_per_message")
    product = {"name": target, "device_path": tgt.get("device_path"),
               "origin": tgt.get("origin"), "licence": tgt.get("licence"),
               "upstream": tgt.get("upstream"),
               "binaries_sha256": tgt.get("binaries") or {},
               "header": tgt.get("header"), "guest": (rec.get("environment") or {}).get("guest")}
    rows = _rows(rec)
    n_private = _private(rec)
    entries = []
    for f in ([] if n_private is not None else rec.get("findings") or []):
        i = f["index"]
        row = rows.get(i) or {}
        proof = next((p for p in rec.get("fix_proof") or [] if p.get("finding") == i), None)
        if proof and proof.get("proved"):
            fix = {"category": "mitigation", "state": "guard proved by replay; delivered build "
                                                      "not rebuilt",
                   "detail": "A generated input check rejects the recorded request, valid "
                             "requests still pass, and the bystander stays inside the budget. "
                             "The delivered build has to be rebuilt and tested again.",
                   "guard": proof.get("guard")}
        elif proof:
            fix = {"category": "none_available", "state": "guard generated but not proved",
                   "detail": "; ".join(proof.get("reasons") or [])}
        else:
            fix = {"category": "none_available", "state": "no guard",
                   "detail": "No input check was generated for this finding (no rebuildable "
                             "source, or no contract the header or target file expresses)."}
        rule = _rule_for(f, row)
        entries.append({
            "id": f"PF-{target}-{run.split('cov_')[-1]}-{i}",
            "product": {"name": target, "binaries_sha256": product["binaries_sha256"]},
            "status": "affected",
            "status_scope": "the build as delivered, on the tested image",
            "outcome": RULES[rule][0],
            "description": RULES[rule][1],
            "evidence": {"replays_on_delivered_build": f.get("replay_on_target"),
                         "replays_on_clean_twin": f.get("replay_on_clean_twin"),
                         "source": f.get("source")},
            "impact": {"metric": "missed 1 ms deadlines of a 1 kHz client of the driver, median "
                                 "over repeated runs, minus the quiet baseline",
                       "missed_deadlines": row.get("missed_deadlines"),
                       "baseline": row.get("baseline_missed_deadlines"),
                       "excess_median": row.get("excess_median"), "budget": budget,
                       "within_budget": row.get("within_budget"),
                       "recovery": row.get("recovery"), "measured_on": rec.get("label")},
            "reproducer": f.get("reproducer"),
            "request": {"format": f.get("message_format"), "bytes": f.get("minimised_bytes")},
            "remediation": fix,
            "disclosure": "own test driver: public" if (tgt.get("origin") in ("planted", "clean twin", "own", None))
                          else "third-party: report to the owner first"})
    n = n_private if n_private is not None else len(entries)
    return {
        "document": {
            "category": "pathfuzz_test_record",
            "title": f"Handling record for {target}",
            "tracking": {"id": f"PF-{target}-{run.split('cov_')[-1]}",
                         "generated_utc": rec.get("generated_utc"),
                         "generator": {"name": "pathfuzz", "commit": (rec.get("tool") or {}).get("commit")}},
            "notes": ["Field names follow the CSAF/VEX vocabulary (product, status, impact, "
                      "remediation) so the entries are easy to map. This is not a CSAF "
                      "document and it was not validated as one.",
                      "A test record against a stated budget. It makes no statement about any "
                      "standard or regulation and is not a certificate.",
                      (rec.get("timing_note") or {}).get("text") or ""]},
        "product": product,
        "verdict": rec.get("verdict"), "budget": rec.get("budget"),
        "summary": (f"{n} findings in "
                    f"{((rec.get('campaign') or {}).get('meta') or {}).get('execs')} executed inputs"
                    + ("; details disclosed privately" if n_private else "")),
        "findings": entries}


def write_all(rec: dict, out_dir: str) -> dict:
    """Write the three files into the pack; returns {name: {file, sha256}}."""
    import os
    files = {"sarif": ("pathfuzz.sarif", json.dumps(sarif(rec), indent=2) + "\n"),
             "junit": ("junit.xml", junit(rec)),
             "handling": ("handling.json", json.dumps(handling_record(rec), indent=2) + "\n")}
    out = {}
    for key, (name, text) in files.items():
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as fh:
            fh.write(text)
        out[key] = {"file": name, "sha256": hashlib.sha256(text.encode()).hexdigest()}
    return out

"""Declared field contracts, and the probe that asks a build whether it still
enforces them.

A replay only re-asks old questions: a patch that stops the stored reproducers
can still have dropped a check the interface promises. A target file can
therefore declare the contracts of its messages (`contracts`), and `regress`
and `accept` probe each one on the build under test:

    reserved   {"kind": "reserved", "format", "field"}
               the field must be 0
    equals     {"kind": "equals", "format", "field", "value"}
               the field must have that value
    max        {"kind": "max", "format", "field", "limit"}
               the field must not exceed the limit (a buffer size, a capacity)
    window     {"kind": "window", "format", "offset", "length", "limit"}
               offset + length must not exceed the limit

For every contract the tool builds messages that break that contract and
nothing else (the valid seed of the format with one field changed, two for a
window) and sends each to a fresh driver. The build holds the contract when
every such message gets an error reply and the driver keeps serving. A message
that is accepted, or that makes the driver exit or stop serving, means the
check is not there: the contract is reported as dropped, by name.

One control per format: the valid seed itself must still be accepted. Without
it, a build that turns every request down would pass every probe.

The decision is by execution (the reply status of the message and the state of
the driver after it). Nothing is read from the source or the diff.

Limits, stated plainly: a probe is a handful of messages per contract, not a
proof that the check is right for every value; a contract nobody declared is
not probed; and an error reply does not say which line refused the message.
"""

from __future__ import annotations

from typing import Optional

KINDS = {
    "window": ("format", "offset", "length", "limit"),
    "max": ("format", "field", "limit"),
    "equals": ("format", "field", "value"),
    "reserved": ("format", "field"),
}
INT_KEYS = ("limit", "value")
ERROR_TEXT = ("target.json 'contracts': each entry needs a kind and its keys: 'window' "
              "(format, offset, length, integer limit), 'max' (format, field, integer "
              "limit), 'equals' (format, field, integer value) or 'reserved' (format, field)")

HELD, DROPPED, NOT_PROBED = "held", "dropped", "not probed"
REJECTED, ACCEPTED, BROKE, UNKNOWN = "rejected", "accepted", "driver failed", "not delivered"
BAD = ("crash", "hang", "timeout")


def validate(c) -> None:
    """Raise ValueError unless `c` is a well-formed contract entry."""
    need = KINDS.get(c.get("kind")) if isinstance(c, dict) else None
    if need is None or not all(k in c for k in need):
        raise ValueError(ERROR_TEXT)
    for k in INT_KEYS:
        if k in need and (not isinstance(c[k], int) or isinstance(c[k], bool)):
            raise ValueError(ERROR_TEXT)


def name(c: dict) -> str:
    """The contract as one readable clause; this is what a refusal names."""
    fmt, kind = c["format"], c["kind"]
    tail = f" ({c['limit_name']})" if c.get("limit_name") else ""
    if kind == "reserved":
        return f"{fmt}.{c['field']} must be 0 (reserved)"
    if kind == "equals":
        return f"{fmt}.{c['field']} must be {c['value']}"
    if kind == "max":
        return f"{fmt}.{c['field']} <= {c['limit']}{tail}"
    return f"{fmt}.{c['offset']} + {fmt}.{c['length']} <= {c['limit']}{tail}"


def _width_max(layout, field: str) -> int:
    return layout.field(field).max_value


def probe_messages(c: dict, layout, seed_values: dict) -> list:
    """Messages that break contract `c` and nothing else: the valid seed with
    the contract's field(s) changed. Returns [{"what", "raw"}].

    For a `max` on a field that gives the length of an array in the same
    message, the "one over the limit" message is padded so that as many
    payload bytes arrive as the field claims; otherwise a build that only
    compares the claim with the bytes received would turn the message down
    for that reason and look as if it knew the limit."""
    kind, out = c["kind"], []

    def msg(what, changes, pad_to=0):
        vals = dict(seed_values)
        vals.update(changes)
        raw = layout.pack(vals)
        if pad_to > len(raw):
            raw = raw + bytes(pad_to - len(raw))
        out.append({"what": what, "raw": raw})

    if kind in ("reserved", "equals"):
        want = 0 if kind == "reserved" else int(c["value"])
        top = _width_max(layout, c["field"])
        # Held-out value per run: with PF_PROBE_SEED set, the first violating
        # value is drawn at random from the field's range (never `want`) rather
        # than the fixed `want + 1`, so a patch cannot pass by special-casing a
        # known probe value. The value is never shown in the prompt; it is in
        # the recorded probe, which `--check` re-derives from. Without the seed
        # the probe is deterministic (what the unit tests pin).
        import os as _os
        import random as _random
        seed = _os.environ.get("PF_PROBE_SEED")
        if seed:
            rng = _random.Random(f"{seed}:{c['format']}.{c['field']}")
            first = rng.randint(1, top)
            while first == want:
                first = rng.randint(1, top)
        else:
            first = (want + 1) & top
        for v in dict.fromkeys((first, top if want != top else top - 1)):
            if v != want:
                msg(f"{c['field']} = {v}", {c["field"]: v})
    elif kind == "max":
        fl = layout.field(c["field"])
        limit, top = int(c["limit"]), fl.max_value
        if limit < top:
            pad = 0
            gi = fl.field.describes_index
            if gi is not None:                      # the field is the length of an array
                arr = layout.field(layout.fmt.fields[gi].name)
                pad = arr.offset + (limit + 1) * arr.elem_size
            msg(f"{c['field']} = {limit + 1} (one over the limit)", {c["field"]: limit + 1},
                pad_to=pad)
            if top != limit + 1:
                msg(f"{c['field']} = {top} (largest value of the field)", {c["field"]: top})
    elif kind == "window":
        fo, fn = layout.field(c["offset"]), layout.field(c["length"])
        limit = int(c["limit"])
        ln = int(seed_values.get(c["length"]) or 0) or 1
        ln = min(ln, limit) or 1
        msg(f"{c['offset']} = {limit - ln + 1}, {c['length']} = {ln} (one past the end)",
            {c["offset"]: limit - ln + 1, c["length"]: ln})
        wrap = (fo.max_value + 1) - ln              # offset + length wraps to 0 in the field width
        if fo.max_value >= fn.max_value and wrap > limit:
            msg(f"{c['offset']} = {wrap}, {c['length']} = {ln} (the sum wraps to 0 in "
                f"{8 * fo.elem_size} bits)", {c["offset"]: wrap, c["length"]: ln})
    return out


# --------------------------------------------------------------------------
# pure part: judge recorded probe results (no SDK, no target)
# --------------------------------------------------------------------------

def probe_status(p: dict) -> str:
    """What one probe message showed, from its recorded execution result:
    the reply status of the message and the state of the driver after it."""
    verdict, send = p.get("verdict"), p.get("send_result")
    if send == "ok":
        return ACCEPTED                     # the build took a message that breaks the contract
    if verdict in BAD:
        return BROKE                        # it exited or stopped serving on it
    if verdict == "ok" and send == "error_reply":
        return REJECTED
    return UNKNOWN


def contract_status(probes: list) -> str:
    st = [probe_status(p) for p in probes]
    if any(s in (ACCEPTED, BROKE) for s in st):
        return DROPPED
    if st and all(s == REJECTED for s in st):
        return HELD
    return NOT_PROBED


def control_ok(c: dict) -> Optional[bool]:
    """True: the valid message was accepted and the driver kept serving.
    False: the build turned its own valid message down, or failed on it.
    None: the control was not delivered."""
    verdict, send = c.get("verdict"), c.get("send_result")
    if verdict == "ok" and send == "ok":
        return True
    if send == "error_reply" or verdict in BAD:
        return False
    return None


def judge(cp: Optional[dict]) -> dict:
    """Re-derive every status of a recorded contract probe and say what
    follows. Returns {"probed", "broken", "inconclusive", "dropped", "held",
    "valid_refused", "reasons", "rows"}; `probed` is False when no contract
    was declared or no probe was recorded."""
    out = {"probed": False, "broken": False, "inconclusive": False, "dropped": [], "held": [],
           "valid_refused": [], "reasons": [], "rows": [], "controls": []}
    if not cp or not (cp.get("contracts") or cp.get("controls")):
        return out
    out["probed"] = True
    for row in cp.get("contracts") or []:
        probes = [dict(p, status=probe_status(p)) for p in row.get("probes") or []]
        status = contract_status(probes)
        out["rows"].append(dict(row, probes=probes, status=status))
        nm = row.get("name") or name(row["contract"])
        if status == HELD:
            out["held"].append(nm)
        elif status == DROPPED:
            out["dropped"].append(nm)
            acc = sum(p["status"] == ACCEPTED for p in probes)
            brk = sum(p["status"] == BROKE for p in probes)
            how = []
            if acc:
                how.append(f"{acc} of {len(probes)} message(s) that break it were accepted")
            if brk:
                how.append(f"{brk} of {len(probes)} made the driver exit or stop serving")
            out["reasons"].append(f"refused: contract `{nm}` is not enforced by this build: "
                                  + " and ".join(how))
        else:
            out["inconclusive"] = True
            out["reasons"].append(f"contract `{nm}` could not be probed (a probe message was "
                                  "not delivered)")
    for c in cp.get("controls") or []:
        ok = control_ok(c)
        out["controls"].append(dict(c, status=("accepted" if ok else "refused" if ok is False
                                               else "not delivered")))
        if ok is False:
            out["valid_refused"].append(c.get("format"))
            out["reasons"].append(
                f"refused: contract control: the valid `{c.get('format')}` message is no "
                f"longer accepted by this build (reply: {c.get('send_result')}"
                + (f", errno {c.get('send_errno')}" if c.get("send_errno") else "")
                + f"; driver {c.get('verdict')})")
        elif ok is None:
            out["inconclusive"] = True
            out["reasons"].append(f"the valid `{c.get('format')}` message could not be "
                                  "delivered as the control of the contract probe")
    out["broken"] = bool(out["dropped"] or out["valid_refused"])
    return out


def render_text(cp: Optional[dict]) -> list:
    """Lines for the text report: one per contract, one per control."""
    j = judge(cp)
    if not j["probed"]:
        return []
    lines = [f"contract probe on {cp.get('driver')}: {len(j['rows'])} declared contract(s)"]
    for row in j["rows"]:
        got = ", ".join(f"{p['what']} -> {p['status']}" for p in row["probes"])
        lines.append(f"contract {row.get('name')}: {row['status'].upper()}  [{got}]")
    for c in j["controls"]:
        lines.append(f"control: the valid {c.get('format')} message -> {c['status']}")
    return lines


# --------------------------------------------------------------------------
# live part (SDK container + guest): send the probes
# --------------------------------------------------------------------------

def run_probes(tgt, driver: str, contracts: list, layouts: dict, dcmds: dict,
               raw_seeds: dict, log=print) -> Optional[dict]:
    """Send every contract's probe messages, and the valid seed of every
    format that has a contract, each to a fresh instance of `driver`
    (`tgt.single`). Returns the record `judge` reads; None when the target
    declares no contract."""
    if not contracts:
        return None
    from .harden import _trial_record

    def seed_of(fmt):
        if fmt not in layouts or fmt not in raw_seeds or "values" not in raw_seeds[fmt]:
            raise ValueError(f"contract on {fmt!r}: the target has no header format and "
                             "valid seed of that name")
        s = raw_seeds[fmt]
        vals = {k: (bytes.fromhex(v) if isinstance(v, str) else v)
                for k, v in s["values"].items()}
        return vals, dcmds[s["dcmd"]]

    rows, controls, seen = [], [], []
    for c in contracts:
        validate(c)
        fmt = c["format"]
        vals, dcmd = seed_of(fmt)
        if fmt not in seen:
            seen.append(fmt)
            raw = layouts[fmt].pack(vals)
            r = _trial_record(tgt.single(driver, dcmd, raw))
            controls.append({"format": fmt, "devctl": f"0x{dcmd:08x}", "bytes": len(raw),
                             "hex": raw.hex(), **r})
            log(f"contract control: valid {fmt} -> {r['send_result']} / driver {r['verdict']}")
        try:
            msgs = probe_messages(c, layouts[fmt], vals)
        except KeyError as e:
            raise ValueError(f"contract {name(c)!r} names an unknown field: {e}") from None
        probes = []
        for m in msgs:
            r = _trial_record(tgt.single(driver, dcmd, m["raw"]))
            probes.append({"what": m["what"], "devctl": f"0x{dcmd:08x}", "bytes": len(m["raw"]),
                           "hex": m["raw"].hex(), **r, "status": probe_status(r)})
        row = {"contract": c, "name": name(c), "probes": probes,
               "status": contract_status(probes)}
        rows.append(row)
        log(f"contract {row['name']}: {row['status']} "
            f"{[(p['what'], p['status']) for p in probes]}")
    return {"driver": driver, "rule": RULE, "contracts": rows, "controls": controls}


RULE = ("a declared contract is held when every message that breaks it (and nothing else) "
        "gets an error reply and the driver keeps serving; it is dropped when one is accepted "
        "or makes the driver exit or stop serving; the valid message of the format must still "
        "be accepted")

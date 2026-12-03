"""Harden-and-prove: from a finding to a guard, and from a guard to a proof.

Step 1 (host, pure): compare the minimised message with the compiler-proved
layout and find which *length contract* it breaks — a length/count field whose
value exceeds the buffer it governs, or exceeds the bytes that actually arrived.
From that, emit a small C guard (`pf_guard.h`): validation to run in the
resource manager's devctl handler before it touches the payload.

Step 2 (live, `prove`): compile the guard into the driver, replay the unchanged
reproducer and require all of:

    - the reproducer now gets an error reply and the driver keeps answering;
    - the valid seed messages are still accepted (the guard did not break
      normal traffic);
    - the 1 kHz bystander's median excess over its quiet baseline is inside the
      budget.

Scope, stated plainly: the guard is derived from the header and the finding, and
it is proved for the listed reproducers on a driver whose source can be rebuilt.
It is not a proof for all inputs, and a finding that breaks no header-derivable
contract gets no guard (it is reported as not covered).
"""

from __future__ import annotations

import os
import re
import struct
import subprocess
from dataclasses import dataclass, field as dc_field
from typing import Optional

from .extractor import Role
from .layout import Layout

EINVAL = 22


@dataclass
class GuardInput:
    finding: int            # 1-based index in the report
    verdict: str
    format_name: str
    dcmd: int
    raw: bytes              # the minimised message


@dataclass
class Guard:
    text: str
    covered: list = dc_field(default_factory=list)      # findings the guard addresses
    uncovered: list = dc_field(default_factory=list)    # findings with no derivable contract
    checks: list = dc_field(default_factory=list)       # human-readable list of emitted checks


def _decl(name: str) -> str:
    return name if name.endswith("_t") else f"struct {name}"


def _governing_fields(layout: Layout):
    """(length_or_count FieldLayout, governed array FieldLayout) pairs."""
    for fl in layout.fields:
        f = fl.field
        if f.role in (Role.LENGTH, Role.COUNT) and f.describes_index is not None \
                and not f.is_array and not f.is_pointer:
            gov = layout.fields[f.describes_index]
            if gov.field.is_array and gov.count > 1:
                yield fl, gov


def violations(layout: Layout, raw: bytes) -> list:
    """Length contracts of `layout` that the message `raw` breaks.

    `raw` is the devctl payload as sent, so len(raw) is what the handler would
    see as received. A field that lies beyond the end of `raw` is not judged."""
    out = []
    for fl, gov in _governing_fields(layout):
        if fl.offset + fl.size > len(raw):
            continue
        value = struct.unpack_from("<" + fl.code.upper(), raw, fl.offset)[0]
        unit = 1 if fl.field.role is Role.LENGTH else gov.elem_size
        capacity = gov.size // unit
        arrived = max(0, len(raw) - gov.offset) // unit
        trailing = gov is layout.fields[-1]
        kinds = []
        if value > capacity:
            kinds.append("exceeds_governed")
        if trailing and value > arrived:
            kinds.append("exceeds_received")
        if kinds:
            out.append({"field": fl.field.name, "governs": gov.field.name, "value": value,
                        "governed_size": capacity, "received": arrived,
                        "role": fl.field.role.value, "trailing": trailing, "kinds": kinds})
    return out


def window_violations(layout: Layout, raw: bytes, contracts: Optional[list]) -> list:
    """Window contracts (`offset + length <= limit`) that the message breaks.

    A window bound lives in the driver, not in the message struct, so the header
    cannot express it; target.json names it (`contracts`, kind "window"). The
    sum is evaluated here in unbounded integers. `wraps_32bit` records that the
    same sum in 32 bits lands back inside the limit, which is how a handler that
    adds first and compares second lets the message through."""
    out = []
    for c in contracts or []:
        if c.get("kind") != "window" or c.get("format") != layout.fmt.name:
            continue
        try:
            fo, fn = layout.field(c["offset"]), layout.field(c["length"])
        except (KeyError, StopIteration, ValueError) as e:
            raise ValueError(f"window contract names an unknown field: {c}") from e
        if max(fo.offset + fo.size, fn.offset + fn.size) > len(raw):
            continue
        off = struct.unpack_from("<" + fo.code.upper(), raw, fo.offset)[0]
        ln = struct.unpack_from("<" + fn.code.upper(), raw, fn.offset)[0]
        limit = int(c["limit"])
        if off + ln > limit:
            out.append({"offset_field": fo.field.name, "length_field": fn.field.name,
                        "offset": off, "length": ln, "limit": limit,
                        "limit_name": c.get("limit_name") or "",
                        "wraps_32bit": ((off + ln) & 0xFFFFFFFF) <= limit})
    return out


def bound_violations(layout: Layout, raw: bytes, contracts: Optional[list]) -> list:
    """Upper-bound contracts (`field <= limit`) that the message breaks.

    Like a window, such a limit lives in the driver (a capacity, a table size),
    so target.json names it (`contracts`, kind "max"). A field that did not
    arrive is not judged."""
    out = []
    for c in contracts or []:
        if c.get("kind") != "max" or c.get("format") != layout.fmt.name:
            continue
        try:
            fl = layout.field(c["field"])
        except (KeyError, StopIteration, ValueError) as e:
            raise ValueError(f"max contract names an unknown field: {c}") from e
        if fl.offset + fl.size > len(raw):
            continue
        value = struct.unpack_from("<" + fl.code.upper(), raw, fl.offset)[0]
        limit = int(c["limit"])
        if value > limit:
            out.append({"field": fl.field.name, "value": value, "limit": limit,
                        "limit_name": c.get("limit_name") or ""})
    return out


# --------------------------------------------------------------------------
# text from the target file that ends up in the generated C
# --------------------------------------------------------------------------

_IDENT = re.compile(r"[A-Za-z_]\w*\Z")
_DEFINE = re.compile(r"^[ \t]*#[ \t]*define[ \t]+([A-Za-z_]\w*)(?![\w(])", re.M)
# sizeof data[] | sizeof data | sizeof(data) | sizeof (data[]) | sizeof(m->data)
_SIZEOF_FIELD = re.compile(
    r"sizeof\s*(?:\(\s*(?:m\s*->\s*)?([A-Za-z_]\w*)\s*(?:\[\s*\])?\s*\)"
    r"|(?:m\s*->\s*)?([A-Za-z_]\w*)\s*(?:\[\s*\])?)\Z")


def header_macros(header_path: str) -> set:
    """Object-like macro names `#define`d in the header itself (not in the
    headers it includes). A `limit_name` is used as C only when it is one."""
    if not header_path:
        return set()
    with open(header_path, encoding="utf-8", errors="replace") as fh:
        return set(_DEFINE.findall(fh.read()))


def _comment(text) -> str:
    """Text safe inside a C block comment."""
    return str(text).replace("*/", "* /").replace("/*", "/ *").replace("\n", " ")


def _c_string(text) -> str:
    """Text safe inside a C string literal (without the quotes)."""
    out = []
    for ch in str(text):
        if ch in "\\\"":
            out.append("\\" + ch)
        elif " " <= ch <= "~":
            out.append(ch)
        else:
            out.append("?")
    return "".join(out)


@dataclass
class _Limit:
    expr: str                  # C expression the check compares with, inside the guard function
    assert_expr: str = ""      # file-scope constant to _Static_assert against the number ("" = none)
    label: str = ""            # how comments and the check list name the limit


def _limit(c: dict, lay: Layout, decl: str, macros: Optional[set]) -> _Limit:
    """Turn a contract's `limit` and optional `limit_name` into C.

    `limit_name` is free text in target.json (targets/README.md). It becomes C
    only in two forms the generator can check:

      - a macro `#define`d in the target's header (`RING_CAPACITY`): the
        check compares with the macro and a _Static_assert ties it to `limit`;
      - `sizeof <field>` of the same message, written `sizeof data[]`,
        `sizeof data`, `sizeof(data)` or `sizeof(m->data)`: the size is known
        from the layout, so a disagreement with `limit` is an error here, and
        the guard compares with `sizeof(m-><field>)`.

    Any other text (a phrase, an identifier the header does not define, a
    number) is a label: the check uses the number and the text appears only
    in comments."""
    limit = int(c["limit"])
    name = str(c.get("limit_name") or "").strip()
    number = f"{limit}u"
    if not name:
        return _Limit(number, "", str(limit))
    m = _SIZEOF_FIELD.match(name)
    if m:
        fname = m.group(1) or m.group(2)
        try:
            fl = lay.field(fname)
        except (KeyError, StopIteration, ValueError):
            fl = None
        if fl is not None:
            if fl.size != limit:
                raise ValueError(
                    f"target.json contract {c.get('kind')} on {lay.fmt.name}: limit {limit} "
                    f"but {name!r} is {fl.size} bytes in the header")
            return _Limit(f"sizeof(m->{fname})",
                          f"sizeof(((const {decl} *)0)->{fname})", name)
    if _IDENT.match(name) and macros and name in macros:
        return _Limit(name, name, name)
    return _Limit(number, "", name)


def emit_guard(layouts: dict, inputs: list, target: str = "", run: str = "",
               contracts: Optional[list] = None, macros: Optional[set] = None) -> Guard:
    """Render `pf_guard.h` for the given findings.

    `macros` are the names `#define`d in the target's header
    (`header_macros`); a contract's `limit_name` is pasted as C only when it is
    one of them or a `sizeof` of a field of the message (`_limit`)."""
    by_fmt: dict = {}          # format -> {"dcmds": set, "fields": {name: violation}, "notes": []}
    covered, uncovered, checks = [], [], []
    for gi in inputs:
        lay = layouts.get(gi.format_name)
        vs = violations(lay, gi.raw) if lay else []
        ws = window_violations(lay, gi.raw, contracts) if lay else []
        bs = bound_violations(lay, gi.raw, contracts) if lay else []
        if not vs and not ws and not bs:
            uncovered.append(gi.finding)
            continue
        covered.append(gi.finding)
        slot = by_fmt.setdefault(gi.format_name, {"dcmds": set(), "fields": {}, "notes": [],
                                                  "windows": {}, "bounds": {}})
        slot["dcmds"].add(gi.dcmd)
        for v in vs:
            slot["fields"].setdefault(v["field"], v)
            slot["notes"].append(
                f"finding {gi.finding} ({gi.verdict}): {v['field']} = {v['value']} but "
                f"{v['governs']} holds {v['governed_size']} and {v['received']} arrived")
        for w in ws:
            slot["windows"].setdefault((w["offset_field"], w["length_field"]), w)
            slot["notes"].append(
                f"finding {gi.finding} ({gi.verdict}): {w['offset_field']} = {w['offset']} plus "
                f"{w['length_field']} = {w['length']} leaves the {w['limit']}-byte window"
                + (" (the 32-bit sum wraps back inside it)" if w["wraps_32bit"] else ""))
        for b in bs:
            slot["bounds"].setdefault(b["field"], b)
            slot["notes"].append(
                f"finding {gi.finding} ({gi.verdict}): {b['field']} = {b['value']} but the "
                f"limit is {b['limit_name'] or b['limit']}"
                + (f" ({b['limit']})" if b["limit_name"] else ""))
        for w in ws:
            w["c"] = _limit(dict(w, kind="window"), lay, _decl(gi.format_name), macros)
        for b in bs:
            b["c"] = _limit(dict(b, kind="max"), lay, _decl(gi.format_name), macros)

    L = ["/*",
         " * pf_guard.h — generated by Pathfuzz (harden-and-prove).",
         f" * target: {_comment(target or '?')}   run: {_comment(run or '?')}",
         " *",
         " * Input validation for the devctl handler, derived from the message header,",
         " * the contracts named in target.json and the findings listed below. Call",
         " * pf_guard_devctl() before the handler reads the payload (or paste the",
         " * checks into the handler):",
         " *",
         " *     int g = pf_guard_devctl(msg->i.dcmd, _DEVCTL_DATA(msg->i), received);",
         " *     if (g != EOK) return g;",
         " *",
         " * `received` is the number of payload bytes that actually arrived, taken",
         " * from the kernel (ctp->info.srcmsglen - sizeof(io_devctl_t)), never from a",
         " * field of the message.",
         " *",
         " * Proved only by replaying the listed reproducers; not a proof for all inputs.",
         " * Include after the header that declares the message structs.",
         " */",
         "#ifndef PF_GUARD_GENERATED_H",
         "#define PF_GUARD_GENERATED_H",
         "#include <errno.h>",
         "#include <stddef.h>",
         "#include <stdint.h>",
         ""]
    cases = []
    for name, slot in by_fmt.items():
        lay = layouts[name]
        decl = _decl(name)
        fn = f"pf_guard_{name}"
        for n in slot["notes"]:
            L.append(f"/* {_comment(n)} */")
        for x in list(slot["windows"].values()) + list(slot["bounds"].values()):
            lc = x["c"]
            if lc.assert_expr:
                L.append(f"_Static_assert({lc.assert_expr} == {x['limit']}, "
                         f"\"target.json limit differs from {_c_string(lc.label)} in the header\");")
            elif x["limit_name"]:
                L.append(f"/* limit {x['limit']}: \"{_comment(x['limit_name'])}\" in target.json is "
                         "not a macro of the header nor a sizeof of a field; the number is used */")
        L.append(f"static inline int {fn}(const {decl} *m, size_t received)")
        L.append("{")
        if slot["fields"]:
            first_gov = min((lay.field(v["governs"]) for v in slot["fields"].values()),
                            key=lambda g: g.offset)
            L.append(f"    if (received < offsetof({decl}, {first_gov.field.name}))")
            L.append("        return EINVAL;   /* the fixed part did not arrive */")
            checks.append(f"{name}: fixed part must have arrived")
        for w in slot["windows"].values():
            o, n = w["offset_field"], w["length_field"]
            lim = w["c"].expr
            last = max(lay.field(o), lay.field(n), key=lambda x: x.offset)
            L.append(f"    if (received < offsetof({decl}, {last.field.name}) + "
                     f"sizeof(m->{last.field.name}))")
            L.append("        return EINVAL;   /* the window fields did not arrive */")
            L.append(f"    if (m->{o} > {lim} || m->{n} > {lim} - m->{o})")
            L.append(f"        return EINVAL;   /* {o} + {n} leaves the window; asked without "
                     "a sum that can overflow */")
            checks.append(f"{name}: window {o} + {n} <= {w['c'].label} "
                          "(no overflowing sum)")
        for b in slot["bounds"].values():
            f = b["field"]
            lim = b["c"].expr
            L.append(f"    if (received < offsetof({decl}, {f}) + sizeof(m->{f}))")
            L.append(f"        return EINVAL;   /* {f} did not arrive */")
            L.append(f"    if (m->{f} > {lim})")
            L.append(f"        return EINVAL;   /* {f} is above the limit the driver can meet */")
            checks.append(f"{name}.{f} <= {b['c'].label}")
        for v in slot["fields"].values():
            f, g = v["field"], v["governs"]
            cap = (f"sizeof(m->{g})" if v["role"] == "length"
                   else f"sizeof(m->{g}) / sizeof(m->{g}[0])")
            L.append(f"    if (m->{f} > {cap})")
            L.append(f"        return EINVAL;   /* {f} exceeds the buffer it governs */")
            checks.append(f"{name}.{f} <= size of {g}")
            if v["trailing"]:
                arrived = f"received - offsetof({decl}, {g})"
                if v["role"] != "length":
                    arrived = f"({arrived}) / sizeof(m->{g}[0])"
                L.append(f"    if (m->{f} > {arrived})")
                L.append(f"        return EINVAL;   /* {f} exceeds the bytes received */")
                checks.append(f"{name}.{f} <= bytes of {g} actually received")
        L += ["    return EOK;", "}", ""]
        for d in sorted(slot["dcmds"]):
            cases.append(f"    case 0x{d:08x}u: return {fn}((const {decl} *)data, received);")
    if uncovered:
        L.append("/* not covered: finding(s) " + ", ".join(map(str, uncovered)) +
                 " break no length contract derivable from the header and no contract "
                 "named in target.json; they need a hand-written check. */")
    L += ["static inline int pf_guard_devctl(unsigned dcmd, const void *data, size_t received)",
          "{",
          "    (void)data; (void)received;",
          "    switch (dcmd) {"] + cases + [
          "    default: return EOK;      /* other commands: unchanged */",
          "    }",
          "}",
          "",
          "#endif /* PF_GUARD_GENERATED_H */",
          ""]
    return Guard("\n".join(L), covered, uncovered, checks)


def judge_proof(finding: int, replays: list, seeds: list, rt_cost: Optional[dict],
                budget: int, guard_file: str = "", guard_c: str = "") -> dict:
    """Decide whether a guard is proved for one finding. Pure: the inputs are
    execution results (replay verdicts + send results, seed results, priced
    bystander cost); nothing is inferred."""
    reasons = []
    rejected = bool(replays) and all(
        r.get("verdict") == "ok" and r.get("send_result") == "error_reply" for r in replays)
    if not rejected:
        if any(r.get("verdict") != "ok" for r in replays):
            reasons.append("the driver did not survive the reproducer on the guarded build")
        else:
            reasons.append("the reproducer was not rejected by the guarded build")
    ok_seeds = [s for s in seeds if s.get("verdict") == "ok" and s.get("send_result") == "ok"]
    if len(ok_seeds) != len(seeds):
        reasons.append("the guard rejected a valid seed message")
    excess = (rt_cost or {}).get("excess_missed_median")
    if excess is None:
        reasons.append("bystander cost on the guarded build was not measured")
    elif excess > budget:
        reasons.append(f"bystander median excess {excess} is over the budget {budget}")

    def describe(r):
        if r.get("verdict") != "ok":
            return f"driver {r.get('verdict')}"
        if r.get("send_result") == "error_reply":
            return f"rejected (errno {r.get('send_errno')}), driver answering"
        return f"not rejected ({r.get('send_result')})"

    return {"finding": finding, "guard_file": guard_file, "guard_c": guard_c,
            "replay_guarded": [describe(r) for r in replays],
            "valid_seeds_ok": f"{len(ok_seeds)}/{len(seeds)}",
            "rt_cost": rt_cost, "budget": budget,
            "proved": not reasons, "reasons": reasons}


# --------------------------------------------------------------------------
# live part (needs the SDK container + a running guest)
# --------------------------------------------------------------------------

def _sh(args):
    p = subprocess.run(args, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"{args} failed ({p.returncode}):\n{p.stdout}\n{p.stderr}")
    return p.stdout + p.stderr


def _trial_record(t) -> dict:
    import json
    send = {}
    if t.kv.get("SEND", "").startswith("{"):
        send = json.loads(t.kv["SEND"])
    return {"verdict": t.verdict.value, "send_result": send.get("result"),
            "send_errno": send.get("errno")}


def build_guarded(guard: Guard, run_dir: str, guard_build: str, guard_binary: str,
                  out_bin: str, in_container: str, target) -> str:
    """Write guards/pf_guard.h, rebuild the driver with it, push it. Returns the
    guard path."""
    gdir = os.path.join(run_dir, "guards")
    os.makedirs(gdir, exist_ok=True)
    gpath = os.path.join(gdir, "pf_guard.h")
    with open(gpath, "w", encoding="utf-8") as fh:
        fh.write(guard.text)
    _sh([in_container, guard_build.replace("{guard_h}", gpath)])
    target.put([os.path.join(out_bin, guard_binary)])
    return gpath


def prove(target, guard: Guard, guard_path: str, guard_binary: str, findings: list,
          inputs: list, seeds: list, budget: int, rt_runs: int, run_dir: str,
          out_bin: str, in_container: str, repo: str, log=print) -> list:
    """Replay every covered finding's reproducer on the guarded build and price
    it. `findings` are the report dicts (with `reproducer` paths), `inputs` the
    matching GuardInputs, `seeds` [(name, dcmd, bytes)] valid messages."""
    from . import confirm
    seed_recs = []
    for name, dcmd, raw in seeds:
        r = _trial_record(target.single(guard_binary, dcmd, raw))
        r["name"] = name
        seed_recs.append(r)
    log(f"guarded build: valid seeds {[(s['name'], s['send_result']) for s in seed_recs]}")
    proofs = []
    rel_guard = os.path.relpath(guard_path, repo)
    for f, gi in zip(findings, inputs):
        if gi.finding not in guard.covered:
            proofs.append({"finding": gi.finding, "guard_file": None, "guard_c": "",
                           "replay_guarded": [], "valid_seeds_ok": "–", "rt_cost": None,
                           "budget": budget, "proved": False,
                           "reasons": ["this message breaks no length contract derivable from "
                                       "the header and no window or limit contract named in "
                                       "target.json; no guard was emitted"]})
            continue
        # the reproducer .c itself, rebuilt and replayed unchanged
        rbin = os.path.join(out_bin, f"proof_repro_{gi.finding}")
        _sh([in_container, f"qcc -Vgcc_ntox86_64 -Wall -o {rbin} {os.path.join(repo, f['reproducer'])}"])
        target.put([rbin])
        replays = [_trial_record(target.replay_bin(guard_binary, f"proof_repro_{gi.finding}"))
                   for _ in range(3)]
        cost = confirm.price(target, guard_binary, gi.dcmd, gi.raw, rt_runs=rt_runs)
        p = judge_proof(gi.finding, replays, seed_recs, cost, budget,
                        guard_file=rel_guard, guard_c=guard.text)
        p["seeds"] = seed_recs
        log(f"proof finding {gi.finding}: {p['replay_guarded']}; excess "
            f"{cost.get('excess_missed_median')} (budget {budget}) -> "
            f"{'proved' if p['proved'] else 'NOT proved: ' + '; '.join(p['reasons'])}")
        proofs.append(p)
    return proofs

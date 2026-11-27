"""Deadline budget, tick by tick: host renderer for rt_client's per-tick log.

`rt_client` (drivers/common/rt_client.c) records, for every 1 ms period, whether
its request was answered on time, answered late, or failed, plus the latency. It
keeps the records in memory and writes them only after the loop, so logging does
not disturb the loop being measured. This module parses that log and draws it:

    render_strip / render_zoom   a terminal strip (ANSI colour or plain ASCII)
    render_html / render_page    an SVG timeline, one panel per run

Two lanes run side by side. Lane A talks to the driver under test; lane B is an
identical loop that talks to an independent, healthy driver and never touches
the one under test. Nothing is synthesised: a tick is drawn exactly as the guest
recorded it, emulator noise included.

Log format (one file per lane):

    # pf-ticks v1 lane=A path=/dev/x period_us=1000 deadline_us=1000 ticks=N start_ns=T
    <tick> <issue_time_us since start> <o|l|f> <latency_us> <wake_late_us>

    o = replied within the deadline, l = replied late, f = failed / no reply.
    wake_late_us = how late the client itself woke up (emulator jitter; shown,
    never charged to the driver).
"""

from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from typing import Optional

from .html_report import CSS, esc

LABEL = "QEMU TCG, emulated"
CODES = {"o": "ok", "l": "late", "f": "fail"}
RANK = {"o": 0, "l": 1, "f": 2}
ASCII = {"o": ".", "l": "l", "f": "X"}
ANSI = {"o": "\x1b[32m█\x1b[0m", "l": "\x1b[33m█\x1b[0m", "f": "\x1b[31m█\x1b[0m"}
WORD = {"o": "on time", "l": "late", "f": "failed"}
FILL = {"o": "var(--good)", "l": "var(--warn)", "f": "var(--crit)"}
HEIGHT = {"o": 0.35, "l": 0.65, "f": 1.0}    # status is also encoded by bar height


@dataclass
class Tick:
    i: int
    t_us: int
    code: str
    lat_us: int
    wake_late_us: int = 0


@dataclass
class Lane:
    name: str
    path: str = ""
    period_us: int = 1000
    deadline_us: int = 1000
    start_ns: int = 0
    ticks: list = dc_field(default_factory=list)
    role: str = ""

    def counts(self) -> dict:
        c = {"ok": 0, "late": 0, "fail": 0}
        for t in self.ticks:
            c[CODES[t.code]] += 1
        return c

    @property
    def missed(self) -> int:
        c = self.counts()
        return c["late"] + c["fail"]

    def rel_us(self, mono_ns: Optional[int]) -> Optional[int]:
        return None if mono_ns is None else (mono_ns - self.start_ns) // 1000

    def index_at(self, mono_ns: Optional[int]) -> Optional[int]:
        """Index of the first tick issued at or after `mono_ns`."""
        rel = self.rel_us(mono_ns)
        if rel is None:
            return None
        for k, t in enumerate(self.ticks):
            if t.t_us >= rel:
                return k
        return len(self.ticks)


def parse_ticklog(text: str, role: str = "") -> Lane:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines or not lines[0].startswith("# pf-ticks v1"):
        raise ValueError("not a pf-ticks v1 log")
    kv = dict(tok.split("=", 1) for tok in lines[0].split()[3:] if "=" in tok)
    lane = Lane(name=kv.get("lane", "?"), path=kv.get("path", ""),
                period_us=int(kv.get("period_us", 1000)),
                deadline_us=int(kv.get("deadline_us", 1000)),
                start_ns=int(kv.get("start_ns", 0)), role=role)
    for ln in lines[1:]:
        p = ln.split()
        if len(p) < 4 or p[2] not in CODES:
            raise ValueError(f"bad tick line: {ln!r}")
        lane.ticks.append(Tick(int(p[0]), int(p[1]), p[2], int(p[3]),
                               int(p[4]) if len(p) > 4 else 0))
    return lane


def outage_after(lane: Lane, event_ns: Optional[int]) -> dict:
    """What happened to this lane from the message onwards (measured, not inferred).

    broke: any failed tick at/after the event. recovered: the lane failed and was
    answering again by its last tick. outage_ms: first failed request -> first
    request answered again (None while still out at the end of the run)."""
    k0 = lane.index_at(event_ns) or 0
    k0 = max(0, k0 - 2)                 # the request in flight when the message landed
    tail = lane.ticks[k0:]
    fails = [t for t in tail if t.code == "f"]
    out = {"broke": bool(fails), "recovered": False, "failed_ticks": len(fails),
           "late_ticks": sum(t.code == "l" for t in tail), "outage_ms": None,
           "first_fail_ms": None}
    if not fails:
        return out
    first, last = fails[0], fails[-1]
    out["first_fail_ms"] = round(first.t_us / 1000.0, 3)
    after = [t for t in tail if t.i > last.i]
    if after:
        out["recovered"] = True
        out["outage_ms"] = round((after[0].t_us - first.t_us) / 1000.0, 1)
    return out


def lane_summary(lane: Lane, event_ns: Optional[int]) -> dict:
    d = dict(lane.counts())
    d.update(outage_after(lane, event_ns))
    d["ticks"] = len(lane.ticks)
    d["missed"] = lane.missed
    d["late_wakeups"] = sum(1 for t in lane.ticks if t.wake_late_us > lane.deadline_us)
    return d


def _sentence(lane: Lane, event_ns: Optional[int]) -> str:
    s = lane_summary(lane, event_ns)
    txt = f"{s['ok']} on time · {s['late']} late · {s['fail']} failed"
    if s["broke"] and s["recovered"]:
        txt += f" — broke at the message, recovered after {s['outage_ms']:.1f} ms"
    elif s["broke"]:
        txt += " — broke at the message and was still out at the end of the run"
    elif event_ns is not None:
        txt += " — no failed request"
    return txt


# --------------------------------------------------------------------------
# evidence on disk: tick logs + lanes.json, so a page can be re-rendered later
# --------------------------------------------------------------------------

ROLE_A = "1 kHz client of the driver under test"
ROLE_B = "1 kHz client of an independent healthy driver; never talks to the one under test"


def save_panel(run_dir: str, tag: str, title: str, lanes_out: dict,
               caption: str = "", roles: Optional[dict] = None) -> dict:
    """Write the raw tick logs of one two-lane run (target.QemuTarget.lanes
    output) into `run_dir` and return its lanes.json entry (with the measured
    per-lane summary)."""
    import os
    roles = roles or {"A": ROLE_A, "B": ROLE_B}
    send = lanes_out.get("send") or {}
    event_ns = send.get("t0_ns")
    sup = lanes_out.get("watchdog")
    if sup:
        from . import watchdog
        caption = (caption + " " + watchdog.describe(sup)).strip()
    entry = {"tag": tag, "title": title, "caption": caption, "event_ns": event_ns,
             "send": send, "driver_exits": lanes_out.get("driver_exits", []),
             "supervisor": sup, "lanes": []}
    for name in sorted(lanes_out.get("ticks", {})):
        fn = f"ticks_{tag}_{name}.log"
        with open(os.path.join(run_dir, fn), "w", encoding="utf-8") as fh:
            fh.write(lanes_out["ticks"][name])
        lane = parse_ticklog(lanes_out["ticks"][name], roles.get(name, ""))
        entry["lanes"].append({"name": name, "role": lane.role, "log": fn,
                               "summary": lane_summary(lane, event_ns)})
    return entry


def write_lanes_json(run_dir: str, entries: list, label: str = LABEL) -> str:
    import json, os
    path = os.path.join(run_dir, "lanes.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"label": label, "panels": entries}, fh, indent=2)
    return path


def load_panels(lanes_json: str) -> list:
    """Rebuild Panels from a lanes.json and the tick logs beside it."""
    import json, os
    base = os.path.dirname(os.path.abspath(lanes_json))
    with open(lanes_json, encoding="utf-8") as fh:
        d = json.load(fh)
    panels = []
    for e in d.get("panels", []):
        lanes = []
        for l in e["lanes"]:
            with open(os.path.join(base, l["log"]), encoding="utf-8") as fh:
                lanes.append(parse_ticklog(fh.read(), l.get("role", "")))
        panels.append(Panel(e["title"], lanes, e.get("event_ns"), e.get("caption", ""),
                            restart_ns=list((e.get("supervisor") or {}).get("restart_ns")
                                            or []),
                            supervisor=e.get("supervisor")))
    return panels


def render_terminal(panels: list, color: bool = True) -> str:
    out = []
    for p in panels:
        out += ["", p.title, render_strip(p.lanes, p.event_ns, color=color,
                                          restart_ns=p.restart_ns)]
        if p.event_ns is not None:
            out.append(render_zoom(p.lanes, p.event_ns, color=color, restart_ns=p.restart_ns))
        for lane in p.lanes:
            out.append(f"Lane {lane.name}: {_sentence(lane, p.event_ns)}")
        if p.supervisor and p.supervisor.get("restarts"):
            from . import watchdog
            out.append("Supervisor: " + watchdog.describe(p.supervisor))
    return "\n".join(out)


# --------------------------------------------------------------------------
# terminal
# --------------------------------------------------------------------------

def _worst(ticks) -> str:
    return max((t.code for t in ticks), key=RANK.get, default="o")


def _row(name: str, cells: list, color: bool, tail: str = "") -> str:
    glyph = ANSI if color else ASCII
    return f"{name:<4}|" + "".join(glyph[c] for c in cells) + "|" + tail


def _marker(col: Optional[int], width: int, restarts: Optional[list] = None) -> str:
    cells = [" "] * width
    marked = False
    for r in restarts or []:
        if r is not None and 0 <= r < width:
            cells[r] = "r"
            marked = True
    if col is not None and 0 <= col < width:
        cells[col] = "v"
    return ("    |" + "".join(cells) + "|  v = message delivered"
            + ("  r = driver restarted" if marked else ""))


def render_strip(lanes: list, event_ns: Optional[int] = None, width: int = 96,
                 color: bool = True, restart_ns: Optional[list] = None) -> str:
    """Whole run, `width` columns; a column shows the worst tick it covers."""
    out = []
    n = max(len(l.ticks) for l in lanes)
    per = max(1, -(-n // width))
    width = -(-n // per)                 # no empty columns past the last tick
    if event_ns is not None:
        k = lanes[0].index_at(event_ns)
        rs = [lanes[0].index_at(r) // per + (1 if lanes[0].index_at(r) // per == k // per else 0)
              for r in (restart_ns or [])] if k is not None else []
        out.append(_marker(None if k is None else k // per, width, rs))
    for lane in lanes:
        cells = [_worst(lane.ticks[c * per:(c + 1) * per]) for c in range(width)]
        c = lane.counts()
        out.append(_row(lane.name, cells, color,
                        f"  ok {c['ok']}  late {c['late']}  fail {c['fail']}"))
    key = ("  ".join(f"{(ANSI if color else ASCII)[k]} {WORD[k]}" for k in "olf"))
    out.append(f"    {per} ms per column · {key} · {LABEL}")
    return "\n".join(out)


def render_zoom(lanes: list, event_ns: Optional[int], before: int = 20, after: int = 76,
                color: bool = True, restart_ns: Optional[list] = None) -> str:
    """One column per 1 ms tick around the message."""
    k0 = lanes[0].index_at(event_ns) or 0
    rs = [before + (lanes[0].index_at(r) - k0) for r in (restart_ns or [])]
    out = [_marker(before, before + after, rs)]
    for lane in lanes:
        k = lane.index_at(event_ns) or 0
        lo = max(0, k - before)
        cells = [t.code for t in lane.ticks[lo:k + after]]
        cells += ["o"] * 0
        out.append(_row(lane.name, cells, color))
    out.append(f"    1 ms per column, {before} ms before to {after} ms after the message")
    return "\n".join(out)


# --------------------------------------------------------------------------
# HTML / SVG
# --------------------------------------------------------------------------

@dataclass
class Panel:
    title: str
    lanes: list
    event_ns: Optional[int] = None
    caption: str = ""
    restart_ns: list = dc_field(default_factory=list)   # supervisor restarts (monotonic ns)
    supervisor: Optional[dict] = None


def _rle(codes: list) -> list:
    runs, start = [], 0
    for k in range(1, len(codes) + 1):
        if k == len(codes) or codes[k] != codes[start]:
            runs.append((start, k - start, codes[start]))
            start = k
    return runs


def _bars(codes: list, x0: float, y0: float, w: float, h: float, tip) -> str:
    if not codes:
        return ""
    cw = w / len(codes)
    out = [f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{w:.1f}" height="{h:.1f}" '
           f'fill="none" stroke="var(--grid)"/>']
    for s, n, c in _rle(codes):
        bh = h * HEIGHT[c]
        out.append(f'<rect x="{x0 + s * cw:.2f}" y="{y0 + h - bh:.1f}" '
                   f'width="{max(n * cw, 0.8):.2f}" height="{bh:.1f}" fill="{FILL[c]}">'
                   f'<title>{esc(tip(s, n, c))}</title></rect>')
    return "".join(out)


def _panel_svg(p: Panel) -> str:
    W, LX, RX, RH, GAP = 900, 64, 14, 24, 8
    pw = W - LX - RX
    nl = len(p.lanes)
    n = max(len(l.ticks) for l in p.lanes)
    cols = min(n, 400)
    per = max(1, -(-n // cols))
    cols = -(-n // per)
    period_ms = p.lanes[0].period_us / 1000.0
    y = 34
    out = []
    # ---- whole run
    out.append(f'<text x="{LX}" y="{y - 22}">whole run — each column covers {per * period_ms:g} ms '
               f'(worst tick shown)</text>')
    top = y
    for lane in p.lanes:
        codes = [_worst(lane.ticks[c * per:(c + 1) * per]) for c in range(cols)]
        out.append(f'<text class="lbl" x="{LX - 8}" y="{y + RH * 0.7:.1f}" text-anchor="end">'
                   f'Lane {esc(lane.name)}</text>')
        out.append(_bars(codes, LX, y, pw, RH,
                         lambda s, k, c, per=per: f"{s * per * period_ms:g}–{(s + k) * per * period_ms:g} ms: {WORD[c]}"))
        y += RH + GAP
    total_ms = n * period_ms
    for i in range(7):
        v = total_ms * i / 6
        anchor = "start" if i == 0 else "end" if i == 6 else "middle"
        out.append(f'<text x="{LX + pw * i / 6:.1f}" y="{y + 8}" text-anchor="{anchor}">'
                   f'{v:g} ms</text>')
    k_ev = p.lanes[0].index_at(p.event_ns)
    if k_ev is not None:
        ex = LX + pw * (k_ev / n)
        out.append(f'<line x1="{ex:.1f}" x2="{ex:.1f}" y1="{top - 3}" y2="{y - GAP + 3}" '
                   f'stroke="var(--text)" stroke-width="1.5" stroke-dasharray="3 2"/>')
        out.append(f'<text class="lbl" x="{ex:.1f}" y="{top - 7}" text-anchor="middle">'
                   f'▼ message delivered</text>')
    for r in p.restart_ns:
        kr = p.lanes[0].index_at(r)
        if kr is not None and kr < n:
            rx = LX + pw * (kr / n)
            out.append(f'<line x1="{rx:.1f}" x2="{rx:.1f}" y1="{top - 3}" y2="{y - GAP + 3}" '
                       f'stroke="var(--text)" stroke-width="1" stroke-dasharray="1 2"/>')
    y += 34
    # ---- zoom, one column per tick
    before, after = 40, 260
    k_ev0 = p.lanes[0].index_at(p.event_ns)
    r_offs = [p.lanes[0].index_at(r) - k_ev0 for r in (p.restart_ns if k_ev0 is not None else [])]
    r_note = "".join(f" · dotted line: driver restarted ({o:+d} ms)" for o in r_offs
                     if -before <= o <= after)
    out.append(f'<text x="{LX}" y="{y - 6}">zoom — one column per {period_ms:g} ms tick, '
               f'{before} ms before to {after} ms after the message{r_note}</text>')
    ztop = y
    for lane in p.lanes:
        k = lane.index_at(p.event_ns)
        k = (len(lane.ticks) // 3) if k is None else k
        lo = max(0, k - before)
        win = lane.ticks[lo:k + after]
        codes = [t.code for t in win]
        out.append(f'<text class="lbl" x="{LX - 8}" y="{y + RH * 0.7:.1f}" text-anchor="end">'
                   f'Lane {esc(lane.name)}</text>')
        zw = pw * len(codes) / (before + after)
        out.append(_bars(codes, LX, y, zw, RH,
                         lambda s, kk, c, win=win: (
                             f"tick {win[s].i}–{win[s + kk - 1].i}: {WORD[c]}, latency "
                             f"{min(t.lat_us for t in win[s:s + kk])}–"
                             f"{max(t.lat_us for t in win[s:s + kk])} µs")))
        y += RH + GAP
    if p.event_ns is not None:
        ex = LX + pw * before / (before + after)
        out.append(f'<line x1="{ex:.1f}" x2="{ex:.1f}" y1="{ztop - 3}" y2="{y - GAP + 3}" '
                   f'stroke="var(--text)" stroke-width="1.5" stroke-dasharray="3 2"/>')
    for off in r_offs:
        if -before <= off <= after:
            rx = LX + pw * (off + before) / (before + after)
            out.append(f'<line x1="{rx:.1f}" x2="{rx:.1f}" y1="{ztop - 3}" y2="{y - GAP + 3}" '
                       f'stroke="var(--text)" stroke-width="1" stroke-dasharray="1 2"/>')
    for off in range(-before, after + 1, 20):
        out.append(f'<text x="{LX + pw * (off + before) / (before + after):.1f}" y="{y + 8}" '
                   f'text-anchor="middle">{off:+d}</text>')
    H = y + 16
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="'
            f'{esc(p.title)}: per-tick deadline status for {nl} lanes">' + "".join(out) + "</svg>")


LEGEND = ('<p class="legend">'
          '<span><i style="background:var(--good)"></i>✓ on time (short bar)</span>'
          '<span><i style="background:var(--warn)"></i>! late — replied after the 1 ms deadline '
          '(medium bar)</span>'
          '<span><i style="background:var(--crit)"></i>✕ failed — no reply / error (full bar)</span>'
          "</p>")


def render_html(panels: list, label: str = LABEL) -> str:
    """HTML fragment: one card per panel (embedded by html_report / accept)."""
    out = []
    for p in panels:
        out.append(f'<div class="card"><h3>{esc(p.title)}</h3>')
        out.append(_panel_svg(p))
        out.append(LEGEND)
        out.append("<table><tr><th>lane</th><th>what it does</th><th>measured</th></tr>")
        for lane in p.lanes:
            out.append(f"<tr><td style='white-space:nowrap'><b>Lane {esc(lane.name)}</b></td><td>{esc(lane.role)}</td>"
                       f"<td>{esc(_sentence(lane, p.event_ns))}</td></tr>")
        out.append("</table>")
        if p.caption:
            out.append(f'<p class="small">{esc(p.caption)}</p>')
        out.append("</div>")
    out.append(f'<p class="small">{esc(label)}. Each lane is a 1 kHz SCHED_FIFO loop on the '
               "guest; every bar is a tick as the guest recorded it (logged in memory, written "
               "after the loop). Late ticks that appear in both lanes and in quiet runs are "
               "emulator noise, shown as measured.</p>")
    return "".join(out)


def render_page(panels: list, title: str = "Deadline budget, tick by tick") -> str:
    return ("<!DOCTYPE html>\n" '<html lang="en"><head><meta charset="utf-8">'
            f"<title>{esc(title)}</title><style>{CSS}</style></head><body><main>"
            f"<h1>{esc(title)}</h1>" + render_html(panels) + "</main></body></html>")

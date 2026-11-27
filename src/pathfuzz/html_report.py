"""One-page HTML report for a campaign run (self-contained, works offline).

Renders a `results.json` (the campaign schema written by cov_runner) as a single
HTML file with inline CSS and inline SVG — no script, font or image is fetched:

    campaign summary -> coverage over time -> (deadline-budget timeline) ->
    findings (minimised reproducer + source line) -> bystander cost table
    (median + range) -> (fix proof) -> limits

Nothing here decides a verdict; it only renders what execution produced. Every
timing number is printed next to the run's label ("QEMU TCG, emulated").

    python3 -m pathfuzz.cli report runs/<run>/results.json --html report.html
"""

from __future__ import annotations

import html
import os
import re
from typing import Optional

LABEL_DEFAULT = "QEMU TCG, emulated"

CSS = """
:root{color-scheme:light;--surface:#fcfcfb;--panel:#ffffff;--text:#0b0b0b;
--text2:#52514e;--muted:#6f6e69;--grid:#e1e0d9;--axis:#c3c2b7;
--border:rgba(11,11,11,.10);--series1:#2a78d6;--good:#0ca30c;--warn:#fab219;
--crit:#d03b3b;--idle:#c3c2b7;--code:#f4f3ef}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--surface:#1a1a19;
--panel:#222220;--text:#f0efec;--text2:#c3c2b7;--muted:#9a998f;--grid:#2c2c2a;
--axis:#383835;--border:rgba(255,255,255,.10);--series1:#3987e5;--idle:#55544f;
--code:#262624}}
*{box-sizing:border-box}
body{margin:0;background:var(--surface);color:var(--text);
font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
main{max-width:980px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:36px 0 10px}
h3{font-size:15px;margin:0 0 8px}
p{margin:6px 0}.sub{color:var(--text2)}.small{font-size:13px;color:var(--muted)}
.chip{display:inline-block;border:1px solid var(--border);border-radius:999px;
padding:1px 10px;font-size:12px;color:var(--text2);margin-right:6px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));
gap:10px;margin:16px 0}
.tile{background:var(--panel);border:1px solid var(--border);border-radius:8px;
padding:10px 12px}.tile b{display:block;font-size:22px;font-weight:600}
.tile span{font-size:12px;color:var(--text2)}
.card{background:var(--panel);border:1px solid var(--border);border-radius:8px;
padding:14px 16px;margin:12px 0}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--grid);
vertical-align:top}
th{color:var(--text2);font-weight:600}td.n,th.n{text-align:right;
font-variant-numeric:tabular-nums}
caption{caption-side:bottom;text-align:left;font-size:12px;color:var(--muted);
padding-top:6px}
code,pre{font:12.5px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace}
pre{background:var(--code);border-radius:6px;padding:10px 12px;overflow-x:auto;
margin:8px 0}
pre .hit{background:rgba(208,59,59,.16);display:inline-block;min-width:100%}
details summary{cursor:pointer;color:var(--text2);font-size:13px}
.st{font-weight:600;white-space:nowrap}
.st i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px}
.verdict{border-radius:8px;padding:12px 16px;margin:16px 0;
border:1px solid var(--border);background:var(--panel)}
.verdict b{font-size:20px}
svg text{fill:var(--text2);font:11px -apple-system,BlinkMacSystemFont,sans-serif}
svg .lbl{fill:var(--text);font-weight:600}
.legend{font-size:12px;color:var(--text2);margin:6px 0}
.legend span{margin-right:14px;white-space:nowrap}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;
margin-right:4px;vertical-align:-1px}
"""


def esc(x) -> str:
    return html.escape("" if x is None else str(x), quote=True)


# --------------------------------------------------------------------------
# data helpers (unit-tested)
# --------------------------------------------------------------------------

def coverage_points(result: dict) -> list:
    """(exec, edges) points; the curve is extended flat to the last execution."""
    pts = [(int(a), int(b)) for a, b in
           (result.get("coverage", {}) or {}).get("curve_exec_edges", [])]
    execs = (result.get("meta", {}) or {}).get("execs")
    if pts and execs and execs > pts[-1][0]:
        pts.append((int(execs), pts[-1][1]))
    return pts


_SITE = re.compile(r"(?:in\s+)?(\w+)\s*\(.*\)\s+at\s+(\S+):(\d+)")


def source_site(backtrace) -> Optional[tuple]:
    """First frame in the target's own source: (file, line, function)."""
    for fr in backtrace or []:
        m = _SITE.search(fr)
        if m and not m.group(2).startswith("libc/"):
            return m.group(2), int(m.group(3)), m.group(1)
    return None


def source_excerpt(repo: Optional[str], path: str, line: int, ctx: int = 2) -> Optional[list]:
    """[(lineno, text, is_hit)] around `line`, or None when the file is absent."""
    if not repo:
        return None
    for base in ("", "drivers"):
        p = os.path.join(repo, base, path)
        if os.path.isfile(p):
            with open(p, encoding="utf-8", errors="replace") as fh:
                rows = fh.read().splitlines()
            lo, hi = max(1, line - ctx), min(len(rows), line + ctx)
            return [(n, rows[n - 1], n == line) for n in range(lo, hi + 1)]
    return None


def _range_pair(text) -> Optional[tuple]:
    m = re.fullmatch(r"\s*(-?[\d.]+)(?:-(-?[\d.]+))?\s*", str(text or ""))
    if not m:
        return None
    return m.group(1), m.group(2) or m.group(1)


def cost_cell(cost: dict, key: str, legacy_key: Optional[str] = None,
              baseline: bool = False) -> tuple:
    """(median, 'min–max') for one metric; median is None for runs that stored
    only a range (results written before per-run statistics were kept)."""
    st = (cost.get("baseline_stats" if baseline else "stats") or {}).get(key)
    if st:
        return st["median"], f"{st['min']}–{st['max']}"
    legacy = cost.get(legacy_key or key)
    pr = _range_pair(legacy)
    if pr:
        return None, f"{pr[0]}–{pr[1]}"
    return None, "–"


# --------------------------------------------------------------------------
# sections
# --------------------------------------------------------------------------

def _status(kind: str, text: str) -> str:
    colour = {"good": "var(--good)", "warn": "var(--warn)", "crit": "var(--crit)",
              "idle": "var(--idle)"}[kind]
    mark = {"good": "✓", "warn": "!", "crit": "✕", "idle": "·"}[kind]
    return (f'<span class="st"><i style="background:{colour}"></i>'
            f'{mark} {esc(text)}</span>')


def _coverage_svg(pts: list, label: str) -> str:
    if not pts:
        return '<p class="small">No coverage curve in this run.</p>'
    W, H, L, R, T, B = 760, 230, 44, 70, 14, 32
    xmax = max(p[0] for p in pts) or 1
    ytop = max(p[1] for p in pts)
    step = max(1, -(-ytop // 4))
    step = next(s for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000, 10 ** 6) if s >= step)
    ymax = step * -(-ytop // step)

    def X(v):
        return L + (W - L - R) * v / xmax

    def Y(v):
        return T + (H - T - B) * (1 - v / ymax)

    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
           f'aria-label="Edges covered over executions ({esc(label)})">']
    for g in range(0, ymax + 1, step):
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(g):.1f}" y2="{Y(g):.1f}" '
                   f'stroke="var(--grid)" stroke-width="1"/>')
        out.append(f'<text x="{L - 6}" y="{Y(g) + 4:.1f}" text-anchor="end">{g}</text>')
    out.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" '
               f'stroke="var(--axis)" stroke-width="1"/>')
    for i in range(5):
        v = round(xmax * i / 4)
        out.append(f'<text x="{X(v):.1f}" y="{H - 12}" text-anchor="middle">{v}</text>')
    out.append(f'<text x="{(L + W - R) / 2:.1f}" y="{H - 0.5}" text-anchor="middle">'
               f'executions</text>')
    d = [f"M{X(pts[0][0]):.1f},{Y(pts[0][1]):.1f}"]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        d.append(f"H{X(x1):.1f}")
        if y1 != y0:
            d.append(f"V{Y(y1):.1f}")
    out.append(f'<path d="{" ".join(d)}" fill="none" stroke="var(--series1)" '
               f'stroke-width="2" stroke-linejoin="round"/>')
    for x, y in pts[:-1] if len(pts) > 1 and pts[-1][1] == pts[-2][1] else pts:
        out.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="3" fill="var(--series1)" '
                   f'stroke="var(--surface)" stroke-width="2"/>')
        out.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="11" fill="transparent">'
                   f'<title>execution {x}: {y} edges</title></circle>')
    lx, ly = pts[-1]
    out.append(f'<text class="lbl" x="{X(lx) + 8:.1f}" y="{Y(ly) + 4:.1f}">{ly} edges</text>')
    out.append("</svg>")
    return "".join(out)


def _summary(result: dict, label: str) -> str:
    m = result.get("meta", {}) or {}
    tiles = [("executions", m.get("execs")), ("executions / s", m.get("execs_per_s")),
             ("edges covered", m.get("edges_covered")),
             ("distinct findings", m.get("distinct_defects", len(result.get("findings", [])))),
             ("raw → reproduced", f"{m.get('raw_findings', '–')} → {m.get('reproduced_findings', '–')}"),
             ("cost repeats / finding", m.get("rt_cost_runs"))]
    out = ['<div class="tiles">']
    for name, val in tiles:
        if val is None:
            continue
        out.append(f'<div class="tile"><b>{esc(val)}</b><span>{esc(name)}</span></div>')
    out.append("</div>")
    rows = []
    for name, c in (result.get("targets", {}) or {}).items():
        n = c.get("findings", 0)
        rows.append(
            f"<tr><td><code>{esc(name)}</code></td><td class=n>{esc(c.get('sent', 0))}</td>"
            f"<td class=n>{esc(n)}</td><td class=n>{esc(c.get('crash', 0))}</td>"
            f"<td class=n>{esc(c.get('hang', 0))}</td>"
            f"<td class=n>{esc(c.get('with_reproducer', 0))}</td>"
            f"<td>{_status('crit', 'findings') if n else _status('good', 'no findings')}</td></tr>")
    out.append('<table><tr><th>target build</th><th class=n>messages sent</th>'
               '<th class=n>findings</th><th class=n>crash</th><th class=n>stopped answering</th>'
               '<th class=n>with reproducer</th><th>result</th></tr>' + "".join(rows) +
               f"<caption>Every verdict was decided by executing the target ({esc(label)}). "
               "A zero row is a result too: it bounds what this budget of messages found, "
               "it does not prove the absence of defects.</caption></table>")
    neg = result.get("negative_controls") or {}
    if neg:
        out.append('<p class="small">Negative controls: ' + "; ".join(
            f"{esc(k)} — {'PASS' if v is True else 'FAIL' if v is False else esc(v)}"
            for k, v in neg.items()) + "</p>")
    return "".join(out)


def _finding_card(i: int, f: dict, repo: Optional[str]) -> str:
    verdict = f.get("verdict", "?")
    human = {"crash": "driver process exited (crash)",
             "hang": "driver stopped answering (hang)",
             "timeout": "no reply in time"}.get(verdict, verdict)
    out = [f'<div class="card" id="finding-{i}"><h3>Finding {i} — {_status("crit", human)}</h3>',
           f'<p class="sub">target <code>{esc(f.get("target"))}</code> · message '
           f'<code>{esc(f.get("format_name"))}</code> · devctl <code>{esc(f.get("dcmd"))}</code>'
           f' · {esc(f.get("mutation"))}</p>']
    site = source_site(f.get("backtrace"))
    if f.get("source"):
        s = f["source"]
        site = (s.get("file"), s.get("line"), s.get("function"))
    if site:
        out.append(f'<p><b>Source line:</b> <code>{esc(site[0])}:{esc(site[1])}</code> in '
                   f'<code>{esc(site[2])}</code> (QNX <code>dumper</code> core → '
                   f'<code>ntox86_64-gdb</code>)</p>')
        ex = (f.get("source") or {}).get("excerpt") or source_excerpt(repo, site[0], site[1])
        if ex:
            body = "".join(
                f'<span class="{"hit" if hit else ""}">{n:>4}  {esc(t)}</span>\n'
                for n, t, hit in ex)
            out.append(f"<pre>{body}</pre>")
    elif verdict == "hang":
        out.append('<p><b>Source line:</b> not attributed — the process stays alive, so '
                   'there is no core to read a backtrace from.</p>')
    out.append(f'<p><b>Minimised message:</b> {esc(f.get("orig_bytes"))} → '
               f'{esc(f.get("min_bytes"))} bytes <code>{esc(f.get("min_hex"))}</code></p>')
    if f.get("replay_target") or f.get("replay_twin"):
        out.append(f'<p><b>Replay:</b> on the target {esc(", ".join(f.get("replay_target") or []))}'
                   f' · same message on the clean twin '
                   f'{esc(", ".join(f.get("replay_twin") or [])) or "–"}</p>')
    rp = f.get("reproducer")
    if rp:
        src = None
        if repo and os.path.isfile(os.path.join(repo, rp)):
            with open(os.path.join(repo, rp), encoding="utf-8", errors="replace") as fh:
                src = fh.read()
        src = f.get("reproducer_c") or src
        out.append(f'<p><b>Reproducer:</b> <code>{esc(rp)}</code> — one message, one file, '
                   'builds with <code>qcc</code>, runs without this tool.</p>')
        if src:
            out.append(f"<details><summary>show {esc(os.path.basename(rp))}</summary>"
                       f"<pre>{esc(src)}</pre></details>")
    if f.get("backtrace"):
        out.append("<details><summary>backtrace</summary><pre>" +
                   esc("\n".join(f["backtrace"])) + "</pre></details>")
    out.append("</div>")
    return "".join(out)


def _med(v) -> str:
    return '<span class="small">range only</span>' if v is None else esc(v)


def _bystander_table(result: dict, label: str, budget: Optional[int]) -> str:
    rows = []
    priced = [(f'<a href="#finding-{i}">Finding {i}</a> ({esc(f.get("verdict"))})', f.get("rt_cost"))
              for i, f in enumerate(result.get("findings", []), 1)]
    for i, f in enumerate(result.get("findings", []), 1):
        if f.get("rt_cost_no_watchdog"):
            priced.append((f'Finding {i} ({esc(f.get("verdict"))}), no watchdog '
                           '<span class="small">(reference)</span>', f["rt_cost_no_watchdog"]))
    priced += [(f'valid message <code>{esc(v.get("name"))}</code>', v.get("rt_cost"))
               for v in result.get("valid_message_costs", []) or []]
    for who, c in priced:
        if not c:
            continue
        mm, mr = cost_cell(c, "missed_deadlines")
        bm, br = cost_cell(c, "missed_deadlines", "baseline_missed_deadlines", baseline=True)
        _, blk = cost_cell(c, "max_block_us")
        om, orng = cost_cell(c, "max_outage_ms")
        ex = c.get("excess_missed_median")
        lw = (c.get("stats") or {}).get("late_wakeups")
        late = (f"{lw['median']} ({lw['min']}–{lw['max']})" if lw else "not recorded")
        verdict = ""
        if budget is not None:
            if ex is None:
                verdict = "<td>" + _status("idle", "no median in this run") + "</td>"
            elif ex > budget:
                verdict = "<td>" + _status("crit", f"over budget ({budget})") + "</td>"
            else:
                verdict = "<td>" + _status("good", f"inside budget ({budget})") + "</td>"
        rows.append(
            f'<tr><td>{who}</td>'
            f'<td class=n>{esc(c.get("runs"))}</td><td class=n>{_med(mm)}</td>'
            f'<td class=n>{esc(mr)}</td><td class=n>{_med(bm)}</td><td class=n>{esc(br)}</td>'
            f'<td class=n>{esc(ex) if ex is not None else "–"}</td>'
            f'<td class=n>{esc(blk)}</td><td class=n>{esc(orng)}</td>'
            f'<td class=n>{esc(late)}</td>{verdict}</tr>')
    if not rows:
        return ('<p class="small">No bystander cost was measured in this run '
                '(no finding to price).</p>')
    head = ('<tr><th>one message</th><th class=n>runs</th><th class=n>missed deadlines, median</th>'
            '<th class=n>range</th><th class=n>quiet baseline, median</th><th class=n>range</th>'
            '<th class=n>excess (median)</th><th class=n>longest block, µs</th>'
            '<th class=n>outage, ms</th>'
            '<th class=n>ticks the client woke late, median (range)</th>'
            + ("<th>budget</th>" if budget is not None else "") +
            "</tr>")
    return ("<table>" + head + "".join(rows) +
            f"<caption>{esc(label)}. A healthy 1 kHz SCHED_FIFO client shares the system and "
            "sends one valid request per 1 ms period to the same driver; a missed deadline is "
            "a request that failed or took longer than 1 ms from issue to reply. The quiet "
            "baseline is the same run with no message delivered — under emulation it is not "
            "zero, so the excess over the baseline is the cost charged to the message. "
            "Absolute milliseconds will differ on hardware. "
            + esc(_timing_text(result)) + "</caption></table>")


def _timing_text(result: dict) -> str:
    from .accept import timing_note
    return timing_note(result)["text"]


def _tally(items) -> str:
    """['a', 'a', 'a'] -> '3/3 a' (keeps distinct outcomes visible)."""
    items = list(items or [])
    if not items:
        return "–"
    kinds = sorted(set(items), key=items.index)
    return "; ".join(f"{items.count(k)}/{len(items)} {k}" for k in kinds)


def _proof_table(proofs: list, label: str) -> str:
    rows = []
    for p in proofs:
        ok = p.get("proved")
        c = p.get("rt_cost") or {}
        mm, mr = cost_cell(c, "missed_deadlines")
        ex = c.get("excess_missed_median")
        rows.append(
            f'<tr><td>Finding {esc(p.get("finding"))}</td>'
            f'<td><code>{esc(p.get("guard_file"))}</code></td>'
            f'<td>{esc(_tally(p.get("replay_guarded")))}</td>'
            f'<td>{esc(p.get("valid_seeds_ok"))}</td>'
            f'<td class=n>{_med(mm)} <span class="small">({esc(mr)})</span></td>'
            f'<td class=n>{esc(ex) if ex is not None else "–"}</td>'
            f'<td>{_status("good", "proved") if ok else _status("crit", "not proved")}</td></tr>')
    out = ["<table><tr><th>finding</th><th>guard</th><th>reproducer on the guarded build</th>"
           "<th>valid messages still accepted</th><th class=n>missed deadlines, median (range)</th>"
           "<th class=n>excess</th><th>result</th></tr>" + "".join(rows) +
           f"<caption>{esc(label)}. “Proved” means: the emitted guard was compiled into the "
           "driver, the unchanged reproducer was replayed and got an error reply while the "
           "driver kept answering, valid seed messages were still accepted, and the bystander's "
           "median excess stayed inside the budget. It is proved for these reproducers on this "
           "driver, not for all inputs.</caption></table>"]
    seen = set()
    for p in proofs:
        if p.get("guard_c") and p["guard_c"] not in seen:
            seen.add(p["guard_c"])
            out.append(f'<details><summary>show the generated guard ({esc(p.get("guard_file"))})'
                       f'</summary><pre>{esc(p["guard_c"])}</pre></details>')
    return "".join(out)


DEFAULT_LIMITS = [
    "All timing was measured in an emulator (QEMU TCG, no hardware acceleration); "
    "absolute milliseconds will differ on hardware. The contrast with the quiet "
    "baseline is the result.",
    "A message budget is a sample, not a proof: zero findings bounds what this run "
    "found; it does not show the absence of defects.",
    "Findings are execution verdicts (process exit / no reply to a valid probe). No "
    "sanitizer report is used.",
]


def _stat_cell(s) -> str:
    if not s:
        return "–"
    return f'{esc(s.get("median"))} ({esc(s.get("min"))}–{esc(s.get("max"))})'


def _hb_note(result: dict) -> str:
    notes = []
    for i, f in enumerate(result.get("findings", []) or [], 1):
        rec = (f.get("rt_cost") or {}).get("recovery") or {}
        if "watchdog" in (rec.get("cause") or []) and rec.get("heartbeat_errnos"):
            errs = rec["heartbeat_errnos"]
            how = ("timed out" if errs == [260] else
                   "were answered with an error (errno " + ", ".join(map(str, errs)) + ")")
            notes.append(f" Finding {i}: the failed heartbeats {esc(how)}.")
    return "".join(notes)


def _recovery_table(result: dict, label: str) -> str:
    """Recovery after each finding, from the supervisor's event log."""
    rows, cfg = [], {}
    for i, f in enumerate(result.get("findings", []) or [], 1):
        c = f.get("rt_cost") or {}
        rec = c.get("recovery")
        if not rec:
            continue
        cfg = cfg or rec.get("config") or {}
        out_ms = (c.get("stats") or {}).get("max_outage_ms")
        cause = {"watchdog": "killed by the watchdog after missed heartbeats",
                 "exit": "the process exited"}
        rows.append(
            f'<tr><td><a href="#finding-{i}">Finding {i}</a> ({esc(f.get("verdict"))})</td>'
            f'<td>{esc(", ".join(cause.get(x, x) for x in rec.get("cause") or []) or "–")}</td>'
            f'<td class=n>{esc(rec.get("runs_restarted"))}/{esc(rec.get("runs"))}</td>'
            f'<td class=n>{_stat_cell(rec.get("detect_ms"))}</td>'
            f'<td class=n>{_stat_cell(rec.get("restart_ms"))}</td>'
            f'<td class=n>{_stat_cell(rec.get("restore_ms"))}</td>'
            f'<td class=n>{_stat_cell(out_ms)}</td>'
            f'<td class=n>{esc(rec.get("runs_still_out_at_end"))}</td></tr>')
        ref = f.get("rt_cost_no_watchdog")
        if ref:
            rows.append(
                f'<tr><td>Finding {i}, no watchdog <span class="small">(reference)</span></td>'
                '<td>restart-on-exit loop only</td><td class=n>–</td><td class=n>–</td>'
                '<td class=n>–</td><td class=n>–</td>'
                f'<td class=n>{_stat_cell((ref.get("stats") or {}).get("max_outage_ms"))}</td>'
                f'<td class=n>{esc(ref.get("outage_open_at_end_runs"))}</td></tr>')
    if not rows:
        return ""
    return ("<h2>Recovery after the finding</h2><table><tr><th>one message</th>"
            "<th>why the driver was restarted</th><th class=n>runs restarted</th>"
            "<th class=n>message → declared stuck, ms</th>"
            "<th class=n>driver gone → answering, ms</th>"
            "<th class=n>message → answering, ms</th>"
            "<th class=n>bystander outage, ms</th><th class=n>runs still out at the end</th></tr>"
            + "".join(rows) +
            f"<caption>{esc(label)}. Median (range) over the repeated runs. The supervisor is "
            f"the harness watchdog: a valid probe every {esc(cfg.get('period_ms'))} ms, "
            f"{esc(cfg.get('deadline_ms'))} ms to reply, kill and restart after "
            f"{esc(cfg.get('max_miss'))} failures in a row. The first three time columns come "
            "from the watchdog's event log; the bystander outage is what the 1 kHz client saw "
            "(first failed request to the next answered one). Times depend on the watchdog "
            "settings and on the emulator." + _hb_note(result) + "</caption></table>")


def render_html(result: dict, repo: Optional[str] = None, budget: Optional[int] = None,
                timeline_html: str = "", proofs: Optional[list] = None,
                verdict: Optional[dict] = None, limits: Optional[list] = None,
                title: str = "Pathfuzz report") -> str:
    """The whole page as one string. `timeline_html`, `proofs` and `verdict` are
    optional sections supplied by timeline.py / harden.py / accept.py."""
    meta = result.get("meta", {}) or {}
    label = meta.get("label") or LABEL_DEFAULT
    findings = result.get("findings", []) or []
    out = ["<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           f"<title>{esc(title)} — {esc(meta.get('target', ''))}</title>",
           f"<style>{CSS}</style></head><body><main>",
           f"<h1>{esc(title)}</h1>",
           f'<p class="sub">Robustness testing of a QNX 8.0 resource manager by message '
           f'path — target <code>{esc(meta.get("target", "?"))}</code>, run '
           f'{esc(meta.get("started_utc", "?"))}.</p>',
           f'<p><span class="chip">{esc(label)}</span>'
           f'<span class="chip">{esc(meta.get("mode", "campaign"))}</span>'
           + (f'<span class="chip">budget: {esc(budget)} missed deadlines / message</span>'
              if budget is not None else "") + "</p>"]
    if verdict:
        kind = "good" if verdict.get("verdict") == "ACCEPT" else "crit"
        out.append(f'<div class="verdict"><b>{_status(kind, verdict.get("verdict", "?"))}</b>'
                   + "".join(f"<p>{esc(r)}</p>" for r in verdict.get("reasons", []))
                   + '<p class="small">This is a test record against a stated budget, not a '
                     "certificate.</p></div>")
    out += ["<h2>Campaign summary</h2>", _summary(result, label)]
    out += ["<h2>Coverage over time</h2>",
            '<div class="card">', _coverage_svg(coverage_points(result), label),
            '<p class="small">Distinct control-flow edges of the instrumented driver reached, '
            "by number of executed inputs (edge runtime: <code>-fsanitize-coverage=trace-pc</code>"
            "). A flat tail means this budget stopped finding new paths.</p>",
            "<details><summary>table view</summary><table><tr><th class=n>execution</th>"
            "<th class=n>edges</th></tr>" +
            "".join(f"<tr><td class=n>{x}</td><td class=n>{y}</td></tr>"
                    for x, y in coverage_points(result)) + "</table></details></div>"]
    if timeline_html:
        out += ["<h2>Deadline budget, tick by tick</h2>", timeline_html]
    out.append(f"<h2>Findings ({len(findings)})</h2>")
    if not findings:
        out.append('<div class="card">No findings: no message in this run made the driver '
                   "exit or stop answering. That bounds this run; it is not a proof.</div>")
    for i, f in enumerate(findings, 1):
        out.append(_finding_card(i, f, repo))
    out += ["<h2>Bystander cost of one message</h2>", _bystander_table(result, label, budget)]
    out.append(_recovery_table(result, label))
    if proofs:
        out += ["<h2>Fix proof (guard, replayed)</h2>", _proof_table(proofs, label)]
    out.append("<h2>Limits</h2><ul>" +
               "".join(f"<li>{esc(x)}</li>" for x in (limits or DEFAULT_LIMITS)) + "</ul>")
    out.append('<p class="small">Generated by Pathfuzz. Self-contained file: nothing is '
               "loaded from the network.</p></main></body></html>")
    return "\n".join(out)


def write_html(path: str, result: dict, **kw) -> str:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render_html(result, **kw))
    return path

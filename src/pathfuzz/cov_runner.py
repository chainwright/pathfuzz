"""Live coverage-guided run against the QNX 8.0 QEMU guest.

Wires the tested host loop (`engine.CovLoop`) to the on-target execution agent
(`drivers/common/pf_agent.c`). One long-lived `pf_agent` process reads sequence
wire-forms from stdin over ssh and streams back one result line each, so the
cumulative edge map persists across the whole run and the host gets real
feedback between batches.

    python3 -m pathfuzz.cov_runner [--execs N] [--seconds S]

Needs the QNX SDP toolchain (build/build_in_container.sh) and a running guest
(build/qemu_run.sh start). Importing this module needs neither.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from .campaign import Message
from .engine import AgentResult, AgentTransport, CovLoop
from .extractor import extract_from_file
from .layout import compute_layout, eval_dcmd, layout_check_source, parse_dcmd_defs
from .mutator import Mutator
from .sequence import Op, Sequence, SequenceMutator
from .target import GUEST_DIR, GUEST_SH, REPO, QemuTarget

IN_CONTAINER = os.path.join(REPO, "build", "build_in_container.sh")
OUT_BIN = os.path.join(REPO, "build", "out", "gcc_ntox86_64")
COV_SHM = "/pf_agent_cov"


def _sh(args, **kw) -> str:
    p = subprocess.run(args, capture_output=True, text=True, **kw)
    if p.returncode != 0:
        raise RuntimeError(f"{args} failed ({p.returncode}):\n{p.stdout}\n{p.stderr}")
    return p.stdout + p.stderr


class GuestAgent(AgentTransport):
    """Persistent pf_agent process on the guest, fed sequences over ssh stdin."""

    def __init__(self, driver: str, path: str, probe_dcmd: int, probe_hex: str,
                 respawn_every: int = 1) -> None:
        cmd = (f"cd {GUEST_DIR} && export PF_COV_SHM={COV_SHM} && "
               f"exec ./pf_agent ./{driver} {path} - {probe_dcmd:08x} {probe_hex} {respawn_every}")
        self.p = subprocess.Popen([GUEST_SH, "run", cmd],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, bufsize=1)

    def run_batch(self, seqs: list[Sequence]) -> list[AgentResult]:
        assert self.p.stdin and self.p.stdout
        for s in seqs:
            self.p.stdin.write(s.to_wire())
        self.p.stdin.flush()
        out: list[AgentResult] = []
        while len(out) < len(seqs):
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError("pf_agent closed early:\n" + self._drain())
            line = line.strip()
            if not line.startswith("R "):
                continue
            out.append(self._parse(line, len(out)))
        return out

    @staticmethod
    def _parse(line: str, idx: int) -> AgentResult:
        kv = {}
        for tok in line.split()[2:]:
            if "=" in tok:
                k, v = tok.split("=", 1)
                kv[k] = v
        return AgentResult(
            idx=idx, verdict=kv.get("verdict", "ok"),
            new_edges=int(kv.get("new", 0)), total_edges=int(kv.get("total", 0)),
            raw=int(kv.get("raw", 0)),
            exit_sig=int(kv["exit"]) if "exit" in kv else None)

    def _drain(self) -> str:
        try:
            return self.p.stdout.read() if self.p.stdout else ""
        except Exception:
            return ""

    def close(self) -> None:
        try:
            if self.p.stdin:
                self.p.stdin.close()
            self.p.wait(timeout=30)
        except Exception:
            self.p.kill()


@dataclass
class CovConfig:
    name: str = "sensor_rm"
    driver: str = "sensor_rm_p1_cov"       # instrumented driver to fuzz
    path: str = "/dev/sensor"
    header: str = os.path.join(REPO, "drivers", "sensor_rm", "sensor_msg.h")
    seeds: str = os.path.join(REPO, "drivers", "sensor_rm", "seeds.json")
    dcmd_macros: tuple = (("config", "DCMD_SENSOR_CONFIG"), ("read", "DCMD_SENSOR_READ"))
    build: str = "make -C drivers cov && make -C drivers all"
    confirm_buggy: str = "sensor_rm_p1_noasan"
    confirm_twin: str = "sensor_rm_noasan"
    name_label: str = "Apache-2.0 (planted)"
    private_findings: bool = False
    watchdog: Optional[str] = None         # "period:deadline:max_miss" (pf_watchdog) or None
    layout_check: Optional[dict] = None    # set by _prepare once qcc accepted the layout

    @classmethod
    def from_spec(cls, spec) -> "CovConfig":
        return cls(
            name=spec.name, driver=spec.driver_instrumented, path=spec.device_path,
            header=spec.header, seeds=spec.seeds,
            dcmd_macros=tuple(spec.dcmd_macros.items()),
            build=spec.build or "true",
            confirm_buggy=spec.confirm_buggy or spec.driver_instrumented,
            confirm_twin=spec.confirm_twin,
            name_label=("unknown (vendor)" if spec.private_findings else "Apache-2.0"),
            private_findings=spec.private_findings,
            watchdog=spec.watchdog.arg() if spec.watchdog else None)


def layout_check(ext_dir: str, header: str, layouts: dict, dcmds: dict, dcmd_macros: dict,
                 include_dirs=()) -> dict:
    """Compile the generated `_Static_assert` file with the target compiler.
    Raises when a computed size, offset or devctl code differs from qcc's."""
    chk = os.path.join(ext_dir, "layout_check.c")
    with open(chk, "w", encoding="utf-8") as fh:
        fh.write(layout_check_source(header, layouts, dcmds, dict(dcmd_macros)))
    inc = " ".join(f"-I{d}" for d in include_dirs)
    _sh([IN_CONTAINER, f"qcc -Vgcc_ntox86_64 {inc} -c -o {ext_dir}/layout_check.o {chk}"])
    n = sum(len(l.fields) + 1 for l in layouts.values()) + len(dcmds)
    return {"checked_by": "qcc -c (_Static_assert)", "assertions": n,
            "formats": sorted(layouts), "devctl_codes": sorted(dcmds)}


def _prepare(cfg: CovConfig, log=print):
    """Build the cov pieces, push them, and derive layouts/dcmds/seeds (host)."""
    ext_dir = os.path.join(REPO, "build", "out", "extract")
    macro_args = [f"{a}={b}" for a, b in cfg.dcmd_macros]
    _sh([os.path.join(REPO, "build", "extract_header.sh"), cfg.header, ext_dir, *macro_args])
    layouts = {f.name: compute_layout(f) for f in extract_from_file(os.path.join(ext_dir, "structs.i"))}
    defs = parse_dcmd_defs(open(os.path.join(ext_dir, "dcmd.i")).read())
    dcmds = {n: eval_dcmd(e, layouts) for n, e in defs.items()}
    cfg.layout_check = layout_check(ext_dir, cfg.header, layouts, dcmds, cfg.dcmd_macros)
    log(f"prepare: layout and devctl codes checked against qcc "
        f"({cfg.layout_check['assertions']} assertions)")
    _sh([IN_CONTAINER, cfg.build])               # build instrumented (+ confirm) binaries
    # a valid probe (the seed flagged probe=true) for pf_trial.sh's hang oracle
    raw = {k: v for k, v in json.load(open(cfg.seeds)).items() if not k.startswith("_")}
    pname = next(k for k, v in raw.items() if v.get("probe"))
    pvals = {k: (bytes.fromhex(v) if isinstance(v, str) else v)
             for k, v in raw[pname]["values"].items()}
    with open(os.path.join(ext_dir, "probe.hex"), "w") as fh:
        fh.write(layouts[pname].pack(pvals).hex())
    with open(os.path.join(ext_dir, "probe.dcmd"), "w") as fh:
        fh.write(f"{dcmds[raw[pname]['dcmd']]:08x}")
    bins = {cfg.driver, cfg.confirm_buggy, "pf_agent", "cov_read", "pf_send", "rt_client",
            "pf_watchdog"}
    if cfg.confirm_twin:
        bins.add(cfg.confirm_twin)
    tgt = QemuTarget()
    tgt.run(f"mkdir -p {GUEST_DIR}")
    # The image starts the system core dumper. With it running, a faulting
    # driver takes tens of milliseconds longer to exit (the core is written
    # first), and that would be billed to the message. All runs here are made
    # with it stopped; crash attribution starts its own dumper for one replay
    # (backtrace.py). Recorded in the run's meta as `core_dumper`.
    tgt.run("slay -f -Q dumper >/dev/null 2>&1; true")
    tgt.put([os.path.join(OUT_BIN, b) for b in sorted(bins)]
            + [os.path.join(REPO, "build", "guest", "pf_trial.sh"),
               os.path.join(ext_dir, "probe.hex"),
               os.path.join(ext_dir, "probe.dcmd")])
    log(f"prepare: built + pushed for target '{cfg.name}' (agent/drivers/probe)")
    return layouts, dcmds


def _seed_sequences_and_mutators(cfg, layouts, dcmds):
    raw = {k: v for k, v in json.load(open(cfg.seeds)).items() if not k.startswith("_")}
    seeds, fmuts, named = [], [], []
    probe = None
    for name, spec in raw.items():
        vals = {k: (bytes.fromhex(v) if isinstance(v, str) else v)
                for k, v in spec["values"].items()}
        dcmd = dcmds[spec["dcmd"]]
        data = layouts[name].pack(vals)
        seeds.append(Sequence([Op("D", 0, dcmd=dcmd, data=data)]))
        named.append((name, dcmd, data))
        fmuts.append(Mutator(layouts[name], vals, dcmd=dcmd))
        if spec.get("probe"):
            probe = (dcmd, data.hex())
    if probe is None:                      # fall back to the first seed as the probe
        s = next(iter(raw.values()))
        probe = (dcmds[s["dcmd"]], seeds[0].ops[0].data.hex())
    return seeds, fmuts, probe, named


@dataclass
class CampaignRun:
    """What a live campaign leaves behind for the later steps (harden, accept)."""
    result: dict
    run_dir: str
    cfg: CovConfig
    layouts: dict
    dcmds: dict
    seeds: list            # [(format name, dcmd, valid message bytes)]


def _parse_args(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="pathfuzz-cov")
    ap.add_argument("--execs", type=int, default=400)
    ap.add_argument("--seconds", type=float, default=0.0, help="stop after S seconds if >0")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--respawn-every", type=int, default=1,
                    help="fresh driver every N sequences (1 = deterministic per-input)")
    ap.add_argument("--target", help="a target.json (see targetspec.py); default: the planted driver")
    ap.add_argument("--rt-runs", type=int, default=3,
                    help="repeats for the bystander real-time cost (>=10 for a measurement)")
    return ap.parse_args(argv)


def run_campaign(args, log=print) -> CampaignRun:
    """Coverage-guided loop -> minimise/reproduce/attribute/price every distinct
    finding -> results.json + results.md + report.html in runs/cov_<stamp>/."""
    import random
    if args.target:
        from .targetspec import load_target
        cfg = CovConfig.from_spec(load_target(args.target, REPO))
    else:
        cfg = CovConfig()
    layouts, dcmds = _prepare(cfg)
    seeds, fmuts, (probe_dcmd, probe_hex), named = \
        _seed_sequences_and_mutators(cfg, layouts, dcmds)
    fmt_of = {dcmd: name for name, dcmd, _ in named}

    agent = GuestAgent(cfg.driver, cfg.path, probe_dcmd, probe_hex,
                       respawn_every=args.respawn_every)
    loop = CovLoop(transport=agent, seeds=seeds,
                   mutate_seq=SequenceMutator(rng=random.Random(args.seed + 1)),
                   field_mutators=fmuts, rng=random.Random(args.seed), batch_size=16)
    t0 = time.monotonic()
    ops_by_kind: dict = {}
    names = {"O": "open", "C": "close", "D": "devctl", "W": "io_write", "R": "io_read"}

    def count(seqs):
        for sq in seqs:
            for op in sq.ops:
                k = names.get(op.kind, op.kind)
                ops_by_kind[k] = ops_by_kind.get(k, 0) + 1
    try:
        count(seeds)
        loop.seed_run()
        while loop.tracker.execs < args.execs:
            if args.seconds and time.monotonic() - t0 > args.seconds:
                break
            n = min(loop.batch_size, args.execs - loop.tracker.execs)
            batch = [loop._next_input() for _ in range(n)]
            count(batch)
            for s, r in zip(batch, agent.run_batch(batch)):
                loop._record(s, r)
    finally:
        agent.close()
    elapsed = time.monotonic() - t0

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
    run_dir = os.path.join(REPO, "runs", f"cov_{stamp}")
    os.makedirs(run_dir, exist_ok=True)

    # Minimise EVERY distinct finding and reproduce it on the non-instrumented
    # driver (deterministic). Dedup single-message findings by (dcmd, bytes).
    from . import confirm, report
    tgt = QemuTarget(watchdog=cfg.watchdog)
    seen, distinct = set(), []
    for f in loop.findings:
        if len(f.sequence.ops) == 1 and f.sequence.ops[0].kind == "D":
            op = f.sequence.ops[0]
            key = (op.dcmd, bytes(op.data))
            if key in seen:
                continue
            seen.add(key)
            distinct.append(Message(fmt_of.get(op.dcmd, "unknown"), op.dcmd, bytes(op.data),
                                    "coverage-guided finding"))
    # phase 1 (cheap): confirm + minimise each distinct raw finding, dedup by the
    # minimised bytes so the many crashes that collapse to one bug cost one price.
    minimised, byhex = [], set()
    for m0 in distinct:
        res = confirm.confirm_and_minimise(tgt, cfg.confirm_buggy, m0)
        if not res:
            continue
        m1, v0 = res
        if m1.raw.hex() in byhex:
            continue
        byhex.add(m1.raw.hex())
        minimised.append((m1, v0, len(m0.raw)))
    # phase 2 (reproduce + attribute): build a .c, replay, and backtrace each
    # minimised finding. The crash site then groups findings that are really the
    # same defect (e.g. many over-length values hitting one line).
    reproduced, m1s = [], {}
    for i, (m1, v0, orig) in enumerate(minimised, 1):
        f = confirm.reproduce(tgt, cfg.confirm_buggy, cfg.confirm_twin or cfg.confirm_buggy,
                              m1, v0, orig, run_dir, i, OUT_BIN, IN_CONTAINER, REPO)
        reproduced.append(f)
        m1s[id(f)] = m1
    # phase 3 (expensive): price ONE representative per distinct defect over
    # args.rt_runs repeats; the rest keep their reproducer but share the price.
    by_sig = {}
    for f in reproduced:
        by_sig.setdefault(confirm.crash_signature(f), []).append(f)
    uniq = []
    for sig, group in by_sig.items():
        rep = group[0]
        m1 = m1s[id(rep)]
        rep.rt_cost = confirm.price(tgt, cfg.confirm_buggy, m1.dcmd, m1.raw,
                                    rt_runs=args.rt_runs)
        rep.mutation += f"  (+{len(group) - 1} more inputs, same site)" if len(group) > 1 else ""
        uniq.append(rep)

    summaries = [
        report.TargetSummary(cfg.confirm_buggy, cfg.name_label,
                             sent=loop.tracker.execs,
                             crashes=sum(f.verdict == "crash" for f in uniq),
                             hangs=sum(f.verdict == "hang" for f in uniq),
                             timeouts=sum(f.verdict == "timeout" for f in uniq),
                             with_reproducer=sum(1 for f in uniq if f.has_reproducer)),
    ]
    if cfg.confirm_twin:
        summaries.append(report.TargetSummary(cfg.confirm_twin,
                         "Apache-2.0 (clean twin)", sent=loop.tracker.execs))
    meta = {
        "started_utc": stamp, "label": "QEMU TCG, emulated", "target": cfg.name,
        "mode": "coverage-guided", "execs": loop.tracker.execs,
        "elapsed_s": round(elapsed, 1),
        "execs_per_s": round(loop.tracker.execs / elapsed, 1) if elapsed else None,
        "edges_covered": loop.tracker.total_edges, "corpus": len(loop.corpus),
        "ops_by_kind": ops_by_kind,
        "rt_cost_runs": args.rt_runs,
        "layout_check": cfg.layout_check,
        "core_dumper": "stopped (system dumper is not running during the campaign or the "
                       "bystander measurements)",
        "supervisor": ({"kind": "pf_watchdog", "setting": cfg.watchdog} if cfg.watchdog
                       else {"kind": "restart-on-exit shell loop"}),
        "raw_findings": len(loop.findings),
        "reproduced_findings": len(reproduced),
        "distinct_defects": len(uniq),
    }
    if cfg.private_findings:
        meta["note"] = "vendor target: counts only; findings disclosed privately"
    coverage = {"curve_exec_edges": loop.tracker.as_dict()["curve"]}
    negatives = {"clean twin: 0 findings in confirm":
                 all(v == "ok" for f in uniq for v in (f.replay_twin or ["ok"]))}
    text = report.render_report(summaries, uniq, meta, negatives)
    report.write_report(os.path.join(run_dir, "results.md"), text)
    result = {"meta": meta, "coverage": coverage,
              "targets": {s.target: {"sent": s.sent, "findings": s.findings,
                                     "crash": s.crashes, "hang": s.hangs,
                                     "timeout": s.timeouts,
                                     "with_reproducer": s.with_reproducer}
                          for s in summaries},
              "negative_controls": negatives,
              "findings": [f.__dict__ for f in uniq]}
    # Snapshot the attributed source line into the result, so the report does
    # not depend on the source file staying unchanged after the run.
    from . import html_report
    for fd in result["findings"]:
        site = html_report.source_site(fd.get("backtrace"))
        if site:
            ex = html_report.source_excerpt(REPO, site[0], site[1])
            fd["source"] = {"file": site[0], "line": site[1], "function": site[2],
                            "excerpt": ex}
    with open(os.path.join(run_dir, "results.json"), "w") as fh:
        json.dump(result, fh, indent=2)
    html_report.write_html(os.path.join(run_dir, "report.html"), result, repo=REPO)
    log(json.dumps(meta, indent=2))
    log(f"distinct findings: {len(uniq)}; report -> {os.path.relpath(run_dir, REPO)}")
    return CampaignRun(result, run_dir, cfg, layouts, dcmds, named)


def main(argv=None) -> int:
    run_campaign(_parse_args(argv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

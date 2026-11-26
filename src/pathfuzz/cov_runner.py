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
from .layout import compute_layout, eval_dcmd, parse_dcmd_defs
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
    driver: str = "sensor_rm_p1_cov"
    twin: str = "sensor_rm_cov"
    path: str = "/dev/sensor"
    header: str = os.path.join(REPO, "drivers", "sensor_rm", "sensor_msg.h")
    seeds: str = os.path.join(REPO, "drivers", "sensor_rm", "seeds.json")
    dcmd_macros: tuple = (("config", "DCMD_SENSOR_CONFIG"), ("read", "DCMD_SENSOR_READ"))


def _prepare(cfg: CovConfig, log=print):
    """Build the cov pieces, push them, and derive layouts/dcmds/seeds (host)."""
    ext_dir = os.path.join(REPO, "build", "out", "extract")
    macro_args = [f"{a}={b}" for a, b in cfg.dcmd_macros]
    _sh([os.path.join(REPO, "build", "extract_header.sh"), cfg.header, ext_dir, *macro_args])
    layouts = {f.name: compute_layout(f) for f in extract_from_file(os.path.join(ext_dir, "structs.i"))}
    defs = parse_dcmd_defs(open(os.path.join(ext_dir, "dcmd.i")).read())
    dcmds = {n: eval_dcmd(e, layouts) for n, e in defs.items()}
    _sh([IN_CONTAINER, "make -C drivers cov"])
    _sh([IN_CONTAINER, "make -C drivers all"])   # non-instrumented set for deterministic confirm
    # a valid probe (the seed flagged probe=true) for pf_trial.sh's hang oracle
    raw = {k: v for k, v in json.load(open(cfg.seeds)).items() if not k.startswith("_")}
    pname = next(k for k, v in raw.items() if v.get("probe"))
    pvals = {k: (bytes.fromhex(v) if isinstance(v, str) else v)
             for k, v in raw[pname]["values"].items()}
    with open(os.path.join(ext_dir, "probe.hex"), "w") as fh:
        fh.write(layouts[pname].pack(pvals).hex())
    with open(os.path.join(ext_dir, "probe.dcmd"), "w") as fh:
        fh.write(f"{dcmds[raw[pname]['dcmd']]:08x}")
    tgt = QemuTarget()
    tgt.run(f"mkdir -p {GUEST_DIR}")
    tgt.put([os.path.join(OUT_BIN, b) for b in
             (cfg.driver, cfg.twin, "pf_agent", "cov_read",
              CONFIRM_BUGGY, CONFIRM_TWIN, "pf_send", "rt_client")]
            + [os.path.join(REPO, "build", "guest", "pf_trial.sh"),
               os.path.join(ext_dir, "probe.hex"),
               os.path.join(ext_dir, "probe.dcmd")])
    log("prepare: built cov + non-instrumented set, pushed agent/drivers/probe")
    return layouts, dcmds


CONFIRM_BUGGY = "sensor_rm_p1_noasan"
CONFIRM_TWIN = "sensor_rm_noasan"


def _seed_sequences_and_mutators(cfg, layouts, dcmds):
    raw = {k: v for k, v in json.load(open(cfg.seeds)).items() if not k.startswith("_")}
    seeds, fmuts = [], []
    probe = None
    for name, spec in raw.items():
        vals = {k: (bytes.fromhex(v) if isinstance(v, str) else v)
                for k, v in spec["values"].items()}
        dcmd = dcmds[spec["dcmd"]]
        data = layouts[name].pack(vals)
        seeds.append(Sequence([Op("D", 0, dcmd=dcmd, data=data)]))
        fmuts.append(Mutator(layouts[name], vals, dcmd=dcmd))
        if spec.get("probe"):
            probe = (dcmd, data.hex())
    if probe is None:                      # fall back to the first seed as the probe
        s = next(iter(raw.values()))
        probe = (dcmds[s["dcmd"]], seeds[0].ops[0].data.hex())
    return seeds, fmuts, probe


def main(argv=None) -> int:
    import argparse, random
    ap = argparse.ArgumentParser(prog="pathfuzz-cov")
    ap.add_argument("--execs", type=int, default=400)
    ap.add_argument("--seconds", type=float, default=0.0, help="stop after S seconds if >0")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--respawn-every", type=int, default=1,
                    help="fresh driver every N sequences (1 = deterministic per-input)")
    args = ap.parse_args(argv)

    cfg = CovConfig()
    layouts, dcmds = _prepare(cfg)
    seeds, fmuts, (probe_dcmd, probe_hex) = _seed_sequences_and_mutators(cfg, layouts, dcmds)

    agent = GuestAgent(cfg.driver, cfg.path, probe_dcmd, probe_hex,
                       respawn_every=args.respawn_every)
    loop = CovLoop(transport=agent, seeds=seeds,
                   mutate_seq=SequenceMutator(rng=random.Random(args.seed + 1)),
                   field_mutators=fmuts, rng=random.Random(args.seed), batch_size=16)
    t0 = time.monotonic()
    try:
        loop.seed_run()
        while loop.tracker.execs < args.execs:
            if args.seconds and time.monotonic() - t0 > args.seconds:
                break
            n = min(loop.batch_size, args.execs - loop.tracker.execs)
            batch = [loop._next_input() for _ in range(n)]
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
    tgt = QemuTarget()
    seen, distinct = set(), []
    for f in loop.findings:
        if len(f.sequence.ops) == 1 and f.sequence.ops[0].kind == "D":
            op = f.sequence.ops[0]
            key = (op.dcmd, bytes(op.data))
            if key in seen:
                continue
            seen.add(key)
            distinct.append(Message("sensor_config", op.dcmd, bytes(op.data),
                                    "coverage-guided finding"))
    # phase 1 (cheap): confirm + minimise each distinct raw finding, dedup by the
    # minimised bytes so the many crashes that collapse to one bug cost one price.
    minimised, byhex = [], set()
    for m0 in distinct:
        res = confirm.confirm_and_minimise(tgt, CONFIRM_BUGGY, m0)
        if not res:
            continue
        m1, v0 = res
        if m1.raw.hex() in byhex:
            continue
        byhex.add(m1.raw.hex())
        minimised.append((m1, v0, len(m0.raw)))
    # phase 2 (expensive): reproduce + price each UNIQUE minimised finding.
    uniq = []
    for i, (m1, v0, orig) in enumerate(minimised, 1):
        uniq.append(confirm.reproduce_and_cost(
            tgt, CONFIRM_BUGGY, CONFIRM_TWIN, m1, v0, orig, run_dir, i,
            OUT_BIN, IN_CONTAINER, REPO))

    summaries = [
        report.TargetSummary(CONFIRM_BUGGY, "Apache-2.0 (planted)",
                             sent=loop.tracker.execs,
                             crashes=sum(f.verdict == "crash" for f in uniq),
                             hangs=sum(f.verdict == "hang" for f in uniq),
                             timeouts=sum(f.verdict == "timeout" for f in uniq),
                             with_reproducer=sum(1 for f in uniq if f.has_reproducer)),
        report.TargetSummary(CONFIRM_TWIN, "Apache-2.0 (clean twin)",
                             sent=loop.tracker.execs),
    ]
    meta = {
        "started_utc": stamp, "label": "QEMU TCG, emulated",
        "mode": "coverage-guided", "execs": loop.tracker.execs,
        "elapsed_s": round(elapsed, 1),
        "execs_per_s": round(loop.tracker.execs / elapsed, 1) if elapsed else None,
        "edges_covered": loop.tracker.total_edges, "corpus": len(loop.corpus),
        "raw_findings": len(loop.findings), "distinct_findings": len(uniq),
    }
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
    with open(os.path.join(run_dir, "results.json"), "w") as fh:
        json.dump(result, fh, indent=2)
    print(json.dumps(meta, indent=2))
    print(f"distinct findings: {len(uniq)}; report -> {os.path.relpath(run_dir, REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

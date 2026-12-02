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
from dataclasses import dataclass, field as dc_field
from datetime import datetime, timezone
from typing import Optional

from .campaign import Message
from .engine import AgentResult, AgentTransport, CovLoop, reply_counts
from .extractor import extract_from_file
from .layout import eval_dcmd, layout_check_source, layouts_for, parse_dcmd_defs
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

    def __init__(self, driver: str, path: str, probe_kind, probe_hex: str,
                 respawn_every: int = 1, plain_spawn: bool = False) -> None:
        kind = f"{probe_kind:08x}" if isinstance(probe_kind, int) else probe_kind
        env = f"export PF_COV_SHM={COV_SHM} && " + ("export PF_PLAIN_SPAWN=1 && " if plain_spawn else "")
        cmd = (f"cd {GUEST_DIR} && {env}"
               f"exec ./pf_agent ./{driver} {path} - {kind} {probe_hex} {respawn_every}")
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
        rep = kv.get("replies")
        return AgentResult(
            idx=idx, verdict=kv.get("verdict", "ok"),
            new_edges=int(kv.get("new", 0)), total_edges=int(kv.get("total", 0)),
            raw=int(kv.get("raw", 0)),
            exit_sig=int(kv["exit"]) if "exit" in kv else None,
            replies=tuple(x for x in rep.split(",") if x and x != "-") if rep else (),
            probe_reply=kv.get("probe"))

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
    driver: str = "sensor_rm_p1_cov"       # the binary the loop runs against
    path: str = "/dev/sensor"
    header: str = os.path.join(REPO, "drivers", "sensor_rm", "sensor_msg.h")
    seeds: str = os.path.join(REPO, "drivers", "sensor_rm", "seeds.json")
    dcmd_macros: tuple = (("config", "DCMD_SENSOR_CONFIG"), ("read", "DCMD_SENSOR_READ"))
    build: str = "make -C drivers cov && make -C drivers all"
    confirm_buggy: str = "sensor_rm_p1_noasan"
    confirm_twin: str = "sensor_rm_noasan"
    name_label: str = "planted (Apache-2.0)"
    twin_label: str = "clean twin (Apache-2.0)"
    private_findings: bool = False
    watchdog: Optional[str] = None         # "period:deadline:max_miss" (pf_watchdog) or None
    layout_check: Optional[dict] = None    # set by _prepare once qcc accepted the layout
    include_dirs: tuple = ()               # extra -I for the header (target.json)
    roles: tuple = ()                      # ("format.field", role) overrides
    instrument: bool = True                # False: no coverage feedback
    read_only: bool = False                # generate no io_write
    procs: tuple = ()                      # process names the guest clears before a trial
    launchers: dict = dc_field(default_factory=dict)   # launcher script name -> its text
    push: tuple = ()                       # extra host files to copy to the guest
    extra_bins: tuple = ()                 # other binaries of the target (guard, lane B)
    extract: str = ""                      # how the header was read (set by _prepare)
    skipped_formats: tuple = ()

    @classmethod
    def from_spec(cls, spec) -> "CovConfig":
        launchers, procs = {}, list(spec.process_names)
        if spec.launch:
            # A target with its own start command: the harness starts every
            # driver as `./<name> <path>`, so it gets a one-line script of that
            # name which replaces itself with the real command (same pid).
            name = f"pf_launch_{spec.name}"
            line = spec.launch.replace("{device_path}", spec.device_path)
            launchers[name] = f"#!/bin/sh\nexec {line}\n"
            driver = buggy = name
            twin = ""
            procs += [os.path.basename(line.split()[0]), name]
        else:
            buggy = spec.confirm_buggy or spec.driver_instrumented
            driver = spec.driver_instrumented if spec.instrument else buggy
            twin = spec.confirm_twin
            procs += [x for x in (driver, buggy, twin, spec.guard_binary, spec.bystander_b) if x]
        twin_lic = f" ({spec.licence})" if spec.licence else ""
        return cls(
            name=spec.name, driver=driver, path=spec.device_path,
            header=spec.header, seeds=spec.seeds,
            dcmd_macros=tuple(spec.dcmd_macros.items()),
            build=spec.build or "true",
            confirm_buggy=buggy, confirm_twin=twin,
            name_label=spec.label, twin_label="clean twin" + twin_lic,
            private_findings=spec.private_findings,
            watchdog=spec.watchdog.arg() if spec.watchdog else None,
            include_dirs=tuple(spec.include_dirs), roles=tuple(spec.roles.items()),
            instrument=spec.instrument, read_only=spec.read_only,
            procs=tuple(dict.fromkeys(procs)), launchers=launchers, push=tuple(spec.push),
            extra_bins=tuple(x for x in (spec.guard_binary, spec.bystander_b) if x))

    def target(self, watchdog="cfg") -> QemuTarget:
        return QemuTarget(watchdog=self.watchdog if watchdog == "cfg" else watchdog,
                          device_path=self.path, procs=self.procs)


HARNESS_BINS = ("pf_agent", "cov_read", "pf_send", "rt_client", "pf_watchdog")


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


def read_header(cfg: CovConfig, ext_dir: str, log=print):
    """Preprocess the header with qcc and return (layouts, devctl codes).

    First choice: the header as delivered, preprocessed together with the
    system headers it includes; only the structs defined in the header itself
    are kept (line markers), and typedefs resolve through the SDP's own. If the
    parser cannot read that output, fall back to the guarded form (system
    includes skipped with -DPATHFUZZ_HOST_EXTRACT), which needs the header to
    carry that guard. Which one was used is recorded."""
    macro_args = [f"{a}={b}" for a, b in cfg.dcmd_macros]
    env = dict(os.environ, PF_INCLUDE_DIRS=" ".join(cfg.include_dirs))
    _sh([os.path.join(REPO, "build", "extract_header.sh"), cfg.header, ext_dir, *macro_args],
        env=env)
    roles = dict(cfg.roles)
    formats, how = None, ""
    try:
        formats = extract_from_file(os.path.join(ext_dir, "structs_full.i"), add_prelude=False,
                                    only_file=os.path.basename(cfg.header))
        how = "header as delivered, with the system headers it includes"
    except Exception as e:                     # pycparser could not read the SDP headers
        log(f"prepare: full preprocess not parsed ({type(e).__name__}: {str(e)[:120]}); "
            "using the guarded form")
    if not formats:
        formats = extract_from_file(os.path.join(ext_dir, "structs.i"))
        how = "guarded form (-DPATHFUZZ_HOST_EXTRACT, system includes skipped)"
    layouts, skipped = layouts_for(formats, roles)
    for line in skipped:
        log("prepare: " + line)
    defs = parse_dcmd_defs(open(os.path.join(ext_dir, "dcmd.i")).read())
    dcmds = {n: eval_dcmd(e, layouts) for n, e in defs.items()}
    cfg.extract, cfg.skipped_formats = how, tuple(skipped)
    cfg.layout_check = layout_check(ext_dir, cfg.header, layouts, dcmds, cfg.dcmd_macros,
                                    cfg.include_dirs)
    log(f"prepare: {how}; layout and devctl codes checked against qcc "
        f"({cfg.layout_check['assertions']} assertions)")
    return layouts, dcmds


def probe_of(ops) -> tuple:
    """(kind, payload-hex) of a one-request probe, as the guest tools take it."""
    reqs = [o for o in ops if o.kind in ("D", "W", "R")]
    if len(reqs) != 1:
        raise ValueError("the probe seed must be exactly one devctl, read or write")
    o = reqs[0]
    if o.kind == "D":
        return f"{(o.dcmd or 0):08x}", o.data.hex() or "-"
    if o.kind == "W":
        return "w", o.data.hex() or "-"
    return f"r{o.nbytes}", "-"


def _prepare(cfg: CovConfig, log=print):
    """Build the pieces, push them, and derive layouts/dcmds/probe (host)."""
    ext_dir = os.path.join(REPO, "build", "out", "extract")
    os.makedirs(ext_dir, exist_ok=True)
    layouts, dcmds = read_header(cfg, ext_dir, log) if cfg.header else ({}, {})
    _sh([IN_CONTAINER, "make -C drivers harness"])
    _sh([IN_CONTAINER, cfg.build])               # the target's own build line
    _, _, (pkind, phex), _ = _seed_sequences_and_mutators(cfg, layouts, dcmds)
    with open(os.path.join(ext_dir, "probe.hex"), "w") as fh:
        fh.write(phex)
    with open(os.path.join(ext_dir, "probe.dcmd"), "w") as fh:
        fh.write(pkind)
    files = [os.path.join(OUT_BIN, b) for b in HARNESS_BINS]
    if not cfg.launchers:
        own = {cfg.driver, cfg.confirm_buggy, cfg.confirm_twin, *cfg.extra_bins} - {""}
        files += [os.path.join(OUT_BIN, b) for b in sorted(own)
                  if os.path.isfile(os.path.join(OUT_BIN, b))]
    files += list(cfg.push)
    for name, text in cfg.launchers.items():
        lp = os.path.join(ext_dir, name)
        with open(lp, "w") as fh:
            fh.write(text)
        os.chmod(lp, 0o755)
        files.append(lp)
    tgt = cfg.target()
    tgt.run(f"mkdir -p {GUEST_DIR}")
    # The image starts the system core dumper. With it running, a faulting
    # driver takes tens of milliseconds longer to exit (the core is written
    # first), and that would be billed to the message. All runs here are made
    # with it stopped; crash attribution starts its own dumper for one replay
    # (backtrace.py). Recorded in the run's meta as `core_dumper`.
    tgt.run("slay -f -Q dumper >/dev/null 2>&1; true")
    # a driver left over from an interrupted run keeps its file busy (and one
    # that has gone silent ignores a polite signal)
    left = " ".join(dict.fromkeys(list(cfg.procs) + ["pf_agent", "pf_watchdog", "rt_client"]))
    tgt.run(f"for p in {left}; do slay -s KILL -f -Q $p >/dev/null 2>&1; done; sleep 1; true")
    payload = files + [os.path.join(REPO, "build", "guest", "pf_trial.sh"),
                       os.path.join(ext_dir, "probe.hex"),
                       os.path.join(ext_dir, "probe.dcmd")]
    try:
        tgt.put(payload)
    except subprocess.CalledProcessError:      # a binary still being torn down
        time.sleep(3)
        tgt.put(payload)
    names = " ".join(os.path.basename(f) for f in files)
    tgt.run(f"cd {GUEST_DIR} && chmod +x {names}")
    log(f"prepare: built + pushed for target '{cfg.name}' ({len(files)} files)")
    return layouts, dcmds


def _seed_sequences_and_mutators(cfg, layouts, dcmds):
    """(seed sequences, field mutators, probe, named single-message seeds).

    A seed is either the field values of a header format (`values` + `dcmd`)
    or, for a target without a header, an op sequence (`ops`). The probe is the
    seed flagged `probe`, else the first seed."""
    from .sequence import parse_wire
    from .targetspec import load_seeds
    raw = load_seeds(cfg.seeds)
    seeds, fmuts, named = [], [], []
    probe = None
    for name, spec in raw.items():
        if "ops" in spec:
            seq = parse_wire("\n".join(spec["ops"]))
            for o in seq.ops:
                if o.kind == "O" and not o.path:
                    o.path = cfg.path
            seeds.append(seq)
            if spec.get("probe") or probe is None and len(raw) == 1:
                probe = probe_of(seq.ops)
            continue
        if name not in layouts:
            raise ValueError(f"seed {name!r}: the header has no such message format "
                             f"(or it was skipped: {'; '.join(cfg.skipped_formats) or 'none'})")
        vals = {k: (bytes.fromhex(v) if isinstance(v, str) else v)
                for k, v in spec["values"].items()}
        dcmd = dcmds[spec["dcmd"]]
        data = layouts[name].pack(vals)
        seeds.append(Sequence([Op("D", 0, dcmd=dcmd, data=data)]))
        named.append((name, dcmd, data))
        fmuts.append(Mutator(layouts[name], vals, dcmd=dcmd))
        if spec.get("probe"):
            probe = (f"{dcmd:08x}", data.hex() or "-")
    if probe is None:                      # fall back to the first seed as the probe
        probe = probe_of(seeds[0].ops)
    return seeds, fmuts, probe, named


def distinct_candidates(findings, fmt_of: dict) -> tuple:
    """Split the loop's raw findings into one-devctl messages and everything
    else (a read or write, or several requests), each list without repeats.
    Both kinds go on to confirmation; none is dropped for its shape."""
    seen, singles, seqs = set(), [], []
    for f in findings:
        ops = f.sequence.ops
        if len(ops) == 1 and ops[0].kind == "D":
            key = (ops[0].dcmd, bytes(ops[0].data))
            if key not in seen:
                seen.add(key)
                singles.append(Message(fmt_of.get(ops[0].dcmd, "unknown"), ops[0].dcmd,
                                       bytes(ops[0].data), "coverage-guided finding"))
        else:
            key = f.sequence.to_wire()
            if key not in seen:
                seen.add(key)
                seqs.append(f.sequence)
    return singles, seqs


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
    """Mutation loop (coverage-guided when the target is instrumented) ->
    minimise/reproduce/attribute/price every distinct finding -> results.json +
    results.md + report.html in runs/cov_<stamp>/."""
    import random
    spec = None
    if args.target:
        from .targetspec import load_target
        spec = load_target(args.target, REPO)
        for w in spec.warnings:
            log(f"target.json: {w}")
        cfg = CovConfig.from_spec(spec)
    else:
        cfg = CovConfig()
    layouts, dcmds = _prepare(cfg, log)
    seeds, fmuts, (probe_kind, probe_hex), named = \
        _seed_sequences_and_mutators(cfg, layouts, dcmds)
    probe = (probe_kind, probe_hex)
    fmt_of = {dcmd: name for name, dcmd, _ in named}
    plain = not cfg.instrument

    agent = GuestAgent(cfg.driver, cfg.path, probe_kind, probe_hex,
                       respawn_every=args.respawn_every, plain_spawn=plain)
    loop = CovLoop(transport=agent, seeds=seeds,
                   mutate_seq=SequenceMutator(rng=random.Random(args.seed + 1),
                                              allow_write=not cfg.read_only),
                   field_mutators=fmuts, rng=random.Random(args.seed), batch_size=16)
    t0 = time.monotonic()
    ops_by_kind: dict = {}
    held = 0
    answered: list = []                    # every AgentResult, for the reply-status counts
    names = {"O": "open", "C": "close", "D": "devctl", "W": "io_write", "R": "io_read"}

    def count(seqs):
        for sq in seqs:
            for op in sq.ops:
                k = names.get(op.kind, op.kind)
                ops_by_kind[k] = ops_by_kind.get(k, 0) + 1
    try:
        count(seeds)
        res0 = agent.run_batch(seeds)      # the valid seeds prime corpus and coverage
        answered += res0
        for sq, r in zip(seeds, res0):
            loop._record(sq, r)
        while loop.tracker.execs < args.execs:
            if args.seconds and time.monotonic() - t0 > args.seconds:
                break
            n = min(loop.batch_size, args.execs - loop.tracker.execs)
            batch = [loop._next_input() for _ in range(n)]
            count(batch)
            res = agent.run_batch(batch)
            answered += res
            for sq, r in zip(batch, res):
                held += r.verdict == "held"
                loop._record(sq, r)
    finally:
        agent.close()
    elapsed = time.monotonic() - t0

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
    run_dir = os.path.join(REPO, "runs", f"cov_{stamp}")
    os.makedirs(run_dir, exist_ok=True)

    # Minimise EVERY distinct finding and reproduce it on the non-instrumented
    # driver (deterministic), a fresh instance per trial.
    from . import confirm, report
    from .minimiser import minimise_sequence
    tgt = cfg.target()
    singles, seq_cands = distinct_candidates(loop.findings, fmt_of)

    # findings that are not one devctl: confirm and shrink them as sequences
    seq_min, seq_seen = [], set()
    if seq_cands:
        replayer = GuestAgent(cfg.confirm_buggy, cfg.path, probe_kind, probe_hex,
                              respawn_every=1, plain_spawn=plain or bool(cfg.launchers)
                              or cfg.confirm_buggy != cfg.driver)

        def verdict_of(sq):
            return replayer.run_batch([sq])[0].verdict
        try:
            for sq in seq_cands:
                v0 = verdict_of(sq)
                if v0 not in ("crash", "hang"):
                    log(f"  dropped: sequence did not reproduce on fresh {cfg.confirm_buggy} "
                        f"(got {v0})")
                    continue
                small = minimise_sequence(lambda x: verdict_of(x) == v0, sq)
                if len(small.ops) == 1 and small.ops[0].kind == "D":
                    op = small.ops[0]       # it is one devctl after all: the usual path
                    if (op.dcmd, bytes(op.data)) not in {(m.dcmd, m.raw) for m in singles}:
                        singles.append(Message(fmt_of.get(op.dcmd, "unknown"), op.dcmd,
                                               bytes(op.data), "coverage-guided finding"))
                    continue
                key = v0 + "|" + small.to_wire()
                if key not in seq_seen:
                    seq_seen.add(key)
                    seq_min.append((small, v0, sq.size))
        finally:
            replayer.close()

    # phase 1 (cheap): confirm + minimise each distinct raw finding, dedup by the
    # minimised bytes so the many crashes that collapse to one bug cost one price.
    minimised, byhex = [], set()
    for m0 in singles:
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
    twin = cfg.confirm_twin or cfg.confirm_buggy
    for i, (m1, v0, orig) in enumerate(minimised, 1):
        f = confirm.reproduce(tgt, cfg.confirm_buggy, twin, m1, v0, orig, run_dir, i, OUT_BIN,
                              IN_CONTAINER, REPO, device_path=cfg.path, probe=probe)
        reproduced.append(f)
        m1s[id(f)] = m1
    for j, (small, v0, orig) in enumerate(seq_min, len(minimised) + 1):
        from .campaign import Verdict
        m = Message("sequence", None, b"".join(o.data for o in small.ops),
                    "; ".join(o.to_line() for o in small.ops))
        f = confirm.reproduce(tgt, cfg.confirm_buggy, twin, m, Verdict(v0), orig, run_dir, j,
                              OUT_BIN, IN_CONTAINER, REPO, device_path=cfg.path, probe=probe,
                              ops=small.ops)
        reproduced.append(f)
        m1s[id(f)] = m
    if not cfg.confirm_twin:
        for f in reproduced:
            f.replay_twin = None            # no twin: nothing was replayed elsewhere
    # phase 3 (expensive): price ONE representative per distinct defect over
    # args.rt_runs repeats; the rest keep their reproducer but share the price.
    by_sig = {}
    for f in reproduced:
        sig = confirm.crash_signature(f) if not f.sequence else f.verdict + "@" + "|".join(f.sequence)
        by_sig.setdefault(sig, []).append(f)
    uniq = []
    for sig, group in by_sig.items():
        rep = group[0]
        m1 = m1s[id(rep)]
        rep.rt_cost = confirm.price(tgt, cfg.confirm_buggy, m1.dcmd, m1.raw,
                                    rt_runs=args.rt_runs, sender=rep.sender)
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
        summaries.append(report.TargetSummary(cfg.confirm_twin, cfg.twin_label,
                                              sent=loop.tracker.execs))
    meta = {
        "started_utc": stamp, "label": "QEMU TCG, emulated", "target": cfg.name,
        "mode": ("coverage-guided" if cfg.instrument else
                 "mutation without coverage feedback (target not instrumented)"),
        "execs": loop.tracker.execs,
        "elapsed_s": round(elapsed, 1),
        "execs_per_s": round(loop.tracker.execs / elapsed, 1) if elapsed else None,
        "edges_covered": loop.tracker.total_edges if cfg.instrument else None,
        "corpus": len(loop.corpus),
        "ops_by_kind": ops_by_kind,
        "rt_cost_runs": args.rt_runs,
        "layout_check": cfg.layout_check,
        "header_read": cfg.extract or "no header (op-sequence seeds)",
        "skipped_formats": list(cfg.skipped_formats),
        "device_path": cfg.path,
        "probe": {"kind": probe_kind, "payload_hex": probe_hex},
        "read_only": cfg.read_only,
        "held_requests": held,
        # how the requests of the executed inputs were answered (pf_agent's
        # reply status): an error reply and an accepted request both leave the
        # driver "ok", so they are counted apart here
        "reply_status": reply_counts(answered),
        "core_dumper": "stopped (system dumper is not running during the campaign or the "
                       "bystander measurements)",
        "supervisor": ({"kind": "pf_watchdog", "setting": cfg.watchdog} if cfg.watchdog
                       else {"kind": "restart-on-exit shell loop"}),
        "raw_findings": len(loop.findings),
        "reproduced_findings": len(reproduced),
        "distinct_defects": len(uniq),
    }
    if spec is not None:
        meta["origin"] = spec.origin or None
        meta["licence"] = spec.licence or None
        meta["upstream"] = spec.upstream
    if held:
        meta["held_note"] = ("held_requests: inputs in which one request was not answered "
                             "while the driver went on answering a new client's valid "
                             "request (a call that waits by design, such as a read with "
                             "nothing to read). Counted, not findings.")
    if cfg.private_findings:
        meta["note"] = "third-party target: counts only; findings disclosed privately"
    coverage = {"curve_exec_edges": loop.tracker.as_dict()["curve"] if cfg.instrument else []}
    negatives = ({"clean twin: 0 findings in confirm":
                  all(v == "ok" for f in uniq for v in (f.replay_twin or ["ok"]))}
                 if cfg.confirm_twin else {})
    text = report.render_report(summaries, uniq, meta, negatives)
    report.write_report(os.path.join(run_dir, "results.md"), text)
    result = {"meta": meta, "coverage": coverage,
              "targets": {s.target: {"sent": s.sent, "findings": s.findings,
                                     "crash": s.crashes, "hang": s.hangs,
                                     "timeout": s.timeouts,
                                     "with_reproducer": s.with_reproducer,
                                     "label": s.licence}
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


def describe_target(spec, out=print) -> None:
    """`campaign --dry-run --target`: what a live run would use, read from the
    target file alone. Nothing is built, nothing is pushed, nothing is sent."""
    cfg = CovConfig.from_spec(spec)
    out(f"dry run for target '{spec.name}' ({spec.label}) — {spec.source_path}")
    out(f"  device path: {cfg.path}")
    out(f"  header: {os.path.relpath(cfg.header, REPO) if cfg.header else 'none (op-sequence seeds)'}")
    if cfg.header:
        out(f"    devctl macros: {dict(cfg.dcmd_macros) or 'none'}")
        out(f"    include_dirs: {list(cfg.include_dirs) or 'none'}")
        out(f"    roles: {dict(cfg.roles) or 'none (name heuristic only)'}")
    out(f"  seeds: {os.path.relpath(cfg.seeds, REPO)}")
    out(f"  build line (in the container): {cfg.build}")
    out(f"  driver in the loop: {cfg.driver} — " +
        ("instrumented, coverage-guided" if cfg.instrument
         else "not instrumented: mutation with no coverage feedback"))
    for name, text in cfg.launchers.items():
        out(f"  launcher {name}: {text.splitlines()[1]}")
    out(f"  confirm on: {cfg.confirm_buggy}; clean twin: {cfg.confirm_twin or 'none'}")
    out(f"  files pushed besides the harness tools: "
        f"{[os.path.relpath(x, REPO) for x in cfg.push] or 'the binaries of the build line'}")
    for x in cfg.push:
        if not os.path.isfile(x):
            out(f"    missing on the host now: {os.path.relpath(x, REPO)} (the build line may create it)")
    out(f"  process names cleared before a trial: {list(cfg.procs)}")
    out(f"  read_only: {cfg.read_only}" + (" (no io_write is generated)" if cfg.read_only else ""))
    out(f"  supervisor: {'pf_watchdog ' + cfg.watchdog if cfg.watchdog else 'restart-on-exit loop'}")
    out(f"  budget: {spec.budget.max_missed_per_message} missed deadlines per message "
        f"(period {spec.budget.period_us} us); `accept --budget N` overrides it")
    if spec.contracts:
        from .contracts import name as _cname
        out(f"  declared contracts probed by regress/accept ({len(spec.contracts)}):")
        for c in spec.contracts:
            try:
                out(f"    - {_cname(c)}")
            except (KeyError, TypeError):
                out(f"    - (malformed contract entry: {c})")
    else:
        out("  declared contracts: none (regress and accept will not probe any)")
    out(f"  guard: {spec.guard_binary or 'none (no fix proof)'}; private findings: "
        f"{spec.private_findings}")
    out(f"  guest directory: {GUEST_DIR}; harness tools: {', '.join(HARNESS_BINS)}")
    for w in spec.warnings:
        out(f"  warning: {w}")
    from .targetspec import load_seeds
    seeds = load_seeds(cfg.seeds)
    out(f"  seeds: {len(seeds)} ({', '.join(seeds)}); probe: "
        f"{next((k for k, v in seeds.items() if v.get('probe')), 'first seed')}")
    if cfg.header:
        try:
            from .campaign import Generator
            formats = extract_from_file(cfg.header, host_view=True)
            lays, skipped = layouts_for(formats, dict(cfg.roles))
            for line in skipped:
                out("  " + line)
            total = 0
            for name, lay in lays.items():
                sv = {k: (bytes.fromhex(v) if isinstance(v, str) else v)
                      for k, v in (seeds.get(name, {}).get("values") or {}).items()}
                n = len(list(Generator().candidates(lay, sv, None)))
                total += n
                out(f"  message {name} ({lay.size} bytes): {n} candidate messages")
            out(f"  total: {total} candidate messages from the one-field generator "
                "(layout computed on the host; the live run checks it against qcc)")
        except Exception as e:
            out(f"  the header needs the preprocessor (qcc -E) before it can be listed here "
                f"({type(e).__name__}); the live run does that")
    out("dry run: nothing was built, pushed or sent")


def main(argv=None) -> int:
    run_campaign(_parse_args(argv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

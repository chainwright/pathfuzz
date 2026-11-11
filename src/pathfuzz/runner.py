"""Pathfuzz tool: one campaign, end to end, as a reusable object.

This is the productized form of the 11.11 go/no-go spike (spike.py stays as the
frozen go/no-go evidence). It reuses the same working pieces --- the header
extractor, the byte layout + devctl evaluation, the one-field `Generator`, the
QNX/QEMU transport, the reproducer `Minimiser` and the `report` renderer --- but
through the reusable `campaign.Campaign` / `campaign.Transport` abstractions, so
the host-side logic is unit-testable on a stub and the live run writes the
honest report.

Pipeline (Runner.run):
    read a driver header -> message formats + byte layouts + devctl codes
      (checked against qcc) -> one-field variants -> run each on a FRESH driver
      in the QEMU guest, for the buggy target and the clean twin -> record
      faults -> minimise the first finding to a one-message .c reproducer and
      replay it -> measure the real-time cost to a 1 kHz client -> write
      results.json and results.md.

Needs the QNX SDP toolchain (build/build_in_container.sh) and a running guest
(build/qemu_run.sh start). Importing this module needs neither; only `prepare`
and `run` touch the toolchain.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass, field as dc_field
from datetime import datetime, timezone
from typing import Optional

from . import report
from .campaign import Campaign, Generator, SeedSpec, Verdict
from .extractor import extract_from_file
from .layout import compute_layout, eval_dcmd, parse_dcmd_defs
from .minimiser import Minimiser
from .target import GUEST_DIR, REPO, QemuTarget, QemuTransport


@dataclass
class TargetConfig:
    """Which resource manager to test and how to build it.

    Defaults describe the planted-bug driver `drivers/sensor_rm` (case #1 +
    clean twin). A different target supplies its header, seeds and dcmd macro
    map; the rest of the pipeline is unchanged.
    """
    name: str = "sensor_rm"
    header: str = os.path.join(REPO, "drivers", "sensor_rm", "sensor_msg.h")
    seeds: str = os.path.join(REPO, "drivers", "sensor_rm", "seeds.json")
    # dcmd label (used in seeds.json) -> the macro name in the header
    dcmd_macros: dict = dc_field(default_factory=lambda: {
        "config": "DCMD_SENSOR_CONFIG", "read": "DCMD_SENSOR_READ"})
    buggy: str = "sensor_rm_p1_noasan"     # the target under test
    twin: str = "sensor_rm_noasan"         # the clean negative control
    # extra binaries to build/push alongside the drivers
    extra_bins: tuple = ("pf_send", "rt_client")


IN_CONTAINER = os.path.join(REPO, "build", "build_in_container.sh")
OUT_BIN = os.path.join(REPO, "build", "out", "gcc_ntox86_64")


def _sh(args, **kw) -> str:
    p = subprocess.run(args, capture_output=True, text=True, **kw)
    if p.returncode != 0:
        raise RuntimeError(f"{args} failed ({p.returncode}):\n{p.stdout}\n{p.stderr}")
    return p.stdout + p.stderr


def _decode_values(values: dict) -> dict:
    """seeds.json stores array fields as hex strings; decode to bytes."""
    out = {}
    for k, v in values.items():
        out[k] = bytes.fromhex(v) if isinstance(v, str) else v
    return out


class Runner:
    def __init__(self, cfg: Optional[TargetConfig] = None,
                 target: Optional[QemuTarget] = None,
                 log=print) -> None:
        self.cfg = cfg or TargetConfig()
        self.target = target or QemuTarget()
        self.transport = QemuTransport(self.target)
        self.log = log
        self.layouts: dict = {}
        self.dcmds: dict = {}
        self.seeds_raw: dict = {}

    # ---- 1. header -> formats -> layouts -> dcmd codes (checked by qcc)
    def prepare(self) -> None:
        cfg = self.cfg
        with open(cfg.seeds, encoding="utf-8") as fh:
            self.seeds_raw = {k: v for k, v in json.load(fh).items()
                              if not k.startswith("_")}
        ext_dir = os.path.join(REPO, "build", "out", "extract")
        macro_args = [f"{label}={macro}" for label, macro in cfg.dcmd_macros.items()]
        _sh([os.path.join(REPO, "build", "extract_header.sh"),
             cfg.header, ext_dir, *macro_args])
        formats = extract_from_file(os.path.join(ext_dir, "structs.i"))
        self.layouts = {f.name: compute_layout(f) for f in formats}
        with open(os.path.join(ext_dir, "dcmd.i"), encoding="utf-8") as fh:
            defs = parse_dcmd_defs(fh.read())
        self.dcmds = {name: eval_dcmd(expr, self.layouts) for name, expr in defs.items()}
        self._layout_check(ext_dir)
        self.log("prepare: layouts",
                 [(n, l.size) for n, l in self.layouts.items()],
                 "dcmd", {k: f"0x{v:08x}" for k, v in self.dcmds.items()},
                 "(checked against qcc)")
        self._build_and_push(ext_dir)

    def _layout_check(self, ext_dir: str) -> None:
        chk = os.path.join(ext_dir, "layout_check.c")
        with open(chk, "w") as fh:
            fh.write(f'#include <stddef.h>\n#include "{self.cfg.header}"\n')
            fh.write("\n".join(l.static_asserts() for l in self.layouts.values()) + "\n")
            for label, code in self.dcmds.items():
                macro = self.cfg.dcmd_macros[label]
                fh.write(f'_Static_assert((unsigned){macro} == 0x{code:08x}u, '
                         f'"dcmd {label}");\n')
        _sh([IN_CONTAINER, f"qcc -Vgcc_ntox86_64 -c -o {ext_dir}/layout_check.o {chk}"])

    def _build_and_push(self, ext_dir: str) -> None:
        cfg = self.cfg
        _sh([IN_CONTAINER, "make -C drivers"])
        # a valid probe message (a seed flagged probe=true) for the hang oracle
        probe_name = next(k for k, v in self.seeds_raw.items() if v.get("probe"))
        pv = _decode_values(self.seeds_raw[probe_name]["values"])
        probe_raw = self.layouts[probe_name].pack(pv)
        probe_dcmd = self.dcmds[self.seeds_raw[probe_name]["dcmd"]]
        with open(os.path.join(ext_dir, "probe.hex"), "w") as fh:
            fh.write(probe_raw.hex())
        with open(os.path.join(ext_dir, "probe.dcmd"), "w") as fh:
            fh.write(f"{probe_dcmd:08x}")
        bins = [os.path.join(OUT_BIN, b)
                for b in (cfg.buggy, cfg.twin, *cfg.extra_bins)]
        self.target.run(f"mkdir -p {GUEST_DIR}")
        self.target.put(bins + [os.path.join(REPO, "build", "guest", "pf_trial.sh"),
                                os.path.join(ext_dir, "probe.hex"),
                                os.path.join(ext_dir, "probe.dcmd")])
        self.log("prepare: built with qcc and pushed to the guest")

    def _campaign(self) -> Campaign:
        seeds = {}
        for name, spec in self.seeds_raw.items():
            seeds[name] = SeedSpec(name, self.dcmds[spec["dcmd"]],
                                   _decode_values(spec["values"]))
        return Campaign(self.layouts, seeds, Generator())

    # ---- 2..6. campaign, finding -> reproducer, real-time cost, report
    def run(self, run_dir: Optional[str] = None) -> dict:
        cfg = self.cfg
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
        run_dir = run_dir or os.path.join(REPO, "runs", f"campaign_{stamp}")
        os.makedirs(run_dir, exist_ok=True)
        camp = self._campaign()

        # campaign: buggy target and clean twin, fresh driver per message
        buggy_run = camp.run_target(self.transport, cfg.buggy)
        twin_run = camp.run_target(self.transport, cfg.twin)
        self.log(f"campaign: {len(buggy_run.case_results)} messages/build;",
                 f"{cfg.buggy} findings={buggy_run.findings}",
                 f"{cfg.twin} findings={twin_run.findings}")

        summaries = [
            report.summarise_run(cfg.buggy, "Apache-2.0 (planted)", buggy_run),
            report.summarise_run(cfg.twin, "Apache-2.0 (clean twin)", twin_run),
        ]
        negatives = {
            "valid seeds reply OK (buggy + twin)":
                buggy_run.seeds_ok and twin_run.seeds_ok,
            "clean twin: 0 findings, 0 harness errors":
                twin_run.findings == 0 and twin_run.harness_errors == 0,
        }

        findings = []
        idxs = buggy_run.finding_indices()
        if idxs:
            findings.append(self._first_finding(camp, buggy_run, idxs[0], run_dir))
        # Honest reproducer count: only findings with a standalone reproducer
        # actually built in this run (the tool minimises the first finding).
        for s in summaries:
            s.with_reproducer = sum(1 for f in findings
                                    if f.target == s.target and f.has_reproducer)

        meta = {
            "started_utc": stamp,
            "target": cfg.name,
            "guest": self.target.run("uname -a").strip(),
            "messages_per_build": len(buggy_run.case_results),
        }
        text = report.render_report(summaries, findings, meta, negatives)
        report.write_report(os.path.join(run_dir, "results.md"), text)
        result = {
            "meta": meta,
            "targets": {s.target: {"sent": s.sent, "findings": s.findings,
                                   "crash": s.crashes, "hang": s.hangs,
                                   "timeout": s.timeouts,
                                   "with_reproducer": s.with_reproducer}
                        for s in summaries},
            "negative_controls": negatives,
            "findings": [f.__dict__ for f in findings],
        }
        with open(os.path.join(run_dir, "results.json"), "w") as fh:
            json.dump(result, fh, indent=2)
        self.log("report written to", os.path.relpath(run_dir, REPO))
        return result

    def _first_finding(self, camp: Campaign, buggy_run, idx: int,
                        run_dir: str) -> "report.Finding":
        cfg = self.cfg
        m0 = buggy_run.case_results[idx].message
        v0 = buggy_run.case_results[idx].verdict
        # minimise (verdict-preserving, fresh driver each step)
        mini = Minimiser(
            replay=lambda m: self.transport.run_message(cfg.buggy, m).verdict,
            target_verdict=v0)
        m1, _ = mini.minimise(m0)
        c_src = mini.emit_reproducer_c(m1, title=f"{cfg.buggy} {m1.mutation}")
        c_path = os.path.join(run_dir, "repro_1.c")
        with open(c_path, "w") as fh:
            fh.write(c_src)
        rbin = os.path.join(OUT_BIN, "repro_1")
        _sh([IN_CONTAINER, f"qcc -Vgcc_ntox86_64 -Wall -o {rbin} {c_path}"])
        self.target.put([rbin])
        rep_buggy = [self.target.replay_bin(cfg.buggy, "repro_1").verdict.value
                     for _ in range(3)]
        rep_twin = [self.target.replay_bin(cfg.twin, "repro_1").verdict.value
                    for _ in range(3)]
        self.log("minimised", len(m0.raw), "->", len(m1.raw), "bytes;",
                 "reproducer replays buggy", rep_buggy, "twin", rep_twin)
        rt = self._rt_cost(m1)
        return report.Finding(
            target=cfg.buggy, format_name=m0.format_name, mutation=m0.mutation,
            verdict=v0.value, orig_bytes=len(m0.raw), min_bytes=len(m1.raw),
            min_hex=m1.raw.hex(), dcmd=f"0x{(m0.dcmd or 0):08x}",
            reproducer=os.path.relpath(c_path, REPO),
            replay_target=rep_buggy, replay_twin=rep_twin, rt_cost=rt)

    def _rt_cost(self, m1, runs: int = 3) -> dict:
        cfg = self.cfg
        baseline = [self.target.cost(cfg.buggy, None, None, secs=3.0, send_at=1.0)
                    for _ in range(runs)]
        finding = [self.target.cost(cfg.buggy, m1.dcmd, m1.raw, secs=3.0, send_at=1.0)
                   for _ in range(runs)]
        return report.rt_cost_summary(finding, baseline)


def main(argv=None) -> int:
    r = Runner()
    r.prepare()
    res = r.run()
    print(json.dumps(res["targets"], indent=2))
    # exit 0 if the tool ran, the twin stayed clean and a finding was reproduced
    ok = (res["negative_controls"].get("clean twin: 0 findings, 0 harness errors")
          and res["findings"]
          and all(v == res["findings"][0]["verdict"]
                  for v in res["findings"][0]["replay_target"]))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

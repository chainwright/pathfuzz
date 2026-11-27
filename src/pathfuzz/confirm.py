"""Confirm, minimise, reproduce and price a finding on a fresh driver.

The coverage-guided loop (engine/cov_runner) finds crashing inputs fast against
a persistent, instrumented driver. This module turns such an input into the
vendor-ready artefact, deterministically, on the *non-instrumented* driver using
the same fresh-driver-per-message path the 11.11 spike used (build/guest/
pf_trial.sh via target.QemuTarget):

    confirm -> minimise (verdict-preserving) -> standalone .c -> build with qcc
    -> replay on the buggy driver (same verdict) and the clean twin (harmless)
    -> real-time cost of the one message to the 1 kHz bystander client.

Reused by cov_runner for "minimise every distinct finding". Decides nothing by
label; every step is an execution verdict.
"""

from __future__ import annotations

import os
import subprocess

from . import report
from .campaign import Message, Verdict
from .minimiser import Minimiser


def _sh(args):
    p = subprocess.run(args, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"{args} failed ({p.returncode}):\n{p.stdout}\n{p.stderr}")
    return p.stdout + p.stderr


def confirm_and_minimise(target, buggy: str, m0: Message, log=print):
    """Confirm `m0` reproduces on a fresh non-instrumented driver and shrink it.
    Returns (m1, verdict) or None if it did not reproduce (a loop false alarm)."""
    v0 = target.single(buggy, m0.dcmd, m0.raw).verdict
    if v0 not in (Verdict.CRASH, Verdict.HANG, Verdict.TIMEOUT):
        log(f"  dropped: did not reproduce on fresh {buggy} (got {v0.value})")
        return None
    mini = Minimiser(replay=lambda m: target.single(buggy, m.dcmd, m.raw).verdict,
                     target_verdict=v0)
    m1, _ = mini.minimise(m0)
    return m1, v0


def reproduce(target, buggy: str, twin: str, m1: Message, v0: Verdict,
              orig_bytes: int, run_dir: str, idx: int, out_bin: str,
              in_container: str, repo: str, with_backtrace: bool = True, log=print,
              device_path: str = "/dev/null", probe=None, ops=None):
    """Emit a standalone .c for the minimised message, build it with qcc, replay
    on the buggy driver and the clean twin, and (for a crash) capture a
    backtrace. Does NOT price it — call `price()` for that. Returns a Finding
    with rt_cost=None; its `backtrace` top frame is the crash signature used to
    dedup findings that are really the same defect before the expensive pricing."""
    if ops is not None:                 # a finding that needs more than one devctl
        from .minimiser import emit_reproducer_c
        c_src = emit_reproducer_c(ops, device_path=device_path, probe=probe,
                                  title=f"{buggy}: {len(ops)} request(s)")
    else:
        mini = Minimiser(replay=lambda m: v0, target_verdict=v0)  # emitter only
        c_src = mini.emit_reproducer_c(m1, title=f"{buggy} {m1.mutation}",
                                       device_path=device_path, probe=probe)
    c_path = os.path.join(run_dir, f"repro_{idx}.c")
    with open(c_path, "w") as fh:
        fh.write(c_src)
    rbin = os.path.join(out_bin, f"repro_{idx}")
    _sh([in_container, f"qcc -Vgcc_ntox86_64 -Wall -o {rbin} {c_path}"])
    target.put([rbin])
    rep_buggy = [target.replay_bin(buggy, f"repro_{idx}").verdict.value for _ in range(3)]
    rep_twin = [target.replay_bin(twin, f"repro_{idx}").verdict.value for _ in range(3)]
    bt = None
    if v0 is Verdict.CRASH and with_backtrace:
        from . import backtrace
        driver_bin = os.path.join(out_bin, buggy)
        bt = backtrace.capture(target, buggy, f"repro_{idx}", driver_bin,
                               os.path.join(run_dir, "cores"), in_container, log=log,
                               device_path=device_path)
    log(f"finding {idx}: {v0.value}; {orig_bytes}->{len(m1.raw)}B; "
        f"replay buggy {rep_buggy} twin {rep_twin}"
        + (f"; top frame {bt[1] if bt and len(bt) > 1 else (bt[0] if bt else '-')}" if v0 is Verdict.CRASH else ""))
    return report.Finding(
        target=buggy, format_name=m1.format_name, mutation=m1.mutation,
        verdict=v0.value, orig_bytes=orig_bytes, min_bytes=len(m1.raw),
        min_hex=m1.raw.hex(), dcmd=(f"0x{(m1.dcmd or 0):08x}" if ops is None else None),
        reproducer=os.path.relpath(c_path, repo),
        replay_target=rep_buggy, replay_twin=rep_twin, rt_cost=None, backtrace=bt,
        sequence=[o.to_line() for o in ops] if ops is not None else None,
        sender=f"repro_{idx}" if ops is not None else None)


def crash_signature(f) -> str:
    """Group key: findings sharing a verdict and crash site are the same defect."""
    if f.backtrace:
        for fr in f.backtrace:                 # first frame in our own source file
            if ".c:" in fr and "libc/" not in fr:
                return f.verdict + "@" + fr.split(" at ")[-1]
    return f.verdict + "@" + (f.min_hex[:8] if f.verdict != "hang" else "hang")


def price(target, buggy: str, m1_dcmd, m1_raw, rt_runs: int = 10, baseline=None,
          sender=None):
    """Measure the bystander real-time cost of one message over `rt_runs` repeats
    (>=10 for a measurement), against a no-message baseline (measured here, or
    passed in when several messages share one). Returns rt_cost."""
    if baseline is None:
        baseline = [target.cost(buggy, None, None, secs=3.0, send_at=1.0)
                    for _ in range(rt_runs)]
    finding = [target.cost(buggy, m1_dcmd, m1_raw, secs=3.0, send_at=1.0, sender=sender)
               for _ in range(rt_runs)]
    return report.rt_cost_summary(finding, baseline)

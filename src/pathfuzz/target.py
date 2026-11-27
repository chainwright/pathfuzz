"""Transport to a QNX 8.0 QEMU guest over ssh (build/guest.sh).

Every `single` trial starts a FRESH driver instance in the guest, delivers one
message with `pf_send`, and decides the verdict by execution (guest script
build/guest/pf_trial.sh): the driver exited -> crash; a well-formed probe gets
no timely reply -> hang; otherwise ok. `cost` runs the driver under a restart
supervisor with the 1 kHz `rt_client` attached and returns its timing.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass, field as dc_field
from typing import Optional

from .campaign import CaseResult, Message, Transport, Verdict

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
GUEST_SH = os.path.join(REPO, "build", "guest.sh")
GUEST_DIR = "/data/pf"


@dataclass
class TrialOutput:
    verdict: Verdict
    kv: dict = dc_field(default_factory=dict)
    drvlog: list = dc_field(default_factory=list)
    raw: str = ""
    seconds: float = 0.0


def _parse(out: str) -> tuple[dict, list]:
    kv, drv = {}, []
    for line in out.splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k == "DRVLOG":
            drv.append(v.strip())
        elif k.isupper():
            kv[k] = v.strip()
    return kv, drv


def parse_lanes_output(out: str) -> dict:
    """Split `pf_trial.sh lanes` output into KEY=VALUE records and tick logs."""
    head, logs, cur = [], {}, None
    for line in out.splitlines():
        if line.startswith("@@TICKS "):
            cur = line.split()[1]
            logs[cur] = []
        elif line.startswith("@@END"):
            cur = None
        elif cur is not None:
            logs[cur].append(line)
        else:
            head.append(line)
    kv, drv = _parse("\n".join(head))

    def js(k):
        return json.loads(kv[k]) if kv.get(k, "").startswith("{") else None

    send = js("SEND")
    return {"ticks": {k: "\n".join(v) + "\n" for k, v in logs.items()},
            "rt_client": js("RT"), "rt_client_b": js("RT_B"), "send": send,
            "watchdog": _watchdog(kv, send),
            "driver_exits": _exits(kv), "raw_head": head}


def _watchdog(kv: dict, send) -> Optional[dict]:
    """Recovery summary from the supervisor's event log (`WDOG=`), if it ran."""
    from . import watchdog
    return watchdog.from_compact(kv.get("WDOG", ""), (send or {}).get("t0_ns"))


def _exits(kv: dict) -> list:
    """Driver exits the driver caused itself (`exit=<status>`), from the shell
    supervisor's list or from the watchdog's log (its own kills are excluded)."""
    if kv.get("WDOG", "").startswith("# pf-wdog"):
        from . import watchdog
        return [f"exit={e['kv'].get('status')}"
                for e in watchdog.parse_events(kv["WDOG"])["events"]
                if e["event"] == "exit" and e["kv"].get("cause") == "exit"]
    return kv.get("DRIVER_EXITS_DURING_RUN", "").split()


class QemuTarget:
    def __init__(self, timeout_s: float = 60.0, watchdog: Optional[str] = None,
                 device_path: str = "/dev/pf_sensor", procs=()) -> None:
        self.timeout_s = timeout_s
        # from target.json: where the driver attaches, and the process names
        # the guest script clears before a trial
        self.device_path = device_path
        self.procs = list(procs)
        # "period_ms:deadline_ms:max_miss" -> cost/lanes run under pf_watchdog;
        # None -> the plain restart-on-exit shell loop.
        self.watchdog = watchdog

    def _trial(self, args: str) -> str:
        return (f"PF_DEV={self.device_path} PF_PROCS='{' '.join(self.procs)}' "
                f"sh {GUEST_DIR}/pf_trial.sh {args}")

    @staticmethod
    def _msg(dcmd, raw, sender=None) -> str:
        """`<kind> <payload-hex>` as pf_trial.sh takes it. dcmd is an int (a
        devctl code), a kind string ("w", "r8"), or None; `sender` names a
        standalone reproducer binary that delivers the message instead."""
        if sender:
            return f"@{sender} -"
        hexs = raw.hex() if raw else "-"
        if dcmd is None:
            return f"0 {hexs}"
        return f"{dcmd:08x} {hexs}" if isinstance(dcmd, int) else f"{dcmd} {hexs}"

    def run(self, cmd: str, timeout: Optional[float] = None) -> str:
        p = subprocess.run([GUEST_SH, "run", cmd], capture_output=True, text=True,
                           timeout=timeout or self.timeout_s)
        return p.stdout + (("\n[stderr] " + p.stderr) if p.stderr.strip() else "")

    def put(self, files: list[str], dest: str = GUEST_DIR) -> None:
        subprocess.run([GUEST_SH, "put", *files, dest], check=True,
                       timeout=self.timeout_s)

    def single(self, driver: str, dcmd: Optional[int], raw: Optional[bytes]) -> TrialOutput:
        t0 = time.monotonic()
        out = self.run(self._trial(f"single {driver} {self._msg(dcmd, raw)}"))
        kv, drv = _parse(out)
        v = kv.get("VERDICT", "error")
        verdict = Verdict(v) if v in Verdict._value2member_map_ else Verdict.ERROR
        return TrialOutput(verdict, kv, drv, out, time.monotonic() - t0)

    def replay_bin(self, driver: str, repro_bin: str) -> TrialOutput:
        t0 = time.monotonic()
        out = self.run(self._trial(f"replay {driver} {repro_bin} x"))
        kv, drv = _parse(out)
        v = kv.get("VERDICT", "error")
        verdict = Verdict(v) if v in Verdict._value2member_map_ else Verdict.ERROR
        return TrialOutput(verdict, kv, drv, out, time.monotonic() - t0)

    def cost(self, driver: str, dcmd: Optional[int], raw: Optional[bytes],
             secs: float = 3.0, send_at: float = 1.0, watchdog="default",
             sender: Optional[str] = None) -> dict:
        """One bystander run. `watchdog="default"` uses the target's supervisor
        setting; pass None to force the plain restart-on-exit loop."""
        wd = self.watchdog if watchdog == "default" else watchdog
        out = self.run(self._trial(f"cost {driver} {self._msg(dcmd, raw, sender)} {secs} "
                                   f"{send_at} {wd or '-'}"), timeout=secs + 60)
        kv, drv = _parse(out)
        rt = json.loads(kv["RT"]) if kv.get("RT", "").startswith("{") else None
        send = json.loads(kv["SEND"]) if kv.get("SEND", "").startswith("{") else None
        return {"rt_client": rt, "send": send, "driver_exits": _exits(kv),
                "watchdog": _watchdog(kv, send), "drvlog": drv, "raw": out}

    def lanes(self, driver: str, dcmd: Optional[int], raw: Optional[bytes],
              lane_b_driver: Optional[str], secs: float = 3.0, send_at: float = 1.0,
              sender: Optional[str] = None) -> dict:
        """Two 1 kHz loops with per-tick logs (pf_trial.sh lanes). Returns the
        raw tick-log text per lane plus the send record; timeline.py parses it."""
        out = self.run(self._trial(f"lanes {driver} {self._msg(dcmd, raw, sender)} "
                                   f"{secs} {send_at} {lane_b_driver or '-'} "
                                   f"{self.watchdog or '-'}"), timeout=secs + 90)
        return parse_lanes_output(out)

    def as_case(self, msg: Message, t: TrialOutput) -> CaseResult:
        detail = []
        if "DRIVER_EXIT" in t.kv:
            detail.append(f"driver exit status {t.kv['DRIVER_EXIT']}")
        if "SEND" in t.kv:
            detail.append(f"send {t.kv['SEND']}")
        detail += t.drvlog[:2]
        return CaseResult(msg, t.verdict, "; ".join(detail))


class QemuTransport(Transport):
    """Live transport: delivers one message to a FRESH driver instance in the
    QNX 8.0 QEMU guest and returns an execution verdict (campaign.Transport).

    The drivers and clients must already be built and pushed to the guest
    (runner.Runner.prepare, or build/spike.sh). `verdict` comes from
    build/guest/pf_trial.sh, never from a field label.
    """

    def __init__(self, target: Optional["QemuTarget"] = None) -> None:
        self.target = target or QemuTarget()

    def run_message(self, driver: str, msg: Message) -> CaseResult:
        t = self.target.single(driver, msg.dcmd, msg.raw)
        return self.target.as_case(msg, t)

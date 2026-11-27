"""`target.json`: aim Pathfuzz at your own QNX 8.0 resource manager.

A target file names the header to read, the device path, a valid-message seed
set, the `devctl` macro map, how to build and launch the driver, and the
real-time budget. The coverage-guided runner (`cov_runner`) consumes it, so the
same engine runs against the planted driver, a user's driver, or an unmodified
SDP service — no code change, just a different `target.json`.

Minimal example (our planted driver), `targets/sensor_rm.json`:

    {
      "name": "sensor_rm",
      "header": "drivers/sensor_rm/sensor_msg.h",
      "device_path": "/dev/sensor",
      "seeds": "drivers/sensor_rm/seeds.json",
      "dcmd_macros": {"config": "DCMD_SENSOR_CONFIG", "read": "DCMD_SENSOR_READ"},
      "build": "make -C drivers cov && make -C drivers all",
      "driver_instrumented": "sensor_rm_p1_cov",
      "confirm_buggy": "sensor_rm_p1_noasan",
      "confirm_twin": "sensor_rm_noasan",
      "guard": {"build": "make -C drivers guarded GUARD_H={guard_h}",
                "binary": "sensor_rm_p1_guarded"},
      "budget": {"period_us": 1000, "max_missed_per_message": 50}
    }

For an **unmodified / binary-only** target (a stock SDP service) there is no
source to instrument and no clean twin: set `"instrument": false` and give the
launch command and a header of its public `devctl` codes. The loop then runs
without coverage feedback (blind mutation over the header grammar) on read-only
paths, and the report gives counts only (findings in vendor code are disclosed
privately; see README "Reporting").
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field as dc_field
from typing import Optional


@dataclass
class Budget:
    period_us: int = 1000
    max_missed_per_message: int = 50


@dataclass
class Watchdog:
    """Harness supervisor settings (drivers/common/pf_watchdog.c): a heartbeat
    with the valid probe every `period_ms`, `deadline_ms` to reply, and the
    driver is killed and restarted after `max_miss` failures in a row."""
    period_ms: int = 10
    deadline_ms: int = 20
    max_miss: int = 3

    def arg(self) -> str:
        return f"{self.period_ms}:{self.deadline_ms}:{self.max_miss}"

    def as_dict(self) -> dict:
        return {"kind": "pf_watchdog", "period_ms": self.period_ms,
                "deadline_ms": self.deadline_ms, "max_miss": self.max_miss}


@dataclass
class TargetSpec:
    name: str
    header: str                       # path to the C header (preprocessed by qcc -E)
    device_path: str                  # e.g. /dev/sensor
    seeds: str                        # seeds.json (valid messages)
    dcmd_macros: dict = dc_field(default_factory=dict)
    include_dirs: list = dc_field(default_factory=list)   # extra qcc -I for extract
    build: Optional[str] = None       # shell line to build (in the qnx-build container)
    instrument: bool = True
    driver_instrumented: str = ""     # the instrumented binary to fuzz
    confirm_buggy: str = ""           # non-instrumented binary for deterministic confirm
    confirm_twin: str = ""            # clean twin (optional; absent for stock targets)
    launch: Optional[str] = None      # explicit launch command (for binary-only targets)
    read_only: bool = False           # restrict to safe paths (stock SDP targets)
    budget: Budget = dc_field(default_factory=Budget)
    private_findings: bool = False    # report counts only; disclose privately
    # harden-and-prove (source targets only): how to rebuild the driver with a
    # generated guard header ({guard_h} = its absolute path) and the binary name.
    guard_build: str = ""
    guard_binary: str = ""
    # lane B of the timeline: an independent healthy driver binary (served on
    # its own path); defaults to the clean twin.
    bystander_b: str = ""
    # hang recovery: None = the plain restart-on-exit shell loop of week 2
    watchdog: Optional[Watchdog] = None
    # extra contracts the header cannot express (see harden.py): an offset+length
    # window against a limit {"kind":"window","format","offset","length","limit"},
    # or an upper bound on one field {"kind":"max","format","field","limit"}
    contracts: list = dc_field(default_factory=list)
    # facts for the security-policy fragment (secpol.py); None = not generated
    secpol: Optional[dict] = None
    source_path: str = ""             # the target.json this spec was loaded from

    @property
    def has_twin(self) -> bool:
        return bool(self.confirm_twin)


def load_target(path: str, repo: str) -> TargetSpec:
    """Load and validate a target.json. Relative paths resolve against `repo`."""
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    for req in ("name", "header", "device_path", "seeds"):
        if req not in d:
            raise ValueError(f"target.json missing required field: {req!r}")

    def rel(p):
        return p if os.path.isabs(p) else os.path.join(repo, p)

    b = d.get("budget", {})
    wd = None
    if d.get("watchdog"):
        w = d["watchdog"]
        wd = Watchdog(period_ms=int(w.get("period_ms", 10)),
                      deadline_ms=int(w.get("deadline_ms", 20)),
                      max_miss=int(w.get("max_miss", 3)))
        if wd.period_ms <= 0 or wd.deadline_ms <= 0 or wd.max_miss <= 0:
            raise ValueError("target.json 'watchdog' needs period_ms, deadline_ms and "
                             "max_miss all > 0")
    spec = TargetSpec(
        name=d["name"], header=rel(d["header"]), device_path=d["device_path"],
        seeds=rel(d["seeds"]), dcmd_macros=d.get("dcmd_macros", {}),
        include_dirs=[rel(x) for x in d.get("include_dirs", [])],
        build=d.get("build"), instrument=d.get("instrument", True),
        driver_instrumented=d.get("driver_instrumented", ""),
        confirm_buggy=d.get("confirm_buggy", ""),
        confirm_twin=d.get("confirm_twin", ""),
        launch=d.get("launch"), read_only=d.get("read_only", False),
        budget=Budget(period_us=b.get("period_us", 1000),
                      max_missed_per_message=b.get("max_missed_per_message", 50)),
        private_findings=d.get("private_findings", False),
        guard_build=(d.get("guard") or {}).get("build", ""),
        guard_binary=(d.get("guard") or {}).get("binary", ""),
        bystander_b=d.get("bystander_b", "") or d.get("confirm_twin", ""),
        watchdog=wd, contracts=list(d.get("contracts", [])),
        secpol=d.get("secpol"), source_path=os.path.abspath(path))

    for c in spec.contracts:
        need = {"window": ("format", "offset", "length"), "max": ("format", "field")}.get(
            c.get("kind"))
        if need is None or not all(k in c for k in need) or not isinstance(c.get("limit"), int):
            raise ValueError("target.json 'contracts': each entry needs an integer limit and "
                             "either kind 'window' with format, offset, length or kind 'max' "
                             "with format, field")
    if spec.instrument and not spec.driver_instrumented:
        raise ValueError("instrumented target needs 'driver_instrumented'")
    if not spec.instrument and not spec.launch:
        raise ValueError("binary-only target (instrument:false) needs 'launch'")
    return spec

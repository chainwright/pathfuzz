"""`target.json`: aim Pathfuzz at a QNX 8.0 resource manager.

A target file names the device path, a valid-message seed set, and how the
driver is built and started. For a driver with a message header it also names
the header and the `devctl` macro map. The coverage-guided runner
(`cov_runner`) consumes it, so the same engine runs against our demo drivers,
a driver built from somebody else's source, or a binary you only have the
executable of. Every key that is read is used, except `budget.period_us`,
which is recorded only (the client runs at 1 kHz); unknown keys are reported.

Our first demo driver, `targets/sensor_rm.json`:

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
      "budget": {"period_us": 1000, "max_missed_per_message": 5}
    }

A target that is not instrumented (`"instrument": false`) needs `launch`, the
command that starts it on the guest (`{device_path}` is substituted), and
`push`, the files to copy there. The loop then runs without coverage feedback
(mutation over the seeds only), there is no clean twin and no guard. Seeds for
a target without a header are op sequences (`"ops"`, the wire form of
`sequence.py`). `read_only` keeps `io_write` out of what is generated.
See `targets/README.md` for every key.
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


KNOWN_KEYS = {
    "name", "header", "device_path", "seeds", "dcmd_macros", "include_dirs", "roles", "build",
    "instrument", "driver_instrumented", "confirm_buggy", "confirm_twin", "launch", "push",
    "process_names", "read_only", "budget", "private_findings", "guard", "bystander_b",
    "watchdog", "contracts", "secpol", "origin", "licence", "upstream"}
ORIGINS = ("planted", "clean twin", "own", "third-party")
ROLES = ("length", "offset", "count", "subtype", "payload", "pointer", "reserved", "scalar")


@dataclass
class TargetSpec:
    name: str
    header: str                       # path to the C header ("" = no header: op-sequence seeds)
    device_path: str                  # where the driver attaches, e.g. /dev/sensor
    seeds: str                        # seeds.json (valid messages)
    dcmd_macros: dict = dc_field(default_factory=dict)
    include_dirs: list = dc_field(default_factory=list)   # extra -I for extract + layout check
    roles: dict = dc_field(default_factory=dict)          # "format.field" -> role override
    build: Optional[str] = None       # shell line to build (in the qnx-build container)
    instrument: bool = True
    driver_instrumented: str = ""     # the instrumented binary to fuzz
    confirm_buggy: str = ""           # non-instrumented binary for deterministic confirm
    confirm_twin: str = ""            # clean twin (optional; absent for stock targets)
    launch: Optional[str] = None      # start command on the guest ({device_path} substituted)
    push: list = dc_field(default_factory=list)           # host files copied to the guest
    process_names: list = dc_field(default_factory=list)  # extra names cleared before a trial
    read_only: bool = False           # generate no io_write
    budget: Budget = dc_field(default_factory=Budget)
    private_findings: bool = False    # report counts only; disclose privately
    # harden-and-prove (source targets only): how to rebuild the driver with a
    # generated guard header ({guard_h} = its absolute path) and the binary name.
    guard_build: str = ""
    guard_binary: str = ""
    # lane B of the timeline: an independent healthy driver binary (served on
    # its own path); defaults to the clean twin. None for a launch target.
    bystander_b: str = ""
    # hang recovery: None = a plain restart-on-exit shell loop
    watchdog: Optional[Watchdog] = None
    # extra contracts the header cannot express (see harden.py): an offset+length
    # window against a limit {"kind":"window","format","offset","length","limit"},
    # or an upper bound on one field {"kind":"max","format","field","limit"}
    contracts: list = dc_field(default_factory=list)
    # facts for the security-policy fragment (secpol.py); None = not generated
    secpol: Optional[dict] = None
    # provenance, shown in the reports: who wrote the driver and under what terms
    origin: str = ""                  # planted | clean twin | own | third-party
    licence: str = ""
    upstream: Optional[dict] = None   # {"url", "commit", ...} for third-party sources
    warnings: list = dc_field(default_factory=list)
    source_path: str = ""             # the target.json this spec was loaded from

    @property
    def has_twin(self) -> bool:
        return bool(self.confirm_twin)

    @property
    def label(self) -> str:
        """Provenance label for report tables, e.g. `planted (Apache-2.0)`."""
        o = self.origin or ("third-party" if self.private_findings else "own")
        return f"{o} ({self.licence})" if self.licence else o


def load_seeds(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return {k: v for k, v in json.load(fh).items() if not k.startswith("_")}


def resolve_path(p: str, target_file: str, repo: str) -> str:
    """Where a relative path named in a target file points.

    Beside the target file first, so a target kept in your own tree can name
    its header, seeds and binaries relative to itself. If nothing is there,
    in the tool's folder `repo` (how the targets committed here are written:
    `drivers/...`, `build/out/...`). A file that exists in neither place yet
    (a binary the build line will create) is expected beside the target file
    when that file lives outside the tool's folder, else in the tool's folder."""
    if os.path.isabs(p):
        return p
    here = os.path.dirname(os.path.abspath(target_file))
    beside, in_repo = os.path.join(here, p), os.path.join(repo, p)
    if os.path.exists(beside):
        return beside
    if os.path.exists(in_repo):
        return in_repo
    root = os.path.abspath(repo)
    inside = os.path.commonpath([root, here]) == root
    return in_repo if inside else beside


def load_target(path: str, repo: str) -> TargetSpec:
    """Load and validate a target.json. Relative paths are looked up beside
    the target file first, then in `repo` (see `resolve_path`)."""
    if not os.path.isfile(path):
        raise ValueError(f"target file not found: {path}")
    with open(path, encoding="utf-8") as fh:
        try:
            d = json.load(fh)
        except ValueError as e:
            raise ValueError(f"{path} is not valid JSON ({e})") from None
    if not isinstance(d, dict):
        raise ValueError(f"{path}: a target file is one JSON object")
    for req in ("name", "device_path", "seeds"):
        if req not in d:
            raise ValueError(f"target.json missing required field: {req!r}")

    def rel(p):
        return resolve_path(p, path, repo)

    warnings = [f"unknown key {k!r} is ignored" for k in sorted(d)
                if k not in KNOWN_KEYS and not k.startswith("_")]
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
    instrument = d.get("instrument", True)
    launch = d.get("launch")
    spec = TargetSpec(
        name=d["name"], header=rel(d["header"]) if d.get("header") else "",
        device_path=d["device_path"],
        seeds=rel(d["seeds"]), dcmd_macros=d.get("dcmd_macros", {}),
        include_dirs=[rel(x) for x in d.get("include_dirs", [])],
        roles=dict(d.get("roles", {})),
        build=d.get("build"), instrument=instrument,
        driver_instrumented=d.get("driver_instrumented", ""),
        confirm_buggy=d.get("confirm_buggy", ""),
        confirm_twin=d.get("confirm_twin", ""),
        launch=launch, push=[rel(x) for x in d.get("push", [])],
        process_names=list(d.get("process_names", [])),
        read_only=bool(d.get("read_only", False)),
        budget=Budget(period_us=b.get("period_us", 1000),
                      max_missed_per_message=b.get("max_missed_per_message", 50)),
        private_findings=d.get("private_findings", False),
        guard_build=(d.get("guard") or {}).get("build", ""),
        guard_binary=(d.get("guard") or {}).get("binary", ""),
        bystander_b=d.get("bystander_b", "") or d.get("confirm_twin", ""),
        watchdog=wd, contracts=list(d.get("contracts", [])),
        secpol=d.get("secpol"), origin=d.get("origin", ""), licence=d.get("licence", ""),
        upstream=d.get("upstream"), warnings=warnings,
        source_path=os.path.abspath(path))

    if spec.origin and spec.origin not in ORIGINS:
        raise ValueError(f"target.json 'origin' must be one of {', '.join(ORIGINS)}")
    for k, v in spec.roles.items():
        if "." not in k or v not in ROLES:
            raise ValueError("target.json 'roles': each entry is \"<format>.<field>\": one of "
                             + ", ".join(ROLES))
    for c in spec.contracts:
        need = {"window": ("format", "offset", "length"), "max": ("format", "field")}.get(
            c.get("kind"))
        if need is None or not all(k in c for k in need) or not isinstance(c.get("limit"), int):
            raise ValueError("target.json 'contracts': each entry needs an integer limit and "
                             "either kind 'window' with format, offset, length or kind 'max' "
                             "with format, field")
    if spec.instrument and not spec.driver_instrumented:
        raise ValueError("instrumented target needs 'driver_instrumented'")
    if not spec.instrument and not (spec.launch or spec.confirm_buggy):
        raise ValueError("a target with instrument:false needs 'launch' (the command that "
                         "starts it on the guest) or 'confirm_buggy' (a binary started as "
                         "`./<binary> <device_path>`)")
    if spec.launch and spec.guard_build:
        raise ValueError("'guard' needs a driver rebuilt from source; it cannot be combined "
                         "with 'launch'")
    if spec.launch and d.get("bystander_b"):
        raise ValueError("'bystander_b' (a second instance on its own path) cannot be combined "
                         "with 'launch'")
    if spec.launch:
        spec.bystander_b = ""
    if os.path.isfile(spec.seeds):
        from .sequence import parse_wire
        for name, e in load_seeds(spec.seeds).items():
            if "ops" in e:
                ops = parse_wire("\n".join(e["ops"])).ops
                if spec.read_only and any(o.kind == "W" for o in ops):
                    raise ValueError(f"read_only target: seed {name!r} contains an io_write")
            elif "values" in e:
                if not spec.header:
                    raise ValueError(f"seed {name!r} names message fields ('values'), so the "
                                     "target needs a 'header'; a target without one takes "
                                     "op-sequence seeds ('ops')")
            else:
                raise ValueError(f"seed {name!r} needs 'values' (fields of a header format) "
                                 "or 'ops' (an op sequence)")
    return spec

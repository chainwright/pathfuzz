"""The 16.11 go/no-go spike, end to end, from one command.

    python3 -m pathfuzz.spike            (guest must be up: build/qemu_run.sh start)

Steps (docs/spike_go_no_go.md):
  1. header -> formats: qcc -E the driver header, extract formats + field roles,
     compute byte layouts, CHECK them against qcc (_Static_assert compile), and
     evaluate the devctl command codes from the expanded macros;
  2. build the drivers, the sender and the 1 kHz client with qcc; push to guest;
  3. negative control: the valid seed messages -> ok on every build;
  4. campaign: one-field mutations of each seed, each on a fresh driver instance,
     on the planted build and on the clean twin;
  5. first finding: stability replays, minimise to the shortest message, emit a
     standalone .c reproducer, build it with qcc, replay it on fresh instances
     (planted -> same verdict, twin -> ok);
  6. real-time cost: the 1 kHz client during a baseline run and during the
     reproducer, with the driver under a restart supervisor.
Everything is written to runs/spike_<timestamp>/ (results.json, summary.md,
the reproducer .c, raw guest output).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

from .campaign import Generator, Message, Verdict
from .extractor import extract_from_file
from .layout import compute_layout, eval_dcmd, parse_dcmd_defs
from .minimiser import Minimiser
from .target import GUEST_DIR, REPO, QemuTarget

DRV_DIR = os.path.join(REPO, "drivers")
HEADER = os.path.join(DRV_DIR, "sensor_rm", "sensor_msg.h")
SEEDS = os.path.join(DRV_DIR, "sensor_rm", "seeds.json")
OUT_BIN = os.path.join(REPO, "build", "out", "gcc_ntox86_64")
LIBASAN = os.path.expanduser("~/qnx800/target/qnx/x86_64/lib/libasan.so.8")
IN_CONTAINER = os.path.join(REPO, "build", "build_in_container.sh")

# Primary builds: no sanitizer (crash oracle = abnormal exit by signal). The
# ASan builds of the resmgr fault on the first received message in this setup
# (open item, see docs/SPIKE_RESULT_2026-11.md); they are probed and recorded.
PLANTED = "sensor_rm_p1_noasan"
TWIN = "sensor_rm_noasan"
PLANTED_ASAN = "sensor_rm_p1"
TWIN_ASAN = "sensor_rm"


def sh(args, **kw) -> str:
    p = subprocess.run(args, capture_output=True, text=True, **kw)
    if p.returncode != 0:
        raise RuntimeError(f"{args} failed ({p.returncode}):\n{p.stdout}\n{p.stderr}")
    return p.stdout + p.stderr


class Log:
    def __init__(self, run_dir: str) -> None:
        self.run_dir = run_dir
        self.t0 = time.monotonic()
        self.fh = open(os.path.join(run_dir, "spike.log"), "w")

    def __call__(self, *a) -> None:
        line = f"[{time.monotonic() - self.t0:7.1f}s] " + " ".join(str(x) for x in a)
        print(line, flush=True)
        self.fh.write(line + "\n")
        self.fh.flush()


def main() -> int:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
    run_dir = os.path.join(REPO, "runs", f"spike_{stamp}")
    os.makedirs(run_dir, exist_ok=True)
    log = Log(run_dir)
    res: dict = {"started_utc": stamp, "steps": {}}
    tgt = QemuTarget()
    timings: dict = {}

    # ---- 0. versions
    res["versions"] = {
        "qemu": sh(["qemu-system-x86_64", "--version"]).splitlines()[0],
        "qcc": sh([IN_CONTAINER, "qcc -V 2>&1 | head -3"]).strip(),
        "guest": tgt.run("uname -a").strip(),
        "host": sh(["uname", "-mrs"]).strip(),
    }
    log("versions", json.dumps(res["versions"]))

    # ---- 1. header -> formats -> layouts -> dcmd codes
    t = time.monotonic()
    seeds = {k: v for k, v in json.load(open(SEEDS)).items() if not k.startswith("_")}
    ext_dir = os.path.join(REPO, "build", "out", "extract")
    sh([os.path.join(REPO, "build", "extract_header.sh"), HEADER, ext_dir,
        "config=DCMD_SENSOR_CONFIG", "read=DCMD_SENSOR_READ"])
    formats = extract_from_file(os.path.join(ext_dir, "structs.i"))
    layouts = {f.name: compute_layout(f) for f in formats}
    defs = parse_dcmd_defs(open(os.path.join(ext_dir, "dcmd.i")).read())
    dcmds = {name: eval_dcmd(expr, layouts) for name, expr in defs.items()}
    # layout check against the real compiler
    chk = os.path.join(ext_dir, "layout_check.c")
    with open(chk, "w") as fh:
        fh.write(f'#include <stddef.h>\n#include "{HEADER}"\n')
        fh.write("\n".join(l.static_asserts() for l in layouts.values()) + "\n")
        for name, code in dcmds.items():
            macro = {"config": "DCMD_SENSOR_CONFIG", "read": "DCMD_SENSOR_READ"}[name]
            fh.write(f'_Static_assert((unsigned){macro} == 0x{code:08x}u, "dcmd {name}");\n')
    sh([IN_CONTAINER, f"qcc -Vgcc_ntox86_64 -c -o {ext_dir}/layout_check.o {chk}"])
    res["steps"]["extract"] = {
        "formats": [
            {"name": l.fmt.name, "size": l.size,
             "fields": [{"name": fl.field.name, "type": fl.field.type_name,
                         "role": fl.field.role.value, "offset": fl.offset, "size": fl.size,
                         "governs": (l.fields[fl.field.describes_index].field.name
                                     if fl.field.describes_index is not None else None)}
                        for fl in l.fields]}
            for l in layouts.values()],
        "dcmd": {k: f"0x{v:08x}" for k, v in dcmds.items()},
        "layout_checked_by_qcc": True,
    }
    timings["extract_s"] = round(time.monotonic() - t, 1)
    log("extract ok:", {k: f"0x{v:08x}" for k, v in dcmds.items()},
        [(l.fmt.name, l.size) for l in layouts.values()], "layout matches qcc")

    # ---- 2. build + push
    t = time.monotonic()
    sh([IN_CONTAINER, "make -C drivers"])
    probe_name = next(k for k, v in seeds.items() if v.get("probe"))
    probe_raw = layouts[probe_name].pack(seeds[probe_name]["values"])
    probe_dcmd = dcmds[seeds[probe_name]["dcmd"]]
    with open(os.path.join(ext_dir, "probe.hex"), "w") as fh:
        fh.write(probe_raw.hex())
    with open(os.path.join(ext_dir, "probe.dcmd"), "w") as fh:
        fh.write(f"{probe_dcmd:08x}")
    tgt.run(f"mkdir -p {GUEST_DIR}/lib")
    tgt.put([os.path.join(OUT_BIN, b) for b in
             (TWIN, TWIN_ASAN, PLANTED, PLANTED_ASAN, "pf_send", "rt_client")]
            + [os.path.join(REPO, "build", "guest", "pf_trial.sh"),
               os.path.join(ext_dir, "probe.hex"), os.path.join(ext_dir, "probe.dcmd")])
    tgt.put([LIBASAN], f"{GUEST_DIR}/lib")
    timings["build_push_s"] = round(time.monotonic() - t, 1)
    log("built with qcc and pushed to guest")

    def seed_msg(fmt_name: str) -> Message:
        s = seeds[fmt_name]
        vals = dict(s["values"])
        for k, v in vals.items():
            if isinstance(v, str):
                vals[k] = bytes.fromhex(v)
        return Message(fmt_name, dcmds[s["dcmd"]], layouts[fmt_name].pack(vals), "seed (valid)")

    # ---- 3. negative control: valid seeds -> ok everywhere
    t = time.monotonic()
    neg = []
    for drv in (TWIN, PLANTED):
        for fmt_name in seeds:
            m = seed_msg(fmt_name)
            o = tgt.single(drv, m.dcmd, m.raw)
            neg.append({"driver": drv, "format": fmt_name, "verdict": o.verdict.value,
                        "send": o.kv.get("SEND")})
            log("seed", drv, fmt_name, "->", o.verdict.value, o.kv.get("SEND", ""))
    res["steps"]["seed_control"] = neg
    # ASan probe: does the sanitizer build answer a valid message at all?
    asan = []
    for drv in (TWIN_ASAN, PLANTED_ASAN):
        m = seed_msg(probe_name)
        o = tgt.single(drv, m.dcmd, m.raw)
        asan.append({"driver": drv, "verdict": o.verdict.value, "detail": o.kv.get("DETAIL"),
                     "drvlog": o.drvlog[:3]})
        log("asan probe", drv, "->", o.verdict.value, o.kv.get("DETAIL", ""))
    res["steps"]["asan_probe"] = asan
    timings["seed_control_s"] = round(time.monotonic() - t, 1)

    # ---- 4. campaign: planted vs clean twin (ASan builds), plus planted without ASan
    t = time.monotonic()
    gen = Generator()
    cands: list[Message] = []
    for fmt_name, s in seeds.items():
        vals = dict(s["values"])
        for k, v in vals.items():
            if isinstance(v, str):
                vals[k] = bytes.fromhex(v)
        cands += list(gen.candidates(layouts[fmt_name], vals, dcmds[s["dcmd"]]))
    log(f"campaign: {len(cands)} candidate messages per build")
    camp: dict = {}
    for drv in (PLANTED, TWIN):
        rows = []
        for m in cands:
            o = tgt.single(drv, m.dcmd, m.raw)
            rows.append({"format": m.format_name, "mutation": m.mutation,
                         "bytes": len(m.raw), "verdict": o.verdict.value,
                         "driver_exit": o.kv.get("DRIVER_EXIT"), "send": o.kv.get("SEND"),
                         "probe": o.kv.get("PROBE"), "drvlog": o.drvlog[:3],
                         "trial_s": round(o.seconds, 2)})
            log(f"{drv:<20} {m.mutation:<40} -> {o.verdict.value:<6}",
                o.kv.get("DRIVER_EXIT", ""), (o.drvlog[:1] or [""])[0][:90])
        camp[drv] = rows
    res["steps"]["campaign"] = camp
    timings["campaign_s"] = round(time.monotonic() - t, 1)
    bad = {"crash", "hang", "timeout"}
    counts = {d: sum(r["verdict"] in bad for r in rows) for d, rows in camp.items()}
    errors = {d: sum(r["verdict"] == "error" for r in rows) for d, rows in camp.items()}
    res["steps"]["campaign_counts"] = {"findings": counts, "harness_errors": errors,
                                       "sent_per_build": len(cands)}
    log("findings per build:", counts, "harness errors:", errors)

    # ---- 5. first finding on the planted build -> stability, minimise, reproducer
    first = next((i for i, r in enumerate(camp[PLANTED]) if r["verdict"] in bad), None)
    if first is None:
        res["verdict"] = "NO-GO (no finding on the planted build)"
        _finish(run_dir, res, timings, log)
        return 1
    m0 = cands[first]
    v0 = Verdict(camp[PLANTED][first]["verdict"])
    t = time.monotonic()
    stab = [tgt.single(PLANTED, m0.dcmd, m0.raw).verdict.value for _ in range(3)]
    log("stability replays of", m0.mutation, "->", stab)
    mini = Minimiser(replay=lambda m: tgt.single(PLANTED, m.dcmd, m.raw).verdict,
                     target_verdict=v0)
    m1, shrink_log = mini.minimise(m0)
    log("minimised:", m1.mutation, f"{len(m1.raw)} bytes", m1.raw.hex())
    c_src = mini.emit_reproducer_c(m1, title=f"{PLANTED} {m1.mutation}")
    c_path = os.path.join(run_dir, "repro_1.c")
    with open(c_path, "w") as fh:
        fh.write(c_src)
    rbin = os.path.join(REPO, "build", "out", "gcc_ntox86_64", "repro_1")
    sh([IN_CONTAINER, f"qcc -Vgcc_ntox86_64 -Wall -o {rbin} {c_path}"])
    tgt.put([rbin])
    rep_planted = [tgt.replay_bin(PLANTED, "repro_1") for _ in range(3)]
    rep_twin = [tgt.replay_bin(TWIN, "repro_1") for _ in range(3)]
    timings["finding_to_reproducer_s"] = round(time.monotonic() - t, 1)
    res["steps"]["finding"] = {
        "message": {"format": m0.format_name, "mutation": m0.mutation, "bytes": len(m0.raw),
                    "hex": m0.raw.hex(), "dcmd": f"0x{m0.dcmd:08x}"},
        "verdict": v0.value,
        "stability_replays": stab,
        "minimised": {"bytes": len(m1.raw), "hex": m1.raw.hex(), "steps": shrink_log},
        "reproducer_c": os.path.relpath(c_path, REPO),
        "replay_planted": [{"verdict": o.verdict.value, "exit": o.kv.get("DRIVER_EXIT"),
                            "send": o.kv.get("SEND")} for o in rep_planted],
        "replay_twin": [{"verdict": o.verdict.value, "send": o.kv.get("SEND")} for o in rep_twin],
    }
    log("reproducer replays planted:", [o.verdict.value for o in rep_planted],
        "twin:", [o.verdict.value for o in rep_twin])

    # ---- 6. real-time cost (1 kHz client, driver under restart supervisor)
    t = time.monotonic()
    cost = {}
    for label, drv, msg in (("baseline_twin_no_message", TWIN, None),
                            ("baseline_planted_no_message", PLANTED, None),
                            ("twin_with_reproducer", TWIN, m1),
                            ("planted_with_reproducer", PLANTED, m1)):
        runs = []
        for _ in range(3):
            c = tgt.cost(drv, msg.dcmd if msg else None, msg.raw if msg else None,
                         secs=3.0, send_at=1.0)
            runs.append({"rt_client": c["rt_client"], "send": c["send"],
                         "driver_exits": c["driver_exits"]})
            log("cost", label, json.dumps(c["rt_client"]), "exits:", c["driver_exits"])
        cost[label] = runs
    res["steps"]["rt_cost"] = cost
    timings["rt_cost_s"] = round(time.monotonic() - t, 1)

    # ---- verdict
    planted_found = counts[PLANTED] > 0
    twin_clean = counts[TWIN] == 0 and errors[TWIN] == 0
    seeds_ok = all(r["verdict"] == "ok" for r in neg)
    reproduced = all(o.verdict == v0 for o in rep_planted)
    twin_repro_ok = all(o.verdict == Verdict.OK for o in rep_twin)
    impact = any((r["rt_client"] or {}).get("failed", 0) > 0 for r in cost["planted_with_reproducer"])
    res["criteria"] = {
        "qcc_builds_driver_and_clients": True,
        "driver_answers_well_formed_messages": seeds_ok,
        "one_malformed_message_faults_planted_driver": planted_found,
        "reproducible_by_standalone_one_message_client": reproduced,
        "clean_twin_zero_findings": twin_clean,
        "reproducer_harmless_on_twin": twin_repro_ok,
        "rt_client_impact_measured": impact,
        "whole_loop_scripted": True,
    }
    res["verdict"] = "GO" if all(res["criteria"].values()) else "NO-GO"
    _finish(run_dir, res, timings, log)
    return 0 if res["verdict"] == "GO" else 1


def _finish(run_dir: str, res: dict, timings: dict, log: Log) -> None:
    res["timings"] = timings
    with open(os.path.join(run_dir, "results.json"), "w") as fh:
        json.dump(res, fh, indent=2)
    log("VERDICT:", res.get("verdict"), "criteria:", json.dumps(res.get("criteria", {})))
    log("results:", os.path.relpath(os.path.join(run_dir, "results.json"), REPO))


if __name__ == "__main__":
    sys.exit(main())

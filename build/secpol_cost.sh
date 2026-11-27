#!/bin/sh
# Bystander deadline numbers on an image with a security policy and on one
# without, by the same steps (build/secpol/guest_cost.sh).
#
#   build/secpol_cost.sh typed <label> [runs]   policy image: driver as pf_driver_t,
#                                               1 kHz client and sender as pf_client_t
#   build/secpol_cost.sh plain <label> [runs]   the same commands without types
#
#   PF_SSH_PORT  guest ssh port (default 10023, the secpol VM; the standard
#                guest is 10022)
#   PF_COST_DIR  guest work dir (default /data/home/root/pf)
#   -> build/out/secpol/cost_<label>.json and a table on stdout
#
# Three rows, <runs> runs each (default 10), 3 s per run, message at 1.0 s:
#   quiet   no message
#   valid   the valid sensor_config seed message
#   exits   the recorded "driver exits" reproducer of acceptance/sensor_rm, sent
#           by the allowed client to the planted build; restart-on-exit loop
# The supervisor is the plain shell loop on every image (no watchdog), so the
# only difference between the images is the policy.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
MODE=${1:?typed|plain}
LABEL=${2:?label}
RUNS=${3:-10}
export PF_SSH_PORT=${PF_SSH_PORT:-10023}
GD=${PF_COST_DIR:-/data/home/root/pf}
OUTB=$REPO/build/out/gcc_ntox86_64
OUT=$REPO/build/out/secpol
mkdir -p "$OUT"
ARGS=$(PYTHONPATH="$REPO/src" python3 - "$REPO" <<'PY'
import json, os, sys
repo = sys.argv[1]
from pathfuzz.extractor import extract_formats
from pathfuzz.layout import compute_layout
hdr = os.path.join(repo, "drivers", "sensor_rm", "sensor_msg.h")
src = "\n".join(l for l in open(hdr).read().splitlines() if not l.lstrip().startswith("#"))
lay = {f.name: compute_layout(f) for f in extract_formats(src)}
seeds = {k: v for k, v in json.load(open(os.path.join(repo, "drivers", "sensor_rm", "seeds.json"))).items() if not k.startswith("_")}
def pack(name):
    vals = {k: (bytes.fromhex(v) if isinstance(v, str) else v) for k, v in seeds[name]["values"].items()}
    return lay[name].pack(vals).hex()
rec = json.load(open(os.path.join(repo, "acceptance", "sensor_rm", "record.json")))
crash = [f for f in rec["findings"] if f["verdict"] == "crash"][0]
cfg_dcmd = crash["devctl"][2:]                    # the finding is a sensor_config message
probe_dcmd = open(os.path.join(repo, "build", "out", "secpol", "probe.dcmd")).read().strip()
assert pack("sensor_read") == open(os.path.join(repo, "build", "out", "secpol", "probe.hex")).read().strip()
print(probe_dcmd, pack("sensor_read"),
      "quiet:sensor_rm_noasan:0:-",
      "valid:sensor_rm_noasan:%s:%s" % (cfg_dcmd, pack("sensor_config")),
      "exits:sensor_rm_p1_noasan:%s:%s" % (cfg_dcmd, crash["minimised_hex"]))
PY
) || { echo "could not derive the messages"; exit 2; }
G=$HERE/guest.sh
"$G" run "mkdir -p $GD" || { echo "guest not reachable on port $PF_SSH_PORT"; exit 2; }
"$G" put "$OUTB/sensor_rm_noasan" "$OUTB/sensor_rm_p1_noasan" "$OUTB/rt_client" "$OUTB/pf_send" \
    "$HERE/secpol/guest_cost.sh" "$GD/" || exit 2
RAW=$OUT/cost_$LABEL.raw
"$G" run "chmod 755 $GD/guest_cost.sh $GD/rt_client $GD/pf_send $GD/sensor_rm_noasan $GD/sensor_rm_p1_noasan; sh $GD/guest_cost.sh $MODE $GD $RUNS $ARGS" > "$RAW" 2>&1
grep -q '^DONE' "$RAW" || { echo "guest script did not finish (see $RAW)"; tail -5 "$RAW"; exit 2; }
PYTHONPATH="$REPO/src" python3 - "$RAW" "$OUT/cost_$LABEL.json" "$LABEL" "$MODE" "$RUNS" <<'PY'
import json, sys
from datetime import datetime, timezone
from pathfuzz.report import _stat
raw, out, label, mode, runs = sys.argv[1:6]
info, rows, errors = {}, {}, []
for ln in open(raw).read().splitlines():
    p = ln.split(" ", 3)
    if p[0] == "INFO":
        k, v = ln[5:].split("=", 1); info[k] = v
    elif p[0] in ("RT", "SEND") and len(p) == 4 and p[3].startswith("{"):
        rows.setdefault(p[1], {"RT": [], "SEND": []})[p[0]].append(json.loads(p[3]))
    elif p[0] == "EXITS":
        rows.setdefault(p[1], {"RT": [], "SEND": []}).setdefault("EXITS", []).append(" ".join(p[3:]).strip())
    elif p[0] == "ERROR":
        errors.append(ln)
rec = {"label": label, "mode": mode, "runs_requested": int(runs), "info": info, "errors": errors,
       "measured_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
       "emulation": "QEMU TCG, emulated", "supervisor": "restart-on-exit shell loop (no watchdog)",
       "rows": {}}
for name, r in rows.items():
    pick = lambda k: [x.get(k) for x in r["RT"]]
    rec["rows"][name] = {
        "runs": len(r["RT"]),
        "missed_deadlines": _stat(pick("missed_deadlines")),
        "failed": _stat(pick("failed")),
        "late_wakeups": _stat(pick("late_wakeups")),
        "mean_ok_latency_us": _stat(pick("mean_ok_latency_us")),
        "max_block_us": _stat(pick("max_block_us")),
        "max_outage_ms": _stat(pick("max_outage_ms")),
        "send_results": sorted({s.get("result") for s in r["SEND"]}),
        "driver_exits": sorted(set(" ".join(r.get("EXITS", [])).split())),
        "raw_missed": pick("missed_deadlines"),
    }
json.dump(rec, open(out, "w"), indent=2)
print("image: %s  mode: %s  policy: %s  generator: %s  dumper: %s" % (
    label, mode, info.get("policy") or "none", info.get("generator"), info.get("dumper")))
for name, r in rec["rows"].items():
    m, l = r["missed_deadlines"], r["mean_ok_latency_us"]
    print("  %-6s runs %2d  missed deadlines median %s (range %s-%s)  mean ok latency median %s us  send %s  exits %s" % (
        name, r["runs"], m and m["median"], m and m["min"], m and m["max"], l and l["median"],
        ",".join(x for x in r["send_results"] if x) or "-", ",".join(r["driver_exits"]) or "-"))
for e in errors:
    print("  " + e)
print("wrote " + out)
sys.exit(1 if errors or any(v["runs"] != int(runs) for v in rec["rows"].values()) or len(rec["rows"]) != 3 else 0)
PY

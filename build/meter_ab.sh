#!/bin/sh
# Side by side: the iteration-3 rt_client (rebuilt from git history, commit c2c37a1)
# and the current one, on the same guest, in alternating order.
#
#   build/meter_ab.sh [pairs]        (default 10; needs the sensor_rm binaries on
#                                     the guest, as after a sensor_rm campaign)
#
# Why: in iteration 4 the 1 kHz meter moved its loop into a child process and began
# charging a failed request for every period it was outstanding. This check
# asks whether that changes the numbers of the first driver, whose packs were
# measured with the iteration-3 meter. Two conditions, driver under pf_watchdog
# (10:20:3), 3 s runs:
#   quiet   no message
#   stops   the committed "stops serving" message of acceptance/sensor_rm at 1.0 s
# Prints every run and the medians. It decides nothing; read the spread.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
PAIRS=${1:-10}
OUTB=$REPO/build/out/gcc_ntox86_64
mkdir -p "$REPO/build/out/w3_client"
git -C "$REPO" show c2c37a1:drivers/common/rt_client.c > "$REPO/build/out/w3_client/rt_client_w3.c" || exit 2
"$HERE/build_in_container.sh" "qcc -Vgcc_ntox86_64 -Wall -O1 -g -o build/out/gcc_ntox86_64/rt_client_w3 build/out/w3_client/rt_client_w3.c" >/dev/null || exit 2
MSG=$(python3 -c 'import json,sys; f=[x for x in json.load(open(sys.argv[1]))["findings"] if x["verdict"]=="hang"][0]; print(f["devctl"][2:], f["minimised_hex"])' "$REPO/acceptance/sensor_rm/record.json") || exit 2
G=$HERE/guest.sh
"$G" put "$OUTB/rt_client_w3" "$OUTB/rt_client" "$OUTB/pf_send" "$OUTB/pf_watchdog" "$HERE/guest/pf_trial.sh" /data/pf || exit 2
OUT=$("$G" run "export PF_DEV=/dev/pf_meter_ab PF_PROCS=\"sensor_rm_noasan sensor_rm_p1_noasan\" && cd /data/pf && printf c0100552 > probe.dcmd && printf 00000000010000000400000000000000 > probe.hex && cp rt_client rt_client_w4 && sed 's#\\./rt_client #./\$RTBIN #g' pf_trial.sh > pf_trial_ab.sh && i=1 && while [ \$i -le $PAIRS ]; do if [ \$((i % 2)) -eq 1 ]; then ORDER='rt_client_w3 rt_client_w4'; else ORDER='rt_client_w4 rt_client_w3'; fi; for v in \$ORDER; do echo \"AB quiet \$v \$(RTBIN=\$v sh pf_trial_ab.sh cost sensor_rm_p1_noasan 0 - 3.0 1.0 10:20:3 | sed -n 's/^RT=//p')\"; echo \"AB stops \$v \$(RTBIN=\$v sh pf_trial_ab.sh cost sensor_rm_p1_noasan $MSG 3.0 1.0 10:20:3 | sed -n 's/^RT=//p')\"; done; i=\$((i+1)); done; rm -f pf_trial_ab.sh rt_client_w4")
printf '%s\n' "$OUT" | PYTHONPATH="$REPO/src" python3 -c '
import json, sys
from pathfuzz.report import _stat
rows = {}
for ln in sys.stdin.read().splitlines():
    p = ln.split(" ", 3)
    if p[0] == "AB" and len(p) == 4 and p[3].startswith("{"):
        rows.setdefault((p[1], p[2]), []).append(json.loads(p[3]))
name = {"rt_client_w3": "iteration-3 meter", "rt_client_w4": "current meter"}
for cond in ("quiet", "stops"):
    for m in ("rt_client_w3", "rt_client_w4"):
        r = rows.get((cond, m), [])
        missed = [x["missed_deadlines"] for x in r]
        s, o, l = _stat(missed), _stat([x["max_outage_ms"] for x in r]), _stat([x["mean_ok_latency_us"] for x in r])
        b = _stat([x.get("blocked_ticks") for x in r])
        print("%-5s %-13s runs %2d  missed %s  median %s (range %s-%s)  outage ms median %s  mean latency us median %s  blocked_ticks median %s" % (
            cond, name[m], len(r), missed, s and s["median"], s and s["min"], s and s["max"],
            o and o["median"], l and l["median"], b["median"] if b else "n/a"))
'

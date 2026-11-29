#!/bin/sh
# Self-check: a driver that goes silent, and the harness clients. Live on the guest.
#
#   build/silent_selfcheck.sh [planted-driver] [dcmd-hex] [payload-hex] [period:deadline:max_miss]
#   (defaults: the ring_rm planted build and the minimised message of its
#    committed finding; binaries and probe must already be on the guest, as
#    after `pathfuzz campaign --target targets/ring_rm.json`.)
#
# On QNX a request the server has already received keeps its sender
# REPLY-blocked until the server replies: the resource-manager channel is
# created with _NTO_CHF_UNBLOCK, so the sender's timeout or signal only sends
# the server a pulse (sources in docs/SILENT_DRIVER_2026-11-27.md). The planted
# ring_rm build receives the next valid request and never answers it. What this
# check shows, one PASS/FAIL line per fact, exit 1 on any FAIL:
#   - the iteration-3 rt_client (rebuilt here from git history, commit c2c37a1)
#     stalls: no result 2 s after its run should have ended, thread state
#     REPLY, our old client process still present after kill -9, gone once
#     the driver is killed;
#   - the current rt_client finishes on time, counts the missed deadlines and
#     says the request was still blocked at the end;
#   - under the watchdog the driver is restarted and the same client is
#     answered again;
#   - pf_send, used as the probe, reports the blocked request and returns.
# This checks the harness, not a third party's driver.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
DRV=${1:-ring_rm_p3_noasan}
# default message: the minimised one of the committed ring_rm finding
REC=$REPO/acceptance/ring_rm/record.json
FROM_REC=$(python3 -c 'import json,sys; f=json.load(open(sys.argv[1]))["findings"][0]; print(f["devctl"][2:], f["minimised_hex"])' "$REC" 2>/dev/null || echo "80100571 43520100110000000000000000000000")
DCMD=${2:-${FROM_REC% *}}
HEX=${3:-${FROM_REC#* }}
WD=${4:-10:20:3}
OUTB=$REPO/build/out/gcc_ntox86_64
mkdir -p "$REPO/build/out/w3_client"
git -C "$REPO" show c2c37a1:drivers/common/rt_client.c > "$REPO/build/out/w3_client/rt_client_w3.c" || exit 2
"$HERE/build_in_container.sh" "qcc -Vgcc_ntox86_64 -Wall -O1 -g -o build/out/gcc_ntox86_64/rt_client_w3 build/out/w3_client/rt_client_w3.c" >/dev/null || exit 2
OUT=$("$HERE/guest.sh" put "$HERE/guest/pf_silentcheck.sh" "$OUTB/rt_client_w3" /data/pf && \
      "$HERE/guest.sh" run "sh /data/pf/pf_silentcheck.sh $DRV $DCMD $HEX $WD")
printf '%s\n' "$OUT" | grep -v '^WDOG=' | sed 's/"t0_ns":[0-9]*/"t0_ns":…/'
printf '%s\n' "$OUT" | PYTHONPATH="$REPO/src" python3 -c '
import json, sys
from pathfuzz import watchdog
kv = dict(l.split("=", 1) for l in sys.stdin.read().splitlines() if "=" in l)
fails = 0
def verdict(ok, label, detail):
    global fails
    print(("PASS " if ok else "FAIL ") + label + " -- " + str(detail))
    fails += 0 if ok else 1
js = lambda k: json.loads(kv[k]) if kv.get(k, "").startswith("{") else {}
if "ERROR" in kv:
    verdict(False, "setup", kv["ERROR"])
old_send, new, wd, probe = js("OLD_SEND"), js("NEW_RT"), js("WD_RT"), js("PROBE")
verdict(old_send.get("result") == "ok", "the message itself gets a normal reply", old_send.get("result"))
verdict(kv.get("OLD_ALIVE_2S_AFTER_END") == "1" and kv.get("OLD_RESULT_BYTES") == "0",
        "iteration-3 rt_client stalls: still running 2 s after its 2 s run should have ended, no result",
        "alive=%s result bytes=%s" % (kv.get("OLD_ALIVE_2S_AFTER_END"), kv.get("OLD_RESULT_BYTES")))
verdict("REPLY" in kv.get("OLD_STATE", ""), "its thread is REPLY-blocked on the driver", kv.get("OLD_STATE", "").strip())
verdict(kv.get("OLD_SURVIVES_SIGKILL") == "1", "our iteration-3 client process is still there after kill -9 while the driver is silent", kv.get("OLD_SURVIVES_SIGKILL"))
verdict(kv.get("OLD_GONE_AFTER_DRIVER_KILL") == "1", "it is gone once the driver is killed", kv.get("OLD_GONE_AFTER_DRIVER_KILL"))
verdict(kv.get("NEW_ALIVE_HALF_S_AFTER_END") == "0" and new.get("ticks") == 2000,
        "current rt_client finishes on time with a result",
        "alive 0.5 s after the end=%s, elapsed %s ms" % (kv.get("NEW_ALIVE_HALF_S_AFTER_END"), new.get("elapsed_ms")))
verdict(new.get("blocked_at_end") is True and new.get("outage_open_at_end") is True and (new.get("missed_deadlines") or 0) > 1400,
        "it counts the missed deadlines and reports the request as still blocked",
        "missed %s of 2000, blocked_ticks %s, ok %s" % (new.get("missed_deadlines"), new.get("blocked_ticks"), new.get("ok")))
verdict(kv.get("NEW_LEFT_AFTER_DRIVER_KILL") == "0", "the blocked child process is gone once the driver is killed",
        "before: %s after: %s" % (kv.get("NEW_LEFT_BEFORE_DRIVER_KILL", "").strip() or "-", kv.get("NEW_LEFT_AFTER_DRIVER_KILL")))
ev = watchdog.parse_events(kv.get("WDOG", "")) if kv.get("WDOG", "").startswith("# pf-wdog") else {"events": [], "config": {}}
t_msg = js("WD_SEND").get("t0_ns")
s = watchdog.recovery_summary(ev, t_msg) if t_msg else {}
for e in ev["events"]:
    if t_msg and e["t_ns"] >= t_msg:
        print("   %+9.2f ms  %s %s" % ((e["t_ns"] - t_msg) / 1e6, e["event"], " ".join(k + "=" + v for k, v in e["kv"].items())))
verdict(s.get("cause") == "watchdog" and s.get("restarts") == 1, "under the watchdog the silent driver is killed and restarted once",
        "declared stuck %s ms after the message, answering again after %s ms" % (s.get("detect_ms"), s.get("restore_ms")))
verdict(wd.get("blocked_at_end") is False and wd.get("outage_open_at_end") is False and (wd.get("blocked_ticks") or 0) > 0
        and (wd.get("ok") or 0) + (wd.get("failed") or 0) == 2000,
        "the same client counts the misses and is answered again",
        "missed %s, outage %s ms, blocked_ticks %s, ok %s" % (wd.get("missed_deadlines"), wd.get("max_outage_ms"), wd.get("blocked_ticks"), wd.get("ok")))
verdict(kv.get("PROBE_RC") == "20" and probe.get("blocked") is True,
        "pf_send as the probe returns and reports the blocked request",
        "rc=%s result=%s after %s ms" % (kv.get("PROBE_RC"), probe.get("result"), round((probe.get("elapsed_us") or 0) / 1000.0, 1)))
verdict(kv.get("PROBE_LEFT_AFTER_DRIVER_KILL") == "0", "its blocked child is gone once the driver is killed",
        "before: %s after: %s" % (kv.get("PROBE_LEFT", "").strip() or "-", kv.get("PROBE_LEFT_AFTER_DRIVER_KILL")))
print("silent_selfcheck: " + ("all checks passed" if not fails else "%d check(s) failed" % fails))
sys.exit(1 if fails else 0)
'

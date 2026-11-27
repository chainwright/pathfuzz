#!/bin/sh
# Self-check of the harness watchdog's timeout path, live on the guest.
#
#   build/watchdog_selfcheck.sh [driver] [period:deadline:max_miss]
#   (defaults: sensor_rm_noasan 10:20:3; binaries and probe must already be on
#    the guest, as after any `pathfuzz campaign --target ...`. The driver has to
#    be the healthy build of the target that ran last: the probe on the guest is
#    that target's valid message, and another driver answers it with an error,
#    which makes the first check fail.)
#
# A healthy driver is frozen with SIGSTOP. It then answers nothing. What the
# check expects, and why:
#   - the heartbeat call does NOT come back with a timeout. The frozen driver's
#     thread was waiting in receive, so the kernel hands it the request and the
#     client is REPLY-blocked at once; from there a client-side timeout only asks
#     the server to release the client, and a frozen server does not. (Observed
#     26 Nov 2026: no "miss" event at all, the watchdog thread shown as REPLY by
#     pidin. The QNX documentation says the same; sources in
#     docs/SILENT_DRIVER_2026-11-27.md.)
#   - the watchdog therefore has to notice the call that never returned, kill
#     the driver, start a new one, and a valid probe must be answered again.
# One PASS/FAIL line per fact, exit 1 on any FAIL. This is a check of the test
# fixture itself; it is not a finding about any driver.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
DRV=${1:-sensor_rm_noasan}
WD=${2:-10:20:3}
OUT=$("$HERE/guest.sh" put "$HERE/guest/pf_wdcheck.sh" /data/pf && \
      "$HERE/guest.sh" run "sh /data/pf/pf_wdcheck.sh $DRV $WD")
printf '%s\n' "$OUT" | grep -v '^WDOG=' | sed 's/"t0_ns":[0-9]*/"t0_ns":…/' 
printf '%s\n' "$OUT" | PYTHONPATH="$HERE/../src" python3 -c '
import json, sys
from pathfuzz import watchdog
kv = dict(l.split("=", 1) for l in sys.stdin.read().splitlines() if "=" in l)
fails = 0
def verdict(ok, label, detail):
    global fails
    print(("PASS " if ok else "FAIL ") + label + " -- " + str(detail))
    fails += 0 if ok else 1
js = lambda k: json.loads(kv[k]) if kv.get(k, "").startswith("{") else {}
before, after = js("BEFORE"), js("AFTER")
ev = watchdog.parse_events(kv.get("WDOG", "")) if kv.get("WDOG", "").startswith("# pf-wdog") else {"events": [], "config": {}}
names = [e["event"] for e in ev["events"]]
t_stop = before.get("t0_ns")
s = watchdog.recovery_summary(ev, t_stop) if t_stop else {}
for e in ev["events"]:
    if t_stop and e["t_ns"] >= t_stop:
        print("   %+9.2f ms  %s %s" % ((e["t_ns"] - t_stop) / 1e6, e["event"], " ".join(k + "=" + v for k, v in e["kv"].items())))
verdict(before.get("result") == "ok", "healthy driver answers before the freeze", before.get("result"))
verdict(kv.get("STOP_RC") == "0", "driver frozen with SIGSTOP", "rc=" + kv.get("STOP_RC", "?"))
verdict(s.get("miss_rc") == [], "the heartbeat call neither failed nor timed out (it stayed blocked)",
        "failed heartbeats: %s" % s.get("miss_rc"))
verdict(s.get("cause") == "watchdog" and s.get("blocked_call") is True,
        "declared stuck by the blocked-call rule and killed by the watchdog",
        "cause=%s blocked_call=%s, %s ms after the last probe before the freeze"
        % (s.get("cause"), s.get("blocked_call"), s.get("detect_ms")))
verdict(s.get("restarts") == 1 and s.get("restore_ms") is not None, "one restart, answering heartbeats again",
        "restarts=%s, %s ms after the last probe before the freeze" % (s.get("restarts"), s.get("restore_ms")))
verdict(kv.get("DRIVER_PID") != kv.get("DRIVER_PID_AFTER") and kv.get("DRIVER_PID_AFTER", "") != "",
        "a new driver process is serving", "pid %s -> %s" % (kv.get("DRIVER_PID"), kv.get("DRIVER_PID_AFTER")))
verdict(after.get("result") == "ok", "valid probe answered after recovery", after.get("result"))
print("watchdog_selfcheck: " + ("all checks passed" if not fails else "%d check(s) failed" % fails))
sys.exit(1 if fails else 0)
'

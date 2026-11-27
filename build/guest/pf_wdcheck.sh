#!/bin/sh
# Guest side of build/watchdog_selfcheck.sh (QNX 8.0). Pushed to /data/pf.
#
# usage: pf_wdcheck.sh <healthy-driver> <period_ms>:<deadline_ms>:<max_miss>
#
# Starts a healthy driver under pf_watchdog, checks that a valid probe is
# answered, then freezes the driver with SIGSTOP. A stopped process keeps its
# path registered but replies to nothing. This exercises the part of the
# watchdog the planted drivers do not reach (their broken state answers with
# errors instead of staying silent). Right after the freeze the script records
# the state of the watchdog's threads (pidin), to show what the heartbeat call
# is doing while the driver is silent.
# Prints KEY=VALUE lines; the host decides.
cd /data/pf || exit 90
BIN=$1; WD=$2
DEV=/dev/pf_sensor
PROBE_DCMD=$(cat probe.dcmd)
PROBE_HEX=$(cat probe.hex)
slay -f -Q pf_watchdog $BIN >/dev/null 2>&1
rm -f wd.log
P=${WD%%:*}; R=${WD#*:}; D=${R%%:*}; M=${R#*:}
on -p 31f ./pf_watchdog $DEV $PROBE_DCMD $PROBE_HEX $P $D $M wd.log ./$BIN $DEV 2>/dev/null &
SUP=$!
waitfor $DEV 10 >/dev/null 2>&1 || { echo "SETUP=driver_did_not_attach"; kill -TERM $SUP; exit 0; }
sleep 1
PID=$(pidin -p $BIN -F "%a" 2>/dev/null | sed -n '2s/ *//gp')
echo "DRIVER_PID=$PID"
echo "BEFORE=$(./pf_send $DEV $PROBE_DCMD $PROBE_HEX 500)"
kill -STOP $PID
echo "STOP_RC=$?"
# thread states of the watchdog while the driver is frozen (name, tid, state, blocked-on)
pidin -p pf_watchdog -F "%N %b %J %B" 2>/dev/null | sed -n '2,$p' | tr -s ' ' | sed 's/^/WD_THREAD=/'
sleep 1
PID2=$(pidin -p $BIN -F "%a" 2>/dev/null | sed -n '2s/ *//gp')
echo "DRIVER_PID_AFTER=$PID2"
echo "AFTER=$(./pf_send $DEV $PROBE_DCMD $PROBE_HEX 500)"
kill -TERM $SUP 2>/dev/null
wait $SUP 2>/dev/null
echo "WDOG=$(tr '\n' '|' < wd.log 2>/dev/null)"
slay -f -Q $BIN >/dev/null 2>&1
exit 0

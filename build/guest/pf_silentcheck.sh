#!/bin/sh
# Guest side of build/silent_selfcheck.sh (QNX 8.0, ksh). Pushed to /data/pf.
#
# usage: pf_silentcheck.sh <planted-driver> <dcmd-hex> <payload-hex> <period:deadline:max_miss>
#
# The message makes the planted driver go silent: the next valid request is
# received and never answered. Four parts, each on a fresh driver, 2 s runs
# with the message at 0.5 s:
#   1. the iteration-3 rt_client (built from git history), no supervisor
#   2. the current rt_client, no supervisor
#   3. the current rt_client, driver under pf_watchdog
#   4. pf_send as the probe
# Prints KEY=VALUE lines; the host decides.
cd /data/pf || exit 90
BIN=$1; DCMD=$2; HEX=$3; WD=$4
DEV=/dev/pf_sensor
PROBE_DCMD=$(cat probe.dcmd)
PROBE_HEX=$(cat probe.hex)
clean() {
    slay -f -Q pf_watchdog >/dev/null 2>&1
    slay -f -Q $BIN >/dev/null 2>&1
    slay -f -Q rt_client_w3 rt_client pf_send >/dev/null 2>&1
    rm -f sc_rt.json sc_wd.log sc_send.json
}
state_of() { pidin -p $1 2>/dev/null | awk 'NR>1 {printf "%s ", $5}'; }

# --- 1: the iteration-3 client -------------------------------------------------
clean
./$BIN $DEV 2>/dev/null &
DRV=$!
waitfor $DEV 10 >/dev/null 2>&1 || { echo "ERROR=driver_did_not_attach"; exit 0; }
on -p 30f ./rt_client_w3 $DEV 2 1000 1000 - A $PROBE_DCMD $PROBE_HEX > sc_rt.json &
RT=$!
sleep 0.5
./pf_send $DEV $DCMD $HEX 500 > sc_send.json
echo "OLD_SEND=$(cat sc_send.json)"
sleep 3.5                       # the 2 s run ended 2 s ago
if kill -0 $RT 2>/dev/null; then echo "OLD_ALIVE_2S_AFTER_END=1"; else echo "OLD_ALIVE_2S_AFTER_END=0"; fi
echo "OLD_STATE=$(state_of $RT)"
echo "OLD_RESULT_BYTES=$(wc -c < sc_rt.json | tr -d ' ')"
kill -9 $RT 2>/dev/null
sleep 0.5
if kill -0 $RT 2>/dev/null; then echo "OLD_SURVIVES_SIGKILL=1"; else echo "OLD_SURVIVES_SIGKILL=0"; fi
kill -9 $DRV 2>/dev/null
sleep 0.5
if kill -0 $RT 2>/dev/null; then echo "OLD_GONE_AFTER_DRIVER_KILL=0"; else echo "OLD_GONE_AFTER_DRIVER_KILL=1"; fi
wait $DRV 2>/dev/null

# --- 2: the current client, no supervisor --------------------------------
clean
./$BIN $DEV 2>/dev/null &
DRV=$!
waitfor $DEV 10 >/dev/null 2>&1 || { echo "ERROR=driver_did_not_attach"; exit 0; }
on -p 30f ./rt_client $DEV 2 1000 1000 - A $PROBE_DCMD $PROBE_HEX > sc_rt.json &
RT=$!
sleep 0.5
./pf_send $DEV $DCMD $HEX 500 > sc_send.json
sleep 2.0                       # 0.5 s after the run ended
if kill -0 $RT 2>/dev/null; then echo "NEW_ALIVE_HALF_S_AFTER_END=1"; else echo "NEW_ALIVE_HALF_S_AFTER_END=0"; fi
echo "NEW_RT=$(cat sc_rt.json)"
echo "NEW_LEFT_BEFORE_DRIVER_KILL=$(pidin -P rt_client 2>/dev/null | awk 'NR>1 {printf "%s ", $5}')"
kill -9 $DRV 2>/dev/null
sleep 0.5
echo "NEW_LEFT_AFTER_DRIVER_KILL=$(pidin -P rt_client 2>/dev/null | awk 'NR>1' | wc -l | tr -d ' ')"
wait $DRV 2>/dev/null

# --- 3: the current client, driver under the watchdog ---------------------
clean
WD_P=${WD%%:*}; WD_REST=${WD#*:}; WD_D=${WD_REST%%:*}; WD_M=${WD_REST#*:}
on -p 31f ./pf_watchdog $DEV $PROBE_DCMD $PROBE_HEX $WD_P $WD_D $WD_M sc_wd.log ./$BIN $DEV 2>/dev/null &
SUP=$!
waitfor $DEV 10 >/dev/null 2>&1 || { echo "ERROR=driver_did_not_attach"; exit 0; }
on -p 30f ./rt_client $DEV 2 1000 1000 - A $PROBE_DCMD $PROBE_HEX > sc_rt.json &
RT=$!
sleep 0.5
./pf_send $DEV $DCMD $HEX 500 > sc_send.json
echo "WD_SEND=$(cat sc_send.json)"
wait $RT
echo "WD_RT=$(cat sc_rt.json)"
kill -TERM $SUP 2>/dev/null
wait $SUP 2>/dev/null
echo "WDOG=$(tr '\n' '|' < sc_wd.log 2>/dev/null)"

# --- 4: pf_send as the probe ----------------------------------------------
clean
./$BIN $DEV 2>/dev/null &
DRV=$!
waitfor $DEV 10 >/dev/null 2>&1 || { echo "ERROR=driver_did_not_attach"; exit 0; }
./pf_send $DEV $DCMD $HEX 500 > sc_send.json
./pf_send $DEV $PROBE_DCMD $PROBE_HEX 500 > sc_rt.json
echo "PROBE_RC=$?"
echo "PROBE=$(cat sc_rt.json)"
echo "PROBE_LEFT=$(pidin -P pf_send 2>/dev/null | awk 'NR>1 {printf "%s ", $5}')"
kill -9 $DRV 2>/dev/null
sleep 0.5
echo "PROBE_LEFT_AFTER_DRIVER_KILL=$(pidin -P pf_send 2>/dev/null | awk 'NR>1' | wc -l | tr -d ' ')"
wait $DRV 2>/dev/null
clean

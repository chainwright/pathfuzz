#!/bin/sh
# Guest-side trial runner (QNX 8.0, ksh). Pushed to /data/pf by the host.
#
# usage: pf_trial.sh single <driver> <dcmd-hex> <payload-hex>
#        pf_trial.sh replay <driver> <reproducer-binary> -
#        pf_trial.sh cost   <driver> <dcmd-hex> <payload-hex> <secs> <send_at_s> [<wd>]
#        pf_trial.sh lanes  <driver> <dcmd-hex> <payload-hex> <secs> <send_at_s> <lane-b-driver> [<wd>]
#
# <wd> = "<period_ms>:<deadline_ms>:<max_miss>" runs the driver under pf_watchdog
#        (restart on exit AND kill + restart when the valid probe stops being
#        answered); "-" or absent keeps the plain restart-on-exit shell loop.
#
# single: start a FRESH driver instance, deliver exactly one message, then decide
#         the verdict by execution: did the driver exit (crash), does a
#         well-formed probe still get a reply in time (else hang), or ok.
# cost:   run the driver under a restart supervisor with the 1 kHz rt_client
#         attached; deliver the message at <send_at_s>; report the client's
#         timing (missed deadlines, max block, outage = restart time).
# lanes:  "deadline budget, live". Two 1 kHz loops with per-tick logs: lane A
#         talks to <driver> (under the restart supervisor); lane B talks to an
#         independent healthy <lane-b-driver> on its own path and never touches
#         the driver under test. The message is delivered at <send_at_s>. Prints
#         both tick logs between @@TICKS markers.
# A message of "-" means: deliver nothing (baseline).
# <dcmd-hex> may also be "w" (write the payload), "r<n>" (read n bytes) or
# "@<binary>" (run that standalone reproducer as the sender: a finding that
# needs more than one request).
#
# Environment (set by the host from target.json; the defaults keep old
# command lines working):
#   PF_DEV    the path the driver attaches            (target.json device_path)
#   PF_PROCS  process names to clear before a trial   (the target's binaries)
#   PF_DIR    the harness directory on the guest      (default: where this script is)
# A driver is started as `./<driver> $PF_DEV`. A target with its own start
# command (target.json "launch") gets a one-line launcher script as <driver>.
#
# Output: KEY=VALUE lines plus the JSON lines of pf_send / rt_client, and the
# sanitizer summary if the driver printed one.
PF_DIR=${PF_DIR:-$(dirname "$0")}
cd $PF_DIR || exit 90
export LD_LIBRARY_PATH=$PF_DIR/lib
export ASAN_OPTIONS=detect_leaks=0
MODE=$1; BIN=$2; DCMD=$3; HEX=$4
DEV=$PF_DEV
[ -n "$DEV" ] || { echo "VERDICT=error"; echo "DETAIL=PF_DEV_not_set"; exit 91; }
PROBE_DCMD=$(cat probe.dcmd)
PROBE_HEX=$(cat probe.hex)
rm -f drv.log exits stop send.json rt.json rt_b.json ticks_a.log ticks_b.log wd.log
# The QNX ASan runtime refuses to start with ASLR on; `on -ad` turns ASLR off
# for that one process. Builds without the sanitizer keep ASLR.
# Only the two sanitizer builds of the first demo driver need it.
case "$BIN" in sensor_rm|sensor_rm_p1) RUN="on -ad" ;; *) RUN="" ;; esac
slay -f -Q pf_watchdog >/dev/null 2>&1
for p in $PF_PROCS $BIN; do slay -f -Q $p >/dev/null 2>&1; done

# send_message: deliver the message under test once (nothing for "-").
send_message() {
    case "$DCMD" in
    @*) ./${DCMD#@} $DEV > send.json; echo "SEND_RC=$?"; echo "SEND=$(cat send.json)" ;;
    *)  if [ "$HEX" != "-" ] || [ "${DCMD#r}" != "$DCMD" ]; then
            ./pf_send $DEV $DCMD $HEX 500 > send.json
            echo "SEND_RC=$?"; echo "SEND=$(cat send.json)"
        fi ;;
    esac
}

# Supervisor for the cost / lanes modes. Sets SUP (its pid).
#   start_supervisor <wd-spec|->
start_supervisor() {
    WD=$1
    if [ -n "$WD" ] && [ "$WD" != "-" ]; then
        WD_P=${WD%%:*}; WD_REST=${WD#*:}; WD_D=${WD_REST%%:*}; WD_M=${WD_REST#*:}
        # one priority level above the 1 kHz clients, so a busy driver cannot starve it
        on -p 31f ./pf_watchdog $DEV $PROBE_DCMD $PROBE_HEX $WD_P $WD_D $WD_M wd.log ./$BIN $DEV 2>>drv.log &
        SUP=$!
    else
        WD=""
        # restart supervisor: a dead driver is started again at once
        ( while [ ! -e stop ]; do $RUN ./$BIN $DEV 2>>drv.log; echo "exit=$?" >> exits; done ) &
        SUP=$!
    fi
}
# stop_supervisor: stop it, then print what it saw (WDOG= is the watchdog's
# event log on one line, events separated by '|').
stop_supervisor() {
    if [ -n "$WD" ]; then
        kill -TERM $SUP 2>/dev/null
        wait $SUP 2>/dev/null
        echo "WDOG=$(tr '\n' '|' < wd.log 2>/dev/null)"
    else
        echo "DRIVER_EXITS_DURING_RUN=$(cat exits 2>/dev/null | tr '\n' ' ')"
        touch stop
        for p in $PF_PROCS $BIN; do slay -f -Q $p >/dev/null 2>&1; done
        wait $SUP 2>/dev/null
    fi
}

if [ "$MODE" = single ] || [ "$MODE" = replay ]; then
    $RUN ./$BIN $DEV 2>drv.log &
    DRV=$!
    waitfor $DEV 10 >/dev/null 2>&1 || { echo "VERDICT=error"; echo "DETAIL=driver_did_not_attach"; kill $DRV 2>/dev/null; exit 0; }
    if [ "$MODE" = replay ]; then
        # DCMD holds the name of a standalone one-message reproducer binary
        ./$DCMD $DEV > send.json
        echo "SEND_RC=$?"
        echo "SEND=$(cat send.json)"
    else
        send_message
    fi
    sleep 0.3
    if kill -0 $DRV 2>/dev/null; then
        ./pf_send $DEV $PROBE_DCMD $PROBE_HEX 500 > probe.json
        prc=$?
        echo "PROBE=$(cat probe.json)"
        if [ $prc -eq 0 ]; then echo "VERDICT=ok"; else echo "VERDICT=hang"; echo "DETAIL=probe_rc_$prc"; fi
        kill -9 $DRV 2>/dev/null
        wait $DRV 2>/dev/null
    else
        wait $DRV
        st=$?
        echo "VERDICT=crash"
        echo "DRIVER_EXIT=$st"
    fi
    # sanitizer / fault summary (first matching lines only)
    grep -E "ERROR: AddressSanitizer|SUMMARY:|#[0-9] .*in (do_config|sensor_devctl|memcpy|__interceptor)" drv.log | head -6 | sed 's/^/DRVLOG=/'
    exit 0
fi

if [ "$MODE" = cost ]; then
    SECS=$5; AT=$6
    start_supervisor "$7"
    waitfor $DEV 10 >/dev/null 2>&1 || { echo "VERDICT=error"; exit 0; }
    on -p 30f ./rt_client $DEV $SECS 1000 1000 - A $PROBE_DCMD $PROBE_HEX > rt.json &
    RT=$!
    sleep $AT
    send_message
    wait $RT
    echo "RT=$(cat rt.json)"
    stop_supervisor
    grep -E "ERROR: AddressSanitizer|SUMMARY:" drv.log | head -2 | sed 's/^/DRVLOG=/'
    exit 0
fi
if [ "$MODE" = lanes ]; then
    SECS=$5; AT=$6; BBIN=$7
    start_supervisor "$8"
    # lane B needs a second, independent instance on its own path; a target
    # that attaches one fixed path cannot provide it ("-": lane A only)
    if [ "$BBIN" != "-" ]; then
        ./$BBIN ${DEV}_b 2>>drv_b.log &
        DRVB=$!
    fi
    waitfor $DEV 10 >/dev/null 2>&1 || { echo "VERDICT=error"; exit 0; }
    on -p 30f ./rt_client $DEV $SECS 1000 1000 ticks_a.log A $PROBE_DCMD $PROBE_HEX > rt.json &
    RTA=$!
    if [ "$BBIN" != "-" ]; then
        waitfor ${DEV}_b 10 >/dev/null 2>&1 || { echo "VERDICT=error"; exit 0; }
        on -p 30f ./rt_client ${DEV}_b $SECS 1000 1000 ticks_b.log B $PROBE_DCMD $PROBE_HEX > rt_b.json &
        RTB=$!
    fi
    sleep $AT
    send_message
    wait $RTA
    echo "RT=$(cat rt.json)"
    if [ "$BBIN" != "-" ]; then
        wait $RTB
        echo "RT_B=$(cat rt_b.json)"
    fi
    stop_supervisor
    if [ "$BBIN" != "-" ]; then
        kill -9 $DRVB 2>/dev/null
        slay -f -Q $BBIN >/dev/null 2>&1
    fi
    for p in $PF_PROCS $BIN; do slay -f -Q $p >/dev/null 2>&1; done
    echo "@@TICKS A"; cat ticks_a.log
    if [ "$BBIN" != "-" ]; then echo "@@TICKS B"; cat ticks_b.log; fi
    echo "@@END"
    exit 0
fi
echo "usage"; exit 2

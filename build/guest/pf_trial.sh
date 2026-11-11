#!/bin/sh
# Guest-side trial runner (QNX 8.0, ksh). Pushed to /data/pf by the host.
#
# usage: pf_trial.sh single <driver> <dcmd-hex> <payload-hex>
#        pf_trial.sh replay <driver> <reproducer-binary> -
#        pf_trial.sh cost   <driver> <dcmd-hex> <payload-hex> <secs> <send_at_s>
#
# single: start a FRESH driver instance, deliver exactly one message, then decide
#         the verdict by execution: did the driver exit (crash), does a
#         well-formed probe still get a reply in time (else hang), or ok.
# cost:   run the driver under a restart supervisor with the 1 kHz rt_client
#         attached; deliver the message at <send_at_s>; report the client's
#         timing (missed deadlines, max block, outage = restart time).
# A message of "-" means: deliver nothing (baseline).
#
# Output: KEY=VALUE lines plus the JSON lines of pf_send / rt_client, and the
# sanitizer summary if the driver printed one.
cd /data/pf || exit 90
export LD_LIBRARY_PATH=/data/pf/lib
export ASAN_OPTIONS=detect_leaks=0
MODE=$1; BIN=$2; DCMD=$3; HEX=$4
DEV=/dev/pf_sensor
PROBE_DCMD=$(cat probe.dcmd)
PROBE_HEX=$(cat probe.hex)
rm -f drv.log exits stop send.json rt.json
# The QNX ASan runtime refuses to start with ASLR on; `on -ad` turns ASLR off
# for that one process. Builds without the sanitizer keep ASLR.
case "$BIN" in *noasan*) RUN="" ;; *) RUN="on -ad" ;; esac
slay -f -Q sensor_rm sensor_rm_noasan sensor_rm_p1 sensor_rm_p1_noasan >/dev/null 2>&1

if [ "$MODE" = single ] || [ "$MODE" = replay ]; then
    $RUN ./$BIN $DEV 2>drv.log &
    DRV=$!
    waitfor $DEV 10 >/dev/null 2>&1 || { echo "VERDICT=error"; echo "DETAIL=driver_did_not_attach"; kill $DRV 2>/dev/null; exit 0; }
    if [ "$MODE" = replay ]; then
        # DCMD holds the name of a standalone one-message reproducer binary
        ./$DCMD $DEV > send.json
        echo "SEND_RC=$?"
        echo "SEND=$(cat send.json)"
    elif [ "$HEX" != "-" ]; then
        ./pf_send $DEV $DCMD $HEX 500 > send.json
        echo "SEND_RC=$?"
        echo "SEND=$(cat send.json)"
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
    # restart supervisor: a dead driver is started again at once
    ( while [ ! -e stop ]; do $RUN ./$BIN $DEV 2>>drv.log; echo "exit=$?" >> exits; done ) &
    SUP=$!
    waitfor $DEV 10 >/dev/null 2>&1 || { echo "VERDICT=error"; exit 0; }
    on -p 30f ./rt_client $DEV $SECS 1000 1000 > rt.json &
    RT=$!
    sleep $AT
    if [ "$HEX" != "-" ]; then
        ./pf_send $DEV $DCMD $HEX 500 > send.json
        echo "SEND_RC=$?"
        echo "SEND=$(cat send.json)"
    fi
    wait $RT
    echo "RT=$(cat rt.json)"
    echo "DRIVER_EXITS_DURING_RUN=$(cat exits 2>/dev/null | tr '\n' ' ')"
    touch stop
    slay -f -Q $BIN >/dev/null 2>&1
    wait $SUP 2>/dev/null
    grep -E "ERROR: AddressSanitizer|SUMMARY:" drv.log | head -2 | sed 's/^/DRVLOG=/'
    exit 0
fi
echo "usage"; exit 2

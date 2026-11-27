#!/bin/sh
# Runs ON THE GUEST (copied there by build/secpol_cost.sh).
#
#   guest_cost.sh <typed|plain> <dir> <runs> <probe-dcmd> <probe-hex> <row>...
#   row = <label>:<driver-binary>:<dcmd-hex>:<payload-hex|->
#
# The bystander measurement of pf_trial.sh `cost`, written so the identical
# steps run on an image with a security policy and on one without:
#   typed  the driver runs as pf_driver_t, the 1 kHz client and the sender as
#          pf_client_t (`on -T`); device paths are looked at from pf_client_t,
#          because the login shell has no connect rule
#   plain  the same commands without `-T`
# Each run: a fresh driver under a restart-on-exit shell loop, rt_client for
# 3 s, the row's message at 1.0 s ("-" = no message). No watchdog here: the
# supervisor is the plain loop on every image, so the images differ only in
# the policy. Prints "RT <label> <run> <json>" / "SEND <label> <run> <json>".
MODE=$1; D=$2; RUNS=$3; PDCMD=$4; PHEX=$5
shift 5
DEV=/dev/pf_sensor
cd "$D" || exit 9
if [ "$MODE" = typed ]; then
    AS_DRV="on -T pf_driver_t"; AS_CLI="on -T pf_client_t"; AS_RT="on -T pf_client_t -p 30f"
else
    AS_DRV=""; AS_CLI=""; AS_RT="on -p 30f"
fi
seen() { $AS_CLI ls $DEV >/dev/null 2>&1; }
echo "INFO uname=$(uname -a)"
echo "INFO mode=$MODE"
echo "INFO policy=$(secpol -Q 2>/dev/null | sed -n 's/.*policy id: *\(.*\)$/\1/p')"
if pidin -F "%N" | grep -q secpolgenerate; then echo "INFO generator=running"; else echo "INFO generator=absent"; fi
slay -f -Q dumper >/dev/null 2>&1
sleep 1
if pidin -F "%N" | grep -q dumper; then echo "INFO dumper=running"; else echo "INFO dumper=stopped"; fi

for ROW in "$@"; do
    LABEL=${ROW%%:*}; R1=${ROW#*:}; BIN=${R1%%:*}; R2=${R1#*:}; DCMD=${R2%%:*}; HEX=${R2#*:}
    i=1
    while [ $i -le $RUNS ]; do
        rm -f stop exits rt.json send.json
        slay -f -Q $BIN >/dev/null 2>&1
        ( while [ ! -e stop ]; do $AS_DRV ./$BIN $DEV 2>>drv.log; echo "exit=$?" >> exits; done ) &
        SUP=$!
        n=0
        while ! seen && [ $n -lt 50 ]; do sleep 0.2; n=$((n+1)); done
        if ! seen; then echo "ERROR $LABEL $i driver_did_not_attach"; touch stop; slay -f -Q $BIN >/dev/null 2>&1; wait $SUP 2>/dev/null; i=$((i+1)); continue; fi
        if [ $i -eq 1 ]; then echo "INFO $LABEL driver_type=$(pidin -p $BIN -F '%_' 2>/dev/null | sed -n '2s/ *//gp')"; fi
        $AS_RT ./rt_client $DEV 3.0 1000 1000 - A $PDCMD $PHEX > rt.json &
        RT=$!
        sleep 1.0
        if [ "$HEX" != "-" ]; then
            $AS_CLI ./pf_send $DEV $DCMD $HEX 500 > send.json
            echo "SEND $LABEL $i $(cat send.json)"
        fi
        wait $RT
        echo "RT $LABEL $i $(cat rt.json)"
        echo "EXITS $LABEL $i $(cat exits 2>/dev/null | tr '\n' ' ')"
        touch stop
        slay -f -Q $BIN >/dev/null 2>&1
        wait $SUP 2>/dev/null
        i=$((i+1))
    done
done
rm -f stop
echo "DONE"

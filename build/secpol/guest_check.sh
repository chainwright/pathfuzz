#!/bin/sh
# Runs ON THE GUEST (copied there by build/secpol_check.sh).
#
#   guest_check.sh check <dcmd-hex> <payload-hex> [<repro-dcmd-hex> <repro-hex>]
#                                                   all steps (enforcing image); with
#                                                   a reproducer message, also the
#                                                   planted-build steps (section 7b)
#   guest_check.sh gen   <dcmd-hex> <payload-hex>   only the steps that are meant
#                                                   to be allowed; used on the
#                                                   policy-generation image so that
#                                                   secpolgenerate records the
#                                                   intended behaviour and none of
#                                                   the actions we want refused
#
# It prints every command it runs ("+ ...") with its output, and one line
# "@@ key=value" per observed fact. It decides nothing itself: the PASS/FAIL
# verdicts are made on the host from the @@ lines.
#
# Everything here runs as uid 0. The only thing that differs between the
# allowed and the refused cases is the security-policy type given to `on -T`.
#
# Looking at a device path (stat, ls -l, waitfor) is itself a connection to
# the driver's channel, so the login shell (user_root_t), which has no connect
# rule, cannot do it on the enforcing image. All observations of the device
# paths are therefore made from pf_client_t, the type that is allowed to.
MODE=${1:-check}
DCMD=$2
PAYLOAD=$3
REPRO_DCMD=${4:-}
REPRO_HEX=${5:-}
D=/data/home/root/pf
DEV_A=/dev/pf_sensor      # the path pf_driver_t may attach
DEV_B=/dev/pf_sensor_b    # a path only pf_driver_b_t may attach
cd "$D" || exit 9

show() { echo "+ $*"; "$@"; _rc=$?; echo "  (exit $_rc)"; return $_rc; }
fact() { echo "@@ $1=$2"; }
# result / errno fields of the one-line JSON printed by pf_send
jres() { echo "$1" | sed -n 's/.*"result":"\([a-z_]*\)".*/\1/p'; }
jerr() { echo "$1" | sed -n 's/.*"errno":\(-*[0-9]*\).*/\1/p'; }
type_of_dev() {  # security type of the sensor_rm_noasan instance serving path $1
  pidin -F "%a %_ %A" 2>/dev/null | grep "sensor_rm_noasan $1 *\$" | sed -n '1s/^ *[0-9]* *\([^ ]*\) .*/\1/p'
}
seen() {         # is path $1 attached, as seen by the allowed client type
  on -T pf_client_t ls "$1" >/dev/null 2>&1
}
wait_seen() {    # wait_seen <path> <tries>
  _i=0
  while [ $_i -lt "$2" ]; do seen "$1" && return 0; sleep 1; _i=$((_i+1)); done
  return 1
}
send_as() {      # send_as <label> <type|-> <path> : run the valid probe from that type
  if [ "$2" = "-" ]; then
    echo "+ ./pf_send $3 $DCMD $PAYLOAD 2000        # from the login shell's own type"
    out=$(./pf_send $3 $DCMD $PAYLOAD 2000 2>&1); rc=$?
  else
    echo "+ on -T $2 ./pf_send $3 $DCMD $PAYLOAD 2000"
    out=$(on -T "$2" ./pf_send $3 $DCMD $PAYLOAD 2000 2>&1); rc=$?
  fi
  echo "$out"; echo "  (exit $rc)"
  fact "$1.exit" "$rc"; fact "$1.result" "$(jres "$out")"; fact "$1.errno" "$(jerr "$out")"
}

echo "=== 0. context"
fact mode "$MODE"
show uname -a
show id
show pidin -p $$ -F "%a %N %U %_"
fact shell.type "$(pidin -p $$ -F '%_' 2>/dev/null | sed -n '2s/ *//gp')"

echo "=== 1. is a policy loaded, and is it the enforcing kind"
show ls -l /proc/boot/secpol.bin
if [ -s /proc/boot/secpol.bin ]; then fact policy.file present; else fact policy.file absent-or-empty; fi
show secpol -Q
fact policy.id "$(secpol -Q 2>/dev/null | sed -n 's/.*policy id: *\(.*\)$/\1/p')"
# The generation images (--secpol=develop|open) run secpolgenerate, which grants
# and records instead of refusing. An enforcing image must not have it.
echo "+ pidin -F '%a %N' | grep secpolgenerate; ls /dev/secpolgenerate"
pidin -F "%a %N" | grep secpolgenerate
ls /dev/secpolgenerate 2>&1
if pidin -F "%N" | grep -q secpolgenerate || [ -e /dev/secpolgenerate ]; then fact generator running; else fact generator absent; fi
if [ "$MODE" = check ]; then
  # what the loaded policy says about each of our types
  for t in pf_driver_t pf_driver_b_t pf_client_t pf_other_t; do show secpol -f reference -t $t; done
fi

echo "=== 2. start the driver as pf_driver_t on $DEV_A"
slay -f sensor_rm_noasan >/dev/null 2>&1
echo "+ on -d -T pf_driver_t ./sensor_rm_noasan $DEV_A >drv_a.log 2>&1"
on -d -T pf_driver_t ./sensor_rm_noasan $DEV_A >drv_a.log 2>&1 </dev/null
echo "  (exit $?)"
wait_seen $DEV_A 6
show cat drv_a.log
show on -T pf_client_t ls -l $DEV_A
if seen $DEV_A; then fact driver.path present; else fact driver.path absent; fi
show pidin -p sensor_rm_noasan -F "%a %N %U %_ %A"
fact driver.type "$(type_of_dev $DEV_A)"
fact driver.uid "$(pidin -p sensor_rm_noasan -F '%U' 2>/dev/null | sed -n '2s/ *//gp')"

echo "=== 3. allowed client type sends the valid probe"
send_as client pf_client_t $DEV_A

if [ "$MODE" = check ]; then
  echo "=== 4. a typed process with no connect rule sends the same probe"
  send_as other pf_other_t $DEV_A
  echo "=== 4b. the root login shell (uid 0, its own type) sends the same probe"
  send_as shell - $DEV_A
  echo "=== 5. the driver type tries to attach a second path it has no allow_attach for"
  echo "+ on -d -T pf_driver_t ./sensor_rm_noasan $DEV_B >drv_b_denied.log 2>&1"
  on -d -T pf_driver_t ./sensor_rm_noasan $DEV_B >drv_b_denied.log 2>&1 </dev/null
  echo "  (exit $?)"
  wait_seen $DEV_B 4
  show cat drv_b_denied.log
  show on -T pf_client_t ls -l $DEV_B
  if seen $DEV_B; then fact confined.path present; else fact confined.path absent; fi
  send_as confined_probe pf_client_t $DEV_B
  fact confined.msg "$(sed -n '1p' drv_b_denied.log)"
  show pidin -p sensor_rm_noasan -F "%a %N %U %_ %A"
  fact confined.still_serving_a "$(type_of_dev $DEV_A)"
  fact confined.instance_b "$(type_of_dev $DEV_B)"
fi

echo "=== 6. control: same binary, same path $DEV_B, from a type that has the allow_attach"
echo "+ on -d -T pf_driver_b_t ./sensor_rm_noasan $DEV_B >drv_b_ok.log 2>&1"
on -d -T pf_driver_b_t ./sensor_rm_noasan $DEV_B >drv_b_ok.log 2>&1 </dev/null
echo "  (exit $?)"
wait_seen $DEV_B 6
show cat drv_b_ok.log
show on -T pf_client_t ls -l $DEV_B
if seen $DEV_B; then fact control.path present; else fact control.path absent; fi
show pidin -p sensor_rm_noasan -F "%a %N %U %_ %A"
fact control.type "$(type_of_dev $DEV_B)"
send_as control_probe pf_client_t $DEV_B

if [ "$MODE" = check ]; then
  echo "=== 7. a type name the policy does not define"
  echo "+ on -T pf_undefined_t ./pf_send $DEV_A $DCMD $PAYLOAD 2000"
  out=$(on -T pf_undefined_t ./pf_send $DEV_A $DCMD $PAYLOAD 2000 2>&1); rc=$?
  echo "$out"; echo "  (exit $rc)"
  fact undefined.exit "$rc"; fact undefined.result "$(jres "$out")"
fi

if [ "$MODE" = check ] && [ -n "$REPRO_HEX" ] && [ -x ./sensor_rm_p1_noasan ]; then
  echo "=== 7b. the planted build under the same policy, and a recorded reproducer message"
  slay -f sensor_rm_noasan >/dev/null 2>&1
  sleep 1
  echo "+ on -d -T pf_driver_t ./sensor_rm_p1_noasan $DEV_A >drv_p1.log 2>&1"
  on -d -T pf_driver_t ./sensor_rm_p1_noasan $DEV_A >drv_p1.log 2>&1 </dev/null
  echo "  (exit $?)"
  wait_seen $DEV_A 6
  show cat drv_p1.log
  send_as planted_probe pf_client_t $DEV_A
  # the reproducer from a type with no connect rule: it must not reach the driver
  echo "+ on -T pf_other_t ./pf_send $DEV_A $REPRO_DCMD $REPRO_HEX 2000"
  out=$(on -T pf_other_t ./pf_send $DEV_A $REPRO_DCMD $REPRO_HEX 2000 2>&1); rc=$?
  echo "$out"; echo "  (exit $rc)"
  fact repro_other.result "$(jres "$out")"; fact repro_other.errno "$(jerr "$out")"
  send_as after_other pf_client_t $DEV_A
  # the limit: the same message from the allowed type is delivered as before
  echo "+ on -T pf_client_t ./pf_send $DEV_A $REPRO_DCMD $REPRO_HEX 2000"
  out=$(on -T pf_client_t ./pf_send $DEV_A $REPRO_DCMD $REPRO_HEX 2000 2>&1); rc=$?
  echo "$out"; echo "  (exit $rc)"
  fact repro_client.result "$(jres "$out")"; fact repro_client.errno "$(jerr "$out")"
  sleep 1
  send_as after_client pf_client_t $DEV_A
  show pidin -p sensor_rm_p1_noasan -F "%a %N %_"
  slay -f sensor_rm_p1_noasan >/dev/null 2>&1
fi

echo "=== 8. process list with types, then cleanup"
show pidin -F "%a %N %U %_"
slay -f sensor_rm_noasan >/dev/null 2>&1
sleep 1
if seen $DEV_A; then fact cleanup.path present; else fact cleanup.path absent; fi
fact done yes

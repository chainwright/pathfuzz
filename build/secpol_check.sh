#!/bin/sh
# Live check of the security-policy confinement of the Pathfuzz demo driver,
# against the booted image made by build/make_secpol_image.sh.
#
#   build/secpol_check.sh          run all checks on the enforcing image;
#                                  one PASS/FAIL line per check, exit 1 on any FAIL
#   build/secpol_check.sh gen      policy-generation run (phase-1 image): performs
#                                  only the actions the policy is meant to allow,
#                                  so secpolgenerate records them; no verdicts
#
#   PF_SECPOL_REPRO  "<dcmd-hex>:<payload-hex>" of a recorded reproducer for the
#                 planted build; default: the finding where the driver exits in
#                 acceptance/sensor_rm/record.json. Enables checks (g) and (h).
#   PF_SSH_PORT   guest ssh port (default 10023, the secpol VM)
#   PF_SSH_KEY    ssh key (default: $PF_TARGET_DIR/keys/id_ed25519)
#   PF_SECPOL_LOG where the full guest transcript goes
#                 (default build/out/secpol/check_last.log)
#
# Every verdict comes from what the guest did in this run: the guest script
# (build/secpol/guest_check.sh) prints "@@ key=value" facts and this script
# only compares them. Driver, clients and the refused processes all run as
# uid 0; they differ only in the type passed to `on -T`.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
MODE=${1:-check}
export PF_SSH_PORT=${PF_SSH_PORT:-10023}
BIN=$HERE/out/secpol
LOG=${PF_SECPOL_LOG:-$BIN/check_last.log}
G=$HERE/guest.sh
GD=/data/home/root/pf

# The test uses its own copies of the guest binaries and the probe, so a rebuild
# of build/out/gcc_ntox86_64 in the middle of a run cannot change them.
mkdir -p "$BIN"
for f in sensor_rm_noasan pf_send; do [ -f "$BIN/$f" ] || cp "$HERE/out/gcc_ntox86_64/$f" "$BIN/$f" 2>/dev/null; done
for f in probe.dcmd probe.hex; do [ -f "$BIN/$f" ] || cp "$HERE/out/extract/$f" "$BIN/$f" 2>/dev/null; done
for f in sensor_rm_noasan pf_send probe.dcmd probe.hex; do
  [ -f "$BIN/$f" ] || { echo "FAIL setup: missing $BIN/$f (build the drivers and the probe first)"; exit 2; }
done
# Optional: the planted build and one recorded reproducer message (checks g, h).
[ -f "$BIN/sensor_rm_p1_noasan" ] || cp "$HERE/out/gcc_ntox86_64/sensor_rm_p1_noasan" "$BIN/sensor_rm_p1_noasan" 2>/dev/null
REPRO=${PF_SECPOL_REPRO:-$(python3 -c "
import json,sys
r=json.load(open(sys.argv[1]))
f=[x for x in r['findings'] if x['verdict']=='crash'][0]
print(f['devctl'][2:]+':'+f['minimised_hex'])" "$HERE/../acceptance/sensor_rm/record.json" 2>/dev/null)}
RDCMD=${REPRO%%:*}; RHEX=${REPRO#*:}
EXTRA=""
if [ -n "$REPRO" ] && [ -f "$BIN/sensor_rm_p1_noasan" ] && [ "$MODE" = check ]; then EXTRA="$BIN/sensor_rm_p1_noasan"; else RDCMD=""; RHEX=""; fi
DCMD=$(tr -d ' \n' < "$BIN/probe.dcmd")
PAYLOAD=$(tr -d ' \n' < "$BIN/probe.hex")

"$G" run "mkdir -p $GD" || { echo "FAIL setup: guest not reachable on port $PF_SSH_PORT"; exit 2; }
"$G" put "$BIN/sensor_rm_noasan" "$BIN/pf_send" $EXTRA "$HERE/secpol/guest_check.sh" "$GD/" || { echo "FAIL setup: copy to guest failed"; exit 2; }
"$G" run "chmod 755 $GD/guest_check.sh $GD/pf_send $GD/sensor_rm_noasan $GD/sensor_rm_p1_noasan 2>/dev/null; sh $GD/guest_check.sh $MODE $DCMD $PAYLOAD $RDCMD $RHEX" > "$LOG" 2>&1
echo "guest transcript: $LOG"

f() { sed -n "s/^@@ $1=//p" "$LOG" | tr -d '\r' | head -1; }

if [ "$(f 'done')" != yes ]; then echo "FAIL setup: guest script did not finish (see transcript)"; exit 2; fi
if [ "$MODE" = gen ]; then
  echo "generation run done: driver.type=$(f driver.type) client=$(f client.result) control.type=$(f control.type) control_probe=$(f control_probe.result) generator=$(f generator)"
  exit 0
fi

fails=0
verdict() { # verdict <ok:0|1> <label> <detail>
  if [ "$1" -eq 0 ]; then echo "PASS $2 -- $3"; else echo "FAIL $2 -- $3"; fails=$((fails+1)); fi
}
is() { [ "$1" = "$2" ]; }

# (a) a compiled policy is loaded and it refuses rather than records:
#     non-empty /proc/boot/secpol.bin, the kernel reports a policy id marked
#     immutable, no secpolgenerate (the grant-and-record service of the
#     develop/open images), and a type the policy does not define cannot be used.
ok=1
if is "$(f policy.file)" present && is "$(f generator)" absent && ! is "$(f undefined.exit)" 0 \
   && ! is "$(f undefined.result)" ok; then
  case "$(f policy.id)" in *immutable*) ok=0 ;; esac
fi
verdict $ok "(a) policy loaded and enforcing" "secpol.bin=$(f policy.file) policy_id=$(f policy.id) secpolgenerate=$(f generator) undefined-type-run exit=$(f undefined.exit)"

# (b) driver runs typed and attached its path
ok=1; is "$(f driver.type)" pf_driver_t && is "$(f driver.path)" present && ok=0
verdict $ok "(b) driver runs as pf_driver_t and attaches /dev/pf_sensor" "type=$(f driver.type) uid=$(f driver.uid) path=$(f driver.path)"

# (c) allowed client gets a normal reply
ok=1; is "$(f client.result)" ok && is "$(f client.exit)" 0 && ok=0
verdict $ok "(c) pf_client_t sends the valid probe" "result=$(f client.result) errno=$(f client.errno) exit=$(f client.exit)"

# (d) a type without the connect rule is refused at open
ok=1; is "$(f other.result)" open_failed && [ "$(f other.errno)" -gt 0 ] 2>/dev/null && ok=0
verdict $ok "(d) pf_other_t is refused at open" "result=$(f other.result) errno=$(f other.errno) exit=$(f other.exit)"

# (d2) the uid-0 login shell's own type has no connect rule either
ok=1; is "$(f shell.result)" open_failed && [ "$(f shell.errno)" -gt 0 ] 2>/dev/null && ok=0
verdict $ok "(d2) uid-0 login shell type $(f shell.type) is refused at open" "result=$(f shell.result) errno=$(f shell.errno)"

# (e) the driver type cannot attach a path outside its allow_attach:
#     the second instance reports an error, no process serves the path, and the
#     allowed client finds nothing there (open fails with "no such path").
ok=1
if is "$(f confined.path)" absent && is "$(f confined_probe.result)" open_failed && [ -z "$(f confined.instance_b)" ] \
   && is "$(f confined.still_serving_a)" pf_driver_t && [ -n "$(f confined.msg)" ]; then ok=0; fi
verdict $ok "(e) pf_driver_t cannot attach /dev/pf_sensor_b" "path=$(f confined.path) client-open errno=$(f confined_probe.errno) driver said: $(f confined.msg)"

# (f) controls: the same actions from an allowed type are not blocked
ok=1; is "$(f client.result)" ok && is "$(f other.result)" open_failed && ok=0
verdict $ok "(f1) control for (d): same binary, uid and arguments, only the type differs" "pf_client_t=$(f client.result) pf_other_t=$(f other.result)"
ok=1
if is "$(f control.path)" present && is "$(f control.type)" pf_driver_b_t && is "$(f control_probe.result)" ok \
   && is "$(f confined.path)" absent; then ok=0; fi
verdict $ok "(f2) control for (e): same binary attaches /dev/pf_sensor_b as pf_driver_b_t" "path=$(f control.path) type=$(f control.type) probe=$(f control_probe.result)"

# (g), (h): the planted build under the same policy and a recorded reproducer.
if [ -n "$RHEX" ]; then
  # (g) from a type with no connect rule the message never reaches the driver,
  #     which keeps answering the allowed client
  ok=1; is "$(f planted_probe.result)" ok && is "$(f repro_other.result)" open_failed && is "$(f after_other.result)" ok && ok=0
  verdict $ok "(g) recorded reproducer from pf_other_t does not reach the planted driver" "send=$(f repro_other.result) errno=$(f repro_other.errno) driver-after=$(f after_other.result)"
  # (h) the limit, shown rather than asserted: the policy does not repair the
  #     handler. The same message from the allowed type still stops the driver.
  ok=1; ! is "$(f repro_client.result)" open_failed && [ -n "$(f after_client.result)" ] && ! is "$(f after_client.result)" ok && ok=0
  verdict $ok "(h) limit: same message from pf_client_t still stops the planted driver" "send=$(f repro_client.result) driver-after=$(f after_client.result) errno=$(f after_client.errno)"
else
  echo "SKIP (g)(h) -- no reproducer / planted build available"
fi

if [ $fails -eq 0 ]; then echo "secpol_check: all checks passed"; exit 0; fi
echo "secpol_check: $fails check(s) failed"; exit 1

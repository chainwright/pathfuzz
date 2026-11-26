#!/bin/sh
# 16.11 go/no-go spike, start to finish, no manual steps between them:
#   image (if missing) -> boot QEMU -> header extract -> qcc build -> push ->
#   seed control -> campaign (planted + clean twin) -> minimise -> .c reproducer
#   -> replay -> 1 kHz real-time cost -> verdict -> stop QEMU.
# Criteria: docs/spike_go_no_go.md. Result: runs/spike_<timestamp>/results.json.
# Needs: colima running with the qnx-build container (tools/qnx-build), qemu.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
VM=${PF_TARGET_DIR:-$REPO/qemu-target}/vm-x86_64
[ -f "$VM/output/ifs.bin" ] || "$HERE/make_image.sh"
# 3200M: the QNX ASan runtime refuses to start below 3G, and the spike probes
# the sanitizer builds. QEMU commits host memory lazily.
PF_RAM=${PF_RAM:-3200M} "$HERE/qemu_run.sh" start
trap '"$HERE/qemu_run.sh" stop' EXIT
"$HERE/qemu_run.sh" wait
cd "$REPO"
PYTHONPATH=src python3 -m pathfuzz.spike

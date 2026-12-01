#!/bin/sh
# Boot / stop the QNX 8.0 x86_64 QEMU target headless on a macOS (Apple silicon) host.
#
# mkqnximage's own runimage script wants a Linux bridge for networking, which a
# Mac does not have, so we start QEMU directly with user-mode networking and an
# ssh port-forward (host 127.0.0.1:$PF_SSH_PORT -> guest :22). TCG emulation
# (no hvf: the guest is x86_64, the host is arm64).
#
# usage: build/qemu_run.sh start|stop|wait|status
#   PF_TARGET_DIR  where the QEMU image lives (default: qemu-target/ in the repo)
#   PF_VM_DIR      the x86_64 VM dir (default $PF_TARGET_DIR/vm-x86_64)
#   PF_SSH_PORT host port for ssh (default 10022)
#   PF_RAM      guest RAM (default 1G; use 3200M for sanitizer builds: the QNX ASan runtime refuses < 3G;
#               QEMU commits host memory lazily, so real use stays far lower)
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
VM_DIR=${PF_VM_DIR:-${PF_TARGET_DIR:-$HERE/../qemu-target}/vm-x86_64}
PORT=${PF_SSH_PORT:-10022}
KEY=${PF_SSH_KEY:-$VM_DIR/../keys/id_ed25519}
OUT=$VM_DIR/output
PID=$OUT/qemu.pid
SSH="ssh -i $KEY -p $PORT -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=5 root@127.0.0.1"

case "${1:-}" in
start)
  if [ -f "$PID" ] && kill -0 "$(cat "$PID")" 2>/dev/null; then echo "already running"; exit 0; fi
  # The disk is the flat image mkqnximage writes next to its 512-byte VMDK
  # descriptor. Boot the flat file itself: opened through the descriptor, QEMU
  # adds one parentCID line to it on every start (the descriptor has no CID
  # line), and after about twenty starts the extent line no longer fits and
  # the guest finds no file system (seen 1 Dec 2026). A VM folder without the
  # flat file falls back to the descriptor.
  if [ -f "$OUT/disk-qemu" ]; then DISK="file=$OUT/disk-qemu,format=raw"; else DISK="file=$OUT/disk-qemu.vmdk"; fi
  qemu-system-x86_64 \
    -accel tcg,thread=multi -cpu max -smp 2 -m "${PF_RAM:-1G}" \
    -drive "$DISK",if=ide,id=drv0 \
    -kernel "$OUT/ifs.bin" \
    -netdev user,id=net0,hostfwd=tcp:127.0.0.1:$PORT-:22 \
    -device virtio-net-pci,netdev=net0 \
    -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 \
    -display none -serial file:"$OUT/serial.log" \
    -pidfile "$PID" -daemonize
  echo "started pid $(cat "$PID"), serial log $OUT/serial.log"
  ;;
wait)
  # Wait until ssh answers (max ~180 s).
  i=0
  while [ $i -lt 90 ]; do
    if $SSH true 2>/dev/null; then echo "ssh up after ~$((i*2)) s"; exit 0; fi
    i=$((i+1)); sleep 2
  done
  echo "ssh did not come up"; exit 1
  ;;
stop)
  if [ -f "$PID" ]; then kill "$(cat "$PID")" 2>/dev/null || true; fi
  echo stopped
  ;;
status)
  if [ -f "$PID" ] && kill -0 "$(cat "$PID")" 2>/dev/null; then echo running; else echo stopped; fi
  ;;
*) echo "usage: $0 start|stop|wait|status"; exit 2 ;;
esac

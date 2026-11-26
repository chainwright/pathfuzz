#!/bin/sh
# Run a command inside the qnx-build container with the QNX SDP environment.
# The container mounts the contest folder at the same path as on the Mac, so
# paths are identical on both sides.
#   build/build_in_container.sh make -C drivers
#
# The SDP host tools are linux-x86_64 and run under amd64 user-mode emulation in
# colima on Apple silicon. That emulation occasionally kills the compiler with
# a transient SIGSEGV ("cc1 caught signal 11"; seen 11.11 on qcc and mkifs). A
# failed command is retried up to 3 times, and every retry is logged to stderr
# and to build/out/container_retries.log so it is never silent.
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$HERE/build/out"
n=1
while :; do
  out=$(docker exec -w "$HERE" qnx-build bash -lc ". ~/qnx800/qnxsdp-env.sh >/dev/null && $*" 2>&1)
  rc=$?
  if [ $rc -eq 0 ]; then printf '%s\n' "$out"; exit 0; fi
  # Retry a transient amd64-emulation fault: either a recognisable message, or a
  # bare fatal-signal exit (128+N, e.g. 139 = SIGSEGV) with no output, which the
  # emulated cc1/mkifs produce intermittently under colima on Apple silicon.
  sig_exit=0; [ $rc -ge 132 ] && [ $rc -le 143 ] && sig_exit=1
  if [ $n -ge 3 ] || { [ $sig_exit -eq 0 ] && ! printf '%s' "$out" | grep -qE "caught signal|Segmentation fault|qemu: uncaught target signal"; }; then
    printf '%s\n' "$out"; exit $rc
  fi
  echo "build_in_container: transient emulator fault on attempt $n, retrying: $*" >&2
  echo "$(date -u +%FT%TZ) attempt $n: $*" >> "$HERE/build/out/container_retries.log"
  n=$((n+1))
done

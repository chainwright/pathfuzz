#!/bin/sh
# ssh / scp helpers for the QEMU guest started by build/qemu_run.sh.
#   build/guest.sh run '<shell command on the guest>'
#   build/guest.sh put <local files...> <guest dir>
#   build/guest.sh get <guest files...> <local dir>
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
KEY=${PF_SSH_KEY:-${PF_TARGET_DIR:-$HERE/../qemu-target}/keys/id_ed25519}
PORT=${PF_SSH_PORT:-10022}
OPTS="-i $KEY -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=10"
cmd=$1; shift
case "$cmd" in
run) exec ssh $OPTS -p "$PORT" root@127.0.0.1 "$@" ;;
put)
  n=$#; dest=$(eval echo "\${$n}")
  i=1; files=""
  while [ $i -lt $n ]; do files="$files $(eval echo "\${$i}")"; i=$((i+1)); done
  exec scp -q $OPTS -P "$PORT" $files "root@127.0.0.1:$dest" ;;
get)
  n=$#; dest=$(eval echo "\${$n}")
  i=1; srcs=""
  while [ $i -lt $n ]; do srcs="$srcs root@127.0.0.1:$(eval echo "\${$i}")"; i=$((i+1)); done
  exec scp -q $OPTS -P "$PORT" $srcs "$dest" ;;
*) echo "usage: $0 run|put|get ..."; exit 2 ;;
esac

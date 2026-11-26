#!/bin/bash
# Build the qnx800-slim image (from the Dockerfile beside this script) and create
# the `qnx-build` container used by build/build_in_container.sh to run qcc /
# mkqnximage on a macOS or Linux host. Run AFTER ~/qnx800 exists (install QNX
# SDP 8.0 + the Linux host tools via the QNX Software Center first).
#
# Self-contained: it mounts only the SDP and THIS repository (at its real path,
# so paths are identical inside and out), not all of $HOME, and does not use
# --privileged. Override the mounted repo with PF_WORK if you keep it elsewhere.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
SDP="${QNX_SDP:-$HOME/qnx800}"
WORK="${PF_WORK:-$(cd "$HERE/../.." && pwd)}"   # the pathfuzz repo root
# Licence: a writable COPY of ~/.qnx/license (qcc needs a lock file there);
# refresh with: rm -rf ~/.qnx-container/license && cp -R ~/.qnx/license ~/.qnx-container/license
[ -f "$SDP/qnxsdp-env.sh" ] || { echo "no $SDP/qnxsdp-env.sh yet: install SDP 8.0 + Linux host tools in QSC first"; exit 1; }
[ -d "$HOME/.qnx-container/license" ] || { mkdir -p "$HOME/.qnx-container"; cp -R "$HOME/.qnx/license" "$HOME/.qnx-container/license"; }

# 1. build the slim host-tools image (idempotent)
docker build --platform linux/amd64 \
  --build-arg USER_NAME="$USER" --build-arg GROUP_NAME="$USER" \
  --build-arg USER_ID="$(id -u)" --build-arg GROUP_ID="$(id -g)" \
  -t qnx800-slim:latest "$HERE"

# 2. create and start the container
docker rm -f qnx-build >/dev/null 2>&1 || true
docker create -it --name=qnx-build --platform linux/amd64 \
  -v "$SDP:/home/$USER/qnx800" \
  -v "$WORK:$WORK" \
  -v "$HOME/.qnx-container/license:/home/$USER/.qnx/license" \
  -w "$WORK" \
  qnx800-slim:latest /bin/bash
docker start qnx-build
docker exec qnx-build bash -lc '. ~/qnx800/qnxsdp-env.sh >/dev/null; uname -m; which qcc; qcc -V 2>&1 | head -5'

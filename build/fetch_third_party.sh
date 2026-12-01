#!/bin/sh
# Fetch a third-party target's source at its pinned commit. Nothing of it is
# committed here: the source stays in build/out/third_party/ (gitignored) and
# is built from there, unmodified, by the `build` line of its target file.
#   build/fetch_third_party.sh eventfd_mgr
#   build/fetch_third_party.sh devnow
# Checks: the commit is the pinned one, the licence file and the source file
# have the recorded SHA-256, the working tree has no local change, and both the
# LICENSE and the source file header state the recorded licence.
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
case "${1:-}" in
eventfd_mgr)
  URL=https://gitlab.com/qnx/projects/shim-demo.git
  COMMIT=5be2cd24780f51a83de24b0036bc875a73ffab2e
  DIR=$HERE/build/out/third_party/shim-demo
  SUMS="f9946796a8a5bd5981565142fa42e3b0cc36aef6f80e86beaf5905b3c0fef1b5  LICENSE
96acb0f8c2c0ea00761f9d0dfea7c15ac1b98fc098e1959b8bc4bb45a486a5ca  eventfd-mgr.c"
  LICNAME="Apache-2.0"
  LIC_FILE=LICENSE;                         LIC_PAT="Apache License"
  SRC_FILE=eventfd-mgr.c;                   SRC_PAT="Licensed under the Apache License, Version 2.0" ;;
devnow)
  URL=https://github.com/xtang2010/articles.git
  COMMIT=b99748e7265ce7ca4ed733b210a9d0c283dd12aa
  DIR=$HERE/build/out/third_party/articles
  SUMS="7d94f367916aed2aa811bb5d5bcc3b513a58016f519a68303fd78a3de7ea9211  LICENSE
51860462049536ce3f1a62c630756fca61942e4b17679fd572dd021cc093718a  QNX_Resource_Manager/devnow/devnow.c"
  LICNAME="BSD-2-Clause"
  LIC_FILE=LICENSE;                         LIC_PAT="BSD 2-Clause License"
  SRC_FILE=QNX_Resource_Manager/devnow/devnow.c
  SRC_PAT="Redistribution and use in source and binary forms" ;;
*) echo "usage: $0 eventfd_mgr|devnow"; exit 2 ;;
esac
mkdir -p "$(dirname "$DIR")"
[ -d "$DIR/.git" ] || git clone -q "$URL" "$DIR"
git -C "$DIR" fetch -q origin "$COMMIT" 2>/dev/null || true
git -C "$DIR" -c advice.detachedHead=false checkout -q "$COMMIT"
[ "$(git -C "$DIR" rev-parse HEAD)" = "$COMMIT" ] || { echo "not at the pinned commit"; exit 1; }
[ -z "$(git -C "$DIR" status --porcelain)" ] || { echo "the fetched tree has local changes"; exit 1; }
( cd "$DIR" && printf '%s\n' "$SUMS" | shasum -a 256 -c - ) || { echo "checksum mismatch"; exit 1; }
grep -q "$LIC_PAT" "$DIR/$LIC_FILE" || { echo "LICENSE is not the $LICNAME text"; exit 1; }
grep -q "$SRC_PAT" "$DIR/$SRC_FILE" || { echo "source header does not state $LICNAME"; exit 1; }
echo "ok: $URL @ $COMMIT, unmodified, $LICNAME (LICENSE and source header), in ${DIR#$HERE/}"

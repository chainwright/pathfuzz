#!/bin/sh
# Re-pack every committed acceptance pack offline from the run it names
# (no target contacted, nothing re-measured). The previous pack folders are
# moved to a backup folder outside the repo, never deleted.
#   build/repack_all.sh [budget]
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
cd "$HERE"
export PYTHONPATH=src
PY=${PYTHON:-python3}
BUDGET=${1:-5}
BK=${PF_REPACK_BACKUP:-/tmp/pf_repack_backup_$(date -u +%Y%m%d-%H%M%SZ)}
mkdir -p "$BK"
for REC in acceptance/*/record.json; do
  name=$(basename "$(dirname "$REC")")
  [ -f "targets/$name.json" ] || { echo "skip $name (no targets/$name.json)"; continue; }
  RUN=$($PY -c "import json,sys; print(json.load(open(sys.argv[1]))['campaign']['run'])" "$REC")
  rc=0
  $PY -m pathfuzz.cli accept --target "targets/$name.json" --budget "$BUDGET" \
      --from-run "$RUN" --out "acceptance/$name" >/dev/null || rc=$?
  for old in acceptance/"$name".prev-*; do [ -d "$old" ] && mv "$old" "$BK/"; done
  echo "$name: exit $rc ($(head -1 "acceptance/$name/VERDICT.txt")) from $RUN"
done
echo "previous packs moved to $BK"

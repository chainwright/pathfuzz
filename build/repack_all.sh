#!/bin/sh
# Re-pack every committed acceptance pack offline from the run it names
# (no target contacted, nothing re-measured). The previous pack folders are
# moved to a backup folder outside the repo, never deleted.
#   build/repack_all.sh [budget]
# Without an argument each pack keeps the budget its record names and where it
# came from (the target file, or --budget N); with one, every pack is re-decided
# against that budget.
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
cd "$HERE"
export PYTHONPATH=src
PY=${PYTHON:-python3}
BUDGET=${1:-}
BK=${PF_REPACK_BACKUP:-/tmp/pf_repack_backup_$(date -u +%Y%m%d-%H%M%SZ)}
mkdir -p "$BK"
for REC in acceptance/*/record.json; do
  name=$(basename "$(dirname "$REC")")
  [ -f "targets/$name.json" ] || { echo "skip $name (no targets/$name.json)"; continue; }
  RUN=$($PY -c "import json,sys; print(json.load(open(sys.argv[1]))['campaign']['run'])" "$REC")
  B=$BUDGET
  if [ -z "$B" ]; then      # keep the recorded budget; empty = it came from the target file
    B=$($PY -c "import json,sys; b=json.load(open(sys.argv[1]))['budget']; print('' if b.get('from') == 'target.json' else b['max_missed_per_message'])" "$REC")
  fi
  rc=0
  $PY -m pathfuzz.cli accept --target "targets/$name.json" ${B:+--budget "$B"} \
      --from-run "$RUN" --out "acceptance/$name" >/dev/null || rc=$?
  for old in acceptance/"$name".prev-*; do [ -d "$old" ] && mv "$old" "$BK/"; done
  echo "$name: exit $rc ($(head -1 "acceptance/$name/VERDICT.txt")) from $RUN"
done
echo "previous packs moved to $BK"

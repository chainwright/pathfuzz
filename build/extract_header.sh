#!/bin/sh
# Preprocess a driver's message header with qcc so the host extractor can read it.
#   build/extract_header.sh <header.h> <outdir> <dcmd-name>=<MACRO> ...
# Writes:
#   <outdir>/structs.i  the header's own structs (system includes skipped via
#                       -DPATHFUZZ_HOST_EXTRACT), for pathfuzz.extractor
#   <outdir>/dcmd.i     the devctl command macros fully expanded by qcc, for
#                       pathfuzz.layout.eval_dcmd
# Runs qcc inside the qnx-build container (build/build_in_container.sh).
set -eu
HDR=$1; OUT=$2; shift 2
mkdir -p "$OUT"
DIR=$(cd "$(dirname "$HDR")" && pwd)
{
  echo "#include \"$(basename "$HDR")\""
  for kv in "$@"; do echo "unsigned pf_dcmd_${kv%%=*} = ${kv#*=};"; done
} > "$OUT/dcmd.c"
HERE=$(cd "$(dirname "$0")" && pwd)
OUTABS=$(cd "$OUT" && pwd)
"$HERE/build_in_container.sh" "qcc -Vgcc_ntox86_64 -E -P -DPATHFUZZ_HOST_EXTRACT -x c -o $OUTABS/structs.i $DIR/$(basename "$HDR") && qcc -Vgcc_ntox86_64 -E -I$DIR -o $OUTABS/dcmd.i $OUTABS/dcmd.c"
echo "wrote $OUT/structs.i $OUT/dcmd.i"

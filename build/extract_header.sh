#!/bin/sh
# Preprocess a driver's message header with qcc so the host extractor can read it.
#   build/extract_header.sh <header.h> <outdir> <dcmd-name>=<MACRO> ...
#   PF_INCLUDE_DIRS="dir dir"   extra include directories (target.json include_dirs)
# Writes:
#   <outdir>/structs_full.i  the header as delivered, preprocessed together with
#                            the system headers it includes; line markers are
#                            kept, so the extractor can tell the header's own
#                            structs from the SDP's. A few compiler-only keywords
#                            are defined away for the parser; attributes are
#                            left in and read by the extractor (the SDP gives
#                            its integer types their width with a mode
#                            attribute). The layout is checked against qcc
#                            afterwards, on the header itself.
#   <outdir>/structs.i       the older, guarded form: system includes skipped via
#                            -DPATHFUZZ_HOST_EXTRACT (only for a header that
#                            carries that guard; the fallback when the parser
#                            cannot read structs_full.i)
#   <outdir>/dcmd.i          the devctl command macros fully expanded by qcc, for
#                            pathfuzz.layout.eval_dcmd
# Runs qcc inside the qnx-build container (build/build_in_container.sh).
set -eu
HDR=$1; OUT=$2; shift 2
mkdir -p "$OUT"
DIR=$(cd "$(dirname "$HDR")" && pwd)
BASE=$(basename "$HDR")
INC="-I$DIR"
for d in ${PF_INCLUDE_DIRS:-}; do INC="$INC -I$d"; done
{
  echo "#include \"$BASE\""
  for kv in "$@"; do echo "unsigned pf_dcmd_${kv%%=*} = ${kv#*=};"; done
} > "$OUT/dcmd.c"
echo "#include \"$BASE\"" > "$OUT/full.c"
HERE=$(cd "$(dirname "$0")" && pwd)
OUTABS=$(cd "$OUT" && pwd)
NEUTRAL="-D__extension__= -D__inline=inline -D__inline__=inline '-D__asm__(x)=' '-D__asm(x)=' -D__restrict= -D__restrict__= -D__const=const -D__volatile__=volatile -D__signed__=signed -D__builtin_va_list=int '-D__typeof__(x)=int' '-D__alignof__(x)=8' -D_Noreturn= '-D_Static_assert(a,b)=' '-D__builtin_offsetof(a,b)=0' -D__int128=long"
rm -f "$OUTABS/structs_full.i" "$OUTABS/structs.i" "$OUTABS/dcmd.i"
# each step is its own container call, so a transient emulator fault in one is
# retried there (build_in_container.sh) and cannot be hidden by the next
"$HERE/build_in_container.sh" "qcc -Vgcc_ntox86_64 -E $INC $NEUTRAL -o $OUTABS/structs_full.i $OUTABS/full.c" \
  || echo "extract_header: the full preprocess failed; only the guarded form is available" >&2
"$HERE/build_in_container.sh" "qcc -Vgcc_ntox86_64 -E -P -DPATHFUZZ_HOST_EXTRACT $INC -x c -o $OUTABS/structs.i $DIR/$BASE"
"$HERE/build_in_container.sh" "qcc -Vgcc_ntox86_64 -E $INC -o $OUTABS/dcmd.i $OUTABS/dcmd.c"
echo "wrote $OUT/structs_full.i $OUT/structs.i $OUT/dcmd.i"

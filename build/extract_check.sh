#!/bin/sh
# Live check (needs the SDK container, no guest): a header that includes SDP
# headers unconditionally and carries no extract guard is read as delivered,
# and the computed layout and devctl codes are accepted by qcc.
#   build/extract_check.sh [header] [name=MACRO ...]
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
cd "$HERE"
HDR=${1:-tests/fixtures/sdp/amp_msg.h}
[ $# -gt 0 ] && shift
[ $# -gt 0 ] || set -- set_filter=DCMD_AMP_SET_FILTER status=DCMD_AMP_STATUS
PYTHONPATH=src ${PYTHON:-python3} - "$HDR" "$@" <<'PY'
import os, sys
from pathfuzz import cov_runner
hdr = os.path.abspath(sys.argv[1])
macros = tuple(tuple(a.split("=", 1)) for a in sys.argv[2:])
cfg = cov_runner.CovConfig(name="extract_check", header=hdr, dcmd_macros=macros,
                           roles=(("amp_set_filter.extent", "length"),) if "amp_msg" in hdr else ())
ext = os.path.join(cov_runner.REPO, "build", "out", "extract_check")
os.makedirs(ext, exist_ok=True)
layouts, dcmds = cov_runner.read_header(cfg, ext)
for name, lay in layouts.items():
    print(f"message {name}: {lay.size} bytes")
    for fl in lay.fields:
        print(f"    {fl.offset:>3} +{fl.size:<3} {fl.field.role.value:<9} {fl.field.name}")
for n, c in dcmds.items():
    print(f"devctl {n} = 0x{c:08x}")
print("header read:", cfg.extract)
print("qcc check:", cfg.layout_check["checked_by"], "-", cfg.layout_check["assertions"],
      "assertions, all accepted")
assert "as delivered" in cfg.extract, "fell back to the guarded form"
print("EXTRACT CHECK OK")
PY

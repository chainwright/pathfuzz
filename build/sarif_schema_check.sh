#!/bin/sh
# Validate every committed acceptance/*/pathfuzz.sarif against the OASIS SARIF
# 2.1.0 JSON schema and print one line per file (file hash, schema hash,
# result). The schema is not committed; download it from docs.oasis-open.org:
#   https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json
# Needs the Python package `jsonschema`. No SDK, no guest.
#
#   build/sarif_schema_check.sh /path/to/sarif-schema-2.1.0.json
#
# Exit 0 only if every file validates.
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
cd "$HERE"
[ $# -eq 1 ] && [ -f "$1" ] || { echo "usage: build/sarif_schema_check.sh <sarif-schema-2.1.0.json>" >&2; exit 2; }
${PYTHON:-python3} - "$1" <<'PY'
import glob, hashlib, json, sys
import jsonschema
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
schema = json.load(open(sys.argv[1]))
print(f"schema sha256 {sha(sys.argv[1])}  jsonschema {__import__('importlib.metadata').metadata.version('jsonschema')}")
bad = 0
for p in sorted(glob.glob("acceptance/*/pathfuzz.sarif")):
    try:
        jsonschema.validate(json.load(open(p)), schema)
        res = "valid"
    except jsonschema.ValidationError as e:
        res, bad = "INVALID: " + e.message[:120], bad + 1
    print(f"{p}  sha256 {sha(p)}  {res}")
sys.exit(1 if bad else 0)
PY

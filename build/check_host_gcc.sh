#!/bin/sh
# Run the host test suite and the quickstart in a clean Linux container with
# real GCC and Clang, from a copy of the working tree. This is the local stand-in
# for the hosted CI job (.github/workflows/ci.yml, ubuntu-latest, where `cc` is
# GCC): on macOS `cc` and `gcc` are both Apple Clang, so the guard compile tests
# would otherwise never meet GCC before a push.
#
#   build/check_host_gcc.sh [python-image]      (default python:3.12-slim)
#
# Needs docker and network access for apt. Prints compiler versions, the test
# totals, the guard compile tests per compiler, and the quickstart result.
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
IMG=${1:-python:3.12-slim}
docker run --rm -v "$HERE":/src:ro "$IMG" bash -c '
set -e
apt-get update -qq >/dev/null 2>&1 && apt-get install -y -qq gcc libc6-dev clang >/dev/null 2>&1
echo "image: '"$IMG"'  arch: $(uname -m)"; gcc --version | head -1; clang --version | head -1; python --version
cp -r /src /w && cd /w && rm -rf build/out .git
python -m pip install -q -e . >/dev/null 2>&1
echo "--- unit tests (guard compile tests with gcc and clang)"
PF_GUARD_CC=gcc:clang PYTHONPATH=src python -m unittest discover -s tests 2>&1 >/dev/null | tail -3
for cc in gcc clang; do
  echo "--- guard compile tests, $cc only"
  PF_GUARD_CC=$cc PYTHONPATH=src python -m unittest -v tests.test_harden.EmitGuardTests tests.test_window.WindowGuardTests 2>&1 >/dev/null \
    | grep -E "compiles|^Ran|^OK|FAIL|skip" | sed "s/ (tests[^)]*)//"
done
echo "--- quickstart"
./build/check_quickstart.sh 2>&1 | tail -1
'

#!/bin/sh
# Runs the same kinds of commands as the README no-SDK block (extract, dry-run,
# report, HTML report, offline accept for every committed pack, timeline) from
# a fresh clone and checks their output. Not the block verbatim: it renders
# more runs and writes to /tmp.
# No SDK, no QEMU, no network: only Python 3 + pycparser. CI is set up to run
# this on every push (.github/workflows/ci.yml; run locally, not yet run on
# GitHub), so the first-minute path does not rot unnoticed.
#
#   build/check_quickstart.sh
#
# Exit 0 only if every step works.
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
cd "$HERE"
export PYTHONPATH=src
PY=${PYTHON:-python3}
fail() { echo "QUICKSTART FAIL: $1" >&2; exit 1; }

# A --depth 1 checkout (GitHub Actions' default) has no earlier versions of the
# target files, and the README accept command reads one from git history. A
# fresh clone from the README has the history; fetch it here to match.
if [ "$(git rev-parse --is-shallow-repository 2>/dev/null)" = "true" ]; then
  echo "0/8 shallow clone: fetching git history (the README accept reads it)"
  git fetch --quiet --unshallow || fail "git fetch --unshallow"
fi

echo "1/8 unit tests"
$PY -m unittest discover -s tests >/dev/null 2>&1 || fail "make test"

echo "2/8 extract a header"
$PY -m pathfuzz.cli extract drivers/sensor_rm/sensor_msg.h >/tmp/pf_q_extract.txt \
  || fail "extract exited nonzero"
grep -q "message sensor_config" /tmp/pf_q_extract.txt || fail "extract did not list the devctl message"
grep -q "length" /tmp/pf_q_extract.txt || fail "extract did not label a length field"

echo "3/8 dry-run the campaign (list the variants, no target)"
$PY -m pathfuzz.cli campaign --dry-run --target targets/sensor_rm.json >/tmp/pf_q_dry.txt \
  || fail "campaign --dry-run --target exited nonzero"
grep -q "candidate messages" /tmp/pf_q_dry.txt || fail "dry-run printed no candidates"
grep -q "nothing was built, pushed or sent" /tmp/pf_q_dry.txt || fail "dry-run did not say it stayed dry"
$PY -m pathfuzz.cli campaign --dry-run tests/fixtures/can_msg.h >/tmp/pf_q_dry.txt \
  || fail "campaign --dry-run on a header with a union exited nonzero"
grep -q "message can_set_filter" /tmp/pf_q_dry.txt || fail "dry-run did not lay out the union header"

echo "4/8 render a committed run"
RUN=$(ls -d runs/campaign_*/results.json 2>/dev/null | head -1)
[ -n "$RUN" ] || fail "no committed campaign results.json to render"
$PY -m pathfuzz.cli report "$RUN" >/tmp/pf_q_report.txt || fail "report exited nonzero"
grep -q "sensor_rm_p1_noasan" /tmp/pf_q_report.txt || fail "report did not render the target"
grep -q "None reported" /tmp/pf_q_report.txt && fail "report says 'None reported' for a run with a finding"

echo "5/8 one-page HTML report of a committed coverage-guided run"
COV=runs/cov_20261127-084359Z/results.json      # the run the README names
[ -f "$COV" ] || fail "no committed coverage-guided results.json"
$PY -m pathfuzz.cli report "$COV" --html /tmp/pf_q_report.html >/dev/null || fail "report --html exited nonzero"
grep -q "<svg" /tmp/pf_q_report.html || fail "HTML report has no coverage chart"
grep -q "QEMU TCG, emulated" /tmp/pf_q_report.html || fail "HTML report lost the emulation label"

echo "6/8 re-check the eight committed acceptance packs offline (no target)"
# Each committed pack names the run it was built from; rebuild the pack from
# that run's recorded evidence and require the same verdict and exit code.
for T in sensor_rm:1:REJECT sensor_rm_twin:0:ACCEPT logbuf_rm:1:REJECT logbuf_rm_twin:0:ACCEPT \
         ring_rm:1:REJECT ring_rm_twin:0:ACCEPT sensor_bin:1:REJECT devnow:0:ACCEPT; do
  name=${T%%:*}; rest=${T#*:}; want=${rest%%:*}; word=${rest#*:}
  REC=acceptance/$name/record.json
  [ -f "$REC" ] || fail "no committed acceptance record for $name"
  ACC_RUN=$($PY -c "import json,sys; print(json.load(open(sys.argv[1]))['campaign']['run'])" "$REC")
  rc=0
  rm -rf /tmp/pf_q_acceptance
  $PY -m pathfuzz.cli accept --target targets/$name.json \
      --from-run "$ACC_RUN" --allow-changed-inputs --out /tmp/pf_q_acceptance >/tmp/pf_q_accept.txt || rc=$?
  [ "$rc" -eq "$want" ] || fail "accept on $name should exit $want ($word), got $rc"
  grep -q "^$word" /tmp/pf_q_accept.txt || fail "accept on $name did not print $word"
  [ -f /tmp/pf_q_acceptance/record.json ] || fail "accept wrote no record.json for $name"
  [ -f /tmp/pf_q_acceptance/pathfuzz.sarif ] || fail "accept wrote no SARIF for $name"
done
# the README's own command, typed exactly, with no extra flag: REJECT, exit 1
rc=0
rm -rf /tmp/pf_q_readme
$PY -m pathfuzz.cli accept --target targets/sensor_rm.json \
    --from-run runs/cov_20261127-084359Z --out /tmp/pf_q_readme >/tmp/pf_q_readme.txt 2>&1 || rc=$?
[ "$rc" -eq 1 ] || fail "the README accept command should exit 1 (REJECT), got $rc"

echo "7/8 recompute the two recorded regress runs (no target)"
# verdict and exit code are recomputed from the recorded replays
rc=0; $PY -m pathfuzz.cli regress --from regress/sensor_rm__sensor_rm_twin/regress.json \
    >/tmp/pf_q_accept.txt || rc=$?
[ "$rc" -eq 0 ] && grep -q "^FIXED" /tmp/pf_q_accept.txt || fail "regress on the clean twin should be FIXED (0), got $rc"
rc=0; $PY -m pathfuzz.cli regress --from regress/sensor_rm__sensor_rm/regress.json \
    >/tmp/pf_q_accept.txt || rc=$?
[ "$rc" -eq 1 ] && grep -q "^STILL AFFECTED" /tmp/pf_q_accept.txt || fail "regress on the planted build should be STILL AFFECTED (1), got $rc"

echo "8/8 the two-lane timeline of the committed run shows lane A recovering"
$PY -m pathfuzz.cli timeline acceptance/sensor_rm/timeline/lanes.json --no-color >/tmp/pf_q_tl.txt \
  || fail "timeline exited nonzero"
grep -q "r = driver restarted" /tmp/pf_q_tl.txt || fail "timeline shows no supervisor restart"
grep -q "recovered after" /tmp/pf_q_tl.txt || fail "timeline does not show lane A recovering"
grep -q "still out at the end" /tmp/pf_q_tl.txt && fail "a lane is still out at the end of a supervised run"
rm -f /tmp/pf_q_tl.txt

rm -f /tmp/pf_q_extract.txt /tmp/pf_q_dry.txt /tmp/pf_q_report.txt /tmp/pf_q_report.html /tmp/pf_q_accept.txt
rm -rf /tmp/pf_q_acceptance
echo "QUICKSTART OK (tests, extract, dry-run, report, HTML report, offline accept of the eight packs, the two recorded regress runs, timeline all work from a fresh clone)"

# Evidence

What exists and can be checked, versus what is still planned. A row is "present"
only when the artefact is in the repo. This file must match the README lists
"Built today" and "Planned, not built".

## Checkable with no SDK

| Evidence | Where | How to check |
|---|---|---|
| Header → message formats, field roles | `src/pathfuzz/extractor.py`, `tests/test_extractor.py` | `make test`; `pathfuzz extract tests/fixtures/sensor_msg.h` |
| Layout and devctl codes (the `qcc` check itself needs the SDK) | `src/pathfuzz/layout.py`, `tests/test_layout.py` | `make test` |
| Loop logic: corpus, coverage tracker, mutators, sequences | `tests/test_engine.py`, `tests/test_loop.py` | `make test` |
| One-page HTML report from a committed run | `src/pathfuzz/html_report.py`, `tests/test_html_report.py` | `pathfuzz report runs/cov_20261127-032543Z/results.json --html r.html` |
| Tick timeline renderer (strip + SVG) from committed tick logs | `src/pathfuzz/timeline.py`, `tests/test_timeline.py` | `pathfuzz timeline acceptance/sensor_rm/timeline/lanes.json` |
| Guard generation; the guard compiled and run on the reproducers by the host compiler | `src/pathfuzz/harden.py`, `tests/test_harden.py` | `make test` (needs `cc` for the compile test) |
| Verdict logic and pack layout; the committed verdicts recomputed offline | `src/pathfuzz/accept.py`, `tests/test_accept.py` | `./build/check_quickstart.sh` |
| Fresh-clone quickstart, also run in hosted CI | `build/check_quickstart.sh`, `.github/workflows/ci.yml` | `./build/check_quickstart.sh` |

## Measured live (QNX 8.0 on QEMU x86_64, TCG, emulated)

| Evidence | Where | How to check (needs SDK + guest) |
|---|---|---|
| `qcc` builds the driver variants, agent and clients | `drivers/Makefile` | `make drivers` |
| Layout and devctl codes checked by `qcc` | `build/extract_header.sh` | run by every campaign |
| Edge coverage on target (`trace-pc` + `cov_rt.c`) | `docs/COVERAGE_NOTE_2026-11-26.md` | `runs/cov_*/results.json` → `coverage` |
| Coverage-guided run: 300 inputs, 42 edges, 2 distinct findings; clean twin 0 | `runs/cov_20261127-032543Z/`, `runs/cov_20261127-033452Z/` | `pathfuzz campaign --target targets/sensor_rm.json` |
| One-message `.c` reproducers, replay 3/3, twin `ok` 3/3 | `acceptance/sensor_rm/reproducers/` | `results.json` → `replay_target`, `replay_twin` |
| Crash attributed to a source line via `dumper` + gdb | `results.json` → `backtrace`, `source` | `src/pathfuzz/backtrace.py` |
| Bystander cost, median and range over 10 runs, vs quiet baseline | `acceptance/sensor_rm/record.json` → `bystander_table` | `pathfuzz accept --target ... --budget 5` |
| Per-tick logs for two lanes, before and after the guard | `acceptance/sensor_rm/timeline/*.log` | `pathfuzz timeline ...` |
| Guard proof: reproducers rejected 3/3, valid seeds 2/2, cost back inside budget | `acceptance/sensor_rm/record.json` → `fix_proof`, `guards/pf_guard.h` | `pathfuzz accept ...` |
| Verdicts: planted REJECT, clean twin ACCEPT, at budget 5 | `acceptance/sensor_rm/`, `acceptance/sensor_rm_twin/` | exit code of `pathfuzz accept` |
| Hashes of image, binaries, header, seeds, reproducers, guard; tool commit | `acceptance/*/record.json` | `sha256sum` against your own build |
| Earlier runs (11 Nov spike, 26 Nov week 1) | `runs/spike_*`, `runs/campaign_*`, `runs/cov_20261126-195528Z/` | `docs/SPIKE_RESULT_2026-11.md` |

## Planned, not built

| Item | Done when |
|---|---|
| `secpol` fragment for binary-only drivers | a secpol-enabled image boots, the fragment is enforced, a non-allowed client is refused at connect and the allowed client's budget is unchanged |
| Restart of a driver that stops answering (watchdog / PLMS) | the hang timeline shows lane A recovering |
| Budget overrun as a finding inside the loop | non-crashing messages are priced and reported |
| Guards beyond length contracts | offset / state checks generated and proved |
| CI gate with SARIF / JUnit | a runner with QNX executes the live gate |
| More planted defect classes | the case set in `docs/case_set_plan.md` runs |
| Unmodified-SDP / third-party target table | table published, even at 0 |
| `trace-cmp` / cmplog, ASan/UBSan oracle, AI labeller, hardware timing | see README |

## Honesty notes

- Every timing number is emulated (QEMU TCG). The quiet baseline is not zero, so
  the cost charged to a message is the median excess over the baseline, and the
  range is recorded beside each median.
- "After the guard" is not perfectly clean: 1 to 5 late ticks per lane remain in
  those runs. They appear in both lanes and in quiet runs, so we attribute them
  to the emulator, and the report draws them as measured.
- The two findings share one root cause (the planted length defect). They are
  listed separately because the observable outcome differs: the driver exits in
  one case and stops answering in the other.
- The fix proof covers the listed reproducers on a rebuildable driver. It does
  not show that no other malformed message gets through.
- The security-policy probe of 26 Nov changed nothing in the repo. The policy
  text compiled; enforcing it needs an image we have not built.
- The crash oracle is the abnormal exit on non-sanitizer builds
  (`docs/ASAN_OPEN_ITEM.md`).
- CVE-2026-54436 is cited as the same bug class; it is not reproduced here.
- Targets are built and run inside the QEMU guest. A finding in vendor code is
  reported privately; public text gives counts only.

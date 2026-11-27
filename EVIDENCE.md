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
| One-page HTML report from a committed run | `src/pathfuzz/html_report.py`, `tests/test_html_report.py` | `pathfuzz report runs/cov_20261127-043556Z/results.json --html r.html` |
| Tick timeline renderer (strip + SVG) from committed tick logs | `src/pathfuzz/timeline.py`, `tests/test_timeline.py` | `pathfuzz timeline acceptance/sensor_rm/timeline/lanes.json` |
| Guard generation (length and window contracts); the guards compiled and run on the reproducers by every host compiler found | `src/pathfuzz/harden.py`, `tests/test_harden.py`, `tests/test_window.py` | `make test`; under real GCC and Clang: `build/check_host_gcc.sh` (needs docker), record in `docs/CI_LOCAL_2026-11-26.md` |
| Watchdog event log → recovery statistics; restart marker on the timeline | `src/pathfuzz/watchdog.py`, `tests/test_watchdog.py` | `make test`; `pathfuzz timeline acceptance/sensor_rm/timeline/lanes.json` |
| Security-policy fragment and recorded check results stay consistent | `build/secpol/pathfuzz.secpol`, `tests/test_secpol.py` | `make test` |
| Verdict logic and pack layout; the committed verdicts recomputed offline | `src/pathfuzz/accept.py`, `tests/test_accept.py` | `./build/check_quickstart.sh` |
| Fresh-clone quickstart (7 steps), also the last step of the CI workflow | `build/check_quickstart.sh`, `.github/workflows/ci.yml` | `./build/check_quickstart.sh` |

## Measured live (QNX 8.0 on QEMU x86_64, TCG, emulated)

| Evidence | Where | How to check (needs SDK + guest) |
|---|---|---|
| `qcc` builds the driver variants, agent and clients | `drivers/Makefile` | `make drivers` |
| Layout and devctl codes checked by `qcc` | `build/extract_header.sh` | run by every campaign |
| Edge coverage on target (`trace-pc` + `cov_rt.c`) | `docs/COVERAGE_NOTE_2026-11-26.md` | `runs/cov_*/results.json` → `coverage` |
| `sensor_rm` run: 300 inputs, 42 edges, 2 distinct findings; clean twin 0 | `runs/cov_20261127-043556Z/`, `runs/cov_20261127-044617Z/` | `pathfuzz campaign --target targets/sensor_rm.json` |
| `logbuf_rm` run (second defect class): 300 inputs, 30 edges, 1 finding; clean twin 0 | `runs/cov_20261127-044748Z/`, `runs/cov_20261127-045157Z/` | `pathfuzz campaign --target targets/logbuf_rm.json` |
| One-message `.c` reproducers, replay 3/3, twin `ok` 3/3 | `acceptance/sensor_rm/reproducers/`, `acceptance/logbuf_rm/reproducers/` | `results.json` → `replay_target`, `replay_twin` |
| Crash attributed to a source line via `dumper` + gdb | `results.json` → `backtrace`, `source` | `src/pathfuzz/backtrace.py` |
| Bystander cost, median and range over 10 runs, vs quiet baseline | `acceptance/*/record.json` → `bystander_table` | `pathfuzz accept --target ... --budget 5` |
| Recovery when the driver stops serving: restarted 10/10, outage 38.4 ms (34.9–45.6); no-watchdog reference still out 10/10 | `acceptance/sensor_rm/record.json` → `bystander_table[].recovery`, the `reference` row | `pathfuzz accept ...` |
| Per-tick logs for two lanes, before and after the guard; lane A recovers after both findings | `acceptance/*/timeline/*.log` | `pathfuzz timeline ...` |
| Guard proofs (length guard, window guard): reproducers rejected 3/3, valid seeds 2/2, cost back inside budget | `acceptance/sensor_rm/record.json`, `acceptance/logbuf_rm/record.json` → `fix_proof`, `guards/pf_guard.h` | `pathfuzz accept ...` |
| Verdicts at budget 5: both planted drivers REJECT, both clean twins ACCEPT | `acceptance/` | exit code of `pathfuzz accept` |
| Watchdog self-check on a frozen driver, 3 runs | `docs/WATCHDOG_SELFCHECK_2026-11-26.md` | `build/watchdog_selfcheck.sh <healthy driver of the last target>` |
| Security-policy image (`mkqnximage --secpol=secure`) confining the demo driver; ten checks; the same script failing on the non-enforcing image | `docs/secpol_evidence_2026-11-26/`, `build/secpol/` | `build/make_secpol_image.sh secure`, boot, `build/secpol_check.sh` |
| Hashes of image, binaries, header, seeds, reproducers, guard; tool commit | `acceptance/*/record.json` | `sha256sum` against your own build |
| Earlier runs (11 Nov spike, 26 Nov week 1, week 2 without the watchdog) | `runs/spike_*`, `runs/campaign_*`, `runs/cov_20261126-195528Z/`, `runs/cov_20261127-032543Z/`, `runs/cov_20261127-033452Z/` | `docs/SPIKE_RESULT_2026-11.md`; week-2 packs are in git history at `6dc6e32` |

## Planned, not built

| Item | Done when |
|---|---|
| Security policy generated by the tool and shipped in the pack | the fragment comes from `target.json`, and the allowed client's deadline budget is measured on the policy image (today: hand-written fragment, enforcement checked, no timing on that image) |
| PLMS-supervised restart | a driver that sends its own `libplms` heartbeat is restarted by PLMS and the outage is measured |
| A finding where the driver goes silent | a planted case that blocks, priced and recovered (today only the watchdog self-check covers silence) |
| Budget overrun as a finding inside the loop | non-crashing messages are priced and reported |
| Guards beyond length and window contracts | state-dependent checks and `io_*` paths generated and proved; window limits found without `target.json` |
| CI gate with SARIF / JUnit | a runner with QNX executes the live gate |
| Hosted CI run | the workflow passes on GitHub (today: run locally with `act`, 3.12 leg green, 3.9 leg stopped in `setup-python`; runner now pinned, not re-run) |
| The other eight planted defect classes | the case set in `docs/case_set_plan.md` runs (#1 and #8 exist) |
| Unmodified-SDP / third-party target table | table published, even at 0 |
| `trace-cmp` / cmplog, ASan/UBSan oracle, AI labeller, hardware timing | see README |

## Honesty notes

- Every timing number is emulated (QEMU TCG). The quiet baseline is not zero, so
  the cost charged to a message is the median excess over the baseline, and the
  range is recorded beside each median.
- "After the guard" is not perfectly clean: 1 to 5 late ticks per lane remain in
  those runs. They appear in both lanes and in quiet runs, so we attribute them
  to the emulator, and the report draws them as measured.
- The two `sensor_rm` findings share one root cause (the planted length
  defect). They are listed separately because the observable outcome differs:
  the driver exits in one case and stops serving in the other. "Stops serving"
  means it stays alive and answers every valid request with an error; it does
  not block. Earlier texts called this "stops answering".
- Every bystander number this week was taken with the driver under the harness
  watchdog and with the system core dumper stopped. Both conditions are
  recorded in each pack (`environment.supervisor`, `campaign.meta.core_dumper`).
  The week-2 numbers were taken with the plain restart loop; going by the code
  path, the dumper was stopped then too, as a side effect of the backtrace
  step.
- Recovery times are a property of the watchdog settings and the emulator. A
  first version of the watchdog restarted a healthy driver once in a trial,
  after what looked like a pause of the whole guest; the rule that caused it
  was replaced before the recorded runs, and those show no restart in any
  baseline run.
- The packs were measured on a clean tree at `d8a8e54` and re-packed offline at
  `f438638` after a fix to a label in the report. Both commits are in each
  `record.json`.
- The fix proof covers the listed reproducers on a rebuildable driver. It does
  not show that no other malformed message gets through.
- The security-policy image was built by a separate work session and then
  re-checked from a fresh boot: same verdicts, and the policy checksum in the
  guest equals the host-compiled one. Its base rules are whatever
  `secpolgenerate` recorded during one boot; they were not reviewed for least
  privilege. The root login is the launcher for the test types on that image.
- The crash oracle is the abnormal exit on non-sanitizer builds
  (`docs/ASAN_OPEN_ITEM.md`).
- CVE-2026-54436 is cited as the same bug class; it is not reproduced here.
- Targets are built and run inside the QEMU guest. A finding in vendor code is
  reported privately; public text gives counts only.

# Evidence

What exists and can be checked, versus what is still planned. Kept honest: a row
is only "present" when the artefact is in the repo and reproducible. See the
README "Built today" / "Planned, not built" lists; this file must match them.

## Present at day 0 (no SDK)

| Evidence | Where | How to check |
|---|---|---|
| Header -> message-format extractor | `src/pathfuzz/extractor.py` | `make test`; `PYTHONPATH=src python3 -m pathfuzz.cli extract tests/fixtures/sensor_msg.h` |
| Field-role labelling (length/offset/count/subtype/payload/reserved) | same + `tests/test_extractor.py` | unit tests assert the labels on a synthetic resmgr-style header |
| Results-table renderer (spike AND campaign schema) | `src/pathfuzz/report.py` + `tests/test_report.py` | unit tests; renders zero-finding targets too; `report runs/campaign_*/results.json` |
| Fresh-clone quickstart | `build/check_quickstart.sh`, `.github/workflows/ci.yml` | `./build/check_quickstart.sh` |

## Present since the 11.11 spike (QNX 8.0 on QEMU x86_64, TCG)

| Evidence | Where | How to check |
|---|---|---|
| `qcc` builds the planted driver, clean twin, sender, 1 kHz client | `drivers/Makefile` | `make drivers` |
| Message layout + devctl codes derived from the header and checked by `qcc` | `src/pathfuzz/layout.py`, `build/extract_header.sh` | `make spike` step 1; `tests/test_layout.py` |
| One malformed message faults the planted driver; clean twin 0/21 | `runs/spike_20261111-1450*Z/results.json` | `make spike` |
| 16-byte one-message `.c` reproducer, replays 3/3 on a fresh driver | `runs/spike_*/repro_1.c` | `make spike` step 5 |
| Real-time cost of that message: 54–69 missed 1 ms deadlines in two spike runs, 125–148 in the tool run (baselines 0–14) | `runs/spike_*/results.json`, `runs/campaign_*/results.json` `rt_cost` | caveat in `docs/SPIKE_RESULT_2026-11.md` |

## Planned (gated on further work; not built)

| Evidence | Done when |
|---|---|
| Full planted case set (10 defect classes), 0 false on the clean twin | the labelled case set (`docs/case_set_plan.md`) runs green |
| One-message `.c` reproducer per finding (all, not just the first) | each reproducer builds with `qcc` and replays the verdict |
| `io_write` / `io_read` message paths | builders exist and produce verdicts |
| Unmodified-SDP / third-party target table | honest table: repo/commit/licence + result, published even at 0 |
| Harden-and-prove (secpol rule or guard patch -> re-run green) | reproducer rejected after the fix; real-time cost back inside budget |

## Negative / honesty notes

- The crash oracle is the abnormal-exit signal on non-sanitizer builds. ASan
  builds of the resource manager fault at start-up in this setup, so no
  sanitizer report is claimed (`docs/ASAN_OPEN_ITEM.md`).
- CVE-2026-54436 (QNX SDP 8.0, io-char `devctl`, published 10 Nov 2026) is the
  same bug class as planted case #1; we cite it, we do not reproduce it.
- Rival/third-party code is not executed as untrusted host code; targets are
  built and run inside the QEMU guest. Any finding in vendor code is reported
  privately; public text gives counts only.

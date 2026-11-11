# Evidence

What exists and can be checked, versus what is still planned. Kept honest: a row
is only "present" when the artefact is in the repo and reproducible.

## Present at day 0 (no SDK)

| Evidence | Where | How to check |
|---|---|---|
| Header -> message-format extractor | `src/pathfuzz/extractor.py` | `make test`; `python3 -m pathfuzz.cli extract tests/fixtures/sensor_msg.h` |
| Field-role labelling (length/offset/count/subtype/payload/reserved) | same + `tests/test_extractor.py` | unit tests assert the labels on a synthetic resmgr-style header |
| Results-table renderer | `src/pathfuzz/report.py` + `tests/test_report.py` | unit tests; renders zero-finding targets too |
| Pipeline interfaces (campaign, minimiser) | `src/pathfuzz/campaign.py`, `minimiser.py` | import + read; raise a clear NotImplementedError until the spike |

## Planned (gated on the SDK + QEMU target)

| Evidence | Gate | Done when |
|---|---|---|
| `qcc` builds the planted driver + a hello | SDK install | `drivers/` builds for `gcc_ntox86_64` |
| First malformed message crashes a planted driver on QEMU, with a reproducer | 16.11 spike | `docs/spike_go_no_go.md` pass criteria met |
| 10 planted defects found, 0 false on a clean twin | 16-19.11 | the labelled case set (`docs/case_set_plan.md`) runs green |
| One-message `.c` reproducer per finding | 20-21.11 | each reproducer builds with `qcc` and replays the verdict |
| Third-party target table (QPP, epoll-mgr, eventfd-mgr, codelab, course resmgrs) | 22-25.11 | honest table: repo + commit + licence + result, published even at 0 |
| Real-time cost per finding | 26-27.11 | missed deadlines / max block / restart time recorded |
| Harden-and-prove (secpol rule or guard patch -> re-run green) | 29.11-02.12 | reproducer rejected after patch; campaign green |

## Negative / honesty notes

- No public CVE naming a QNX resmgr `devctl`/`io_*` length-or-offset bug was
  found; the need rests on the vendor's own guidance (see `CLAIMS.md`). The
  table is published whatever the third-party result is, including zero.
- Their code is not executed as untrusted host code during teardown; targets are
  built and run inside the QEMU guest.

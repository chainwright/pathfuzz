# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261127-060024Z |
| label | QEMU TCG, emulated |
| target | ring_rm |
| mode | coverage-guided |
| execs | 300 |
| elapsed_s | 34.1 |
| execs_per_s | 8.8 |
| edges_covered | 31 |
| corpus | 8 |
| ops_by_kind | {'devctl': 333, 'io_read': 4, 'io_write': 3, 'close': 4} |
| rt_cost_runs | 10 |
| core_dumper | stopped (system dumper is not running during the campaign or the bystander measurements) |
| supervisor | {'kind': 'pf_watchdog', 'setting': '10:20:3'} |
| raw_findings | 20 |
| reproduced_findings | 17 |
| distinct_defects | 1 |

## Targets

| target | licence | sent | findings | crash | hang | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| ring_rm_p3_noasan | Apache-2.0 | 300 | 1 | 0 | 1 | 0 | 1 |
| ring_rm_noasan | Apache-2.0 (clean twin) | 300 | 0 | 0 | 0 | 0 | 0 |

## Negative controls

- clean twin: 0 findings in confirm: PASS

## Findings

### 1. ring_rm_p3_noasan: ring_config / coverage-guided finding (truncated 16->16 bytes)  (+16 more inputs, same site)

- verdict: hang
- devctl: 0x80100571
- minimised: 16 -> 16 bytes (`43520100040000020000000000000000`)
- reproducer: `runs/cov_20261127-060024Z/repro_1.c` (one message, builds with qcc)
- replays on the target: ['hang', 'hang', 'hang']
- same message on the clean twin: ['ok', 'ok', 'ok']
- real-time cost of one message: 108-130 missed 1 ms deadlines over 10 runs (baseline 2-7); max block 51275-99671 us, max outage 105.584-128.264 ms; driver exits []


# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261127-044617Z |
| label | QEMU TCG, emulated |
| target | sensor_rm_twin |
| mode | coverage-guided |
| execs | 300 |
| elapsed_s | 19.0 |
| execs_per_s | 15.8 |
| edges_covered | 49 |
| corpus | 12 |
| ops_by_kind | {'devctl': 317, 'io_read': 12, 'io_write': 47, 'close': 4} |
| rt_cost_runs | 10 |
| core_dumper | stopped (system dumper is not running during the campaign or the bystander measurements) |
| supervisor | {'kind': 'pf_watchdog', 'setting': '10:20:3'} |
| raw_findings | 0 |
| reproduced_findings | 0 |
| distinct_defects | 0 |

## Targets

| target | licence | sent | findings | crash | hang | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| sensor_rm_noasan | Apache-2.0 | 300 | 0 | 0 | 0 | 0 | 0 |

## Negative controls

- clean twin: 0 findings in confirm: PASS

## Findings

None reported (no candidate produced a reproducible finding on a target under test).

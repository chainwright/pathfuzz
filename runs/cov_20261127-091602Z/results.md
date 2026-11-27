# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261127-091602Z |
| label | QEMU TCG, emulated |
| target | eventfd_mgr |
| mode | mutation without coverage feedback (target not instrumented) |
| execs | 300 |
| elapsed_s | 18.2 |
| execs_per_s | 16.4 |
| edges_covered | None |
| corpus | 0 |
| ops_by_kind | {'io_write': 222, 'io_read': 112, 'open': 114, 'close': 133} |
| rt_cost_runs | 10 |
| layout_check | None |
| header_read | no header (op-sequence seeds) |
| skipped_formats | [] |
| device_path | /dev/eventfd |
| probe | {'kind': 'w', 'payload_hex': '0100000000000000'} |
| read_only | False |
| held_requests | 0 |
| core_dumper | stopped (system dumper is not running during the campaign or the bystander measurements) |
| supervisor | {'kind': 'pf_watchdog', 'setting': '10:20:3'} |
| raw_findings | 0 |
| reproduced_findings | 0 |
| distinct_defects | 0 |
| origin | third-party |
| licence | Apache-2.0 |
| upstream | {'url': 'https://gitlab.com/qnx/projects/shim-demo', 'commit': '5be2cd24780f51a83de24b0036bc875a73ffab2e', 'file': 'eventfd-mgr.c', 'sha256': '96acb0f8c2c0ea00761f9d0dfea7c15ac1b98fc098e1959b8bc4bb45a486a5ca', 'fetch': 'build/fetch_third_party.sh eventfd_mgr', 'modified': False} |
| note | third-party target: counts only; findings disclosed privately |

## Targets

| target | origin (licence) | sent | findings | driver exits | stops serving or goes silent | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| pf_launch_eventfd_mgr | third-party (Apache-2.0) | 300 | 0 | 0 | 0 | 0 | 0 |

## Findings

None reported (no candidate produced a reproducible finding on a target under test).

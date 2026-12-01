# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261201-143950Z |
| label | QEMU TCG, emulated |
| target | devnow |
| mode | mutation without coverage feedback (target not instrumented) |
| execs | 300 |
| elapsed_s | 19.4 |
| execs_per_s | 15.5 |
| edges_covered | None |
| corpus | 0 |
| ops_by_kind | {'io_read': 420, 'close': 80} |
| rt_cost_runs | 10 |
| layout_check | None |
| header_read | no header (op-sequence seeds) |
| skipped_formats | [] |
| device_path | /dev/now |
| probe | {'kind': 'r64', 'payload_hex': '-'} |
| read_only | True |
| held_requests | 0 |
| core_dumper | stopped (system dumper is not running during the campaign or the bystander measurements) |
| supervisor | {'kind': 'pf_watchdog', 'setting': '10:20:3'} |
| raw_findings | 0 |
| reproduced_findings | 0 |
| distinct_defects | 0 |
| origin | third-party |
| licence | BSD-2-Clause |
| upstream | {'url': 'https://github.com/xtang2010/articles', 'commit': 'b99748e7265ce7ca4ed733b210a9d0c283dd12aa', 'file': 'QNX_Resource_Manager/devnow/devnow.c', 'sha256': '51860462049536ce3f1a62c630756fca61942e4b17679fd572dd021cc093718a', 'fetch': 'build/fetch_third_party.sh devnow', 'modified': False} |
| note | third-party target: counts only; findings disclosed privately |

## Targets

| target | origin (licence) | sent | findings | driver exits | stops serving or goes silent | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| pf_launch_devnow | third-party (BSD-2-Clause) | 300 | 0 | 0 | 0 | 0 | 0 |

## Findings

None reported (no candidate produced a reproducible finding on a target under test).

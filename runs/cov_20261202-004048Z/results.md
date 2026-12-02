# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261202-004048Z |
| label | QEMU TCG, emulated |
| target | sensor_rm_003921Z_2 |
| mode | coverage-guided |
| execs | 300 |
| elapsed_s | 17.9 |
| execs_per_s | 16.8 |
| edges_covered | 50 |
| corpus | 12 |
| ops_by_kind | {'devctl': 317, 'io_read': 12, 'io_write': 47, 'close': 4} |
| rt_cost_runs | 10 |
| layout_check | {'checked_by': 'qcc -c (_Static_assert)', 'assertions': 14, 'formats': ['sensor_config', 'sensor_read'], 'devctl_codes': ['config', 'read']} |
| header_read | header as delivered, with the system headers it includes |
| skipped_formats | [] |
| device_path | /dev/sensor |
| probe | {'kind': 'c0100552', 'payload_hex': '00000000010000000400000000000000'} |
| read_only | False |
| held_requests | 0 |
| reply_status | {'requests': 376, 'accepted': 75, 'error reply': 301, 'no reply': 0, 'server gone': 0, 'valid_probe_error_replies': 0} |
| core_dumper | stopped (system dumper is not running during the campaign or the bystander measurements) |
| supervisor | {'kind': 'pf_watchdog', 'setting': '10:20:3'} |
| raw_findings | 0 |
| reproduced_findings | 0 |
| distinct_defects | 0 |
| origin | own |
| licence | Apache-2.0 |
| upstream | None |

## Targets

| target | origin (licence) | sent | findings | driver exits | stops serving or goes silent | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| sensor_rm_003921Z_2 | own (Apache-2.0) | 300 | 0 | 0 | 0 | 0 | 0 |

## Findings

None reported (no candidate produced a reproducible finding on a target under test).

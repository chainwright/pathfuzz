# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261127-090313Z |
| label | QEMU TCG, emulated |
| target | ring_rm |
| mode | coverage-guided |
| execs | 300 |
| elapsed_s | 46.9 |
| execs_per_s | 6.4 |
| edges_covered | 31 |
| corpus | 6 |
| ops_by_kind | {'devctl': 327, 'io_read': 5, 'io_write': 3, 'close': 4} |
| rt_cost_runs | 10 |
| layout_check | {'checked_by': 'qcc -c (_Static_assert)', 'assertions': 13, 'formats': ['ring_config', 'ring_read'], 'devctl_codes': ['config', 'read']} |
| header_read | header as delivered, with the system headers it includes |
| skipped_formats | [] |
| device_path | /dev/ring |
| probe | {'kind': 'c0100572', 'payload_hex': '00000000000000000000000000000000'} |
| read_only | False |
| held_requests | 0 |
| core_dumper | stopped (system dumper is not running during the campaign or the bystander measurements) |
| supervisor | {'kind': 'pf_watchdog', 'setting': '10:20:3'} |
| raw_findings | 21 |
| reproduced_findings | 18 |
| distinct_defects | 1 |
| origin | planted |
| licence | Apache-2.0 |
| upstream | None |

## Targets

| target | origin (licence) | sent | findings | driver exits | stops serving or goes silent | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| ring_rm_p3_noasan | planted (Apache-2.0) | 300 | 1 | 0 | 1 | 0 | 1 |
| ring_rm_noasan | clean twin (Apache-2.0) | 300 | 0 | 0 | 0 | 0 | 0 |

## Negative controls

- clean twin: 0 findings in confirm: PASS

## Findings

### 1. ring_rm_p3_noasan: ring_config / coverage-guided finding (truncated 16->16 bytes)  (+17 more inputs, same site)

- verdict: hang
- devctl: 0x80100571
- minimised: 16 -> 16 bytes (`43520100040000020000000000000000`)
- reproducer: `runs/cov_20261127-090313Z/repro_1.c` (one message, builds with qcc)
- replays on the target: hang ×3
- same message on the clean twin: ok ×3
- real-time cost of one message: 104-136 missed 1 ms deadlines over 10 runs (baseline 0-6); max block 50667-99535 us, max outage 105.02-133.548 ms; driver exits: none
- late wake-ups of the 1 kHz client itself (woke more than 1 ms after its slot; not counted as missed deadlines): median 1616.5 of 3000 ticks per run (range 1201-1848)


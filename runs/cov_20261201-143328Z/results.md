# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261201-143328Z |
| label | QEMU TCG, emulated |
| target | sensor_bin |
| mode | mutation without coverage feedback (target not instrumented) |
| execs | 300 |
| elapsed_s | 19.1 |
| execs_per_s | 15.7 |
| edges_covered | None |
| corpus | 0 |
| ops_by_kind | {'devctl': 321, 'io_read': 10, 'io_write': 9, 'close': 12} |
| rt_cost_runs | 10 |
| layout_check | None |
| header_read | no header (op-sequence seeds) |
| skipped_formats | [] |
| device_path | /dev/sensor |
| probe | {'kind': '80500551', 'payload_hex': '4353010000000000040000000000000001020304000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'} |
| read_only | False |
| held_requests | 0 |
| core_dumper | stopped (system dumper is not running during the campaign or the bystander measurements) |
| supervisor | {'kind': 'pf_watchdog', 'setting': '10:20:3'} |
| raw_findings | 7 |
| reproduced_findings | 7 |
| distinct_defects | 2 |
| origin | own |
| licence | Apache-2.0 |
| upstream | None |

## Targets

| target | origin (licence) | sent | findings | driver exits | stops serving or goes silent | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| pf_launch_sensor_bin | own (Apache-2.0) | 300 | 2 | 1 | 1 | 0 | 2 |

## Findings

### 1. pf_launch_sensor_bin: unknown / coverage-guided finding (truncated 80->16 bytes)  (+1 more inputs, same site)

- verdict: hang
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`43530100000000000102000000000000`)
- reproducer: `runs/cov_20261201-143328Z/repro_1.c` (one message, builds with qcc)
- replays on the target: hang ×3
- real-time cost of one message: 41-56 missed 1 ms deadlines over 10 runs (baseline 0-1); max block 758-7687 us, max outage 41.266-56.079 ms; driver exits: none
- late wake-ups of the 1 kHz client itself (woke more than 1 ms after its slot; not counted as missed deadlines): median 1428.5 of 3000 ticks per run (range 1067-1909)

### 2. pf_launch_sensor_bin: unknown / coverage-guided finding (truncated 80->16 bytes)  (+4 more inputs, same site)

- verdict: crash
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`43530100000000000410000000000000`)
- reproducer: `runs/cov_20261201-143328Z/repro_2.c` (one message, builds with qcc)
- replays on the target: crash ×3
- real-time cost of one message: 11-23 missed 1 ms deadlines over 10 runs (baseline 0-2); max block 637-2380 us, max outage 12.557-21.669 ms; driver exits: exit=139
- late wake-ups of the 1 kHz client itself (woke more than 1 ms after its slot; not counted as missed deadlines): median 1452.5 of 3000 ticks per run (range 1065-1902)


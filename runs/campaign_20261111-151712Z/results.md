# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261111-151712Z |
| target | sensor_rm |
| guest | QNX pathfuzz 8.0.0 2026/06/05-16:26:03EDT x86pc x86_64 |
| messages_per_build | 21 |

## Targets

| target | licence | sent | findings | crash | hang | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| sensor_rm_p1_noasan | Apache-2.0 (planted) | 21 | 5 | 5 | 0 | 0 | 1 |
| sensor_rm_noasan | Apache-2.0 (clean twin) | 21 | 0 | 0 | 0 | 0 | 0 |

## Negative controls

- valid seeds reply OK (buggy + twin): PASS
- clean twin: 0 findings, 0 harness errors: PASS

## Findings

### 1. sensor_rm_p1_noasan: sensor_config / nbytes(length)=0x41

- verdict: crash
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`43530100000000004100000000000000`)
- reproducer: `runs/campaign_20261111-151712Z/repro_1.c` (one message, builds with qcc)
- replays on the target: ['crash', 'crash', 'crash']
- same message on the clean twin: ['ok', 'ok', 'ok']
- real-time cost of one message: 125-148 missed 1 ms deadlines over 3 runs (baseline 0-1); max block 51643-52931 us, max outage 60.369-104.716 ms; driver exits ['exit=139']


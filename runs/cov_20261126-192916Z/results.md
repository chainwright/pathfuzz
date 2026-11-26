# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261126-192916Z |
| label | QEMU TCG, emulated |
| mode | coverage-guided |
| execs | 200 |
| elapsed_s | 12.9 |
| execs_per_s | 15.5 |
| edges_covered | 28 |
| corpus | 6 |
| raw_findings | 7 |
| distinct_findings | 6 |

## Targets

| target | licence | sent | findings | crash | hang | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| sensor_rm_p1_noasan | Apache-2.0 (planted) | 200 | 6 | 5 | 1 | 0 | 6 |
| sensor_rm_noasan | Apache-2.0 (clean twin) | 200 | 0 | 0 | 0 | 0 | 0 |

## Negative controls

- clean twin: 0 findings in confirm: PASS

## Findings

### 1. sensor_rm_p1_noasan: finding / coverage-guided (crash) (truncated 80->16 bytes)

- verdict: hang
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`43530100ffffffff0404000081000000`)
- reproducer: `runs/cov_20261126-192916Z/repro_1.c` (one message, builds with qcc)
- replays on the target: ['hang', 'hang', 'hang']
- same message on the clean twin: ['ok', 'ok', 'ok']
- real-time cost of one message: 1973-1984 missed 1 ms deadlines over 3 runs (baseline 2-12); max block 1560-1742 us, max outage 1972.103-1981.226 ms; driver exits []

### 2. sensor_rm_p1_noasan: finding / coverage-guided (crash) (truncated 80->16 bytes)

- verdict: crash
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`4353010000000000ffffff7f00000000`)
- reproducer: `runs/cov_20261126-192916Z/repro_2.c` (one message, builds with qcc)
- replays on the target: ['crash', 'crash', 'crash']
- same message on the clean twin: ['ok', 'ok', 'ok']
- real-time cost of one message: 54-76 missed 1 ms deadlines over 3 runs (baseline 2-5); max block 32958-51703 us, max outage 14.681-18.24 ms; driver exits ['exit=139']

### 3. sensor_rm_p1_noasan: finding / coverage-guided (crash) (truncated 80->16 bytes)

- verdict: crash
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`4353010000000010ffffff7f00000000`)
- reproducer: `runs/cov_20261126-192916Z/repro_3.c` (one message, builds with qcc)
- replays on the target: ['crash', 'crash', 'crash']
- same message on the clean twin: ['ok', 'ok', 'ok']
- real-time cost of one message: 64-69 missed 1 ms deadlines over 3 runs (baseline 4-10); max block 45497-50461 us, max outage 15.454-17.537 ms; driver exits ['exit=139']

### 4. sensor_rm_p1_noasan: finding / coverage-guided (crash) (truncated 80->16 bytes)

- verdict: crash
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`43530100000000000000010001000000`)
- reproducer: `runs/cov_20261126-192916Z/repro_4.c` (one message, builds with qcc)
- replays on the target: ['crash', 'crash', 'crash']
- same message on the clean twin: ['ok', 'ok', 'ok']
- real-time cost of one message: 58-68 missed 1 ms deadlines over 3 runs (baseline 4-8); max block 40752-44638 us, max outage 17.023-18.207 ms; driver exits ['exit=139']

### 5. sensor_rm_p1_noasan: finding / coverage-guided (crash) (truncated 80->16 bytes)

- verdict: crash
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`43530100000000000400020000000000`)
- reproducer: `runs/cov_20261126-192916Z/repro_5.c` (one message, builds with qcc)
- replays on the target: ['crash', 'crash', 'crash']
- same message on the clean twin: ['ok', 'ok', 'ok']
- real-time cost of one message: 59-87 missed 1 ms deadlines over 3 runs (baseline 3-7); max block 41930-50554 us, max outage 14.645-30.488 ms; driver exits ['exit=139']

### 6. sensor_rm_p1_noasan: finding / coverage-guided (crash) (truncated 80->16 bytes)

- verdict: crash
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`43530100000000000400000800000000`)
- reproducer: `runs/cov_20261126-192916Z/repro_6.c` (one message, builds with qcc)
- replays on the target: ['crash', 'crash', 'crash']
- same message on the clean twin: ['ok', 'ok', 'ok']
- real-time cost of one message: 58-61 missed 1 ms deadlines over 3 runs (baseline 0-3); max block 39822-44710 us, max outage 14.284-15.34 ms; driver exits ['exit=139']


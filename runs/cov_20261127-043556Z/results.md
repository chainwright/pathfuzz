# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261127-043556Z |
| label | QEMU TCG, emulated |
| target | sensor_rm |
| mode | coverage-guided |
| execs | 300 |
| elapsed_s | 19.0 |
| execs_per_s | 15.8 |
| edges_covered | 42 |
| corpus | 9 |
| ops_by_kind | {'devctl': 327, 'io_read': 15, 'io_write': 43, 'close': 4} |
| rt_cost_runs | 10 |
| core_dumper | stopped (system dumper is not running during the campaign or the bystander measurements) |
| supervisor | {'kind': 'pf_watchdog', 'setting': '10:20:3'} |
| raw_findings | 12 |
| reproduced_findings | 11 |
| distinct_defects | 2 |

## Targets

| target | licence | sent | findings | crash | hang | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| sensor_rm_p1_noasan | Apache-2.0 | 300 | 2 | 1 | 1 | 0 | 2 |
| sensor_rm_noasan | Apache-2.0 (clean twin) | 300 | 0 | 0 | 0 | 0 | 0 |

## Negative controls

- clean twin: 0 findings in confirm: PASS

## Findings

### 1. sensor_rm_p1_noasan: sensor_config / coverage-guided finding (truncated 80->16 bytes)

- verdict: hang
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`43530100ffffffff0404000081000000`)
- reproducer: `runs/cov_20261127-043556Z/repro_1.c` (one message, builds with qcc)
- replays on the target: ['hang', 'hang', 'hang']
- same message on the clean twin: ['ok', 'ok', 'ok']
- real-time cost of one message: 36-49 missed 1 ms deadlines over 10 runs (baseline 1-5); max block 1120-3632 us, max outage 34.94-45.575 ms; driver exits []

### 2. sensor_rm_p1_noasan: sensor_config / coverage-guided finding (truncated 80->16 bytes)  (+9 more inputs, same site)

- verdict: crash
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`4353010000000000ffffff7f00000000`)
- reproducer: `runs/cov_20261127-043556Z/repro_2.c` (one message, builds with qcc)
- replays on the target: ['crash', 'crash', 'crash']
- same message on the clean twin: ['ok', 'ok', 'ok']
- backtrace (core via QNX dumper, ntox86_64-gdb):
    #0 memcpy () at libc/public/private/x86_64/memcpy.si:95
    #1 0x000000141f558e1d in do_config (msg=0x2694cb29e8 <__main_arena+2664>, ctp=0x2694cb2940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
    #2 sensor_devctl (ctp=0x2694cb2940 <__main_arena+2496>, msg=0x2694cb29e8 <__main_arena+2664>, ocb=<optimized out>) at sensor_rm/sensor_rm.c:178
    #3 0x0000002694c63217 in _resmgr_invoke_handler (ctp=ctp@entry=0x2694cb2940 <__main_arena+2496>, msg=msg@entry=0x2694cb29e8 <__main_arena+2664>, bindp=bindp@entry=0x2694cb32d0 <__main_arena+4944>, func=0x141f558da0 <sensor_devctl>, locked=locked@entry=0x3b5ab309a4) at libc/resmgr/_resmgr_io_handler.c:68
    #4 0x0000002694c6346c in _resmgr_io_handler (ctp=ctp@entry=0x2694cb2940 <__main_arena+2496>, msg=msg@entry=0x2694cb29e8 <__main_arena+2664>, bindp=bindp@entry=0x2694cb32d0 <__main_arena+4944>) at libc/resmgr/_resmgr_io_handler.c:308
    #5 0x0000002694c63008 in _resmgr_handler (ctp=0x2694cb2940 <__main_arena+2496>) at libc/resmgr/_resmgr_handler.c:198
    #6 0x0000002694c4b489 in _resmgr_msg_handler (ctp=<optimized out>, code=<optimized out>, flags=<optimized out>, handle=<optimized out>) at libc/dispatch/resmgr.c:311
    #7 0x000000141f559055 in main (argc=<optimized out>, argv=<optimized out>) at sensor_rm/sensor_rm.c:216
- real-time cost of one message: 10-20 missed 1 ms deadlines over 10 runs (baseline 1-7); max block 1651-5339 us, max outage 12.429-17.801 ms; driver exits ['exit=139']


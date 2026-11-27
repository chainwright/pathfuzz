# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261127-032543Z |
| label | QEMU TCG, emulated |
| target | sensor_rm |
| mode | coverage-guided |
| execs | 300 |
| elapsed_s | 18.9 |
| execs_per_s | 15.8 |
| edges_covered | 42 |
| corpus | 9 |
| ops_by_kind | {'devctl': 327, 'io_read': 15, 'io_write': 43, 'close': 4} |
| rt_cost_runs | 10 |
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
- reproducer: `runs/cov_20261127-032543Z/repro_1.c` (one message, builds with qcc)
- replays on the target: ['hang', 'hang', 'hang']
- same message on the clean twin: ['ok', 'ok', 'ok']
- real-time cost of one message: 1966-1984 missed 1 ms deadlines over 10 runs (baseline 1-13); max block 1589-11930 us, max outage 1960.345-1979.099 ms; driver exits []

### 2. sensor_rm_p1_noasan: sensor_config / coverage-guided finding (truncated 80->16 bytes)  (+9 more inputs, same site)

- verdict: crash
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`4353010000000000ffffff7f00000000`)
- reproducer: `runs/cov_20261127-032543Z/repro_2.c` (one message, builds with qcc)
- replays on the target: ['crash', 'crash', 'crash']
- same message on the clean twin: ['ok', 'ok', 'ok']
- backtrace (core via QNX dumper, ntox86_64-gdb):
    #0 memcpy () at libc/public/private/x86_64/memcpy.si:95
    #1 0x00000019878cce1d in do_config (msg=0x554c4609e8 <__main_arena+2664>, ctp=0x554c460940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
    #2 sensor_devctl (ctp=0x554c460940 <__main_arena+2496>, msg=0x554c4609e8 <__main_arena+2664>, ocb=<optimized out>) at sensor_rm/sensor_rm.c:178
    #3 0x000000554c411217 in _resmgr_invoke_handler (ctp=ctp@entry=0x554c460940 <__main_arena+2496>, msg=msg@entry=0x554c4609e8 <__main_arena+2664>, bindp=bindp@entry=0x554c4612d0 <__main_arena+4944>, func=0x19878ccda0 <sensor_devctl>, locked=locked@entry=0x27165c9b04) at libc/resmgr/_resmgr_io_handler.c:68
    #4 0x000000554c41146c in _resmgr_io_handler (ctp=ctp@entry=0x554c460940 <__main_arena+2496>, msg=msg@entry=0x554c4609e8 <__main_arena+2664>, bindp=bindp@entry=0x554c4612d0 <__main_arena+4944>) at libc/resmgr/_resmgr_io_handler.c:308
    #5 0x000000554c411008 in _resmgr_handler (ctp=0x554c460940 <__main_arena+2496>) at libc/resmgr/_resmgr_handler.c:198
    #6 0x000000554c3f9489 in _resmgr_msg_handler (ctp=<optimized out>, code=<optimized out>, flags=<optimized out>, handle=<optimized out>) at libc/dispatch/resmgr.c:311
    #7 0x00000019878cd055 in main (argc=<optimized out>, argv=<optimized out>) at sensor_rm/sensor_rm.c:216
- real-time cost of one message: 21-29 missed 1 ms deadlines over 10 runs (baseline 2-9); max block 1943-4359 us, max outage 16.597-23.151 ms; driver exits ['exit=139']


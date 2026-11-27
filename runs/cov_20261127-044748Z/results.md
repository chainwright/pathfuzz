# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261127-044748Z |
| label | QEMU TCG, emulated |
| target | logbuf_rm |
| mode | coverage-guided |
| execs | 300 |
| elapsed_s | 19.0 |
| execs_per_s | 15.8 |
| edges_covered | 30 |
| corpus | 8 |
| ops_by_kind | {'devctl': 327, 'io_write': 6, 'io_read': 2, 'close': 3} |
| rt_cost_runs | 10 |
| core_dumper | stopped (system dumper is not running during the campaign or the bystander measurements) |
| supervisor | {'kind': 'pf_watchdog', 'setting': '10:20:3'} |
| raw_findings | 1 |
| reproduced_findings | 1 |
| distinct_defects | 1 |

## Targets

| target | licence | sent | findings | crash | hang | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| logbuf_rm_p2_noasan | Apache-2.0 | 300 | 1 | 1 | 0 | 0 | 1 |
| logbuf_rm_noasan | Apache-2.0 (clean twin) | 300 | 0 | 0 | 0 | 0 | 0 |

## Negative controls

- clean twin: 0 findings in confirm: PASS

## Findings

### 1. logbuf_rm_p2_noasan: logbuf_put / coverage-guided finding (truncated 48->20 bytes)

- verdict: crash
- devctl: 0x80300561
- minimised: 48 -> 20 bytes (`4c500100ffffffff040000000000000001020304`)
- reproducer: `runs/cov_20261127-044748Z/repro_1.c` (one message, builds with qcc)
- replays on the target: ['crash', 'crash', 'crash']
- same message on the clean twin: ['ok', 'ok', 'ok']
- backtrace (core via QNX dumper, ntox86_64-gdb):
    #0 0x0000001210eddbaa in do_put (msg=0x2e4aa929e8 <__main_arena+2664>, ctp=0x2e4aa92940 <__main_arena+2496>) at logbuf_rm/logbuf_rm.c:76
    #1 logbuf_devctl (ctp=0x2e4aa92940 <__main_arena+2496>, msg=0x2e4aa929e8 <__main_arena+2664>, ocb=<optimized out>) at logbuf_rm/logbuf_rm.c:116
    #2 0x0000002e4aa43217 in _resmgr_invoke_handler (ctp=ctp@entry=0x2e4aa92940 <__main_arena+2496>, msg=msg@entry=0x2e4aa929e8 <__main_arena+2664>, bindp=bindp@entry=0x2e4aa932d0 <__main_arena+4944>, func=0x1210eddae1 <logbuf_devctl>, locked=locked@entry=0x5229fc6ab4) at libc/resmgr/_resmgr_io_handler.c:68
    #3 0x0000002e4aa4346c in _resmgr_io_handler (ctp=ctp@entry=0x2e4aa92940 <__main_arena+2496>, msg=msg@entry=0x2e4aa929e8 <__main_arena+2664>, bindp=bindp@entry=0x2e4aa932d0 <__main_arena+4944>) at libc/resmgr/_resmgr_io_handler.c:308
    #4 0x0000002e4aa43008 in _resmgr_handler (ctp=0x2e4aa92940 <__main_arena+2496>) at libc/resmgr/_resmgr_handler.c:198
    #5 0x0000002e4aa2b489 in _resmgr_msg_handler (ctp=<optimized out>, code=<optimized out>, flags=<optimized out>, handle=<optimized out>) at libc/dispatch/resmgr.c:311
    #6 0x0000001210eddde3 in main (argc=<optimized out>, argv=<optimized out>) at logbuf_rm/logbuf_rm.c:152
- real-time cost of one message: 13-22 missed 1 ms deadlines over 10 runs (baseline 0-11); max block 1333-12655 us, max outage 11.234-25.271 ms; driver exits ['exit=139']


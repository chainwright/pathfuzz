# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261127-085652Z |
| label | QEMU TCG, emulated |
| target | logbuf_rm |
| mode | coverage-guided |
| execs | 300 |
| elapsed_s | 18.1 |
| execs_per_s | 16.5 |
| edges_covered | 30 |
| corpus | 8 |
| ops_by_kind | {'devctl': 327, 'io_write': 6, 'io_read': 2, 'close': 3} |
| rt_cost_runs | 10 |
| layout_check | {'checked_by': 'qcc -c (_Static_assert)', 'assertions': 14, 'formats': ['logbuf_put', 'logbuf_stat'], 'devctl_codes': ['put', 'stat']} |
| header_read | header as delivered, with the system headers it includes |
| skipped_formats | [] |
| device_path | /dev/logbuf |
| probe | {'kind': 'c0100562', 'payload_hex': '00000000000000000000000000000000'} |
| read_only | False |
| held_requests | 0 |
| core_dumper | stopped (system dumper is not running during the campaign or the bystander measurements) |
| supervisor | {'kind': 'pf_watchdog', 'setting': '10:20:3'} |
| raw_findings | 1 |
| reproduced_findings | 1 |
| distinct_defects | 1 |
| origin | planted |
| licence | Apache-2.0 |
| upstream | None |

## Targets

| target | origin (licence) | sent | findings | driver exits | stops serving or goes silent | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| logbuf_rm_p2_noasan | planted (Apache-2.0) | 300 | 1 | 1 | 0 | 0 | 1 |
| logbuf_rm_noasan | clean twin (Apache-2.0) | 300 | 0 | 0 | 0 | 0 | 0 |

## Negative controls

- clean twin: 0 findings in confirm: PASS

## Findings

### 1. logbuf_rm_p2_noasan: logbuf_put / coverage-guided finding (truncated 48->20 bytes)

- verdict: crash
- devctl: 0x80300561
- minimised: 48 -> 20 bytes (`4c500100ffffffff040000000000000001020304`)
- reproducer: `runs/cov_20261127-085652Z/repro_1.c` (one message, builds with qcc)
- replays on the target: crash ×3
- same message on the clean twin: ok ×3
- backtrace (core via QNX dumper, ntox86_64-gdb):
    #0 0x00000015c0c6cbaa in do_put (msg=0x571226a9e8 <__main_arena+2664>, ctp=0x571226a940 <__main_arena+2496>) at logbuf_rm/logbuf_rm.c:76
    #1 logbuf_devctl (ctp=0x571226a940 <__main_arena+2496>, msg=0x571226a9e8 <__main_arena+2664>, ocb=<optimized out>) at logbuf_rm/logbuf_rm.c:116
    #2 0x000000571221b217 in _resmgr_invoke_handler (ctp=ctp@entry=0x571226a940 <__main_arena+2496>, msg=msg@entry=0x571226a9e8 <__main_arena+2664>, bindp=bindp@entry=0x571226b2d0 <__main_arena+4944>, func=0x15c0c6cae1 <logbuf_devctl>, locked=locked@entry=0x45e9ef7af4) at libc/resmgr/_resmgr_io_handler.c:68
    #3 0x000000571221b46c in _resmgr_io_handler (ctp=ctp@entry=0x571226a940 <__main_arena+2496>, msg=msg@entry=0x571226a9e8 <__main_arena+2664>, bindp=bindp@entry=0x571226b2d0 <__main_arena+4944>) at libc/resmgr/_resmgr_io_handler.c:308
    #4 0x000000571221b008 in _resmgr_handler (ctp=0x571226a940 <__main_arena+2496>) at libc/resmgr/_resmgr_handler.c:198
    #5 0x0000005712203489 in _resmgr_msg_handler (ctp=<optimized out>, code=<optimized out>, flags=<optimized out>, handle=<optimized out>) at libc/dispatch/resmgr.c:311
    #6 0x00000015c0c6cde3 in main (argc=<optimized out>, argv=<optimized out>) at logbuf_rm/logbuf_rm.c:152
- real-time cost of one message: 9-16 missed 1 ms deadlines over 10 runs (baseline 0-6); max block 1520-5281 us, max outage 6.384-12.626 ms; driver exits: exit=139
- late wake-ups of the 1 kHz client itself (woke more than 1 ms after its slot; not counted as missed deadlines): median 1730 of 3000 ticks per run (range 1459-1952)


# Pathfuzz results

Robustness testing of QNX 8.0 resource managers by message path. Every verdict below was decided by executing the target, not by a field label. A finding is only listed once it has a one-message reproducer.

| key | value |
|---|---|
| started_utc | 20261203-070606Z |
| label | QEMU TCG, emulated |
| target | sensor_rm |
| mode | coverage-guided |
| execs | 300 |
| elapsed_s | 18.4 |
| execs_per_s | 16.3 |
| edges_covered | 42 |
| corpus | 9 |
| ops_by_kind | {'devctl': 327, 'io_read': 15, 'io_write': 43, 'close': 4} |
| rt_cost_runs | 10 |
| layout_check | {'checked_by': 'qcc -c (_Static_assert)', 'assertions': 14, 'formats': ['sensor_config', 'sensor_read'], 'devctl_codes': ['config', 'read']} |
| header_read | header as delivered, with the system headers it includes |
| skipped_formats | [] |
| device_path | /dev/sensor |
| probe | {'kind': 'c0100552', 'payload_hex': '00000000010000000400000000000000'} |
| read_only | False |
| held_requests | 0 |
| reply_status | {'requests': 385, 'accepted': 96, 'error reply': 278, 'no reply': 0, 'server gone': 11, 'valid_probe_error_replies': 1} |
| core_dumper | stopped (system dumper is not running during the campaign or the bystander measurements) |
| supervisor | {'kind': 'pf_watchdog', 'setting': '10:20:3'} |
| raw_findings | 12 |
| reproduced_findings | 11 |
| distinct_defects | 2 |
| origin | planted |
| licence | Apache-2.0 |
| upstream | None |

## Targets

| target | origin (licence) | sent | findings | driver exits | stops serving or goes silent | timeout | with reproducer |
|---|---|---:|---:|---:|---:|---:|---:|
| sensor_rm_p1_noasan | planted (Apache-2.0) | 300 | 2 | 1 | 1 | 0 | 2 |
| sensor_rm_noasan | clean twin (Apache-2.0) | 300 | 0 | 0 | 0 | 0 | 0 |

## Negative controls

- clean twin: 0 findings in confirm: PASS

## Findings

### 1. sensor_rm_p1_noasan: sensor_config / coverage-guided finding (truncated 80->16 bytes)

- verdict: hang
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`43530100ffffffff0404000081000000`)
- reproducer: `runs/cov_20261203-070606Z/repro_1.c` (one message, builds with qcc)
- replays on the target: hang ×3
- same message on the clean twin: ok ×3
- real-time cost of one message: 36-53 missed 1 ms deadlines over 10 runs (baseline 0-3); max block 1106-6094 us, max outage 34.181-51.4 ms; driver exits: none
- late wake-ups of our 1 kHz client (woke more than 1 ms after its slot; the delay itself is not charged, the tick's request still is if it fails or is slow): median 1496.5 of 3000 ticks per run (range 1003-1944)

### 2. sensor_rm_p1_noasan: sensor_config / coverage-guided finding (truncated 80->16 bytes)  (+9 more inputs, same site)

- verdict: crash
- devctl: 0x80500551
- minimised: 80 -> 16 bytes (`4353010000000000ffffff7f00000000`)
- reproducer: `runs/cov_20261203-070606Z/repro_2.c` (one message, builds with qcc)
- replays on the target: crash ×3
- same message on the clean twin: ok ×3
- backtrace (core via QNX dumper, ntox86_64-gdb):
    #0 memcpy () at libc/public/private/x86_64/memcpy.si:95
    #1 0x000000119bf94e1d in do_config (msg=0x4e98de69e8 <__main_arena+2664>, ctp=0x4e98de6940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
    #2 sensor_devctl (ctp=0x4e98de6940 <__main_arena+2496>, msg=0x4e98de69e8 <__main_arena+2664>, ocb=<optimized out>) at sensor_rm/sensor_rm.c:178
    #3 0x0000004e98d97217 in _resmgr_invoke_handler (ctp=ctp@entry=0x4e98de6940 <__main_arena+2496>, msg=msg@entry=0x4e98de69e8 <__main_arena+2664>, bindp=bindp@entry=0x4e98de72d0 <__main_arena+4944>, func=0x119bf94da0 <sensor_devctl>, locked=locked@entry=0x37cb4b6a44) at libc/resmgr/_resmgr_io_handler.c:68
    #4 0x0000004e98d9746c in _resmgr_io_handler (ctp=ctp@entry=0x4e98de6940 <__main_arena+2496>, msg=msg@entry=0x4e98de69e8 <__main_arena+2664>, bindp=bindp@entry=0x4e98de72d0 <__main_arena+4944>) at libc/resmgr/_resmgr_io_handler.c:308
    #5 0x0000004e98d97008 in _resmgr_handler (ctp=0x4e98de6940 <__main_arena+2496>) at libc/resmgr/_resmgr_handler.c:198
    #6 0x0000004e98d7f489 in _resmgr_msg_handler (ctp=<optimized out>, code=<optimized out>, flags=<optimized out>, handle=<optimized out>) at libc/dispatch/resmgr.c:311
    #7 0x000000119bf95055 in main (argc=<optimized out>, argv=<optimized out>) at sensor_rm/sensor_rm.c:216
- real-time cost of one message: 9-16 missed 1 ms deadlines over 10 runs (baseline 0); max block 776-3746 us, max outage 8.802-13.45 ms; driver exits: exit=139
- late wake-ups of our 1 kHz client (woke more than 1 ms after its slot; the delay itself is not charged, the tick's request still is if it fails or is slow): median 1538 of 3000 ticks per run (range 1169-1852)


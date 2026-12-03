# Transcript of the live `accept` on the QNX guest (3 Dec 2026, QNX 8.0 in QEMU, TCG)

This file backs the live `accept` screen of the Pathfuzz film (cuts v8.1, v8.2 and v8.3) and
the "Live, with the SDK" line of the README: the README command
`pathfuzz accept --target targets/sensor_rm.json` run on the QNX 8.0 guest,
once, on 3 Dec 2026 from 07:05:39 UTC to 07:16:58 UTC, on a clean tree at
`e02be19` (the guard-generator fix). The record says the same:
`record.json` → `tool.commit` e02be19, `dirty` false.

What was kept: the pack as `live/accept_20261203-070606Z__sensor_rm/` and the
campaign run as `runs/cov_20261203-070606Z/` (its core file is not committed,
as for every run). The run wrote both outside the repository (`--out` pointed
to the film's folder, so the committed `acceptance/sensor_rm/` stayed as it
was); they were copied in unchanged. `accept --from-run runs/cov_20261203-070606Z`
re-decides it offline with the same verdict and exit 1.

How it was recorded: one terminal recorder (96 x 22). The typing is scripted
and the command runs for real. Waits longer than 2 s are cut in the recording,
so the 11 minutes show as about 55 s; nothing below is edited apart from
trailing spaces, and the host prompt is shortened to `$`. The `pack ->` line
names the folder the run wrote to.

## Host terminal

```
$ pathfuzz accept --target targets/sensor_rm.json --out ../video/v8/live/f06/acceptance
prepare: header as delivered, with the system headers it includes; layout and devctl codes checked against qcc (14 assertions)
prepare: built + pushed for target 'sensor_rm' (9 files)
finding 1: hang; 80->16B; replay buggy ['hang', 'hang', 'hang'] twin ['ok', 'ok', 'ok']
finding 2: crash; 80->16B; replay buggy ['crash', 'crash', 'crash'] twin ['ok', 'ok', 'ok']; top frame #1 0x000000119bf94e1d in do_config (msg=0x4e98de69e8 <__main_arena+2664>, ctp=0x4e98de6940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
finding 3: crash; 80->16B; replay buggy ['crash', 'crash', 'crash'] twin ['ok', 'ok', 'ok']; top frame #1 0x0000005fe5907e1d in do_config (msg=0x4c5c1269e8 <__main_arena+2664>, ctp=0x4c5c126940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
finding 4: crash; 80->16B; replay buggy ['crash', 'crash', 'crash'] twin ['ok', 'ok', 'ok']; top frame #1 0x0000005ddabbae1d in do_config (msg=0x23489ac9e8 <__main_arena+2664>, ctp=0x23489ac940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
finding 5: crash; 80->16B; replay buggy ['crash', 'crash', 'crash'] twin ['ok', 'ok', 'ok']; top frame #1 0x0000004517f8be1d in do_config (msg=0x54123549e8 <__main_arena+2664>, ctp=0x5412354940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
finding 6: crash; 80->16B; replay buggy ['crash', 'crash', 'crash'] twin ['ok', 'ok', 'ok']; top frame #1 0x0000002f4419ee1d in do_config (msg=0x3a6385f9e8 <__main_arena+2664>, ctp=0x3a6385f940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
finding 7: crash; 80->16B; replay buggy ['crash', 'crash', 'crash'] twin ['ok', 'ok', 'ok']; top frame #1 0x0000002513b29e1d in do_config (msg=0x40a058c9e8 <__main_arena+2664>, ctp=0x40a058c940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
finding 8: crash; 80->16B; replay buggy ['crash', 'crash', 'crash'] twin ['ok', 'ok', 'ok']; top frame #1 0x000000497c071e1d in do_config (msg=0x583776e9e8 <__main_arena+2664>, ctp=0x583776e940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
finding 9: crash; 80->16B; replay buggy ['crash', 'crash', 'crash'] twin ['ok', 'ok', 'ok']; top frame #1 0x0000005b55a29e1d in do_config (msg=0x3065f7f9e8 <__main_arena+2664>, ctp=0x3065f7f940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
finding 10: crash; 80->16B; replay buggy ['crash', 'crash', 'crash'] twin ['ok', 'ok', 'ok']; top frame #1 0x00000031f4c2ce1d in do_config (msg=0x29aeed89e8 <__main_arena+2664>, ctp=0x29aeed8940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
finding 11: crash; 80->16B; replay buggy ['crash', 'crash', 'crash'] twin ['ok', 'ok', 'ok']; top frame #1 0x0000002bb346ee1d in do_config (msg=0x34e1a4c9e8 <__main_arena+2664>, ctp=0x34e1a4c940 <__main_arena+2496>) at sensor_rm/sensor_rm.c:75
{
  "started_utc": "20261203-070606Z",
  "label": "QEMU TCG, emulated",
  "target": "sensor_rm",
  "mode": "coverage-guided",
  "execs": 300,
  "elapsed_s": 18.4,
  "execs_per_s": 16.3,
  "edges_covered": 42,
  "corpus": 9,
  "ops_by_kind": {
    "devctl": 327,
    "io_read": 15,
    "io_write": 43,
    "close": 4
  },
  "rt_cost_runs": 10,
  "layout_check": {
    "checked_by": "qcc -c (_Static_assert)",
    "assertions": 14,
    "formats": [
      "sensor_config",
      "sensor_read"
    ],
    "devctl_codes": [
      "config",
      "read"
    ]
  },
  "header_read": "header as delivered, with the system headers it includes",
  "skipped_formats": [],
  "device_path": "/dev/sensor",
  "probe": {
    "kind": "c0100552",
    "payload_hex": "00000000010000000400000000000000"
  },
  "read_only": false,
  "held_requests": 0,
  "reply_status": {
    "requests": 385,
    "accepted": 96,
    "error reply": 278,
    "no reply": 0,
    "server gone": 11,
    "valid_probe_error_replies": 1
  },
  "core_dumper": "stopped (system dumper is not running during the campaign or the bystander measurements)",
  "supervisor": {
    "kind": "pf_watchdog",
    "setting": "10:20:3"
  },
  "raw_findings": 12,
  "reproduced_findings": 11,
  "distinct_defects": 2,
  "origin": "planted",
  "licence": "Apache-2.0",
  "upstream": null
}
distinct findings: 2; report -> runs/cov_20261203-070606Z
valid message sensor_config: excess 0
reference without watchdog: excess 1966.5
contract control: valid sensor_config -> ok / driver ok
contract sensor_config.zero must be 0 (reserved): dropped [('zero = 1', 'accepted'), ('zero = 4294967295', 'accepted')]
contract sensor_config.nbytes <= 64 (sizeof data[]): dropped [('nbytes = 65 (one over the limit)', 'accepted'), ('nbytes = 4294967295 (largest value of the field)', 'driver failed')]
contract control: valid sensor_read -> ok / driver ok
contract sensor_read.reserved must be 0 (reserved): held [('reserved = 1', 'rejected'), ('reserved = 4294967295', 'rejected')]
guarded build: valid seeds [('sensor_config', 'ok'), ('sensor_read', 'ok')]
proof finding 1: ['rejected (errno 22), driver answering', 'rejected (errno 22), driver answering', 'rejected (errno 22), driver answering']; excess 0 (budget 5) -> proved
proof finding 2: ['rejected (errno 22), driver answering', 'rejected (errno 22), driver answering', 'rejected (errno 22), driver answering']; excess 0 (budget 5) -> proved
REJECT  (budget 5 missed deadlines / message, from target.json; QEMU TCG, emulated)
 - 2 message(s) made the driver exit or stop answering (build as delivered, 300 executed inputs).
 - finding 1 (hang): bystander median excess 43 missed deadlines is over the budget of 5.
 - finding 2 (crash): bystander median excess 13.5 missed deadlines is over the budget of 5.
 - refused: contract `sensor_config.zero must be 0 (reserved)` is not enforced by this build: 2 of 2 message(s) that break it were accepted
 - refused: contract `sensor_config.nbytes <= 64 (sizeof data[])` is not enforced by this build: 1 of 2 message(s) that break it were accepted and 1 of 2 made the driver exit or stop serving
 - With the generated guard compiled in, all 2 reproducer(s) are rejected, valid messages are still accepted and the bystander stays inside the budget. The delivered build remains REJECT until it is rebuilt with a fix and re-tested.
pack -> ../video/v8/live/f06/acceptance/ (record.json, report.html, reproducers/, pathfuzz.sarif, junit.xml, handling.json)
$ echo $?
1
```

## What it shows

- The delivered build (`sensor_rm`, planted defect) is REJECT, exit 1: two
  messages made it exit or stop answering, and two of its declared contracts
  are not enforced.
- The guard that Pathfuzz generated, compiled into the driver: both
  reproducers are rejected (errno 22) and the driver keeps answering, the
  valid messages of both formats are still accepted, and the bystander's
  excess is 0 against the budget of 5. The verdict on the delivered build
  stays REJECT until it is rebuilt with a fix.
- The bystander numbers of this run (43 and 13.5) are its own; the committed
  27 Nov pack `acceptance/sensor_rm/` has 38 and 8 for the same two findings.
  Both are QEMU TCG, emulated.

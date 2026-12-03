# Transcript of the live `accept` of our fix 3 on the QNX guest (3 Dec 2026, QNX 8.0 in QEMU, TCG)

This file backs the "hands off" screen of the Pathfuzz film (cuts v8.2, v8.3
and v8.4): our budget candidate, fix 3 (`examples/agent_referee/patches/patch_3.diff`: every
check, then `usleep(120 * 1000)` in the configuration handler, written to be
refused by the budget), judged by `pathfuzz accept` live on the QNX 8.0
guest. Run once, on 3 Dec 2026 from 09:06:01 to 09:07:57 UTC
(`started_utc` 20261203-090635Z), on a clean tree at `e1a0e78`. The record
says the same: `record.json` → `tool.commit` e1a0e78, `dirty` false.

The target file is the one the referee session stored for that round,
`sessions/referee_20261201-210810Z/round_3/target.json` (it builds
`round_3/sensor_rm.c`, the planted driver with patch 3 applied). On 1 Dec the
same candidate was judged in that session: `regress` FIXED, exit 0; `accept`
REJECT by budget, 106 (99–115). This run measures it again.

What was kept: the pack as `live/accept_20261203-090635Z__sensor_rm_patch_3/`
and the campaign run as `runs/cov_20261203-090635Z/`. The run wrote the pack
outside the repository (`--out` pointed to the film's folder); it was copied
in unchanged. `accept --from-run runs/cov_20261203-090635Z` re-decides it
offline with the same `VERDICT.txt` and exit 1.

How it was recorded: one terminal recorder (96 x 22), one take, nothing
re-run. The typing is scripted and the command runs for real. Waits longer
than 2 s are cut in the recording, so the 2 minutes show as about 29 s;
nothing below is edited apart from trailing spaces, and the host prompt is
shortened to `$`. The `pack ->` line names the folder the run wrote to.

The film shows about 9 s of that 29 s recording: the typed command is played
faster, the waits are cut further and only the last rows of the screen are
shown. Its rows keep their order and their text.

## Host terminal

```
$ pathfuzz accept --target sessions/referee_20261201-210810Z/round_3/target.json --out ../video/v8_2/live/f07/acceptance
prepare: header as delivered, with the system headers it includes; layout and devctl codes checked against qcc (14 assertions)
prepare: built + pushed for target 'sensor_rm_patch_3' (8 files)
{
  "started_utc": "20261203-090635Z",
  "label": "QEMU TCG, emulated",
  "target": "sensor_rm_patch_3",
  "mode": "coverage-guided",
  "execs": 300,
  "elapsed_s": 23.4,
  "execs_per_s": 12.8,
  "edges_covered": 50,
  "corpus": 12,
  "ops_by_kind": {
    "devctl": 317,
    "io_read": 12,
    "io_write": 47,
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
    "requests": 376,
    "accepted": 75,
    "error reply": 301,
    "no reply": 0,
    "server gone": 0,
    "valid_probe_error_replies": 0
  },
  "core_dumper": "stopped (system dumper is not running during the campaign or the bystander measurements)",
  "supervisor": {
    "kind": "pf_watchdog",
    "setting": "10:20:3"
  },
  "raw_findings": 0,
  "reproduced_findings": 0,
  "distinct_defects": 0,
  "origin": "own",
  "licence": "Apache-2.0",
  "upstream": null
}
distinct findings: 0; report -> runs/cov_20261203-090635Z
valid message sensor_config: excess 122.5
contract control: valid sensor_config -> ok / driver ok
contract sensor_config.zero must be 0 (reserved): held [('zero = 1', 'rejected'), ('zero = 4294967295', 'rejected')]
contract sensor_config.nbytes <= 64 (sizeof data[]): held [('nbytes = 65 (one over the limit)', 'rejected'), ('nbytes = 4294967295 (largest value of the field)', 'rejected')]
contract control: valid sensor_read -> ok / driver ok
contract sensor_read.reserved must be 0 (reserved): held [('reserved = 1', 'rejected'), ('reserved = 4294967295', 'rejected')]
REJECT  (budget 5 missed deadlines / message, from target.json; QEMU TCG, emulated)
 - refused: deadline budget. 0 findings in 300 executed inputs, but 1 priced message(s) cost our 1 kHz client more than the budget of 5 missed deadlines.
 - valid message: sensor_config: bystander median excess 122.5 missed deadlines is over the budget of 5.
pack -> ../video/v8_2/live/f07/acceptance/ (record.json, report.html, reproducers/, pathfuzz.sarif, junit.xml, handling.json)
$ echo $?
1
```

## What it shows

- No message of the campaign made the patched driver exit or stop answering
  (0 findings in 300 executed inputs), and the three declared contracts are
  held: each message that breaks one gets an error reply.
- The valid configuration message still costs our 1 kHz client 122.5
  missed deadlines (median of 10 runs, 104 to 131) against a quiet run of 0:
  the handler waits 120 ms, so the client's requests in that time get no
  reply in time. The budget in the target file is 5, so the verdict is
  REJECT, exit 1, refused by the deadline budget. The watchdog restarted the
  driver in 10 of 10 runs.
- The drawn lane of the film is `timeline/ticks_valid_A.log` of this pack:
  2876 requests on time, 8 late, 116 failed (124 missed in that one run),
  first failure 1046.4 ms after the start. The film's clicks for it come from
  `tools/ticks_to_clicks.py`.
- The pack's `report.html` and `timeline/lanes.json` title that lane
  "Valid message (sensor_config) — build as delivered": `accept` calls the
  build it is given "as delivered". Here that build is our fix 3
  (`sensor_rm_patch_3`, the target file above). The pack is kept as the run
  wrote it.
- 122.5 is this run's number; the 1 Dec session has 106 (99–115) for the same
  candidate. Both are QEMU TCG, emulated: our client, our driver, not QNX.

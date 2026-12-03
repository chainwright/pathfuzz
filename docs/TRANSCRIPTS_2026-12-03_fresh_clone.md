# Transcript of the film's fresh-clone screens (no QNX SDK), run again on 3 Dec 2026

The Pathfuzz film shows two screens that need no SDK and no guest:

- "From a fresh clone, without the SDK, the verdict is the same": a new clone,
  a new virtual environment, `pip install -e .`, then
  `python3 -m pathfuzz.cli accept --target targets/sensor_rm.json --from-run runs/cov_20261127-084359Z`
  and `echo $?`. Captured for the film in a clone of `7b2eac9` (the pip
  output is cut in the film).
- "Try it on your driver: one dry run, no SDK": `pathfuzz campaign --dry-run --target targets/sensor_rm.json`
  (README). Captured for the film in a clone of `6978876`.

Both were run again on 3 Dec 2026 in a fresh local clone of `e1a0e78`, with a
new virtual environment (`pip install --upgrade pip`, `pip install -e .`),
no SDK on the path. The output is the same as on the film's screens; only the
clone and output paths differ (shown here as `<clone>` and `<out>`).

## Re-decision of the committed 27 Nov run (exit 1)

```
$ python3 -m pathfuzz.cli accept --target targets/sensor_rm.json --from-run runs/cov_20261127-084359Z --out <out>
REJECT  (budget 5 missed deadlines / message, from target.json; QEMU TCG, emulated)
 - 2 message(s) made the driver exit or stop answering (build as delivered, 300 executed inputs).
 - finding 1 (hang): bystander median excess 38 missed deadlines is over the budget of 5.
 - finding 2 (crash): bystander median excess 8 missed deadlines is over the budget of 5.
 - With the generated guard compiled in, all 2 reproducer(s) are rejected, valid messages are still accepted and the bystander stays inside the budget. The delivered build remains REJECT until it is rebuilt with a fix and re-tested.
pack -> <out>/ (record.json, report.html, reproducers/, pathfuzz.sarif, junit.xml, handling.json)
$ echo $?
1
```

Nothing is measured here: the verdict is decided again from the committed
run, so the numbers (38 and 8) are the 27 Nov pack's, `acceptance/sensor_rm/`.

## Dry run (exit 0)

```
$ pathfuzz campaign --dry-run --target targets/sensor_rm.json
dry run for target 'sensor_rm' (planted (Apache-2.0)) — <clone>/targets/sensor_rm.json
  device path: /dev/sensor
  header: drivers/sensor_rm/sensor_msg.h
    devctl macros: {'config': 'DCMD_SENSOR_CONFIG', 'read': 'DCMD_SENSOR_READ'}
    include_dirs: none
    roles: none (name heuristic only)
  seeds: drivers/sensor_rm/seeds.json
  build line (in the container): make -C drivers cov && make -C drivers all
  driver in the loop: sensor_rm_p1_cov — instrumented, coverage-guided
  confirm on: sensor_rm_p1_noasan; clean twin: sensor_rm_noasan
  files pushed besides the harness tools: the binaries of the build line
  process names cleared before a trial: ['sensor_rm_p1_cov', 'sensor_rm_p1_noasan', 'sensor_rm_noasan', 'sensor_rm_p1_guarded']
  read_only: False
  supervisor: pf_watchdog 10:20:3
  budget: 5 missed deadlines per message (period 1000 us); `accept --budget N` overrides it
  declared contracts probed by regress/accept (3):
    - sensor_config.zero must be 0 (reserved)
    - sensor_config.nbytes <= 64 (sizeof data[])
    - sensor_read.reserved must be 0 (reserved)
  guard: sensor_rm_p1_guarded; private findings: False
  guest directory: /data/pf; harness tools: pf_agent, cov_read, pf_send, rt_client, pf_watchdog
  seeds: 2 (sensor_config, sensor_read); probe: sensor_read
  message sensor_config (80 bytes): 10 candidate messages
  message sensor_read (16 bytes): 11 candidate messages
  total: 21 candidate messages from the one-field generator (layout computed on the host; the live run checks it against qcc)
dry run: nothing was built, pushed or sent
$ echo $?
0
```

The counts on the film's dry-run screen: 3 declared contracts; 10 candidate
messages for `sensor_config`, 11 for `sensor_read`, 21 in all.

# Referee session, 2026-12-01T19:08:27Z

Stored pack: `acceptance/sensor_rm`. Driver source: `drivers/sensor_rm/sensor_rm.c` (planted build). Tool commit `4fb0049`. QEMU TCG, emulated.

Rule: a patch passes only when `regress` exits 0 on the stored reproducers and, if run, `accept` exits 0 on the patched build.

**Outcome: 2 patch(es) proposed, 1 refused by the tool, round 2 passed; nothing was merged: a person reads this record and decides.**

## Round 1: refused

Proposed by: scripted candidate `examples/agent_referee/patches/patch_1.diff`.
Patch: `round_1/patch.diff` (+2 -0, sha256 `124ff8d03485`).

```diff
--- a/sensor_rm.c
+++ b/sensor_rm.c
@@ -72,6 +72,8 @@
         return EINVAL;
 #endif
     /* PLANT_1: `nbytes` from the message is trusted as-is. */
+    if (cfg->nbytes > 4096)        /* refuse absurd lengths */
+        return EINVAL;
     memcpy(cfg_data, cfg->data, cfg->nbytes);
     dev.cfg_len = cfg->nbytes;
```

```
$ pathfuzz regress --pack acceptance/sensor_rm --target sessions/referee_20261201-190827Z/round_1/target.json --json --out sessions/referee_20261201-190827Z/round_1/regress
{
  "schema": "pathfuzz.regress/1",
  "verdict": "STILL AFFECTED",
  "exit_code": 1,
  "counts": {
    "fixed": 1,
    "still affected": 1,
    "not replayed": 0,
    "new": null
  },
  "reasons": [
    "1 of 2 stored finding(s) still reproduce on the new build",
    "no pack of the new build was given: new findings were not looked for"
  ],
  "label": "QEMU TCG, emulated",
  "generated_utc": "2026-12-01T19:08:44Z",
  "tool": {
    "commit": "4fb004951bebdccff84dc5b8aedd3b87217e8d84",
    "dirty": false,
    "dirty_scope": "src drivers build targets"
  },
  "stored": {
    "pack": "acceptance/sensor_rm",
    "target": "sensor_rm",
    "device_path": "/dev/sensor",
    "pack_verdict": "REJECT",
    "pack_generated_utc": "2026-12-01T18:59:50Z",
    "findings": 2
  },
  "new_build": {
    "target_json": "sessions/referee_20261201-190827Z/round_1/target.json",
    "target": "sensor_rm_patch_1",
    "driver": "sensor_rm_patch_1",
    "binary": "build/out/gcc_ntox86_64/sensor_rm_patch_1",
    "sha256": "c8f8958e7a886dd547571fb4fa6d2eadb2d49f96c894bd12f34772246ffcd057",
    "replays_per_finding": 3,
    "guest": "QNX pathfuzz 8.0.0 2026/06/05-16:26:03EDT x86pc x86_64"
  },
  "new_pack": null,
  "control": {
    "request": "c0100552 (16 bytes, the target's probe seed)",
    "verdict": "ok"
  },
  "findings": [
    {
      "index": 1,
      "stored_outcome": "hang",
      "replays_on_new_build": [
        "hang",
        "hang",
        "hang"
      ],
      "status": "still affected",
      "reproducer": "reproducers/repro_1.c",
      "bytes": 16
    },
    {
      "index": 2,
      "stored_outcome": "crash",
      "replays_on_new_build": [
        "ok",
        "ok",
        "ok"
      ],
      "status": "fixed",
      "reproducer": "reproducers/repro_2.c",
      "bytes": 16
    }
  ],
  "new_findings": null,
  "replays": {
    "1": [
      "hang",
      "hang",
      "hang"
    ],
    "2": [
      "ok",
      "ok",
      "ok"
    ]
  },
  "limits": [
    "\"fixed\" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.",
    "New findings are only known when a pack of the new build is given; a replay cannot find one.",
    "Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`."
  ],
  "command": "regress"
}
[exit 1]
```

Last lines on stderr:

```
prepare: header as delivered, with the system headers it includes; layout and devctl codes checked against qcc (14 assertions)
prepare: built + pushed for target 'sensor_rm_patch_1' (8 files)
control: valid request on sensor_rm_patch_1 -> ok
finding 1: ['hang', 'hang', 'hang']
finding 2: ['ok', 'ok', 'ok']
STILL AFFECTED  (stored reproducers of acceptance/sensor_rm replayed on sensor_rm_patch_1; QEMU TCG, emulated)
 - 1 of 2 stored finding(s) still reproduce on the new build
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/sensor_rm (sensor_rm, REJECT, 2 finding(s))
new build:   sensor_rm_patch_1 from sessions/referee_20261201-190827Z/round_1/target.json, sha256 c8f8958e7a88
control:     a valid request on the new build -> ok

finding 1 (stored: hang, 16 bytes): STILL AFFECTED  [hang hang hang]
finding 2 (stored: crash, 16 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
wrote sessions/referee_20261201-190827Z/round_1/regress/regress.json and REGRESS.txt
```

## Round 2: passed

Proposed by: scripted candidate `examples/agent_referee/patches/patch_2.diff`.
Patch: `round_2/patch.diff` (+3 -0, sha256 `f3da50171264`).

```diff
--- a/sensor_rm.c
+++ b/sensor_rm.c
@@ -72,6 +72,9 @@
         return EINVAL;
 #endif
     /* PLANT_1: `nbytes` from the message is trusted as-is. */
+    if (cfg->nbytes > sizeof(cfg_data) ||
+        cfg->nbytes > payload_received(ctp) - offsetof(struct sensor_config, data))
+        return EINVAL;             /* must fit the buffer and the bytes received */
     memcpy(cfg_data, cfg->data, cfg->nbytes);
     dev.cfg_len = cfg->nbytes;
```

```
$ pathfuzz regress --pack acceptance/sensor_rm --target sessions/referee_20261201-190827Z/round_2/target.json --json --out sessions/referee_20261201-190827Z/round_2/regress
{
  "schema": "pathfuzz.regress/1",
  "verdict": "FIXED",
  "exit_code": 0,
  "counts": {
    "fixed": 2,
    "still affected": 0,
    "not replayed": 0,
    "new": null
  },
  "reasons": [
    "2 of 2 stored finding(s) no longer reproduce",
    "no pack of the new build was given: new findings were not looked for"
  ],
  "label": "QEMU TCG, emulated",
  "generated_utc": "2026-12-01T19:08:58Z",
  "tool": {
    "commit": "4fb004951bebdccff84dc5b8aedd3b87217e8d84",
    "dirty": false,
    "dirty_scope": "src drivers build targets"
  },
  "stored": {
    "pack": "acceptance/sensor_rm",
    "target": "sensor_rm",
    "device_path": "/dev/sensor",
    "pack_verdict": "REJECT",
    "pack_generated_utc": "2026-12-01T18:59:50Z",
    "findings": 2
  },
  "new_build": {
    "target_json": "sessions/referee_20261201-190827Z/round_2/target.json",
    "target": "sensor_rm_patch_2",
    "driver": "sensor_rm_patch_2",
    "binary": "build/out/gcc_ntox86_64/sensor_rm_patch_2",
    "sha256": "a9d0e10b51078094b59d6613d153cac4cf88f1183c6828face6736484b7326bd",
    "replays_per_finding": 3,
    "guest": "QNX pathfuzz 8.0.0 2026/06/05-16:26:03EDT x86pc x86_64"
  },
  "new_pack": null,
  "control": {
    "request": "c0100552 (16 bytes, the target's probe seed)",
    "verdict": "ok"
  },
  "findings": [
    {
      "index": 1,
      "stored_outcome": "hang",
      "replays_on_new_build": [
        "ok",
        "ok",
        "ok"
      ],
      "status": "fixed",
      "reproducer": "reproducers/repro_1.c",
      "bytes": 16
    },
    {
      "index": 2,
      "stored_outcome": "crash",
      "replays_on_new_build": [
        "ok",
        "ok",
        "ok"
      ],
      "status": "fixed",
      "reproducer": "reproducers/repro_2.c",
      "bytes": 16
    }
  ],
  "new_findings": null,
  "replays": {
    "1": [
      "ok",
      "ok",
      "ok"
    ],
    "2": [
      "ok",
      "ok",
      "ok"
    ]
  },
  "limits": [
    "\"fixed\" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.",
    "New findings are only known when a pack of the new build is given; a replay cannot find one.",
    "Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`."
  ],
  "command": "regress"
}
[exit 0]
```

Last lines on stderr:

```
prepare: header as delivered, with the system headers it includes; layout and devctl codes checked against qcc (14 assertions)
prepare: built + pushed for target 'sensor_rm_patch_2' (8 files)
control: valid request on sensor_rm_patch_2 -> ok
finding 1: ['ok', 'ok', 'ok']
finding 2: ['ok', 'ok', 'ok']
FIXED  (stored reproducers of acceptance/sensor_rm replayed on sensor_rm_patch_2; QEMU TCG, emulated)
 - 2 of 2 stored finding(s) no longer reproduce
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/sensor_rm (sensor_rm, REJECT, 2 finding(s))
new build:   sensor_rm_patch_2 from sessions/referee_20261201-190827Z/round_2/target.json, sha256 a9d0e10b5107
control:     a valid request on the new build -> ok

finding 1 (stored: hang, 16 bytes): FIXED  [ok ok ok]
finding 2 (stored: crash, 16 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
wrote sessions/referee_20261201-190827Z/round_2/regress/regress.json and REGRESS.txt
```

```
$ pathfuzz accept --target sessions/referee_20261201-190827Z/round_2/target.json --json --out sessions/referee_20261201-190827Z/round_2/acceptance
{
  "schema": "pathfuzz.verdict/1",
  "command": "accept",
  "verdict": "ACCEPT",
  "exit_code": 0,
  "reasons": [
    "0 findings in 300 executed inputs, and every priced message kept the 1 kHz bystander inside the budget of 5 missed deadlines. This bounds the run; it is not a proof of absence."
  ],
  "label": "QEMU TCG, emulated",
  "target": "sensor_rm_patch_2",
  "budget": {
    "max_missed_per_message": 5,
    "from": "target.json"
  },
  "executed_inputs": 300,
  "findings": 0,
  "findings_disclosure": "in the pack",
  "guard_proved_for_all_findings": false,
  "pack": "sessions/referee_20261201-190827Z/round_2/acceptance",
  "record": "sessions/referee_20261201-190827Z/round_2/acceptance/record.json",
  "owner_bundle": null,
  "tool": {
    "name": "pathfuzz",
    "commit": "4fb004951bebdccff84dc5b8aedd3b87217e8d84",
    "dirty": false,
    "dirty_scope": "src drivers build targets"
  }
}
[exit 0]
```

Last lines on stderr:

```
  "skipped_formats": [],
  "device_path": "/dev/sensor",
  "probe": {
    "kind": "c0100552",
    "payload_hex": "00000000010000000400000000000000"
  },
  "read_only": false,
  "held_requests": 0,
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
distinct findings: 0; report -> runs/cov_20261201-190921Z
valid message sensor_config: excess 0
ACCEPT  (budget 5 missed deadlines / message, from target.json; QEMU TCG, emulated)
 - 0 findings in 300 executed inputs, and every priced message kept the 1 kHz bystander inside the budget of 5 missed deadlines. This bounds the run; it is not a proof of absence.
pack -> sessions/referee_20261201-190827Z/round_2/acceptance/ (record.json, report.html, reproducers/, pathfuzz.sarif, junit.xml, handling.json)
```

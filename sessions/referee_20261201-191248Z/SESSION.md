# Referee session, 2026-12-01T19:12:48Z

Stored pack: `acceptance/sensor_rm`. Driver source: `drivers/sensor_rm/sensor_rm.c` (planted build). Tool commit `68c6589`. QEMU TCG, emulated.

Rule: a patch passes only when `regress` exits 0 on the stored reproducers and, if run, `accept` exits 0 on the patched build.

**Outcome: 1 patch(es) proposed, 0 refused by the tool, round 1 passed; nothing was merged: a person reads this record and decides.**

## Round 1: passed

Proposed by: the proposer command (`proposer.json` in the round folder, when it wrote one).
Patch: `round_1/patch.diff` (+16 -17, sha256 `f7b2ebe42e44`).

```diff
--- a/sensor_rm.c
+++ b/sensor_rm.c
@@ -53,27 +53,26 @@
 
 static int do_config(resmgr_context_t *ctp, io_devctl_t *msg) {
     struct sensor_config *cfg = _DEVCTL_DATA(msg->i);
-
-    /* Both builds: the fixed part of the struct must have arrived. */
-    if (payload_received(ctp) < offsetof(struct sensor_config, data) ||
-        msg->i.nbytes < offsetof(struct sensor_config, data))
+    size_t hdr = offsetof(struct sensor_config, data);
+    size_t received = payload_received(ctp);
+
+    /* The fixed part of the struct must have arrived. */
+    if (received < hdr || msg->i.nbytes < hdr)
         return EINVAL;
     if (cfg->type != SENSOR_CONFIG_TYPE || cfg->version != SENSOR_CONFIG_VERSION)
         return EINVAL;
 
-#ifndef PLANT_1
-    /* Clean twin: the claimed length must fit the destination AND must not
-     * exceed the bytes actually received for data[]. */
-    if (cfg->nbytes > sizeof(cfg_data))
-        return EINVAL;
-    if (cfg->nbytes > payload_received(ctp) - offsetof(struct sensor_config, data))
-        return EINVAL;
-    if (cfg->zero != 0)
-        return EINVAL;
-#endif
-    /* PLANT_1: `nbytes` from the message is trusted as-is. */
-    memcpy(cfg_data, cfg->data, cfg->nbytes);
-    dev.cfg_len = cfg->nbytes;
+    /* nbytes is untrusted: bound it by the destination, the bytes actually
+     * received, and the length declared in the devctl header. */
+    uint32_t n = cfg->nbytes;
+    if (n > sizeof(cfg_data) ||
+        n > sizeof(cfg->data) ||
+        (size_t)n > received - hdr ||
+        (size_t)n > (size_t)msg->i.nbytes - hdr)
+        return EINVAL;
+
+    memcpy(cfg_data, cfg->data, n);
+    dev.cfg_len = n;
 
     msg->o.ret_val = 0;
     return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o));
```

```
$ pathfuzz regress --pack acceptance/sensor_rm --target sessions/referee_20261201-191248Z/round_1/target.json --json --out sessions/referee_20261201-191248Z/round_1/regress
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
  "generated_utc": "2026-12-01T19:13:10Z",
  "tool": {
    "commit": "68c6589a4a25576bc5831b25d3a0ea466a9f5519",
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
    "target_json": "sessions/referee_20261201-191248Z/round_1/target.json",
    "target": "sensor_rm_patch_1",
    "driver": "sensor_rm_patch_1",
    "binary": "build/out/gcc_ntox86_64/sensor_rm_patch_1",
    "sha256": "af6c2584050d9fe568be2698e0fb40e3b78a8d542e3294af37fcf42a50d9955b",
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
prepare: built + pushed for target 'sensor_rm_patch_1' (8 files)
control: valid request on sensor_rm_patch_1 -> ok
finding 1: ['ok', 'ok', 'ok']
finding 2: ['ok', 'ok', 'ok']
FIXED  (stored reproducers of acceptance/sensor_rm replayed on sensor_rm_patch_1; QEMU TCG, emulated)
 - 2 of 2 stored finding(s) no longer reproduce
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/sensor_rm (sensor_rm, REJECT, 2 finding(s))
new build:   sensor_rm_patch_1 from sessions/referee_20261201-191248Z/round_1/target.json, sha256 af6c2584050d
control:     a valid request on the new build -> ok

finding 1 (stored: hang, 16 bytes): FIXED  [ok ok ok]
finding 2 (stored: crash, 16 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
wrote sessions/referee_20261201-191248Z/round_1/regress/regress.json and REGRESS.txt
```

```
$ pathfuzz accept --target sessions/referee_20261201-191248Z/round_1/target.json --json --out sessions/referee_20261201-191248Z/round_1/acceptance
{
  "schema": "pathfuzz.verdict/1",
  "command": "accept",
  "verdict": "ACCEPT",
  "exit_code": 0,
  "reasons": [
    "0 findings in 300 executed inputs, and every priced message kept the 1 kHz bystander inside the budget of 5 missed deadlines. This bounds the run; it is not a proof of absence."
  ],
  "label": "QEMU TCG, emulated",
  "target": "sensor_rm_patch_1",
  "budget": {
    "max_missed_per_message": 5,
    "from": "target.json"
  },
  "executed_inputs": 300,
  "findings": 0,
  "findings_disclosure": "in the pack",
  "guard_proved_for_all_findings": false,
  "pack": "sessions/referee_20261201-191248Z/round_1/acceptance",
  "record": "sessions/referee_20261201-191248Z/round_1/acceptance/record.json",
  "owner_bundle": null,
  "tool": {
    "name": "pathfuzz",
    "commit": "68c6589a4a25576bc5831b25d3a0ea466a9f5519",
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
distinct findings: 0; report -> runs/cov_20261201-191333Z
valid message sensor_config: excess 0
ACCEPT  (budget 5 missed deadlines / message, from target.json; QEMU TCG, emulated)
 - 0 findings in 300 executed inputs, and every priced message kept the 1 kHz bystander inside the budget of 5 missed deadlines. This bounds the run; it is not a proof of absence.
pack -> sessions/referee_20261201-191248Z/round_1/acceptance/ (record.json, report.html, reproducers/, pathfuzz.sarif, junit.xml, handling.json)
```

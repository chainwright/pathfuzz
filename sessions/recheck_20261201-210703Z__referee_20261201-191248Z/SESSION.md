# Referee session, 2026-12-01T21:07:03Z

Stored pack: `acceptance/sensor_rm`. Driver source: `drivers/sensor_rm/sensor_rm.c` (planted build). Tool commit `3ec4571`. QEMU TCG, emulated.

Re-check of `sessions/referee_20261201-191248Z` (tool then: `68c6589`; outcome then: 1 patch(es) proposed, 0 refused by the tool, round 1 passed; nothing was merged: a person reads this record and decides). No patch was proposed here. The patched source stored in each round of the earlier session was built and judged again by the tool at the commit above. The earlier session is unchanged and stays as the record of what the tool said then.

Rule: a patch passes only when `regress` exits 0 (the stored reproducers no longer reproduce and every declared contract is held) and, if run, `accept` exits 0 on the patched build (no finding, contracts held, inside the deadline budget).

**Outcome: 1 stored patch(es) of an earlier session judged again by the tool as it is now: 1 refused (1 by contract), 0 passed; nothing was merged: a person reads this record and decides.**

## Round 1: refused by contract

Proposed by: nobody: this is the patch of `sessions/referee_20261201-191248Z/round_1` (proposed then by: a language model, not named; the tool's decision then: passed).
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
$ pathfuzz regress --pack acceptance/sensor_rm --target sessions/recheck_20261201-210703Z__referee_20261201-191248Z/round_1/target.json --json --out sessions/recheck_20261201-210703Z__referee_20261201-191248Z/round_1/regress
{
  "schema": "pathfuzz.regress/1",
  "verdict": "CONTRACT BROKEN",
  "exit_code": 1,
  "counts": {
    "fixed": 2,
    "still affected": 0,
    "not replayed": 0,
    "new": null
  },
  "reasons": [
    "2 of 2 stored finding(s) no longer reproduce, but the build does not hold its declared contracts",
    "refused: contract `sensor_config.zero must be 0 (reserved)` is not enforced by this build: 2 of 2 message(s) that break it were accepted",
    "no pack of the new build was given: new findings were not looked for"
  ],
  "refusal": [
    "contract"
  ],
  "contracts": {
    "probed": 3,
    "held": [
      "sensor_config.nbytes <= 64 (sizeof data[])",
      "sensor_read.reserved must be 0 (reserved)"
    ],
    "dropped": [
      "sensor_config.zero must be 0 (reserved)"
    ],
    "valid_refused": []
  },
  "contract_probe": {
    "driver": "sensor_rm_patch_1",
    "rule": "a declared contract is held when every message that breaks it (and nothing else) gets an error reply and the driver keeps serving; it is dropped when one is accepted or makes the driver exit or stop serving; the valid message of the format must still be accepted",
    "contracts": [
      {
        "contract": {
          "kind": "reserved",
          "format": "sensor_config",
          "field": "zero"
        },
        "name": "sensor_config.zero must be 0 (reserved)",
        "probes": [
          {
            "what": "zero = 1",
            "devctl": "0x80500551",
            "bytes": 80,
            "hex": "4353010000000000040000000100000001020304000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
            "verdict": "ok",
            "send_result": "ok",
            "send_errno": 0,
            "status": "accepted"
          },
          {
            "what": "zero = 4294967295",
            "devctl": "0x80500551",
            "bytes": 80,
            "hex": "435301000000000004000000ffffffff01020304000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
            "verdict": "ok",
            "send_result": "ok",
            "send_errno": 0,
            "status": "accepted"
          }
        ],
        "status": "dropped"
      },
      {
        "contract": {
          "kind": "max",
          "format": "sensor_config",
          "field": "nbytes",
          "limit": 64,
          "limit_name": "sizeof data[]"
        },
        "name": "sensor_config.nbytes <= 64 (sizeof data[])",
        "probes": [
          {
            "what": "nbytes = 65 (one over the limit)",
            "devctl": "0x80500551",
            "bytes": 81,
            "hex": "435301000000000041000000000000000102030400000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "nbytes = 4294967295 (largest value of the field)",
            "devctl": "0x80500551",
            "bytes": 80,
            "hex": "4353010000000000ffffffff0000000001020304000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          }
        ],
        "status": "held"
      },
      {
        "contract": {
          "kind": "reserved",
          "format": "sensor_read",
          "field": "reserved"
        },
        "name": "sensor_read.reserved must be 0 (reserved)",
        "probes": [
          {
            "what": "reserved = 1",
            "devctl": "0xc0100552",
            "bytes": 16,
            "hex": "00000000010000000400000001000000",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "reserved = 4294967295",
            "devctl": "0xc0100552",
            "bytes": 16,
            "hex": "000000000100000004000000ffffffff",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          }
        ],
        "status": "held"
      }
    ],
    "controls": [
      {
        "format": "sensor_config",
        "devctl": "0x80500551",
        "bytes": 80,
        "hex": "4353010000000000040000000000000001020304000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
        "verdict": "ok",
        "send_result": "ok",
        "send_errno": 0,
        "status": "accepted"
      },
      {
        "format": "sensor_read",
        "devctl": "0xc0100552",
        "bytes": 16,
        "hex": "00000000010000000400000000000000",
        "verdict": "ok",
        "send_result": "ok",
        "send_errno": 0,
        "status": "accepted"
      }
    ]
  },
  "label": "QEMU TCG, emulated",
  "generated_utc": "2026-12-01T21:07:24Z",
  "tool": {
    "commit": "3ec4571ae13b86f5f2a0c96dbe8e3f19285f988b",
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
    "target_json": "sessions/recheck_20261201-210703Z__referee_20261201-191248Z/round_1/target.json",
    "target": "sensor_rm_patch_1",
    "driver": "sensor_rm_patch_1",
    "binary": "build/out/gcc_ntox86_64/sensor_rm_patch_1",
    "sha256": "ee7b01b414438a3d7a261f6c6faf84300e48f9a635a0df803bf707c5ac805cec",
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
    "Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.",
    "A contract probe is a handful of messages per declared contract. A held contract means those messages were turned down, not that the check is right for every value; a contract nobody declared is not probed."
  ],
  "command": "regress"
}
[exit 1]
```

Last lines on stderr:

```
contract sensor_read.reserved must be 0 (reserved): held [('reserved = 1', 'rejected'), ('reserved = 4294967295', 'rejected')]
CONTRACT BROKEN  (stored reproducers of acceptance/sensor_rm replayed on sensor_rm_patch_1; QEMU TCG, emulated)
 - 2 of 2 stored finding(s) no longer reproduce, but the build does not hold its declared contracts
 - refused: contract `sensor_config.zero must be 0 (reserved)` is not enforced by this build: 2 of 2 message(s) that break it were accepted
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/sensor_rm (sensor_rm, REJECT, 2 finding(s))
new build:   sensor_rm_patch_1 from sessions/recheck_20261201-210703Z__referee_20261201-191248Z/round_1/target.json, sha256 ee7b01b41443
control:     a valid request on the new build -> ok

finding 1 (stored: hang, 16 bytes): FIXED  [ok ok ok]
finding 2 (stored: crash, 16 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)
contract probe on sensor_rm_patch_1: 3 declared contract(s)
contract sensor_config.zero must be 0 (reserved): DROPPED  [zero = 1 -> accepted, zero = 4294967295 -> accepted]
contract sensor_config.nbytes <= 64 (sizeof data[]): HELD  [nbytes = 65 (one over the limit) -> rejected, nbytes = 4294967295 (largest value of the field) -> rejected]
contract sensor_read.reserved must be 0 (reserved): HELD  [reserved = 1 -> rejected, reserved = 4294967295 -> rejected]
control: the valid sensor_config message -> accepted
control: the valid sensor_read message -> accepted

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
limit: A contract probe is a handful of messages per declared contract. A held contract means those messages were turned down, not that the check is right for every value; a contract nobody declared is not probed.
wrote sessions/recheck_20261201-210703Z__referee_20261201-191248Z/round_1/regress/regress.json and REGRESS.txt
```

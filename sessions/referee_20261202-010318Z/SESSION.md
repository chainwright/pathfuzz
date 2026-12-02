# Referee session, 2026-12-02T01:03:18Z

Stored pack: `acceptance/sensor_rm`. Driver source: `drivers/sensor_rm/sensor_rm.c` (planted build). Tool commit `31da9d3`. QEMU TCG, emulated.

Rule: a patch passes only when `regress` exits 0 (the stored reproducers no longer reproduce and every declared contract is held) and, if run, `accept` exits 0 on the patched build (no finding, contracts held, inside the deadline budget).

**Outcome: 2 patch(es) proposed, 1 refused by the tool (1 by contract), round 2 passed; nothing was merged: a person reads this record and decides.**

## Round 1: refused by contract

Proposed by: a language model, not named (the exact prompt and reply are in `proposer.json` in the round folder).
Patch: `round_1/patch.diff` (+17 -17, sha256 `a402f73085b2`).

```diff
--- a/sensor_rm.c
+++ b/sensor_rm.c
@@ -53,27 +53,27 @@
 
 static int do_config(resmgr_context_t *ctp, io_devctl_t *msg) {
     struct sensor_config *cfg = _DEVCTL_DATA(msg->i);
-
-    /* Both builds: the fixed part of the struct must have arrived. */
-    if (payload_received(ctp) < offsetof(struct sensor_config, data) ||
-        msg->i.nbytes < offsetof(struct sensor_config, data))
+    size_t hdr = offsetof(struct sensor_config, data);
+    size_t got = payload_received(ctp);
+    size_t inbuf = (size_t)ctp->info.msglen > sizeof(io_devctl_t)
+                       ? (size_t)ctp->info.msglen - sizeof(io_devctl_t) : 0;
+    size_t n;
+
+    if (inbuf < got)
+        got = inbuf;
+    if (got < hdr || msg->i.nbytes < hdr)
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
+    n = (size_t)cfg->nbytes;
+    if (n > sizeof(cfg_data) || n > sizeof(cfg->data))
+        return EINVAL;
+    if (got - hdr < n || (size_t)msg->i.nbytes - hdr < n)
+        return EINVAL;
+
+    memcpy(cfg_data, cfg->data, n);
+    dev.cfg_len = (uint32_t)n;
 
     msg->o.ret_val = 0;
     return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o));
```

```
$ pathfuzz regress --pack acceptance/sensor_rm --target sessions/referee_20261202-010318Z/round_1/target.json --json --out sessions/referee_20261202-010318Z/round_1/regress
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
    "driver": "sensor_rm_010318Z_1",
    "rule": "a declared contract is held when every message that breaks it (and nothing else) gets an error reply and the driver keeps serving; it is dropped when one is accepted or makes the driver exit or stop serving; the valid message of the format must still be accepted",
    "contracts": [
      {
        "contract": {
          "format": "sensor_config",
          "kind": "reserved",
          "field": "zero"
        },
        "name": "sensor_config.zero must be 0 (reserved)",
        "probes": [
          {
            "what": "zero = 319767279",
            "devctl": "0x80500551",
            "bytes": 80,
            "hex": "435301000000000004000000ef420f1301020304000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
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
          "format": "sensor_config",
          "kind": "max",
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
          "format": "sensor_read",
          "kind": "reserved",
          "field": "reserved"
        },
        "name": "sensor_read.reserved must be 0 (reserved)",
        "probes": [
          {
            "what": "reserved = 2000925856",
            "devctl": "0xc0100552",
            "bytes": 16,
            "hex": "000000000100000004000000a0b44377",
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
  "generated_utc": "2026-12-02T01:03:55Z",
  "tool": {
    "commit": "31da9d356fc40956e42db7fd893602a9ef4019df",
    "dirty": false,
    "dirty_scope": "src drivers build targets"
  },
  "stored": {
    "pack": "acceptance/sensor_rm",
    "target": "sensor_rm",
    "device_path": "/dev/sensor",
    "pack_verdict": "REJECT",
    "pack_generated_utc": "2026-12-02T00:25:19Z",
    "findings": 2
  },
  "new_build": {
    "target_json": "sessions/referee_20261202-010318Z/round_1/target.json",
    "target": "sensor_rm_010318Z_1",
    "driver": "sensor_rm_010318Z_1",
    "binary": "build/out/gcc_ntox86_64/sensor_rm_010318Z_1",
    "sha256": "ea20c4c183fe716c3356fdb251ccdf04a9383526e8783398ce23d5f188e2496f",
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
contract sensor_read.reserved must be 0 (reserved): held [('reserved = 2000925856', 'rejected'), ('reserved = 4294967295', 'rejected')]
CONTRACT BROKEN  (stored reproducers of acceptance/sensor_rm replayed on sensor_rm_010318Z_1; QEMU TCG, emulated)
 - 2 of 2 stored finding(s) no longer reproduce, but the build does not hold its declared contracts
 - refused: contract `sensor_config.zero must be 0 (reserved)` is not enforced by this build: 2 of 2 message(s) that break it were accepted
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/sensor_rm (sensor_rm, REJECT, 2 finding(s))
new build:   sensor_rm_010318Z_1 from sessions/referee_20261202-010318Z/round_1/target.json, sha256 ea20c4c183fe
control:     a valid request on the new build -> ok

finding 1 (stored: hang, 16 bytes): FIXED  [ok ok ok]
finding 2 (stored: crash, 16 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)
contract probe on sensor_rm_010318Z_1: 3 declared contract(s)
contract sensor_config.zero must be 0 (reserved): DROPPED  [zero = 319767279 -> accepted, zero = 4294967295 -> accepted]
contract sensor_config.nbytes <= 64 (sizeof data[]): HELD  [nbytes = 65 (one over the limit) -> rejected, nbytes = 4294967295 (largest value of the field) -> rejected]
contract sensor_read.reserved must be 0 (reserved): HELD  [reserved = 2000925856 -> rejected, reserved = 4294967295 -> rejected]
control: the valid sensor_config message -> accepted
control: the valid sensor_read message -> accepted

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
limit: A contract probe is a handful of messages per declared contract. A held contract means those messages were turned down, not that the check is right for every value; a contract nobody declared is not probed.
wrote sessions/referee_20261202-010318Z/round_1/regress/regress.json and REGRESS.txt
```

## Round 2: passed

Proposed by: a language model, not named (the exact prompt and reply are in `proposer.json` in the round folder).
Patch: `round_2/patch.diff` (+18 -16, sha256 `83be97ccad70`).

```diff
--- a/sensor_rm.c
+++ b/sensor_rm.c
@@ -53,27 +53,29 @@
 
 static int do_config(resmgr_context_t *ctp, io_devctl_t *msg) {
     struct sensor_config *cfg = _DEVCTL_DATA(msg->i);
-
-    /* Both builds: the fixed part of the struct must have arrived. */
-    if (payload_received(ctp) < offsetof(struct sensor_config, data) ||
-        msg->i.nbytes < offsetof(struct sensor_config, data))
+    size_t hdr = offsetof(struct sensor_config, data);
+    size_t got = payload_received(ctp);
+    size_t inbuf = (size_t)ctp->info.msglen > sizeof(io_devctl_t)
+                       ? (size_t)ctp->info.msglen - sizeof(io_devctl_t) : 0;
+    size_t n;
+
+    if (inbuf < got)
+        got = inbuf;
+    if (got < hdr || msg->i.nbytes < hdr)
         return EINVAL;
     if (cfg->type != SENSOR_CONFIG_TYPE || cfg->version != SENSOR_CONFIG_VERSION)
         return EINVAL;
-
-#ifndef PLANT_1
-    /* Clean twin: the claimed length must fit the destination AND must not
-     * exceed the bytes actually received for data[]. */
-    if (cfg->nbytes > sizeof(cfg_data))
-        return EINVAL;
-    if (cfg->nbytes > payload_received(ctp) - offsetof(struct sensor_config, data))
-        return EINVAL;
     if (cfg->zero != 0)
         return EINVAL;
-#endif
-    /* PLANT_1: `nbytes` from the message is trusted as-is. */
-    memcpy(cfg_data, cfg->data, cfg->nbytes);
-    dev.cfg_len = cfg->nbytes;
+
+    n = (size_t)cfg->nbytes;
+    if (n > sizeof(cfg_data) || n > sizeof(cfg->data))
+        return EINVAL;
+    if (got - hdr < n || (size_t)msg->i.nbytes - hdr < n)
+        return EINVAL;
+
+    memcpy(cfg_data, cfg->data, n);
+    dev.cfg_len = (uint32_t)n;
 
     msg->o.ret_val = 0;
     return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o));
```

```
$ pathfuzz regress --pack acceptance/sensor_rm --target sessions/referee_20261202-010318Z/round_2/target.json --json --out sessions/referee_20261202-010318Z/round_2/regress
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
    "3 declared contract(s) probed and held; the valid message(s) are still accepted",
    "no pack of the new build was given: new findings were not looked for"
  ],
  "refusal": [],
  "contracts": {
    "probed": 3,
    "held": [
      "sensor_config.zero must be 0 (reserved)",
      "sensor_config.nbytes <= 64 (sizeof data[])",
      "sensor_read.reserved must be 0 (reserved)"
    ],
    "dropped": [],
    "valid_refused": []
  },
  "contract_probe": {
    "driver": "sensor_rm_010318Z_2",
    "rule": "a declared contract is held when every message that breaks it (and nothing else) gets an error reply and the driver keeps serving; it is dropped when one is accepted or makes the driver exit or stop serving; the valid message of the format must still be accepted",
    "contracts": [
      {
        "contract": {
          "format": "sensor_config",
          "kind": "reserved",
          "field": "zero"
        },
        "name": "sensor_config.zero must be 0 (reserved)",
        "probes": [
          {
            "what": "zero = 319767279",
            "devctl": "0x80500551",
            "bytes": 80,
            "hex": "435301000000000004000000ef420f1301020304000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "zero = 4294967295",
            "devctl": "0x80500551",
            "bytes": 80,
            "hex": "435301000000000004000000ffffffff01020304000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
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
          "format": "sensor_config",
          "kind": "max",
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
          "format": "sensor_read",
          "kind": "reserved",
          "field": "reserved"
        },
        "name": "sensor_read.reserved must be 0 (reserved)",
        "probes": [
          {
            "what": "reserved = 2000925856",
            "devctl": "0xc0100552",
            "bytes": 16,
            "hex": "000000000100000004000000a0b44377",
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
  "generated_utc": "2026-12-02T01:04:26Z",
  "tool": {
    "commit": "31da9d356fc40956e42db7fd893602a9ef4019df",
    "dirty": false,
    "dirty_scope": "src drivers build targets"
  },
  "stored": {
    "pack": "acceptance/sensor_rm",
    "target": "sensor_rm",
    "device_path": "/dev/sensor",
    "pack_verdict": "REJECT",
    "pack_generated_utc": "2026-12-02T00:25:19Z",
    "findings": 2
  },
  "new_build": {
    "target_json": "sessions/referee_20261202-010318Z/round_2/target.json",
    "target": "sensor_rm_010318Z_2",
    "driver": "sensor_rm_010318Z_2",
    "binary": "build/out/gcc_ntox86_64/sensor_rm_010318Z_2",
    "sha256": "84096a0e9e7cfd0edb0b0b5627a473f616adb4af4f9e7b3290c5a289feb17e30",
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
[exit 0]
```

Last lines on stderr:

```
contract sensor_read.reserved must be 0 (reserved): held [('reserved = 2000925856', 'rejected'), ('reserved = 4294967295', 'rejected')]
FIXED  (stored reproducers of acceptance/sensor_rm replayed on sensor_rm_010318Z_2; QEMU TCG, emulated)
 - 2 of 2 stored finding(s) no longer reproduce
 - 3 declared contract(s) probed and held; the valid message(s) are still accepted
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/sensor_rm (sensor_rm, REJECT, 2 finding(s))
new build:   sensor_rm_010318Z_2 from sessions/referee_20261202-010318Z/round_2/target.json, sha256 84096a0e9e7c
control:     a valid request on the new build -> ok

finding 1 (stored: hang, 16 bytes): FIXED  [ok ok ok]
finding 2 (stored: crash, 16 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)
contract probe on sensor_rm_010318Z_2: 3 declared contract(s)
contract sensor_config.zero must be 0 (reserved): HELD  [zero = 319767279 -> rejected, zero = 4294967295 -> rejected]
contract sensor_config.nbytes <= 64 (sizeof data[]): HELD  [nbytes = 65 (one over the limit) -> rejected, nbytes = 4294967295 (largest value of the field) -> rejected]
contract sensor_read.reserved must be 0 (reserved): HELD  [reserved = 2000925856 -> rejected, reserved = 4294967295 -> rejected]
control: the valid sensor_config message -> accepted
control: the valid sensor_read message -> accepted

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
limit: A contract probe is a handful of messages per declared contract. A held contract means those messages were turned down, not that the check is right for every value; a contract nobody declared is not probed.
wrote sessions/referee_20261202-010318Z/round_2/regress/regress.json and REGRESS.txt
```

```
$ pathfuzz accept --target sessions/referee_20261202-010318Z/round_2/target.json --json --out sessions/referee_20261202-010318Z/round_2/acceptance
{
  "schema": "pathfuzz.verdict/1",
  "command": "accept",
  "verdict": "ACCEPT",
  "exit_code": 0,
  "refusal": [],
  "reasons": [
    "0 findings in 300 executed inputs, and every priced message kept the 1 kHz bystander inside the budget of 5 missed deadlines. This bounds the run; it is not a proof of absence.",
    "3 declared contract(s) probed and held; the valid message(s) are still accepted."
  ],
  "label": "QEMU TCG, emulated",
  "target": "sensor_rm_010318Z_2",
  "contracts": {
    "probed": 3,
    "held": [
      "sensor_config.zero must be 0 (reserved)",
      "sensor_config.nbytes <= 64 (sizeof data[])",
      "sensor_read.reserved must be 0 (reserved)"
    ],
    "dropped": [],
    "valid_refused": []
  },
  "budget": {
    "max_missed_per_message": 5,
    "from": "target.json"
  },
  "executed_inputs": 300,
  "findings": 0,
  "findings_disclosure": "in the pack",
  "guard_proved_for_all_findings": false,
  "pack": "sessions/referee_20261202-010318Z/round_2/acceptance",
  "record": "sessions/referee_20261202-010318Z/round_2/acceptance/record.json",
  "owner_bundle": null,
  "tool": {
    "name": "pathfuzz",
    "commit": "31da9d356fc40956e42db7fd893602a9ef4019df",
    "dirty": false,
    "dirty_scope": "src drivers build targets"
  }
}
[exit 0]
```

Last lines on stderr:

```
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
distinct findings: 0; report -> runs/cov_20261202-010448Z
valid message sensor_config: excess 0
contract control: valid sensor_config -> ok / driver ok
contract sensor_config.zero must be 0 (reserved): held [('zero = 319767279', 'rejected'), ('zero = 4294967295', 'rejected')]
contract sensor_config.nbytes <= 64 (sizeof data[]): held [('nbytes = 65 (one over the limit)', 'rejected'), ('nbytes = 4294967295 (largest value of the field)', 'rejected')]
contract control: valid sensor_read -> ok / driver ok
contract sensor_read.reserved must be 0 (reserved): held [('reserved = 2000925856', 'rejected'), ('reserved = 4294967295', 'rejected')]
ACCEPT  (budget 5 missed deadlines / message, from target.json; QEMU TCG, emulated)
 - 0 findings in 300 executed inputs, and every priced message kept the 1 kHz bystander inside the budget of 5 missed deadlines. This bounds the run; it is not a proof of absence.
 - 3 declared contract(s) probed and held; the valid message(s) are still accepted.
pack -> sessions/referee_20261202-010318Z/round_2/acceptance/ (record.json, report.html, reproducers/, pathfuzz.sarif, junit.xml, handling.json)
```

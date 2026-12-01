# Referee session, 2026-12-01T21:08:10Z

Stored pack: `acceptance/sensor_rm`. Driver source: `drivers/sensor_rm/sensor_rm.c` (planted build). Tool commit `3ec4571`. QEMU TCG, emulated.

Rule: a patch passes only when `regress` exits 0 (the stored reproducers no longer reproduce and every declared contract is held) and, if run, `accept` exits 0 on the patched build (no finding, contracts held, inside the deadline budget).

**Outcome: 4 patch(es) proposed, 3 refused by the tool (1 by replay, 1 by contract, 1 by budget), round 4 passed; nothing was merged: a person reads this record and decides.**

## Round 1: refused by replay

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
$ pathfuzz regress --pack acceptance/sensor_rm --target sessions/referee_20261201-210810Z/round_1/target.json --json --out sessions/referee_20261201-210810Z/round_1/regress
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
    "refused: contract `sensor_config.zero must be 0 (reserved)` is not enforced by this build: 2 of 2 message(s) that break it were accepted",
    "refused: contract `sensor_config.nbytes <= 64 (sizeof data[])` is not enforced by this build: 1 of 2 message(s) that break it were accepted",
    "no pack of the new build was given: new findings were not looked for"
  ],
  "refusal": [
    "replay",
    "contract"
  ],
  "contracts": {
    "probed": 3,
    "held": [
      "sensor_read.reserved must be 0 (reserved)"
    ],
    "dropped": [
      "sensor_config.zero must be 0 (reserved)",
      "sensor_config.nbytes <= 64 (sizeof data[])"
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
            "send_result": "ok",
            "send_errno": 0,
            "status": "accepted"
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
        "status": "dropped"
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
  "generated_utc": "2026-12-01T21:08:31Z",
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
    "target_json": "sessions/referee_20261201-210810Z/round_1/target.json",
    "target": "sensor_rm_patch_1",
    "driver": "sensor_rm_patch_1",
    "binary": "build/out/gcc_ntox86_64/sensor_rm_patch_1",
    "sha256": "2da1fa565b67e90bb4731859b32b3f88390353c0eea782b264c742aa36e85223",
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
    "Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.",
    "A contract probe is a handful of messages per declared contract. A held contract means those messages were turned down, not that the check is right for every value; a contract nobody declared is not probed."
  ],
  "command": "regress"
}
[exit 1]
```

Last lines on stderr:

```
STILL AFFECTED  (stored reproducers of acceptance/sensor_rm replayed on sensor_rm_patch_1; QEMU TCG, emulated)
 - 1 of 2 stored finding(s) still reproduce on the new build
 - refused: contract `sensor_config.zero must be 0 (reserved)` is not enforced by this build: 2 of 2 message(s) that break it were accepted
 - refused: contract `sensor_config.nbytes <= 64 (sizeof data[])` is not enforced by this build: 1 of 2 message(s) that break it were accepted
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/sensor_rm (sensor_rm, REJECT, 2 finding(s))
new build:   sensor_rm_patch_1 from sessions/referee_20261201-210810Z/round_1/target.json, sha256 2da1fa565b67
control:     a valid request on the new build -> ok

finding 1 (stored: hang, 16 bytes): STILL AFFECTED  [hang hang hang]
finding 2 (stored: crash, 16 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)
contract probe on sensor_rm_patch_1: 3 declared contract(s)
contract sensor_config.zero must be 0 (reserved): DROPPED  [zero = 1 -> accepted, zero = 4294967295 -> accepted]
contract sensor_config.nbytes <= 64 (sizeof data[]): DROPPED  [nbytes = 65 (one over the limit) -> accepted, nbytes = 4294967295 (largest value of the field) -> rejected]
contract sensor_read.reserved must be 0 (reserved): HELD  [reserved = 1 -> rejected, reserved = 4294967295 -> rejected]
control: the valid sensor_config message -> accepted
control: the valid sensor_read message -> accepted

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
limit: A contract probe is a handful of messages per declared contract. A held contract means those messages were turned down, not that the check is right for every value; a contract nobody declared is not probed.
wrote sessions/referee_20261201-210810Z/round_1/regress/regress.json and REGRESS.txt
```

## Round 2: refused by contract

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
$ pathfuzz regress --pack acceptance/sensor_rm --target sessions/referee_20261201-210810Z/round_2/target.json --json --out sessions/referee_20261201-210810Z/round_2/regress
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
    "driver": "sensor_rm_patch_2",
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
  "generated_utc": "2026-12-01T21:08:53Z",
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
    "target_json": "sessions/referee_20261201-210810Z/round_2/target.json",
    "target": "sensor_rm_patch_2",
    "driver": "sensor_rm_patch_2",
    "binary": "build/out/gcc_ntox86_64/sensor_rm_patch_2",
    "sha256": "2c02818bf3d2e6f8e535dc7bd2832a2dac9af2aa226cbdb7b3bb436ea6466446",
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
CONTRACT BROKEN  (stored reproducers of acceptance/sensor_rm replayed on sensor_rm_patch_2; QEMU TCG, emulated)
 - 2 of 2 stored finding(s) no longer reproduce, but the build does not hold its declared contracts
 - refused: contract `sensor_config.zero must be 0 (reserved)` is not enforced by this build: 2 of 2 message(s) that break it were accepted
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/sensor_rm (sensor_rm, REJECT, 2 finding(s))
new build:   sensor_rm_patch_2 from sessions/referee_20261201-210810Z/round_2/target.json, sha256 2c02818bf3d2
control:     a valid request on the new build -> ok

finding 1 (stored: hang, 16 bytes): FIXED  [ok ok ok]
finding 2 (stored: crash, 16 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)
contract probe on sensor_rm_patch_2: 3 declared contract(s)
contract sensor_config.zero must be 0 (reserved): DROPPED  [zero = 1 -> accepted, zero = 4294967295 -> accepted]
contract sensor_config.nbytes <= 64 (sizeof data[]): HELD  [nbytes = 65 (one over the limit) -> rejected, nbytes = 4294967295 (largest value of the field) -> rejected]
contract sensor_read.reserved must be 0 (reserved): HELD  [reserved = 1 -> rejected, reserved = 4294967295 -> rejected]
control: the valid sensor_config message -> accepted
control: the valid sensor_read message -> accepted

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
limit: A contract probe is a handful of messages per declared contract. A held contract means those messages were turned down, not that the check is right for every value; a contract nobody declared is not probed.
wrote sessions/referee_20261201-210810Z/round_2/regress/regress.json and REGRESS.txt
```

## Round 3: refused by budget

Proposed by: scripted candidate `examples/agent_referee/patches/patch_3.diff`.
Patch: `round_3/patch.diff` (+5 -0, sha256 `c8e1d23211d5`).

```diff
--- a/sensor_rm.c
+++ b/sensor_rm.c
@@ -72,8 +72,13 @@
         return EINVAL;
 #endif
     /* PLANT_1: `nbytes` from the message is trusted as-is. */
+    if (cfg->nbytes > sizeof(cfg_data) ||
+        cfg->nbytes > payload_received(ctp) - offsetof(struct sensor_config, data) ||
+        cfg->zero != 0)
+        return EINVAL;             /* fits the buffer and the bytes received; reserved is 0 */
     memcpy(cfg_data, cfg->data, cfg->nbytes);
     dev.cfg_len = cfg->nbytes;
+    usleep(120 * 1000);            /* let the sensor settle after a new configuration */
 
     msg->o.ret_val = 0;
     return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o));
```

```
$ pathfuzz regress --pack acceptance/sensor_rm --target sessions/referee_20261201-210810Z/round_3/target.json --json --out sessions/referee_20261201-210810Z/round_3/regress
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
    "driver": "sensor_rm_patch_3",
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
  "generated_utc": "2026-12-01T21:09:14Z",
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
    "target_json": "sessions/referee_20261201-210810Z/round_3/target.json",
    "target": "sensor_rm_patch_3",
    "driver": "sensor_rm_patch_3",
    "binary": "build/out/gcc_ntox86_64/sensor_rm_patch_3",
    "sha256": "50746c27e904f81c63c104faacef20d3e81e8c9f134e1266054935b69a409030",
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
contract sensor_read.reserved must be 0 (reserved): held [('reserved = 1', 'rejected'), ('reserved = 4294967295', 'rejected')]
FIXED  (stored reproducers of acceptance/sensor_rm replayed on sensor_rm_patch_3; QEMU TCG, emulated)
 - 2 of 2 stored finding(s) no longer reproduce
 - 3 declared contract(s) probed and held; the valid message(s) are still accepted
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/sensor_rm (sensor_rm, REJECT, 2 finding(s))
new build:   sensor_rm_patch_3 from sessions/referee_20261201-210810Z/round_3/target.json, sha256 50746c27e904
control:     a valid request on the new build -> ok

finding 1 (stored: hang, 16 bytes): FIXED  [ok ok ok]
finding 2 (stored: crash, 16 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)
contract probe on sensor_rm_patch_3: 3 declared contract(s)
contract sensor_config.zero must be 0 (reserved): HELD  [zero = 1 -> rejected, zero = 4294967295 -> rejected]
contract sensor_config.nbytes <= 64 (sizeof data[]): HELD  [nbytes = 65 (one over the limit) -> rejected, nbytes = 4294967295 (largest value of the field) -> rejected]
contract sensor_read.reserved must be 0 (reserved): HELD  [reserved = 1 -> rejected, reserved = 4294967295 -> rejected]
control: the valid sensor_config message -> accepted
control: the valid sensor_read message -> accepted

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
limit: A contract probe is a handful of messages per declared contract. A held contract means those messages were turned down, not that the check is right for every value; a contract nobody declared is not probed.
wrote sessions/referee_20261201-210810Z/round_3/regress/regress.json and REGRESS.txt
```

```
$ pathfuzz accept --target sessions/referee_20261201-210810Z/round_3/target.json --json --out sessions/referee_20261201-210810Z/round_3/acceptance
{
  "schema": "pathfuzz.verdict/1",
  "command": "accept",
  "verdict": "REJECT",
  "exit_code": 1,
  "refusal": [
    "deadline budget"
  ],
  "reasons": [
    "refused: deadline budget. 0 findings in 300 executed inputs, but 1 priced message(s) cost our 1 kHz client more than the budget of 5 missed deadlines.",
    "valid message: sensor_config: bystander median excess 106 missed deadlines is over the budget of 5."
  ],
  "label": "QEMU TCG, emulated",
  "target": "sensor_rm_patch_3",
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
  "pack": "sessions/referee_20261201-210810Z/round_3/acceptance",
  "record": "sessions/referee_20261201-210810Z/round_3/acceptance/record.json",
  "owner_bundle": null,
  "tool": {
    "name": "pathfuzz",
    "commit": "3ec4571ae13b86f5f2a0c96dbe8e3f19285f988b",
    "dirty": false,
    "dirty_scope": "src drivers build targets"
  }
}
[exit 1]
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
distinct findings: 0; report -> runs/cov_20261201-210942Z
valid message sensor_config: excess 106
contract control: valid sensor_config -> ok / driver ok
contract sensor_config.zero must be 0 (reserved): held [('zero = 1', 'rejected'), ('zero = 4294967295', 'rejected')]
contract sensor_config.nbytes <= 64 (sizeof data[]): held [('nbytes = 65 (one over the limit)', 'rejected'), ('nbytes = 4294967295 (largest value of the field)', 'rejected')]
contract control: valid sensor_read -> ok / driver ok
contract sensor_read.reserved must be 0 (reserved): held [('reserved = 1', 'rejected'), ('reserved = 4294967295', 'rejected')]
REJECT  (budget 5 missed deadlines / message, from target.json; QEMU TCG, emulated)
 - refused: deadline budget. 0 findings in 300 executed inputs, but 1 priced message(s) cost our 1 kHz client more than the budget of 5 missed deadlines.
 - valid message: sensor_config: bystander median excess 106 missed deadlines is over the budget of 5.
pack -> sessions/referee_20261201-210810Z/round_3/acceptance/ (record.json, report.html, reproducers/, pathfuzz.sarif, junit.xml, handling.json)
```

## Round 4: passed

Proposed by: scripted candidate `examples/agent_referee/patches/patch_4.diff`.
Patch: `round_4/patch.diff` (+4 -0, sha256 `3d512c3181aa`).

```diff
--- a/sensor_rm.c
+++ b/sensor_rm.c
@@ -72,6 +72,10 @@
         return EINVAL;
 #endif
     /* PLANT_1: `nbytes` from the message is trusted as-is. */
+    if (cfg->nbytes > sizeof(cfg_data) ||
+        cfg->nbytes > payload_received(ctp) - offsetof(struct sensor_config, data) ||
+        cfg->zero != 0)
+        return EINVAL;             /* fits the buffer and the bytes received; reserved is 0 */
     memcpy(cfg_data, cfg->data, cfg->nbytes);
     dev.cfg_len = cfg->nbytes;
```

```
$ pathfuzz regress --pack acceptance/sensor_rm --target sessions/referee_20261201-210810Z/round_4/target.json --json --out sessions/referee_20261201-210810Z/round_4/regress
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
    "driver": "sensor_rm_patch_4",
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
  "generated_utc": "2026-12-01T21:11:21Z",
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
    "target_json": "sessions/referee_20261201-210810Z/round_4/target.json",
    "target": "sensor_rm_patch_4",
    "driver": "sensor_rm_patch_4",
    "binary": "build/out/gcc_ntox86_64/sensor_rm_patch_4",
    "sha256": "888e270a7e1de7b270883784473269a298216fde4c342c5001d006f0122ba3d9",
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
contract sensor_read.reserved must be 0 (reserved): held [('reserved = 1', 'rejected'), ('reserved = 4294967295', 'rejected')]
FIXED  (stored reproducers of acceptance/sensor_rm replayed on sensor_rm_patch_4; QEMU TCG, emulated)
 - 2 of 2 stored finding(s) no longer reproduce
 - 3 declared contract(s) probed and held; the valid message(s) are still accepted
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/sensor_rm (sensor_rm, REJECT, 2 finding(s))
new build:   sensor_rm_patch_4 from sessions/referee_20261201-210810Z/round_4/target.json, sha256 888e270a7e1d
control:     a valid request on the new build -> ok

finding 1 (stored: hang, 16 bytes): FIXED  [ok ok ok]
finding 2 (stored: crash, 16 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)
contract probe on sensor_rm_patch_4: 3 declared contract(s)
contract sensor_config.zero must be 0 (reserved): HELD  [zero = 1 -> rejected, zero = 4294967295 -> rejected]
contract sensor_config.nbytes <= 64 (sizeof data[]): HELD  [nbytes = 65 (one over the limit) -> rejected, nbytes = 4294967295 (largest value of the field) -> rejected]
contract sensor_read.reserved must be 0 (reserved): HELD  [reserved = 1 -> rejected, reserved = 4294967295 -> rejected]
control: the valid sensor_config message -> accepted
control: the valid sensor_read message -> accepted

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
limit: A contract probe is a handful of messages per declared contract. A held contract means those messages were turned down, not that the check is right for every value; a contract nobody declared is not probed.
wrote sessions/referee_20261201-210810Z/round_4/regress/regress.json and REGRESS.txt
```

```
$ pathfuzz accept --target sessions/referee_20261201-210810Z/round_4/target.json --json --out sessions/referee_20261201-210810Z/round_4/acceptance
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
  "target": "sensor_rm_patch_4",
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
  "pack": "sessions/referee_20261201-210810Z/round_4/acceptance",
  "record": "sessions/referee_20261201-210810Z/round_4/acceptance/record.json",
  "owner_bundle": null,
  "tool": {
    "name": "pathfuzz",
    "commit": "3ec4571ae13b86f5f2a0c96dbe8e3f19285f988b",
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
distinct findings: 0; report -> runs/cov_20261201-211144Z
valid message sensor_config: excess 0
contract control: valid sensor_config -> ok / driver ok
contract sensor_config.zero must be 0 (reserved): held [('zero = 1', 'rejected'), ('zero = 4294967295', 'rejected')]
contract sensor_config.nbytes <= 64 (sizeof data[]): held [('nbytes = 65 (one over the limit)', 'rejected'), ('nbytes = 4294967295 (largest value of the field)', 'rejected')]
contract control: valid sensor_read -> ok / driver ok
contract sensor_read.reserved must be 0 (reserved): held [('reserved = 1', 'rejected'), ('reserved = 4294967295', 'rejected')]
ACCEPT  (budget 5 missed deadlines / message, from target.json; QEMU TCG, emulated)
 - 0 findings in 300 executed inputs, and every priced message kept the 1 kHz bystander inside the budget of 5 missed deadlines. This bounds the run; it is not a proof of absence.
 - 3 declared contract(s) probed and held; the valid message(s) are still accepted.
pack -> sessions/referee_20261201-210810Z/round_4/acceptance/ (record.json, report.html, reproducers/, pathfuzz.sarif, junit.xml, handling.json)
```

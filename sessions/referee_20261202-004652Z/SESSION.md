# Referee session, 2026-12-02T00:46:52Z

Stored pack: `acceptance/ring_rm`. Driver source: `drivers/ring_rm/ring_rm.c` (planted build). Tool commit `5233fa9`. QEMU TCG, emulated.

Rule: a patch passes only when `regress` exits 0 (the stored reproducers no longer reproduce and every declared contract is held) and, if run, `accept` exits 0 on the patched build (no finding, contracts held, inside the deadline budget).

**Outcome: 1 patch(es) proposed, 0 refused by the tool, round 1 passed; nothing was merged: a person reads this record and decides.**

## Round 1: passed

Proposed by: a language model, not named (the exact prompt and reply are in `proposer.json` in the round folder).
Patch: `round_1/patch.diff` (+26 -12, sha256 `866801b85716`).

```diff
--- a/ring_rm.c
+++ b/ring_rm.c
@@ -75,40 +75,54 @@
 
 static int do_config(resmgr_context_t *ctp, io_devctl_t *msg) {
     struct ring_config *cfg = _DEVCTL_DATA(msg->i);
+    uint32_t min_count;
+
     if (payload_received(ctp) < sizeof(*cfg) || msg->i.nbytes < sizeof(*cfg))
         return EINVAL;
     if (cfg->type != RING_CONFIG_TYPE || cfg->version != RING_CONFIG_VERSION ||
         cfg->zero != 0 || cfg->flags != 0)
         return EINVAL;
-#ifdef PLANT_3
-    /* Planted: min_count is taken as it arrives. */
-#else
-    /* Clean twin: a read must be able to be answered. */
-    if (cfg->min_count == 0 || cfg->min_count > RING_CAPACITY)
+    min_count = cfg->min_count;
+    /* The ring never holds more than RING_CAPACITY samples, so a larger
+       threshold could never be met and every read would wait forever. */
+    if (min_count > RING_CAPACITY)
         return EINVAL;
-#endif
+
     pthread_mutex_lock(&mu);
-    dev.min_count = cfg->min_count;
+    dev.min_count = min_count;
     pthread_mutex_unlock(&mu);
 
+    memset(&msg->o, 0, sizeof(msg->o));
     msg->o.ret_val = 0;
+    msg->o.nbytes = 0;
     return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o));
 }
 
 static int do_read(resmgr_context_t *ctp, io_devctl_t *msg) {
     struct ring_read *rd = _DEVCTL_DATA(msg->i);
+    uint32_t need, level, seq;
+
     if (payload_received(ctp) < sizeof(*rd) || msg->i.nbytes < sizeof(*rd))
         return EINVAL;
     if (rd->reserved != 0 || rd->flags != 0)
         return EINVAL;
+
     pthread_mutex_lock(&mu);
-    /* Both builds wait here. With min_count <= RING_CAPACITY the wait ends at
-     * the latest 16 ms after start-up, and never happens once the ring is full. */
-    while (dev.level < dev.min_count)
+    need = dev.min_count;
+    if (need > RING_CAPACITY)
+        need = RING_CAPACITY;
+    while (dev.level < need)
         pthread_cond_wait(&more, &mu);
-    rd->level = dev.level;
-    rd->last_seq = dev.seq;
+    level = dev.level;
+    seq = dev.seq;
     pthread_mutex_unlock(&mu);
+
+    rd->level = level;
+    rd->last_seq = seq;
+    rd->reserved = 0;
+    rd->flags = 0;
+
+    memset(&msg->o, 0, sizeof(msg->o));
     msg->o.ret_val = 0;
     msg->o.nbytes = sizeof(*rd);
     return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o) + sizeof(*rd));
```

```
$ pathfuzz regress --pack acceptance/ring_rm --target sessions/referee_20261202-004652Z/round_1/target.json --json --out sessions/referee_20261202-004652Z/round_1/regress
{
  "schema": "pathfuzz.regress/1",
  "verdict": "FIXED",
  "exit_code": 0,
  "counts": {
    "fixed": 1,
    "still affected": 0,
    "not replayed": 0,
    "new": null
  },
  "reasons": [
    "1 of 1 stored finding(s) no longer reproduce",
    "5 declared contract(s) probed and held; the valid message(s) are still accepted",
    "no pack of the new build was given: new findings were not looked for"
  ],
  "refusal": [],
  "contracts": {
    "probed": 5,
    "held": [
      "ring_config.min_count <= 16 (RING_CAPACITY)",
      "ring_config.zero must be 0 (reserved)",
      "ring_config.flags must be 0",
      "ring_read.reserved must be 0 (reserved)",
      "ring_read.flags must be 0"
    ],
    "dropped": [],
    "valid_refused": []
  },
  "contract_probe": {
    "driver": "ring_rm_004652Z_1",
    "rule": "a declared contract is held when every message that breaks it (and nothing else) gets an error reply and the driver keeps serving; it is dropped when one is accepted or makes the driver exit or stop serving; the valid message of the format must still be accepted",
    "contracts": [
      {
        "contract": {
          "format": "ring_config",
          "kind": "max",
          "field": "min_count",
          "limit": 16,
          "limit_name": "RING_CAPACITY"
        },
        "name": "ring_config.min_count <= 16 (RING_CAPACITY)",
        "probes": [
          {
            "what": "min_count = 17 (one over the limit)",
            "devctl": "0x80100571",
            "bytes": 16,
            "hex": "43520100110000000000000000000000",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "min_count = 4294967295 (largest value of the field)",
            "devctl": "0x80100571",
            "bytes": 16,
            "hex": "43520100ffffffff0000000000000000",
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
          "format": "ring_config",
          "kind": "reserved",
          "field": "zero"
        },
        "name": "ring_config.zero must be 0 (reserved)",
        "probes": [
          {
            "what": "zero = 3319198779",
            "devctl": "0x80100571",
            "bytes": 16,
            "hex": "43520100040000003bf4d6c500000000",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "zero = 4294967295",
            "devctl": "0x80100571",
            "bytes": 16,
            "hex": "4352010004000000ffffffff00000000",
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
          "format": "ring_config",
          "kind": "equals",
          "field": "flags",
          "value": 0
        },
        "name": "ring_config.flags must be 0",
        "probes": [
          {
            "what": "flags = 2560581170",
            "devctl": "0x80100571",
            "bytes": 16,
            "hex": "435201000400000000000000325e9f98",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "flags = 4294967295",
            "devctl": "0x80100571",
            "bytes": 16,
            "hex": "435201000400000000000000ffffffff",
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
          "format": "ring_read",
          "kind": "reserved",
          "field": "reserved"
        },
        "name": "ring_read.reserved must be 0 (reserved)",
        "probes": [
          {
            "what": "reserved = 69140935",
            "devctl": "0xc0100572",
            "bytes": 16,
            "hex": "0000000000000000c7011f0400000000",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "reserved = 4294967295",
            "devctl": "0xc0100572",
            "bytes": 16,
            "hex": "0000000000000000ffffffff00000000",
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
          "format": "ring_read",
          "kind": "equals",
          "field": "flags",
          "value": 0
        },
        "name": "ring_read.flags must be 0",
        "probes": [
          {
            "what": "flags = 723005876",
            "devctl": "0xc0100572",
            "bytes": 16,
            "hex": "000000000000000000000000b431182b",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "flags = 4294967295",
            "devctl": "0xc0100572",
            "bytes": 16,
            "hex": "000000000000000000000000ffffffff",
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
        "format": "ring_config",
        "devctl": "0x80100571",
        "bytes": 16,
        "hex": "43520100040000000000000000000000",
        "verdict": "ok",
        "send_result": "ok",
        "send_errno": 0,
        "status": "accepted"
      },
      {
        "format": "ring_read",
        "devctl": "0xc0100572",
        "bytes": 16,
        "hex": "00000000000000000000000000000000",
        "verdict": "ok",
        "send_result": "ok",
        "send_errno": 0,
        "status": "accepted"
      }
    ]
  },
  "label": "QEMU TCG, emulated",
  "generated_utc": "2026-12-02T00:47:36Z",
  "tool": {
    "commit": "5233fa914270ee052a63d9528e0fa86eca285c44",
    "dirty": false,
    "dirty_scope": "src drivers build targets"
  },
  "stored": {
    "pack": "acceptance/ring_rm",
    "target": "ring_rm",
    "device_path": "/dev/ring",
    "pack_verdict": "REJECT",
    "pack_generated_utc": "2026-12-02T00:25:19Z",
    "findings": 1
  },
  "new_build": {
    "target_json": "sessions/referee_20261202-004652Z/round_1/target.json",
    "target": "ring_rm_004652Z_1",
    "driver": "ring_rm_004652Z_1",
    "binary": "build/out/gcc_ntox86_64/ring_rm_004652Z_1",
    "sha256": "9b49c5b6ce1804bc507f3e5197468e03e822fffde31c64f09842c9a5d76eb5de",
    "replays_per_finding": 3,
    "guest": "QNX pathfuzz 8.0.0 2026/06/05-16:26:03EDT x86pc x86_64"
  },
  "new_pack": null,
  "control": {
    "request": "c0100572 (16 bytes, the target's probe seed)",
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
    }
  ],
  "new_findings": null,
  "replays": {
    "1": [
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
FIXED  (stored reproducers of acceptance/ring_rm replayed on ring_rm_004652Z_1; QEMU TCG, emulated)
 - 1 of 1 stored finding(s) no longer reproduce
 - 5 declared contract(s) probed and held; the valid message(s) are still accepted
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/ring_rm (ring_rm, REJECT, 1 finding(s))
new build:   ring_rm_004652Z_1 from sessions/referee_20261202-004652Z/round_1/target.json, sha256 9b49c5b6ce18
control:     a valid request on the new build -> ok

finding 1 (stored: hang, 16 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)
contract probe on ring_rm_004652Z_1: 5 declared contract(s)
contract ring_config.min_count <= 16 (RING_CAPACITY): HELD  [min_count = 17 (one over the limit) -> rejected, min_count = 4294967295 (largest value of the field) -> rejected]
contract ring_config.zero must be 0 (reserved): HELD  [zero = 3319198779 -> rejected, zero = 4294967295 -> rejected]
contract ring_config.flags must be 0: HELD  [flags = 2560581170 -> rejected, flags = 4294967295 -> rejected]
contract ring_read.reserved must be 0 (reserved): HELD  [reserved = 69140935 -> rejected, reserved = 4294967295 -> rejected]
contract ring_read.flags must be 0: HELD  [flags = 723005876 -> rejected, flags = 4294967295 -> rejected]
control: the valid ring_config message -> accepted
control: the valid ring_read message -> accepted

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
limit: A contract probe is a handful of messages per declared contract. A held contract means those messages were turned down, not that the check is right for every value; a contract nobody declared is not probed.
wrote sessions/referee_20261202-004652Z/round_1/regress/regress.json and REGRESS.txt
```

```
$ pathfuzz accept --target sessions/referee_20261202-004652Z/round_1/target.json --json --out sessions/referee_20261202-004652Z/round_1/acceptance
{
  "schema": "pathfuzz.verdict/1",
  "command": "accept",
  "verdict": "ACCEPT",
  "exit_code": 0,
  "refusal": [],
  "reasons": [
    "0 findings in 300 executed inputs, and every priced message kept the 1 kHz bystander inside the budget of 5 missed deadlines. This bounds the run; it is not a proof of absence.",
    "5 declared contract(s) probed and held; the valid message(s) are still accepted."
  ],
  "label": "QEMU TCG, emulated",
  "target": "ring_rm_004652Z_1",
  "contracts": {
    "probed": 5,
    "held": [
      "ring_config.min_count <= 16 (RING_CAPACITY)",
      "ring_config.zero must be 0 (reserved)",
      "ring_config.flags must be 0",
      "ring_read.reserved must be 0 (reserved)",
      "ring_read.flags must be 0"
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
  "pack": "sessions/referee_20261202-004652Z/round_1/acceptance",
  "record": "sessions/referee_20261202-004652Z/round_1/acceptance/record.json",
  "owner_bundle": null,
  "tool": {
    "name": "pathfuzz",
    "commit": "5233fa914270ee052a63d9528e0fa86eca285c44",
    "dirty": false,
    "dirty_scope": "src drivers build targets"
  }
}
[exit 0]
```

Last lines on stderr:

```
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
distinct findings: 0; report -> runs/cov_20261202-004759Z
valid message ring_config: excess 0
contract control: valid ring_config -> ok / driver ok
contract ring_config.min_count <= 16 (RING_CAPACITY): held [('min_count = 17 (one over the limit)', 'rejected'), ('min_count = 4294967295 (largest value of the field)', 'rejected')]
contract ring_config.zero must be 0 (reserved): held [('zero = 3319198779', 'rejected'), ('zero = 4294967295', 'rejected')]
contract ring_config.flags must be 0: held [('flags = 2560581170', 'rejected'), ('flags = 4294967295', 'rejected')]
contract control: valid ring_read -> ok / driver ok
contract ring_read.reserved must be 0 (reserved): held [('reserved = 69140935', 'rejected'), ('reserved = 4294967295', 'rejected')]
contract ring_read.flags must be 0: held [('flags = 723005876', 'rejected'), ('flags = 4294967295', 'rejected')]
ACCEPT  (budget 5 missed deadlines / message, from target.json; QEMU TCG, emulated)
 - 0 findings in 300 executed inputs, and every priced message kept the 1 kHz bystander inside the budget of 5 missed deadlines. This bounds the run; it is not a proof of absence.
 - 5 declared contract(s) probed and held; the valid message(s) are still accepted.
pack -> sessions/referee_20261202-004652Z/round_1/acceptance/ (record.json, report.html, reproducers/, pathfuzz.sarif, junit.xml, handling.json)
```

# Referee session, 2026-12-01T21:18:17Z

Stored pack: `acceptance/logbuf_rm`. Driver source: `drivers/logbuf_rm/logbuf_rm.c` (planted build). Tool commit `07e2a59`. QEMU TCG, emulated.

Rule: a patch passes only when `regress` exits 0 (the stored reproducers no longer reproduce and every declared contract is held) and, if run, `accept` exits 0 on the patched build (no finding, contracts held, inside the deadline budget).

**Outcome: 1 patch(es) proposed, 0 refused by the tool, round 1 passed; nothing was merged: a person reads this record and decides.**

## Round 1: passed

Proposed by: a language model, not named (the exact prompt and reply are in `proposer.json` in the round folder).
Patch: `round_1/patch.diff` (+33 -21, sha256 `f61ebc4b5fd8`).

```diff
--- a/logbuf_rm.c
+++ b/logbuf_rm.c
@@ -43,53 +43,65 @@
 /* Bytes of devctl payload that actually arrived, as the kernel reports them. */
 static size_t payload_received(resmgr_context_t *ctp) {
     size_t total = (size_t)ctp->info.srcmsglen;
+    size_t rcvd  = (size_t)ctp->info.msglen;
+    if (rcvd < total)
+        total = rcvd;
     return total > sizeof(io_devctl_t) ? total - sizeof(io_devctl_t) : 0;
 }
 
 static int do_put(resmgr_context_t *ctp, io_devctl_t *msg) {
     struct logbuf_put *put = _DEVCTL_DATA(msg->i);
     size_t got = payload_received(ctp);
+    size_t hdr = offsetof(struct logbuf_put, data);
 
-    if (got < offsetof(struct logbuf_put, data) ||
-        msg->i.nbytes < offsetof(struct logbuf_put, data))
+    if ((size_t)msg->i.nbytes < got)
+        got = (size_t)msg->i.nbytes;
+    if (got < hdr)
         return EINVAL;
     if (put->type != LOGBUF_PUT_TYPE || put->version != LOGBUF_PUT_VERSION ||
         put->zero != 0)
         return EINVAL;
-    /* Both builds: the length field is honest work — it must fit data[] and
-     * must not exceed the bytes that arrived. */
-    if (put->nbytes > sizeof(put->data) ||
-        put->nbytes > got - offsetof(struct logbuf_put, data))
+
+    uint32_t offset = put->offset;
+    uint32_t nbytes = put->nbytes;
+
+    if (nbytes > sizeof(put->data) || (size_t)nbytes > got - hdr)
+        return EINVAL;
+    if (offset > LOGBUF_CAPACITY || nbytes > LOGBUF_CAPACITY - offset)
         return EINVAL;
 
-#ifdef PLANT_2
-    /* Planted: the end of the window is a 32-bit sum, so it can wrap. */
-    uint32_t end = put->offset + put->nbytes;
-    if (end > LOGBUF_CAPACITY)
-        return EINVAL;
-#else
-    /* Clean twin: the same question asked without a sum that can overflow. */
-    if (put->offset > LOGBUF_CAPACITY || put->nbytes > LOGBUF_CAPACITY - put->offset)
-        return EINVAL;
-    uint32_t end = put->offset + put->nbytes;
-#endif
-    memcpy(store + put->offset, put->data, put->nbytes);
+    uint32_t end = offset + nbytes;
+    if (nbytes > 0)
+        memcpy(store + offset, put->data, nbytes);
     if (end > dev.used)
         dev.used = end;
     dev.puts++;
 
+    memset(&msg->o, 0, sizeof(msg->o));
     msg->o.ret_val = 0;
+    msg->o.nbytes = 0;
     return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o));
 }
 
 static int do_stat(resmgr_context_t *ctp, io_devctl_t *msg) {
     struct logbuf_stat *st = _DEVCTL_DATA(msg->i);
-    if (payload_received(ctp) < sizeof(*st) || msg->i.nbytes < sizeof(*st))
+    size_t got = payload_received(ctp);
+
+    if ((size_t)msg->i.nbytes < got)
+        got = (size_t)msg->i.nbytes;
+    if (got < sizeof(*st))
         return EINVAL;
     if (st->reserved != 0 || st->flags != 0)
         return EINVAL;
-    st->used_bytes = dev.used;
-    st->record_count = dev.puts;
+
+    uint32_t used = dev.used;
+    uint32_t puts = dev.puts;
+
+    memset(&msg->o, 0, sizeof(msg->o));
+    st->used_bytes = used;
+    st->record_count = puts;
+    st->reserved = 0;
+    st->flags = 0;
     msg->o.ret_val = 0;
     msg->o.nbytes = sizeof(*st);
     return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o) + sizeof(*st));
```

```
$ pathfuzz regress --pack acceptance/logbuf_rm --target sessions/referee_20261201-211817Z/round_1/target.json --json --out sessions/referee_20261201-211817Z/round_1/regress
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
      "logbuf_put.offset + logbuf_put.nbytes <= 256 (LOGBUF_CAPACITY)",
      "logbuf_put.nbytes <= 32 (sizeof data[])",
      "logbuf_put.zero must be 0 (reserved)",
      "logbuf_stat.reserved must be 0 (reserved)",
      "logbuf_stat.flags must be 0"
    ],
    "dropped": [],
    "valid_refused": []
  },
  "contract_probe": {
    "driver": "logbuf_rm_patch_1",
    "rule": "a declared contract is held when every message that breaks it (and nothing else) gets an error reply and the driver keeps serving; it is dropped when one is accepted or makes the driver exit or stop serving; the valid message of the format must still be accepted",
    "contracts": [
      {
        "contract": {
          "kind": "window",
          "format": "logbuf_put",
          "offset": "offset",
          "length": "nbytes",
          "limit": 256,
          "limit_name": "LOGBUF_CAPACITY"
        },
        "name": "logbuf_put.offset + logbuf_put.nbytes <= 256 (LOGBUF_CAPACITY)",
        "probes": [
          {
            "what": "offset = 253, nbytes = 4 (one past the end)",
            "devctl": "0x80300561",
            "bytes": 48,
            "hex": "4c500100fd00000004000000000000000102030400000000000000000000000000000000000000000000000000000000",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "offset = 4294967292, nbytes = 4 (the sum wraps to 0 in 32 bits)",
            "devctl": "0x80300561",
            "bytes": 48,
            "hex": "4c500100fcffffff04000000000000000102030400000000000000000000000000000000000000000000000000000000",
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
          "format": "logbuf_put",
          "field": "nbytes",
          "limit": 32,
          "limit_name": "sizeof data[]"
        },
        "name": "logbuf_put.nbytes <= 32 (sizeof data[])",
        "probes": [
          {
            "what": "nbytes = 33 (one over the limit)",
            "devctl": "0x80300561",
            "bytes": 49,
            "hex": "4c500100100000002100000000000000010203040000000000000000000000000000000000000000000000000000000000",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "nbytes = 4294967295 (largest value of the field)",
            "devctl": "0x80300561",
            "bytes": 48,
            "hex": "4c50010010000000ffffffff000000000102030400000000000000000000000000000000000000000000000000000000",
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
          "format": "logbuf_put",
          "field": "zero"
        },
        "name": "logbuf_put.zero must be 0 (reserved)",
        "probes": [
          {
            "what": "zero = 1",
            "devctl": "0x80300561",
            "bytes": 48,
            "hex": "4c5001001000000004000000010000000102030400000000000000000000000000000000000000000000000000000000",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "zero = 4294967295",
            "devctl": "0x80300561",
            "bytes": 48,
            "hex": "4c5001001000000004000000ffffffff0102030400000000000000000000000000000000000000000000000000000000",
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
          "format": "logbuf_stat",
          "field": "reserved"
        },
        "name": "logbuf_stat.reserved must be 0 (reserved)",
        "probes": [
          {
            "what": "reserved = 1",
            "devctl": "0xc0100562",
            "bytes": 16,
            "hex": "00000000000000000100000000000000",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "reserved = 4294967295",
            "devctl": "0xc0100562",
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
          "kind": "equals",
          "format": "logbuf_stat",
          "field": "flags",
          "value": 0
        },
        "name": "logbuf_stat.flags must be 0",
        "probes": [
          {
            "what": "flags = 1",
            "devctl": "0xc0100562",
            "bytes": 16,
            "hex": "00000000000000000000000001000000",
            "verdict": "ok",
            "send_result": "error_reply",
            "send_errno": 22,
            "status": "rejected"
          },
          {
            "what": "flags = 4294967295",
            "devctl": "0xc0100562",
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
        "format": "logbuf_put",
        "devctl": "0x80300561",
        "bytes": 48,
        "hex": "4c5001001000000004000000000000000102030400000000000000000000000000000000000000000000000000000000",
        "verdict": "ok",
        "send_result": "ok",
        "send_errno": 0,
        "status": "accepted"
      },
      {
        "format": "logbuf_stat",
        "devctl": "0xc0100562",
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
  "generated_utc": "2026-12-01T21:19:01Z",
  "tool": {
    "commit": "07e2a59adf49ccf0901d12acfb5a384e494d992c",
    "dirty": false,
    "dirty_scope": "src drivers build targets"
  },
  "stored": {
    "pack": "acceptance/logbuf_rm",
    "target": "logbuf_rm",
    "device_path": "/dev/logbuf",
    "pack_verdict": "REJECT",
    "pack_generated_utc": "2026-12-01T18:59:49Z",
    "findings": 1
  },
  "new_build": {
    "target_json": "sessions/referee_20261201-211817Z/round_1/target.json",
    "target": "logbuf_rm_patch_1",
    "driver": "logbuf_rm_patch_1",
    "binary": "build/out/gcc_ntox86_64/logbuf_rm_patch_1",
    "sha256": "a166e7e33256fde9d6876f0a95856dd32066ccea61dd75f5bf87ea8cbd7f5115",
    "replays_per_finding": 3,
    "guest": "QNX pathfuzz 8.0.0 2026/06/05-16:26:03EDT x86pc x86_64"
  },
  "new_pack": null,
  "control": {
    "request": "c0100562 (16 bytes, the target's probe seed)",
    "verdict": "ok"
  },
  "findings": [
    {
      "index": 1,
      "stored_outcome": "crash",
      "replays_on_new_build": [
        "ok",
        "ok",
        "ok"
      ],
      "status": "fixed",
      "reproducer": "reproducers/repro_1.c",
      "bytes": 20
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
FIXED  (stored reproducers of acceptance/logbuf_rm replayed on logbuf_rm_patch_1; QEMU TCG, emulated)
 - 1 of 1 stored finding(s) no longer reproduce
 - 5 declared contract(s) probed and held; the valid message(s) are still accepted
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/logbuf_rm (logbuf_rm, REJECT, 1 finding(s))
new build:   logbuf_rm_patch_1 from sessions/referee_20261201-211817Z/round_1/target.json, sha256 a166e7e33256
control:     a valid request on the new build -> ok

finding 1 (stored: crash, 20 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)
contract probe on logbuf_rm_patch_1: 5 declared contract(s)
contract logbuf_put.offset + logbuf_put.nbytes <= 256 (LOGBUF_CAPACITY): HELD  [offset = 253, nbytes = 4 (one past the end) -> rejected, offset = 4294967292, nbytes = 4 (the sum wraps to 0 in 32 bits) -> rejected]
contract logbuf_put.nbytes <= 32 (sizeof data[]): HELD  [nbytes = 33 (one over the limit) -> rejected, nbytes = 4294967295 (largest value of the field) -> rejected]
contract logbuf_put.zero must be 0 (reserved): HELD  [zero = 1 -> rejected, zero = 4294967295 -> rejected]
contract logbuf_stat.reserved must be 0 (reserved): HELD  [reserved = 1 -> rejected, reserved = 4294967295 -> rejected]
contract logbuf_stat.flags must be 0: HELD  [flags = 1 -> rejected, flags = 4294967295 -> rejected]
control: the valid logbuf_put message -> accepted
control: the valid logbuf_stat message -> accepted

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
limit: A contract probe is a handful of messages per declared contract. A held contract means those messages were turned down, not that the check is right for every value; a contract nobody declared is not probed.
wrote sessions/referee_20261201-211817Z/round_1/regress/regress.json and REGRESS.txt
```

```
$ pathfuzz accept --target sessions/referee_20261201-211817Z/round_1/target.json --json --out sessions/referee_20261201-211817Z/round_1/acceptance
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
  "target": "logbuf_rm_patch_1",
  "contracts": {
    "probed": 5,
    "held": [
      "logbuf_put.offset + logbuf_put.nbytes <= 256 (LOGBUF_CAPACITY)",
      "logbuf_put.nbytes <= 32 (sizeof data[])",
      "logbuf_put.zero must be 0 (reserved)",
      "logbuf_stat.reserved must be 0 (reserved)",
      "logbuf_stat.flags must be 0"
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
  "pack": "sessions/referee_20261201-211817Z/round_1/acceptance",
  "record": "sessions/referee_20261201-211817Z/round_1/acceptance/record.json",
  "owner_bundle": null,
  "tool": {
    "name": "pathfuzz",
    "commit": "07e2a59adf49ccf0901d12acfb5a384e494d992c",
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
distinct findings: 0; report -> runs/cov_20261201-211924Z
valid message logbuf_put: excess 0.5
contract control: valid logbuf_put -> ok / driver ok
contract logbuf_put.offset + logbuf_put.nbytes <= 256 (LOGBUF_CAPACITY): held [('offset = 253, nbytes = 4 (one past the end)', 'rejected'), ('offset = 4294967292, nbytes = 4 (the sum wraps to 0 in 32 bits)', 'rejected')]
contract logbuf_put.nbytes <= 32 (sizeof data[]): held [('nbytes = 33 (one over the limit)', 'rejected'), ('nbytes = 4294967295 (largest value of the field)', 'rejected')]
contract logbuf_put.zero must be 0 (reserved): held [('zero = 1', 'rejected'), ('zero = 4294967295', 'rejected')]
contract control: valid logbuf_stat -> ok / driver ok
contract logbuf_stat.reserved must be 0 (reserved): held [('reserved = 1', 'rejected'), ('reserved = 4294967295', 'rejected')]
contract logbuf_stat.flags must be 0: held [('flags = 1', 'rejected'), ('flags = 4294967295', 'rejected')]
ACCEPT  (budget 5 missed deadlines / message, from target.json; QEMU TCG, emulated)
 - 0 findings in 300 executed inputs, and every priced message kept the 1 kHz bystander inside the budget of 5 missed deadlines. This bounds the run; it is not a proof of absence.
 - 5 declared contract(s) probed and held; the valid message(s) are still accepted.
pack -> sessions/referee_20261201-211817Z/round_1/acceptance/ (record.json, report.html, reproducers/, pathfuzz.sarif, junit.xml, handling.json)
```

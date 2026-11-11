# Labelled case set for the main claim (Vultr rule 2)

The main claim is: *Pathfuzz, driven by message formats derived from headers,
finds length/offset/count mishandling in QNX resource managers by message path,
produces a one-message reproducer for each finding, and measures its real-time
cost.* This document is the labelled case set that backs that claim, plus the
negative controls that keep it honest.

## Test drivers (targets)

### A. Our planted-bug driver (ground truth)
`drivers/sensor_rm` — a small QNX 8.0 resource manager with a known set of
planted defects and a **clean twin** compiled from the same source with the
defects disabled by a build flag. The planted set (target: 10) covers the field
roles the extractor labels:

| # | Planted defect (role) | Expected oracle |
|---|---|---|
| 1 | trusts `nbytes` for a copy without re-checking (length) | crash (ASan OOB) |
| 2 | uses a client offset as an index unchecked (offset) | crash |
| 3 | element count * size overflows before alloc (count) | crash |
| 4 | zero-length read path divides / indexes by len (length=0) | crash |
| 5 | huge length -> unbounded loop (length) | hang / timeout |
| 6 | missing `iofunc_devctl_verify` on a privileged dcmd (subtype) | finding (policy) |
| 7 | reserved field assumed zero, used as a flag (reserved) | crash / misbehave |
| 8 | offset+len wraps (offset+length) | crash |
| 9 | payload copied to fixed stack buffer (payload size) | crash |
| 10 | reply length from client, not actual (length) | hang (REPLY-blocked) |

"Ground truth" means we know all 10; the score is **found / 10** and the number
of **false positives on the clean twin** (target: 0).

### B. Codelab / course drivers (independent, buildable on 8.0)
- the 8.0 resmgr codelab `hello.c` / `ticks.c`;
- course resource managers `block_rm`, `can_rm`, `qtn_sensor_rm`.

### C. BlackBerry / ports drivers (per PLAN; confirmed buildable for 8.0)
- QPP (BlackBerry publish-subscribe, Apache-2.0; qnx-blueprint built it for 8.0);
- `epoll-mgr` (qnx-ports);
- `eventfd-mgr` (BlackBerry shim demo).

For B and C we have **no ground truth**: the honest table records sent / findings
/ reproduced, and any finding is reported privately to the vendor. `0` is a valid,
published result.

Hardware-only resmgrs (RPi gpio/mailbox/thermal/fan) stay optional. The
`phila-bedside-monitor` resmgr is a contest entry and is **out of scope** for
public testing.

## What counts as a finding

Decided by execution on the QEMU target, never by a field label:

- **crash** — ASan/UBSan report, or `SIGSEGV`/`SIGBUS`/abort / abnormal exit;
- **hang** — target stops answering; a healthy client's request blocks past a
  deadline (observed as a `REPLY`-blocked state that does not clear);
- **timeout** — the send/reply does not complete within the time budget T.

A finding is **only reported with a one-message reproducer** (`minimiser` emits a
standalone `.c`). No reproducer -> not a finding.

## Negative controls (keep the claim honest)

1. **Clean twin.** The planted driver built with defects off must produce **0**
   findings. A non-zero result here is a false positive in the tool and blocks
   the claim.
2. **Well-formed traffic.** A batch of valid, in-spec messages must all return
   `OK`. This separates "the message was malformed" from "the driver is fragile
   to anything".
3. **Stability / flakiness guard.** Each candidate finding is replayed N times on
   a fresh target instance; a verdict that does not reproduce consistently is
   logged as *unstable*, not counted.
4. **Oracle attribution.** A crash must be attributed to the message path under
   test (the sanitizer backtrace reaches the handler), not to harness/setup.

## Scoring published

- planted: found / 10, false positives on twin;
- third-party: a table of target + commit + licence + sent + findings + reproduced;
- every finding: its real-time cost (missed deadlines, max block, restart time).

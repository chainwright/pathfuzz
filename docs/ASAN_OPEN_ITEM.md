# Open item: the ASan build cannot be the oracle (investigated 11.11)

This resolves open item #3 of `SPIKE_RESULT_2026-11.md`: *every ASan build of the
resource manager, the clean twin included, faults on the first message.* The
conclusion is that **detection uses the abnormal-exit signal on non-sanitizer
builds**, and why. No sanitizer report is claimed, because none can be produced
in this setup.

## Setup

QNX SDP 8.0 (`~/qnx800`), guest `QNX 8.0.0 2026/06/05` x86_64 under QEMU 11.1.3
(TCG on an Apple-silicon host), `qcc` -> GCC 12.2.0, `libasan.so.8` (8.0.0)
pushed to the guest, ASLR off (`on -ad`, required: the QNX ASan runtime refuses
to start with ASLR on), guest RAM 3200 MB (required: the runtime refuses < 3 GB).
Target: the **clean twin** `sensor_rm` (no planted defect), the ASan build.

## What happens, by execution

| build | message | result |
|---|---|---|
| twin, no ASan | valid `sensor_read` seed | reply `ok`, driver stays up (control) |
| twin, ASan, default options | same valid seed | driver dies at receive-loop entry; device never becomes openable; `AddressSanitizer:DEADLYSIGNAL` then `nested bug in the same thread, aborting` |
| twin, ASan, `handle_segv=0` | — | driver dies with a plain `Memory fault`, exit status **139** (SIGSEGV), right after it prints `up`, before any client connects |
| twin, ASan, `use_sigaltstack=0` | — | same nested-report failure as default |
| trivial ASan program (global overflow) | — | works: a correct ASan global-buffer-overflow report |

The death is at the **entry to the dispatch receive loop** (immediately after the
`"...up (variant twin)"` line, whose next statement is the first
`dispatch_block()`), with **no client message yet** and before `waitfor`/`open`
on the device node succeeds (open returns `ENOENT`, because the dying process
never serviced the attached path).

## What this rules in and out

- **It is a genuine SIGSEGV, not an ASan false alarm.** With `handle_segv=0`
  (ASan does not install its SEGV handler) the process still dies with a real
  memory fault (139). So the instrumented resource manager genuinely faults; it
  is not merely ASan's signal handler misfiring on a benign access.
- **ASan cannot report it.** ASan catches the SEGV (`DEADLYSIGNAL`) and then
  faults again while unwinding to build the report (`nested bug ... aborting`).
  `use_sigaltstack=0` does not change this. So there is **no usable sanitizer
  backtrace** to attribute the fault — we would be guessing, and we do not claim
  a report we cannot produce.
- **The ASan runtime itself is healthy.** The same runtime, same guest, same
  ASLR-off setting produces a correct report for a trivial global overflow. The
  fault is specific to the **instrumented resource manager's interaction with the
  QNX message-passing receive path**, not to ASan being broken in general.
- Already ruled out earlier (SPIKE_RESULT #3): the memory/string interceptors
  (`replace_intrin=0`, `replace_str=0`, `intercept_str*=0`) and stack/globals
  instrumentation (`--param asan-stack=0` / `asan-globals=0`). Re-confirmed here
  with `replace_intrin=0` in combination: no change.

## Decision (what the tool does)

Because the ASan build crashes the **clean twin** at startup, an ASan
differential oracle would flag the twin and is therefore unusable in this setup.
The campaign's crash oracle is the **abnormal-exit signal on the non-sanitizer
builds**, which cleanly separates the planted driver from the twin (5 findings
vs 0 across 21 messages in both spike runs). The ASan probe on a valid message
ran in the 11 Nov spike (`spike.py`, `asan_probe`); the coverage-guided
campaigns do not build or run an ASan variant, so a future SDP/runtime that
fixes this would have to be re-checked by hand.

This is the honest position: the finding is a crash **decided by abnormal exit**,
with a 16-byte one-message reproducer and a measured real-time cost; it is not
labelled an "ASan report", because we have none.

## Next steps (parked, not blocking)

- Try the `gcc_ntoaarch64le` build once the aarch64 virt BSP is installed
  (owner step in QNX Software Center): a different code generator / stack layout
  may let ASan's unwinder survive.
- Read the SDP 8.0 ASan notes for a documented receive-path / signal-stack
  caveat; try `-cpu` without the newest x86 features under TCG.
- If a backtrace is ever needed, capture it from the kernel side (a core via the
  QNX dumper) rather than from ASan, since ASan's own reporter nests here.

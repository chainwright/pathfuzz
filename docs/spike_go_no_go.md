# 16.11 go/no-go spike

A hard gate. If by 16.11 the end-to-end loop below has not worked on QEMU, QNX
stops and the 4-week window goes to other contests (one line to the owner). This
document is the script outline and the pass criteria, written before the SDK is
installed so the bar is fixed in advance.

## Preconditions (by 15.11)

- QNX SDP 8.0 installed (`~/qnx800`), `qnxsdp-env.sh` sources, `qcc -V` prints
  GCC 12.2 (see `docs/build_plan.md`, `../FIELD_BEAT_2026-11-11/SETUP_2026-11-11.md`).
- A QNX 8.0 QEMU x86_64 image that boots and gives a serial or ssh console.

## What runs in the spike

1. **Build a tiny planted driver.** A ~10-line resource manager `/dev/sensor`
   with one planted length defect (case #1 from `case_set_plan.md`): its
   `io_devctl`/`io_write` handler trusts the client-supplied byte count for a
   copy into a fixed buffer. Build with `qcc -Vgcc_ntox86_64 -fsanitize=address`.
2. **Boot it in QEMU.** Start the driver in the guest; confirm `/dev/sensor`
   exists and a well-formed message returns `OK`.
3. **Send one malformed message by hand.** A `devctl` / `_IO_WRITE` with a byte
   count larger than the buffer. Not generated yet — hand-built, to prove the
   path and the oracle.
4. **Observe the oracle.** Expect an ASan report in the guest and `ESRCH` (or an
   equivalent error) at the client when the server dies.
5. **Produce a reproducer by hand.** Save the exact bytes; confirm a second,
   standalone client that sends only that one message reproduces the crash on a
   fresh driver instance.
6. **Coverage probe (half a day, optional for the gate).** Try `__gcov_dump`
   through a private devctl to see whether gcov coverage is retrievable from the
   guest. Write down the verdict either way; coverage is a "nice to have", not a
   gate condition.

## Result (11.11.2026): GO

All boxes below ticked in two runs; details, commands, timings and the open ASan
item: `docs/SPIKE_RESULT_2026-11.md`. The crash came from the abnormal-exit branch
(SIGSEGV), not from an ASan report: ASan builds of the resmgr do not run yet.

## Pass criteria (all required for GO)

- [x] `qcc` builds the planted driver and both clients for `gcc_ntox86_64`.
- [x] The driver runs in QEMU and answers a well-formed message.
- [x] One hand-built malformed message produces a **crash** (ASan report or
      abnormal exit) **or** a **hang** (client blocked past deadline).
- [x] The failure is **reproducible** by a standalone one-message client on a
      fresh driver instance.
- [x] The whole loop (build -> boot -> send -> observe -> reproduce) runs from a
      written script, start to finish, without manual poking between steps.

Coverage retrieval is recorded but **not** required for GO.

## NO-GO

If any required box is unticked on 16.11: stop QNX, free the window, send one
line to the owner. Do a final 9-query field rescan before closing, in case a
fuzzing twin appeared (which would change the calculus regardless).

## Outputs of the spike

- `drivers/sensor_rm/` with the planted driver + the clean-twin build flag;
- `build/` entries that produced the binaries;
- a short `runs/spike_16-11.md` recording each box ticked/unticked, with the
  exact commands and the observed output (sanitizer summary, client error).

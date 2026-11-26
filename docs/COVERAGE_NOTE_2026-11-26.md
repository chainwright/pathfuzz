# Edge coverage on QNX 8.0 under QEMU — what works (26.11.2026)

De-risk result for engine parity. **Edge-coverage feedback works on the target.**

## Toolchain reality

qcc's GCC 12.2 does **not** accept `-fsanitize-coverage=trace-pc-guard` (that is
a Clang option). The valid arguments are `trace-pc` and `trace-cmp`:

    cc1: valid arguments to '-fsanitize-coverage=' are: trace-cmp trace-pc

So Pathfuzz uses GCC's `-fsanitize-coverage=trace-pc`: the compiler inserts a
call to `__sanitizer_cov_trace_pc(void)` at every edge. Our runtime
(`drivers/common/cov_rt.c`, clean-room from the public SanitizerCoverage docs)
identifies the edge by the caller's return address and folds it AFL-style into a
64 KiB hit map in POSIX shared memory, so a separate process
(`drivers/common/cov_read.c`) can snapshot and reset it between executions and
the map survives the target being killed.

## Proof (committed-tool build, QEMU x86_64, TCG)

A trivial instrumented program (`if`/loop) linked with `cov_rt.o`, run with ASLR
off (`on -ad`, so the PC hash is stable across respawns):

    $ on -ad ./covprobe ; ./cov_read sum
    EDGES=6 HITS=12
    # run again
    $ on -ad ./covprobe ; ./cov_read sum
    EDGES=6 HITS=24

Distinct edge buckets are **stable** across runs (6 → 6); only the hit totals
accumulate (the reader resets between executions in the live loop). That is the
signal a coverage-guided loop needs: "did this input reach a bucket not seen
before".

## Consequence for the design

- Instrument the target under test with `-fsanitize-coverage=trace-pc` + link
  `cov_rt.o`; run it with ASLR off.
- The coverage-guided loop resets the map, sends one message, reads the new
  buckets, and keeps the input in the corpus if it hit a bucket the corpus had
  not covered.
- `trace-cmp` callbacks are accepted by the runtime (so a cmplog build links)
  but are a planned step, not used by the edge map yet.

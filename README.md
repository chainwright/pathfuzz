# Pathfuzz

**You maintain a QNX 8.0 resource manager. Pathfuzz tells you what one malformed
message costs the real-time loop next to it, hands you a one-file reproducer,
proposes a guard, and proves by replay that the guard works.**

Point it at a resource manager and its message header. It reads the message
layout from the header (checked against `qcc`), runs a coverage-guided loop of
malformed messages against the driver, and for anything that makes the driver
exit or stop answering it:

1. shrinks the message to the smallest one that still reproduces it and writes
   a standalone `.c` you can build with `qcc` and run without the tool;
2. measures what that one message costs a healthy 1 kHz client on the same
   system, against a quiet baseline (median and range over repeated runs);
3. emits a guard (length checks for the devctl handler), rebuilds the driver
   with it, and replays the unchanged reproducer to show it is now rejected
   while valid messages still pass;
4. writes an acceptance pack with a verdict you can gate on.

```sh
# from a fresh clone, no QNX SDK needed:
PYTHONPATH=src python3 -m pathfuzz.cli extract  tests/fixtures/sensor_msg.h
PYTHONPATH=src python3 -m pathfuzz.cli campaign --dry-run tests/fixtures/sensor_msg.h
PYTHONPATH=src python3 -m pathfuzz.cli report   runs/cov_20261127-032543Z/results.json --html report.html
PYTHONPATH=src python3 -m pathfuzz.cli timeline acceptance/sensor_rm/timeline/lanes.json
PYTHONPATH=src python3 -m pathfuzz.cli accept   --target targets/sensor_rm.json --budget 5 \
    --from-run runs/cov_20261127-032543Z --out /tmp/acceptance      # exit code 1 = REJECT
```

The last three commands re-read a committed live run. Nothing is re-measured;
you get the same report, timeline and verdict from the recorded evidence. With
the SDK and a QEMU guest, drop `--from-run` and the tool runs everything live.

What the committed run found (`acceptance/sensor_rm/`, QEMU TCG, emulated,
budget 5 missed deadlines per message):

| one message | bystander missed 1 ms deadlines, median (range), 10 runs | quiet baseline | after the guard |
|---|---:|---:|---:|
| finding 1: driver stops answering | 1971 (1966–1984) | 4 (1–13) | 4.5 (0–9) |
| finding 2: driver exits | 24 (21–29) | 4 (2–9) | 4.5 (1–7) |
| a valid config message | 6 (2–13) | 5 (2–8) | n/a |

Verdict for the driver as delivered: REJECT. The same command on the clean twin
of that driver (`acceptance/sensor_rm_twin/`): 0 findings, ACCEPT.

The driver under test is our own, with a planted defect. See "Honest scope".

- **Category:** Developer Tooling & Host Tools (a host tool on macOS/Linux that
  tests software targeting QNX 8.0).
- **Target platform:** QNX SDP 8.0 on QEMU (x86_64), built with `qcc` (GCC 12.2).
- **Licence:** Apache-2.0 (see `LICENSE`).

## Install

```sh
pip install -e .            # then: pathfuzz extract ...   (needs pip >= 21.3)
# or, with no install at all:
PYTHONPATH=src python3 -m pathfuzz.cli ...
make test                   # 105 stdlib-unittest tests, no SDK
./build/check_quickstart.sh # the block above, checked end to end
```

## What a "finding" is

A finding is decided by execution, never by a field label or a model guess:

- **crash**: the driver process exits on a signal. Where a core exists, QNX
  `dumper` and `ntox86_64-gdb` attribute it to a source line. No sanitizer
  report is used: ASan builds of the resource manager fault at start-up in this
  setup (`docs/ASAN_OPEN_ITEM.md`).
- **hang**: after the message, a valid probe gets no reply within 500 ms. The
  process is still alive, so there is no core and no source line.

A finding is reported only once it has a one-message reproducer. Every distinct
finding in a run is minimised and replayed; inputs that hit the same crash site
are grouped so each defect is priced once.

## The deadline budget

`target.json` carries a budget: how many 1 ms deadlines one message may cost a
bystander. The bystander is a 1 kHz SCHED_FIFO client that sends the target's
own valid probe every period. A deadline is missed when its request fails or
takes longer than 1 ms from issue to reply.

Under emulation the quiet baseline is not zero (a median of 4 to 6 misses in a
3 s run here), so the cost charged to a message is the median with the message minus the
median of the baseline. The range is printed next to every median.

`pathfuzz timeline` shows the same thing tick by tick, for two loops at once.
Lane A talks to the driver under test. Lane B is the same loop against an
independent healthy driver and never touches the one under test.

```
Finding 2 (crash) — build as delivered
    |                                v                                                             |  v = message delivered
A   |...........l.l..................X.................................l.....l........l............|  ok 2976  late 6  fail 18
B   |..........l..l....................................................l..............l............|  ok 2994  late 6  fail 0
    32 ms per column · . on time  l late  X failed · QEMU TCG, emulated
    |                    v                                                                           |  v = message delivered
A   |....................XXXXXXXXXXXXXXXXXXl.........................................................|
B   |................................................................................................|
    1 ms per column, 20 ms before to 76 ms after the message
```

In the committed run, lane A lost 18 ticks when the driver exited and recovered
16.5 ms later, after the supervisor restarted it. When the driver stopped
answering instead, lane A stayed out for the rest of the run (1968 ticks),
because nothing restarts a process that is still alive. Lane B had no failed
request in any run. After the guard, lane A had none either. The late ticks
that remain show up in both lanes and in quiet runs; that is the emulator, and
it is drawn as measured. The HTML report has the full timelines.

## Harden and prove

For each finding the tool compares the minimised message with the layout and
looks for a broken length contract: a length field larger than the buffer it
governs, or larger than the bytes that actually arrived. From that it writes
`pf_guard.h`, a few lines of validation to run before the handler reads the
payload:

```c
if (m->nbytes > sizeof(m->data))
    return EINVAL;   /* nbytes exceeds the buffer it governs */
if (m->nbytes > received - offsetof(struct sensor_config, data))
    return EINVAL;   /* nbytes exceeds the bytes received */
```

Then it proves the guard by execution. The driver is rebuilt with the guard
(`-DPF_GUARD_H=...`, an opt-in hook in our driver), the unchanged reproducer is
replayed three times, the valid seeds are sent, and the bystander cost is
measured again. "Proved" means all of: the reproducer gets an error reply and
the driver keeps answering; valid messages are still accepted; the bystander's
median excess is inside the budget.

What this is not: a proof for all inputs, or a fix for a driver you cannot
rebuild. A finding that breaks no contract the header can express gets no guard
and is reported as not covered.

## The acceptance pack

```sh
pathfuzz accept --target targets/sensor_rm.json --budget 5      # live; exit 0 / 1 / 2
```

writes `acceptance/` with:

- `record.json`: tool commit (at measurement time and at pack time), guest and
  toolchain versions, SHA-256 of the
  image, binaries, header, seeds, reproducers and guard; the campaign; findings;
  the bystander table (median and range); fix-proof results; limits; what is not
  built.
- `report.html`: one self-contained page with the verdict, coverage over time,
  the tick timelines, findings with reproducer and source line, the bystander
  table and the fix proof.
- `reproducers/*.c`, `guards/pf_guard.h`, `timeline/` (raw per-tick logs).

Exit code 0 is ACCEPT (no finding in the executed inputs and every priced
message inside the budget), 1 is REJECT, 2 is INCONCLUSIVE (nothing measured).
A proved guard does not turn REJECT into ACCEPT: the delivered build has to be
rebuilt and tested again. The pack is a test record against a stated budget. It
is not a certificate and makes no statement about any standard.

## Honest scope and prior art

Message fuzzing on QNX is not new. The publicly available QNXSecurity tools by
Plaskett & Geshev (IPCFuzz, MsgFuzz, PPSFuzz, SyscallFuzz; MWR) fuzz QNX IPC and
target system managers such as PROCMGR and PATHMGR. We do not claim to be first.
Other entries in this contest also fuzz QNX 8.0 resource managers. What differs
here is what happens after a finding: it is priced against a real-time
neighbour, handed over as a standalone `.c`, and closed with a guard that is
proved by replay.

Every result in this repository comes from our own test driver
(`drivers/sensor_rm/`), which has one planted length-handling defect, and from
its clean twin. No unmodified SDP service has been run yet.

### Built today (ran on QNX 8.0 in QEMU, x86_64, TCG)

1. **Message layout from the header, compiler-proved.** Field offsets, sizes and
   `devctl` command codes are computed from the driver's header and checked
   against `qcc` with a generated `_Static_assert` file (`layout.py`,
   `extractor.py`).
2. **Coverage-guided loop.** The target is built with
   `qcc -fsanitize-coverage=trace-pc` and our own edge runtime
   (`drivers/common/cov_rt.c`; `trace-pc-guard` is Clang-only and absent from
   this GCC, see `docs/COVERAGE_NOTE_2026-11-26.md`). An on-target agent
   (`pf_agent.c`) executes inputs; the host keeps a favoured corpus and the
   edges-over-time curve (`engine.py`, `cov_runner.py`, `corpus.py`,
   `coverage.py`).
3. **Two generators.** A deterministic one-field generator (`campaign.py`) and
   a field-aware havoc mutator over the proved layout (`mutator.py`).
4. **Stateful sequences.** `open`/`close`/`devctl`/`io_write`/`io_read` over up
   to four connections (`sequence.py`); the `io_*` handlers are real and
   bounds-checked.
5. **Oracles by execution**: crash with a `dumper` core and gdb backtrace to a
   source line (`backtrace.py`), and hang by probe timeout.
6. **Every distinct finding minimised** to a one-message `.c`, replayed on a
   fresh driver and on the clean twin (`confirm.py`, `minimiser.py`).
7. **Bystander cost, median and range**, against a quiet baseline, for every
   finding and for the valid seed messages (`confirm.py`, `report.py`,
   `drivers/common/rt_client.c`).
8. **Per-tick deadline timeline, two lanes**: `rt_client` logs every tick in
   memory and writes the log after the loop; the host draws a terminal strip
   and an SVG timeline (`timeline.py`, `pathfuzz timeline`).
9. **Harden and prove**: guard emitted from the finding and the layout, proved
   by replay on the rebuilt driver (`harden.py`).
10. **One-page HTML report** (`html_report.py`, `pathfuzz report --html`).
11. **Acceptance pack and verdict** (`accept.py`, `pathfuzz accept`), live or
    re-evaluated offline from a recorded run.
12. **`target.json`** so the same engine runs against another header-based
    resource manager (`targetspec.py`, `targets/`).

### Planned, not built

These do not exist in code. They are not part of any claim above.

- **`secpol` fragment for binary-only drivers.** We tried it on 26 Nov: a small
  policy (driver type, client type, one `channel connect` rule) compiles with
  the SDK's `secpolcompile`, but it cannot be enforced on our guest. The image
  was built without security policies, so `on -T` finds no
  `/proc/boot/secpol.bin`, and pushing a policy at run time left the guest
  refusing new logins until reboot. It needs an image built with
  `mkqnximage --secpol`, with every system service typed. Not done, so no
  fragment is emitted and none is claimed.
- **Restart of a driver that stops answering.** The supervisor is a shell loop
  that restarts a process that exited. A watchdog or a PLMS-supervised restart
  is not built, which is why the hang finding stays out until the run ends.
- **Budget overrun as a finding inside the campaign loop.** The budget is
  applied to findings and to the valid seed messages. Messages that neither
  crash nor hang the driver are not priced one by one.
- **Guards beyond length contracts.** The guard generator covers a length or
  count field against the array it governs and against the bytes received.
  Offset checks, state-dependent checks and the `io_*` paths are not generated.
- **A CI gate with SARIF/JUnit output.** The hosted CI runs the unit tests and
  re-checks the committed evidence; it has no QNX and no QEMU.
- **ASan / UBSan oracle.** Unusable in this setup (`docs/ASAN_OPEN_ITEM.md`).
- **`trace-cmp` / cmplog.** The runtime accepts the callbacks and ignores them.
- **AI header labeller.** No model is used anywhere. Field roles come from a
  deterministic name heuristic, which is what the unit tests pin.
- **Unmodified SDP services and third-party drivers.** Not run. This needs a
  headerless raw mode and the private-disclosure flow (`targets/README.md`).
- **More planted defect classes.** One planted defect exists (a trusted length
  on `devctl`); it shows up as two findings because a moderate overrun corrupts
  the driver's state and a large one faults.
- **Hardware timing.** Every number here is from an emulator.

## Why it matters

QNX's own 8.0 System Security Guide names improper length checking and improper
permission checking as the main sources of resource-manager vulnerabilities, and
says the `devctl` `nbytes` value should not be trusted to determine message
length. Pathfuzz varies the length, offset, count and reserved fields of
`devctl` messages; permission checking is not tested.

This is not hypothetical on 8.0. CVE-2026-54436 (published 10 Nov 2026) is a
heap buffer overflow in the io-char `devctl` handler on QNX SDP 8.0, the same
bug class as our planted case (CWE-122; BlackBerry KB
support.blackberry.com/pkb/s/article/141341). We cite it; we do not reproduce
it. QNX ships in 275M+ vehicles (vendor figure; see `CLAIMS.md`). On a real-time
system the question after "did it crash" is "what did it cost the loop that had
a deadline", and that is the number Pathfuzz reports.

## Measured (QEMU TCG, emulated)

From `runs/cov_20261127-032543Z` and `acceptance/sensor_rm/record.json`:

- Campaign: 300 executed inputs in 18.9 s (15.8/s, a fresh driver per input),
  42 edges, 12 raw findings, 11 reproduced, 2 distinct. Clean twin
  (`runs/cov_20261127-033452Z`): 300 inputs, 49 edges, 0 findings.
- Driver exits (finding 2): 24 missed deadlines (21–29) against a baseline of 4
  (2–9); outage until restart 18.4 ms (16.6–23.2). Attributed to
  `sensor_rm.c:75`.
- Driver stops answering (finding 1): 1971 missed (1966–1984); the outage runs
  to the end of the 3 s measurement.
- After the guard: both reproducers rejected 3/3 with `EINVAL`, both valid seeds
  accepted, missed deadlines 4.5 (0–9) and 4.5 (1–7) against baselines of 4 and
  5.5.

The guest runs under QEMU/TCG on Apple silicon with no hardware acceleration.
Absolute milliseconds will differ on hardware or under KVM. The result is the
contrast with the quiet baseline and with the clean twin, not the absolute
numbers. Earlier runs from 11 Nov and their caveats: `docs/SPIKE_RESULT_2026-11.md`.

## Repository map

```
src/pathfuzz/
  extractor.py   header -> message formats + field-role labels
  layout.py      byte layout + devctl codes from the header, checked by qcc
  campaign.py    one-field generator + campaign runner
  mutator.py sequence.py corpus.py coverage.py engine.py   the coverage-guided loop
  cov_runner.py  live coverage-guided run (target.json) -> results.json
  target.py      QEMU guest transport (ssh): single / replay / cost / lanes
  minimiser.py confirm.py backtrace.py   shrink, reproduce, attribute, price
  timeline.py    per-tick deadline log -> terminal strip + SVG timeline
  harden.py      finding -> guard -> proof by replay
  html_report.py one-page HTML report
  accept.py      acceptance pack + ACCEPT/REJECT exit code
  report.py      Markdown report, bystander statistics
  targetspec.py  target.json
  cli.py         extract / campaign / report / timeline / accept
tests/           unit tests (stdlib unittest)
drivers/         test driver with a planted defect + clean twin, agent, clients
targets/         target.json files
runs/            committed live runs (results, reproducers, tick logs)
acceptance/      committed acceptance packs (planted: REJECT, twin: ACCEPT)
build/           qcc / mkqnximage / QEMU scripts; check_quickstart.sh
tools/qnx-build/ the build container recipe
docs/            design notes, coverage note, spike result
JUDGES.md EVIDENCE.md CLAIMS.md
```

The extractor expects a preprocessed header (the output of `qcc -E`). For a
self-contained header it prepends a small prelude of fixed-width typedefs so
pycparser can read it directly.

## Build and run (target side)

Needs QNX SDP 8.0 and the Linux host tools (install via the QNX Software
Center). On macOS the host tools run in the `qnx-build` container:

```sh
tools/qnx-build/create-container.sh   # build the container (once, after SDP is installed)
make image                            # mkqnximage -> qemu-target/vm-x86_64 (PF_TARGET_DIR)
build/qemu_run.sh start && build/qemu_run.sh wait
pathfuzz campaign --target targets/sensor_rm.json --execs 300 --rt-runs 10
pathfuzz accept   --target targets/sensor_rm.json --budget 5
build/qemu_run.sh stop
```

A full `accept` on the planted driver takes about nine minutes here, most of it
the repeated 3 s bystander measurements. The QEMU image is a multi-GB build
artefact, built locally and never committed.

To aim it at your own driver, copy `targets/sensor_rm.json` and see
`targets/README.md`. The fix proof needs a way to rebuild your driver with the
generated header; `guard.build` in `target.json` is that command.

## Reporting

Findings in third-party or QNX-shipped code are reported privately to the
vendor's security contact. In public the repository states only counts ("N
found, N reported"); `accept` honours this with `"private_findings": true`. We
do not publicly test other contest entries.

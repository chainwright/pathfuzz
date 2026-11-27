# Pathfuzz

**You maintain a QNX 8.0 resource manager. Pathfuzz tells you what one malformed
message costs the real-time loop next to it, hands you a one-file reproducer,
proposes a guard, and proves by replay that the guard works.**

Point it at a resource manager and its message header. It reads the message
layout from the header (checked against `qcc`), runs a coverage-guided loop of
malformed messages against the driver, and for anything that makes the driver
exit or stop serving it:

1. shrinks the message to the smallest one that still reproduces it and writes
   a standalone `.c` you can build with `qcc` and run without the tool;
2. measures what that one message costs a healthy 1 kHz client on the same
   system, against a quiet baseline (median and range over repeated runs);
3. emits a guard (length and window checks for the devctl handler), rebuilds
   the driver with it, and replays the unchanged reproducer to show it is now
   rejected while valid messages still pass;
4. writes an acceptance pack with a verdict you can gate on.

During the measurements the driver runs under a small supervisor that restarts
it when it exits and when it stops serving, so the cost you see is the cost
with a restart in place, and the report also says what the same message costs
without one.

```sh
# from a fresh clone, no QNX SDK needed:
PYTHONPATH=src python3 -m pathfuzz.cli extract  tests/fixtures/sensor_msg.h
PYTHONPATH=src python3 -m pathfuzz.cli campaign --dry-run tests/fixtures/sensor_msg.h
PYTHONPATH=src python3 -m pathfuzz.cli report   runs/cov_20261127-043556Z/results.json --html report.html
PYTHONPATH=src python3 -m pathfuzz.cli timeline acceptance/sensor_rm/timeline/lanes.json
PYTHONPATH=src python3 -m pathfuzz.cli accept   --target targets/sensor_rm.json --budget 5 \
    --from-run runs/cov_20261127-043556Z --out /tmp/acceptance      # exit code 1 = REJECT
```

The last three commands re-read a committed live run. Nothing is re-measured;
you get the same report, timeline and verdict from the recorded evidence. With
the SDK and a QEMU guest, drop `--from-run` and the tool runs everything live.

What the committed runs found (`acceptance/`, QEMU TCG, emulated, budget 5
missed deadlines per message, 10 runs per row):

| one message | bystander missed 1 ms deadlines, median (range) | quiet baseline | after the guard |
|---|---:|---:|---:|
| `sensor_rm` finding 1: driver stops serving, the watchdog restarts it | 39.5 (36–49) | 3 (1–5) | 4 (0–15) |
| the same message with no watchdog (reference) | 1969 (1956–1980) | 2.5 (0–6) | n/a |
| `sensor_rm` finding 2: driver exits | 15 (10–20) | 4.5 (1–7) | 4 (0–9) |
| `logbuf_rm` finding 1: driver exits | 15.5 (13–22) | 5.5 (0–11) | 2 (1–6) |
| a valid `sensor_config` message | 2 (0–6) | 3.5 (0–7) | n/a |
| a valid `logbuf_put` message | 2.5 (1–5) | 2 (0–8) | n/a |

Verdict for both drivers as delivered: REJECT. The same command on the clean
twin of each (`acceptance/sensor_rm_twin/`, `acceptance/logbuf_rm_twin/`): 0
findings, ACCEPT.

The drivers under test are our own, each with one planted defect. See "Honest
scope".

- **Category:** Developer Tooling & Host Tools (a host tool on macOS/Linux that
  tests software targeting QNX 8.0).
- **Target platform:** QNX SDP 8.0 on QEMU (x86_64), built with `qcc` (GCC 12.2).
- **Licence:** Apache-2.0 (see `LICENSE`).

## Install

```sh
pip install -e .            # then: pathfuzz extract ...   (needs pip >= 21.3)
# or, with no install at all:
PYTHONPATH=src python3 -m pathfuzz.cli ...
make test                   # 157 stdlib-unittest tests, no SDK
./build/check_quickstart.sh # the block above, checked end to end
```

## What a "finding" is

A finding is decided by execution, never by a field label or a model guess:

- **crash**: the driver process exits on a signal. Where a core exists, QNX
  `dumper` and `ntox86_64-gdb` attribute it to a source line. No sanitizer
  report is used: ASan builds of the resource manager fault at start-up in this
  setup (`docs/ASAN_OPEN_ITEM.md`).
- **stops serving** (called `hang` in the records): after the message, a valid
  probe is not answered correctly within 500 ms. The process is still alive, so
  there is no core and no source line. In the committed finding the driver does
  not block: its state is damaged and it answers every valid request with an
  error (errno 2 or 25 as seen by the watchdog's heartbeat).

A finding is reported only once it has a one-message reproducer. Every distinct
finding in a run is minimised and replayed; inputs that hit the same crash site
are grouped so each defect is priced once.

## The deadline budget

`target.json` carries a budget: how many 1 ms deadlines one message may cost a
bystander. The bystander is a 1 kHz SCHED_FIFO client that sends the target's
own valid probe every period. A deadline is missed when its request fails or
takes longer than 1 ms from issue to reply.

Under emulation the quiet baseline is not zero (a median of 2 to 6 misses in a
3 s run here), so the cost charged to a message is the median with the message minus the
median of the baseline. The range is printed next to every median.

`pathfuzz timeline` shows the same thing tick by tick, for two loops at once.
Lane A talks to the driver under test. Lane B is the same loop against an
independent healthy driver and never touches the one under test.

```
Finding 1 (hang) — build as delivered
    |                               v r                                                            |  v = message delivered  r = driver restarted
A   |........l...........l..........XXX.......l.......................l..................l..l......|  ok 2956  late 8  fail 36
B   |........l....l......l......ll............l..........................................ll........|  ok 2992  late 8  fail 0
    32 ms per column · . on time  l late  X failed · QEMU TCG, emulated
    |                    v                                r                                          |  v = message delivered  r = driver restarted
A   |....................XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXl.......................................|
B   |................................................................................................|
    1 ms per column, 20 ms before to 76 ms after the message
Lane A: 2956 on time · 8 late · 36 failed — broke at the message, recovered after 36.1 ms
Lane B: 2992 on time · 8 late · 0 failed — no failed request
```

That is the message after which the driver stops serving. In this run lane A
lost 36 ticks; the watchdog declared the driver stuck 27 ms after the message
and restarted it, and lane A was answered again 36.1 ms after its first failed
request. When the driver exited instead (finding 2), lane A lost 10 ticks.
Lane B had no failed request in any run. After the guard, lane A had none
either. The late ticks that remain show up in both lanes and in quiet runs;
that is the emulator, and it is drawn as measured. The HTML report has the
full timelines.

## Recovery when a driver stops serving

A driver that exits is easy to restart. One that stays alive and stops serving
is not, and in week 2 that finding kept lane A down until the run ended. The
harness now runs the driver under its own supervisor, `pf_watchdog`
(`drivers/common/pf_watchdog.c`). It sends the target's valid probe as a
heartbeat every 10 ms with 20 ms to reply. After 3 failed replies in a row, or
one heartbeat call that never returns, it kills the driver and starts it again.
Every step is logged on the same clock as the tick logs.

For the `sensor_rm` finding, over 10 runs (`acceptance/sensor_rm/record.json`):

| | median (range) |
|---|---:|
| message to "declared stuck" | 31.3 ms (28.2–38.2) |
| driver killed to answering again | 9.4 ms (8.6–11.1) |
| outage seen by the 1 kHz bystander | 38.4 ms (34.9–45.6) |
| runs where the driver was restarted | 10 of 10 |
| restarts in the quiet baseline runs | 0 |

Without the watchdog the same message costs 1969 missed deadlines and the
driver is still down at the end of all 10 runs. The times above follow from
the three settings in `target.json` and from the emulator; they are not a
property of the driver.

Why not QNX's own supervisor: PLMS ships in this SDP, but its monitor expects
the supervised process to send the heartbeat itself through `libplms`. A
driver handed over as a binary does not do that, so the harness probes from
outside. `pf_watchdog` is a test fixture standing in for a health monitor.

`build/watchdog_selfcheck.sh` tests the fixture on a case the demo drivers do
not produce: a healthy driver frozen with `SIGSTOP`. No heartbeat fails there.
The call stays REPLY-blocked and its timeout does not bring it back, so only
the "call never returned" rule recovers the driver (118 to 128 ms in three
runs). Record: `docs/WATCHDOG_SELFCHECK_2026-11-26.md`.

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

Some bounds are not in the message struct at all. The second demo driver,
`logbuf_rm`, stores a record at `offset` inside a 256-byte store. Its length
field is checked correctly; the planted build then computes `offset + nbytes`
in 32 bits, and a large offset wraps the sum back under the limit. No length
contract is broken, so the header alone gives the tool nothing to guard. One
line in `target.json` names the window (`contracts`, see `targets/README.md`),
and the guard asks the question without a sum that can overflow:

```c
_Static_assert(LOGBUF_CAPACITY == 256, "target.json limit differs from LOGBUF_CAPACITY in the header");
...
if (m->offset > LOGBUF_CAPACITY || m->nbytes > LOGBUF_CAPACITY - m->offset)
    return EINVAL;   /* offset + nbytes leaves the window */
```

It was proved the same way: reproducer rejected 3/3, both valid seeds accepted,
bystander cost 2 (1–6) against a baseline of 3.

What this is not: a proof for all inputs, or a fix for a driver you cannot
rebuild. A finding that breaks no contract the header or `target.json` can
express gets no guard and is reported as not covered.

## Confinement with a security policy

A guard needs the source. For a driver you cannot rebuild, QNX security
policies can at least narrow who may reach it. `build/make_secpol_image.sh`
builds a second QNX 8.0 image the SDP's own way (`mkqnximage --secpol=develop`
to record what the booted system needs, then `--secpol=secure --policy=...`),
with a hand-written fragment for the demo driver (`build/secpol/pathfuzz.secpol`).
`build/secpol_check.sh` then decides ten checks by execution on the booted
image. Everything runs as uid 0; only the policy type differs.

- The policy is loaded and enforcing, and the driver runs as `pf_driver_t`.
- A `pf_client_t` process sends the valid probe and gets a normal reply.
- A `pf_other_t` process, and the root login shell, are refused at `open`
  (errno 1).
- The driver type cannot register a second path (`resmgr_attach: Permission
  denied`); the same binary under a type that is allowed that path can.
- The recorded reproducer of the "driver exits" finding, sent from
  `pf_other_t`, never reaches the planted build, which keeps serving.
- The same message from `pf_client_t` still stops the planted build.

The last check is the limit, shown on purpose: a policy narrows who can send a
message. It does not repair the handler. The same script fails on the
non-enforcing image, which is how we know the refusals come from the policy.
Logs: `docs/secpol_evidence_2026-11-26/`.

## The acceptance pack

```sh
pathfuzz accept --target targets/sensor_rm.json --budget 5      # live; exit 0 / 1 / 2
pathfuzz accept --target targets/logbuf_rm.json --budget 5
```

writes `acceptance/` with:

- `record.json`: tool commit (at measurement time and at pack time), guest and
  toolchain versions, SHA-256 of the
  image, binaries, header, seeds, reproducers and guard; the campaign; findings;
  the bystander table (median and range) with the recovery statistics; fix-proof
  results; limits; what is not built.
- `report.html`: one self-contained page with the verdict, coverage over time,
  the tick timelines, findings with reproducer and source line, the bystander
  table, recovery after each finding and the fix proof.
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

Every result in this repository comes from our own two test drivers and their
clean twins. `drivers/sensor_rm/` has one planted length-handling defect, and
`drivers/logbuf_rm/` has one planted window check that wraps. No unmodified
SDP service has been run yet.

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
9. **Harden and prove**: guard emitted from the finding and the layout (length
   contracts) or from a window contract named in `target.json`, proved by
   replay on the rebuilt driver (`harden.py`).
10. **One-page HTML report** (`html_report.py`, `pathfuzz report --html`).
11. **Acceptance pack and verdict** (`accept.py`, `pathfuzz accept`), live or
    re-evaluated offline from a recorded run.
12. **`target.json`** so the same engine runs against another header-based
    resource manager (`targetspec.py`, `targets/`). Two drivers run through it.
13. **Recovery when a driver stops serving**: the harness watchdog, recovery
    statistics per finding, a no-watchdog reference, the restart marked on the
    timeline (`pf_watchdog.c`, `watchdog.py`), and a live self-check of the
    watchdog on a frozen driver (`build/watchdog_selfcheck.sh`).
14. **A second planted defect class** in its own driver with a clean twin
    (`drivers/logbuf_rm/`): found by the campaign, attributed to
    `logbuf_rm.c:76`, guarded, proved, REJECT; twin ACCEPT.
15. **A security-policy image that confines the demo driver**, built with
    `mkqnximage --secpol`, and a ten-point live check of what it blocks
    (`build/make_secpol_image.sh`, `build/secpol_check.sh`, `build/secpol/`).
16. **Host checks under GCC and Clang**: the guard compile tests build with
    every host compiler found, and `build/check_host_gcc.sh` runs the suite in
    a Linux container (`docs/CI_LOCAL_2026-11-26.md`).

### Planned, not built

These do not exist in code. They are not part of any claim above.

- **Generating the security policy.** The policy fragment is hand-written for
  the demo driver. The tool does not derive one from `target.json`, and the
  acceptance pack does not include one. The bystander cost was not measured on
  the policy image, and only the non-instrumented builds ran under it.
- **PLMS-supervised restart.** Not used, for the reason given above. A driver
  that links `libplms` and sends its own heartbeat could be supervised that
  way; we have not built or measured it.
- **A finding where the driver goes silent.** Neither demo driver blocks. The
  silent case is exercised only by the watchdog self-check, where a client that
  is already waiting for a reply is not freed by its own timeout.
- **Budget overrun as a finding inside the campaign loop.** The budget is
  applied to findings and to the valid seed messages. Messages that neither
  crash nor hang the driver are not priced one by one.
- **Guards beyond length and window contracts.** The generator covers a length
  or count field against the array it governs and against the bytes received,
  and an offset+length window whose limit you name in `target.json`. It does
  not find such a limit by itself, and state-dependent checks and the `io_*`
  paths are not generated.
- **A CI gate with SARIF/JUnit output.** The hosted CI workflow runs the unit
  tests and re-checks the committed evidence; it has no QNX and no QEMU. It has
  never run on GitHub (nothing is pushed). Locally `act` ran it: the Python 3.12
  leg passed, the 3.9 leg stopped inside `setup-python` on the arm64 runner
  image, and the same steps pass on 3.9 in a plain container
  (`docs/CI_LOCAL_2026-11-26.md`).
- **ASan / UBSan oracle.** Unusable in this setup (`docs/ASAN_OPEN_ITEM.md`).
- **`trace-cmp` / cmplog.** The runtime accepts the callbacks and ignores them.
- **AI header labeller.** No model is used anywhere. Field roles come from a
  deterministic name heuristic, which is what the unit tests pin.
- **Unmodified SDP services and third-party drivers.** Not run. This needs a
  headerless raw mode and the private-disclosure flow (`targets/README.md`).
- **More planted defect classes.** Two of the ten planned cases exist
  (`docs/case_set_plan.md`, #1 and #8): a trusted length and a wrapping window
  check, both on `devctl`. The first shows up as two findings because a
  moderate overrun damages the driver's state and a large one faults.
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

From `acceptance/*/record.json` (runs `runs/cov_20261127-043556Z`, `-044617Z`,
`-044748Z`, `-045157Z`; 10 runs per bystander measurement):

- `sensor_rm` campaign: 300 executed inputs in 19.0 s (15.8/s, a fresh driver
  per input), 42 edges, 12 raw findings, 11 reproduced, 2 distinct. Clean twin:
  300 inputs, 49 edges, 0 findings.
- `logbuf_rm` campaign: 300 inputs in 19.0 s, 30 edges, 1 raw finding, 1
  reproduced. Clean twin: 300 inputs, 31 edges, 0 findings.
- `sensor_rm`, driver stops serving (finding 1): 39.5 missed deadlines (36–49)
  against a baseline of 3 (1–5) with the watchdog; bystander outage 38.4 ms
  (34.9–45.6). With no watchdog: 1969 (1956–1980), still out at the end of
  10/10 runs.
- `sensor_rm`, driver exits (finding 2): 15 missed (10–20) against 4.5 (1–7);
  outage 14.6 ms (12.4–17.8). Attributed to `sensor_rm.c:75`.
- `logbuf_rm`, driver exits (finding 1): 15.5 missed (13–22) against 5.5
  (0–11); outage 14.4 ms (11.2–25.3). Attributed to `logbuf_rm.c:76`.
- After the guards: all three reproducers rejected 3/3 with `EINVAL`, the valid
  seeds accepted; missed deadlines 4 (0–15) and 4 (0–9) on `sensor_rm`, 2 (1–6)
  on `logbuf_rm`, against baselines of 2.5, 2 and 3.
- Measurement conditions that matter: the driver runs under `pf_watchdog`
  (10 ms / 20 ms / 3), and the system core dumper is stopped. With the dumper
  running, a faulting driver took about 35 to 47 ms to exit instead of about
  3, because the core is written first (two trial runs, not part of the
  committed evidence).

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
  watchdog.py    supervisor event log -> recovery statistics
  harden.py      finding -> guard (length / window contract) -> proof by replay
  html_report.py one-page HTML report
  accept.py      acceptance pack + ACCEPT/REJECT exit code
  report.py      Markdown report, bystander statistics
  targetspec.py  target.json
  cli.py         extract / campaign / report / timeline / accept
tests/           unit tests (stdlib unittest)
drivers/         two test drivers (planted defect + clean twin each), agent,
                 clients, pf_watchdog
targets/         target.json files
runs/            committed live runs (results, reproducers, tick logs)
acceptance/      committed acceptance packs (2 planted: REJECT, 2 twins: ACCEPT)
build/           qcc / mkqnximage / QEMU scripts; check_quickstart.sh,
                 check_host_gcc.sh, watchdog_selfcheck.sh
build/secpol/    security policy for the demo driver; ../secpol_check.sh
tools/qnx-build/ the build container recipe
docs/            design notes, coverage note, spike result, secpol evidence,
                 watchdog self-check, local CI record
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
build/watchdog_selfcheck.sh           # optional: the supervisor on a frozen driver
build/qemu_run.sh stop

# the security-policy image is a separate VM (see build/secpol/README.md)
build/make_secpol_image.sh secure
PF_VM_DIR=$PF_TARGET_DIR/vm-x86_64-secpol PF_SSH_PORT=10023 build/qemu_run.sh start
build/secpol_check.sh
```

A full `accept` takes about ten minutes on `sensor_rm`, four on `logbuf_rm` and
under two on a clean twin here, most of it the repeated 3 s bystander
measurements. The QEMU image is a build artefact of a few hundred MB, built
locally and never committed.

To aim it at your own driver, copy `targets/sensor_rm.json` and see
`targets/README.md`. The fix proof needs a way to rebuild your driver with the
generated header; `guard.build` in `target.json` is that command.

## Reporting

Findings in third-party or QNX-shipped code are reported privately to the
vendor's security contact. In public the repository states only counts ("N
found, N reported"); `accept` honours this with `"private_findings": true`. We
do not publicly test other contest entries.

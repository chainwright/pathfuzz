# Pathfuzz

**You maintain a QNX 8.0 resource manager. Pathfuzz tells you what one
malformed message costs the real-time loop next to it — and hands you a
one-file reproducer you can run without the tool.**

Point it at a resource manager and its message header. It derives the message
layout from the header (checked against `qcc`) and runs a coverage-guided loop
of malformed messages and multi-step sequences against the driver, and for
anything that makes the server crash or stop answering it:

1. shrinks the message to the smallest single message that still reproduces it,
   and emits a standalone `.c` you (or a vendor) can build with `qcc` and run;
2. measures what that one message costs a healthy 1 kHz client sharing the
   system — missed deadlines, longest blocked request, outage until restart —
   against a quiet baseline;
3. confirms a clean twin of the same driver is unaffected by the same message.

```sh
# from a fresh clone, no QNX SDK needed:
PYTHONPATH=src python3 -m pathfuzz.cli extract  tests/fixtures/sensor_msg.h
PYTHONPATH=src python3 -m pathfuzz.cli campaign --dry-run tests/fixtures/sensor_msg.h
PYTHONPATH=src python3 -m pathfuzz.cli report   runs/campaign_20261111-151712Z/results.json
```

What a real run produces (from the committed run above, QEMU TCG, emulated):

| target | sent | findings | with reproducer |
|---|---:|---:|---:|
| planted driver | 21 | 5 | 1 |
| clean twin | 21 | 0 | 0 |

and, for the minimised finding, a 16-byte reproducer and its real-time cost
(125–148 missed 1 ms deadlines vs a 0–1 baseline; see "Measured", below).

- **Category:** Developer Tooling & Host Tools (a host tool on macOS/Linux that
  tests software targeting QNX 8.0).
- **Target platform:** QNX SDP 8.0 on QEMU (x86_64), built with `qcc` (GCC 12.2).
- **Licence:** Apache-2.0 (see `LICENSE`).

## Install

```sh
pip install -e .            # then: pathfuzz extract ...   (needs pip >= 21.3)
# or, with no install at all:
PYTHONPATH=src python3 -m pathfuzz.cli ...
make test                   # 25 stdlib-unittest tests, no SDK
```

## What a "finding" is

A finding is decided by **execution**, never by a field label or a model guess:

- **crash** — the driver exits on a signal (observed as an abnormal exit). We do
  not use a sanitizer report: ASan builds of the resource manager fault at
  start-up in this setup, so no sanitizer backtrace is claimed (see
  `docs/ASAN_OPEN_ITEM.md`).
- **hang** — a valid probe message gets no reply within 500 ms (implemented;
  not yet triggered by any test case).

…and a finding is only reported once it has a **one-message reproducer**. Every
distinct finding in a run is minimised and reproduced; duplicates that minimise
to the same message are collapsed so each is priced once.

## Honest scope and prior art

Message fuzzing on QNX is **not new**. The publicly available (no licence file)
QNXSecurity tools by Plaskett & Geshev (IPCFuzz, MsgFuzz, PPSFuzz, SyscallFuzz;
MWR) fuzz QNX IPC and target system managers such as PROCMGR and PATHMGR. We do
not claim to be first, and we do not claim novelty for "fuzzing QNX". Within
this contest, other entries also fuzz QNX 8.0 resource managers; what differs
here is the three steps *after* a finding — price it against a real-time
neighbour, hand it over as a standalone `.c`, and (planned) prove a fix.

What is built here, and what is not, is listed plainly below rather than implied.

### Built today (ran on QNX 8.0 in QEMU, x86_64, TCG)

1. **Message layout from the header, compiler-proved.** The driver's own message
   structs are read from its C header; field byte offsets, sizes, and the
   `devctl` command codes are computed and then **checked against `qcc`** with a
   generated `_Static_assert` file, so the layout is proven, not trusted
   (`src/pathfuzz/layout.py`, `extractor.py`).
2. **Coverage-guided loop.** The target under test is instrumented with
   `qcc -fsanitize-coverage=trace-pc` and our own edge runtime
   (`drivers/common/cov_rt.c`, an AFL-style caller-PC hit map in shared memory;
   `trace-pc-guard` is Clang-only and absent from this GCC — see
   `docs/COVERAGE_NOTE_2026-11-26.md`). An on-target agent
   (`drivers/common/pf_agent.c`) executes inputs and reports new/total edges; the
   host keeps a favoured corpus (`corpus.py`) and the edges-over-time curve
   (`coverage.py`), and drives the loop (`engine.py`, `cov_runner.py`).
3. **Two generators.** A deterministic one-field generator (every candidate is
   one field off a valid seed — explainable; `campaign.py`) and a field-aware
   havoc mutator over the compiler-proved layout (`mutator.py`).
4. **Stateful multi-connection sequences.** `open`/`close`/`devctl`/`io_write`/
   `io_read` over up to four connection slots (`sequence.py`, executed by
   `pf_agent`); `io_write`/`io_read` are real, bounds-checked handlers
   (`drivers/sensor_rm/sensor_rm.c`).
5. **Oracles, by execution.** Crash (abnormal exit / server-gone, with a
   `dumper` core → `ntox86_64-gdb` backtrace attributing the fault to a source
   line, `backtrace.py`) and hang (a valid probe gets no timely reply). ASan is
   not used (see `docs/ASAN_OPEN_ITEM.md`).
6. **Every distinct finding minimised** to a one-message `.c` reproducer, built
   with `qcc`, replayed on a fresh driver (same verdict) and the clean twin
   (harmless), then **priced**: the real-time cost of that one message to a
   healthy 1 kHz SCHED_FIFO client, median+range over repeated runs, with
   emulator wake-up jitter separated and labelled (`confirm.py`,
   `drivers/common/rt_client.c`).

### Planned, not built

These appear in the design docs and the roadmap but **do not exist in code yet**;
they are not part of any claim above.

- **Harden-and-prove.** Turning a finding into a guard patch or a `secpol`
  connection rule and replaying the reproducer to show it is rejected and the
  real-time cost is back inside budget. No `secpol` code exists yet.
- **ASan / UBSan oracle.** Unusable in this setup (see `docs/ASAN_OPEN_ITEM.md`);
  the crash oracle is the abnormal-exit signal on non-sanitizer builds.
- **`trace-cmp` / cmplog** to learn magic values: the runtime accepts the
  callbacks but does not yet use them to guide generation.
- **AI header labeller.** No model is used today; field roles come from a
  deterministic name heuristic (that is what the unit tests pin). A
  model-assisted labeller is planned (`docs/format_extractor_design.md` §AI role).
- **Targets beyond the planted driver.** One planted defect class plus its clean
  twin exist; unmodified SDP targets are next.
- **Planted `io_write`/`io_read` defects.** The `io_*` paths are exercised as
  functional, bounds-checked handlers; the demonstrated defects are on the
  `devctl` path (a char device's `io_write` is streaming, so its offset does not
  carry a client index the way a `devctl` message does).

## Why it matters

QNX's own 8.0 System Security Guide names improper length checking and improper
permission checking as the main sources of resource-manager vulnerabilities, and
says the `devctl` `nbytes` value should not be trusted to determine message
length. Pathfuzz automatically varies the length, offset, count and reserved
fields of `devctl` messages; permission checking is not tested yet.

This is not hypothetical on 8.0: **CVE-2026-54436** (published 10 Nov 2026) is a
heap buffer overflow in the io-char `devctl` handler on QNX SDP 8.0 — the same
bug class as planted case #1 (CWE-122; BlackBerry KB
support.blackberry.com/pkb/s/article/141341). QNX ships in 275M+ vehicles plus
medical, rail and industrial systems (vendor figure; see `CLAIMS.md`). On a
real-time system the question is not only "did it crash" but "what did one bad
message cost the loop that had to meet its deadline" — which is what Pathfuzz
measures.

## Measured (QEMU TCG, emulated)

From the committed spike runs and the tool run (`runs/`), one 16-byte message to
the planted driver cost the 1 kHz client **54–69 missed 1 ms deadlines** across
two spike runs and **125–148** in the later tool run, against a **0–14**
baseline; max block 37–53 ms; outage until the supervisor restarts the driver
13–105 ms. The guest runs under QEMU/TCG on Apple silicon (no hardware
acceleration), which wakes the client's timer late on ~87–93 % of ticks; that
jitter is reported separately and not charged to the target. Absolute
milliseconds will differ on hardware or KVM — the contrast between the planted
driver and the clean twin is the result, not the absolute numbers. Details and
the caveat: `docs/SPIKE_RESULT_2026-11.md`.

## Repository map

```
src/pathfuzz/
  extractor.py   header -> message-format description + field-role labels
  layout.py      byte layout + devctl codes from the header, checked by qcc
  campaign.py    Generator (one-field mutations) + Campaign/Transport runner
  target.py      QEMU guest transport (ssh), fresh driver per message
  minimiser.py   shrink a finding to a one-message .c reproducer
  runner.py      the tool end to end: header -> campaign -> reproducer -> cost -> report
  spike.py       the frozen 11.11 go/no-go loop (evidence)
  report.py      the honest results report (targets + controls + findings + cost)
  cli.py         extract / campaign (--dry-run | --run) / report
tests/           unit tests (stdlib unittest)
drivers/         planted-bug test driver + clean twin, built with qcc
build/           qcc / mkqnximage / QEMU scripts; check_quickstart.sh
tools/qnx-build/ the build container recipe (Dockerfile + create-container.sh)
docs/            design, case-set, spike result, build plan
JUDGES.md EVIDENCE.md CLAIMS.md
```

The extractor expects a **preprocessed** header (the output of `qcc -E` with the
SDP include paths). For a self-contained header it prepends a small prelude of
fixed-width typedefs so pycparser can read it directly.

## Build and run (target side)

Needs QNX SDP 8.0 + the Linux host tools (install via the QNX Software Center).
On macOS the host tools run in the `qnx-build` container:

```sh
tools/qnx-build/create-container.sh   # build the container (once, after SDP is installed)
make image                            # mkqnximage -> qemu-target/vm-x86_64 (PF_TARGET_DIR)
make spike                            # boot QEMU, run the loop, stop QEMU
```

The QEMU image is a multi-GB build artefact, built locally into `qemu-target/`
and never committed. Commands, versions and timings: `docs/SPIKE_RESULT_2026-11.md`.

## Reporting

Findings in third-party or QNX-shipped code are reported privately to the
vendor's security contact. In public the repository states only counts ("N
found, N reported"). We do not publicly test other contest entries.

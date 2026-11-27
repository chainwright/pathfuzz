# Pathfuzz

**You maintain a QNX 8.0 resource manager. Pathfuzz tells you what one malformed
message costs the real-time loop next to it, hands you a one-file reproducer,
proposes a guard, and proves by replay that the guard works.**

Today a driver team writes negative tests by hand, one `devctl` at a time, and
nobody measures what a bad message does to the neighbouring 1 kHz loop.
Pathfuzz reads the message layout from your header, sends malformed messages in
a coverage-guided loop, and for anything that makes the driver exit, stop
serving or go silent it writes down three things: the smallest message that
does it, what it cost a healthy client on the same system, and whether a
generated input check stops it.

- **Your driver:** copy `targets/sensor_rm.json`, point it at your header and
  device path, run `pathfuzz campaign --dry-run --target <file>`. Unions and
  nested structs are read; a binary you cannot rebuild works through `launch`.
  Details: `targets/README.md`.
- **Your security lead gets:** `acceptance/` with a verdict and exit code,
  `reproducers/*.c` (build with `qcc`, run without this tool),
  `pathfuzz.sarif`, `junit.xml` and `handling.json`.

```sh
# from a fresh clone, no QNX SDK needed (needs Python 3.9+ and pycparser):
python3 -m pip install pycparser
export PYTHONPATH=src
python3 -m pathfuzz.cli extract  drivers/sensor_rm/sensor_msg.h
python3 -m pathfuzz.cli campaign --dry-run --target targets/sensor_rm.json
python3 -m pathfuzz.cli report   runs/cov_20261127-084359Z/results.json --html report.html
python3 -m pathfuzz.cli timeline acceptance/sensor_rm/timeline/lanes.json
python3 -m pathfuzz.cli accept   --target targets/sensor_rm.json \
    --from-run runs/cov_20261127-084359Z --out /tmp/acceptance      # exit code 1 = REJECT
```

The last three commands re-read a committed live run. Nothing is re-measured.
With the SDK and a QEMU guest, drop `--from-run` and the tool runs live.

## What the committed runs found

QEMU TCG, emulated; budget 5 missed deadlines per message; 10 runs per row; all
measured in one session on 27 Nov 2026 (`acceptance/`).

| one message | bystander missed 1 ms deadlines, median (range) | quiet baseline | after the guard |
|---|---:|---:|---:|
| `sensor_rm` finding 1: driver stops serving, the watchdog restarts it | 42 (38–52) | 4 (0–8) | 3.5 (1–7) |
| the same message with no watchdog (reference) | 1972.5 (1964–1980) | 5 (1–10) | n/a |
| `sensor_rm` finding 2: driver exits | 11 (7–20) | 3 (0–8) | 3 (1–4) |
| `logbuf_rm` finding 1: driver exits | 12.5 (9–16) | 2 (0–6) | 3 (1–7) |
| `ring_rm` finding 1: driver goes silent, the watchdog restarts it | 118.5 (104–136) | 4 (0–6) | 5 (0–9) |
| the same message with no watchdog (reference) | 1973.5 (1944–1980) | 4 (1–13) | n/a |
| a valid `sensor_config` / `logbuf_put` / `ring_config` message | 1 (0–5) / 5 (1–7) / 3.5 (2–13) | 3 / 2 / 5.5 | n/a |

Verdict for the three planted drivers: REJECT. The same command on the clean
twin of each: 0 findings, ACCEPT.

Read these numbers with two things in mind.

- **The client itself is late in this emulator.** The 1 kHz client woke more
  than 1 ms after its slot on 1182 to 2068 of 3000 ticks per run (39 to 69 %)
  in the rows above. Those ticks are counted separately (`late_wakeups`, in
  every `record.json` and report) and are not missed deadlines: a deadline is
  measured from the moment a request is issued to its reply. The threshold is
  one full period. So this is not a strictly periodic 1 kHz load. We attribute
  the late wake-ups to QEMU TCG together with QNX's default 1 ms timer tick,
  to which `clock_nanosleep()` is aligned; we did not separate the two and
  have no hardware run.
- **"1972.5" is the length of the run.** Without a supervisor the driver stays
  down, the message arrives 1 s into a 3 s run, and the number is the rest of
  that run.

The result is the contrast: planted build against clean twin, with a watchdog
against without, lane A against lane B. The absolute numbers are the emulator's.

### A target we did not write

| target | built | inputs | findings | bystander, quiet |
|---|---|---:|---:|---:|
| `eventfd-mgr` from [gitlab.com/qnx/projects/shim-demo](https://gitlab.com/qnx/projects/shim-demo) @ `5be2cd2`, BlackBerry QNX, Apache-2.0 | unmodified, `qcc`, not instrumented | 300 | 0 | 5 (2–8), no restart |

One run, 27 Nov 2026 (`acceptance/eventfd_mgr/`). This driver has no `devctl`
interface; it is driven by `read` and `write`, so the run used op-sequence
seeds and a `write` as the probe. Without instrumentation there is no coverage
feedback, and 300 blind inputs are a shallow look. 0 findings means the process
did not exit and kept answering a valid request; it is not a statement that
the code is free of defects. No service shipped in the SDP was run.

## Install

```sh
python3 -m pip install --upgrade pip   # stock macOS pip 21.2 cannot do the next line
python3 -m pip install -e .            # installs pycparser and the `pathfuzz` command
make test                              # host unit tests, no SDK
./build/check_quickstart.sh            # the kinds of commands above, checked end to end
```

Category: Developer Tooling & Host Tools. Target: QNX SDP 8.0 on QEMU (x86_64),
built with `qcc` (GCC 12.2). Licence: Apache-2.0 (`LICENSE`).

## What a finding is

Decided by execution, never by a field label or a model:

- **driver exits** (`crash` in the records): the process ends on a signal.
  QNX `dumper` and `ntox86_64-gdb` attribute it to a source line.
- **stops serving** (`hang` in the records): the process stays alive and a
  valid request is answered with an error. It does not block.
- **goes silent** (also `hang`): a valid request is received and never
  answered. On QNX the sender stays blocked whatever its timeout says, so the
  harness sends from child processes and reports the request as held.

A request that is not answered while the driver still answers a new client
(a read that waits by design) is counted as `held` and is not a finding.
Every distinct finding is minimised, written as a standalone `.c`, and
replayed three times on the driver and on its clean twin.

## The deadline budget and the timeline

A 1 kHz SCHED_FIFO client sends the target's own valid request every period.
The cost of a message is the median of missed deadlines with it, minus the
median of the quiet baseline. `pathfuzz timeline` draws two such loops: lane A
talks to the driver under test, lane B to an independent healthy driver.

```
Finding 1 (hang) — build as delivered
    |                                vr                                                            |  v = message delivered  r = driver restarted
A   |...............................lXX..........l............l.l.........l.....l..................|  ok 2949  late 8  fail 43
B   |..............................l..........................l.l....l....l........................|  ok 2994  late 6  fail 0
    32 ms per column · . on time  l late  X failed · QEMU TCG, emulated
```

In this timeline run (one extra run, not one of the ten in the table) lane A
lost 43 ticks; the watchdog declared the driver stuck 33 ms after the message
and lane A was answered again after 43.3 ms. Lane B had no failed request.

During the measurements the driver runs under `pf_watchdog`, a test fixture
that restarts it when it exits or stops answering its heartbeat. QNX's own
PLMS expects the supervised process to send the heartbeat itself, which a
delivered binary does not do. Recovery times, the driver that goes silent, the
guards and the security-policy image are described in `docs/DETAILS.md`.

## The acceptance pack

```sh
pathfuzz accept --target targets/sensor_rm.json      # live; exit 0 ACCEPT / 1 REJECT / 2 INCONCLUSIVE
```

`record.json` (tool commit, versions, SHA-256 of image, binaries, header,
seeds, reproducers and guard; campaign; findings; bystander table with
late wake-ups; fix proof; limits), `report.html`, `reproducers/*.c`,
`guards/pf_guard.h`, `timeline/`, and three machine-readable views:
`pathfuzz.sarif` (SARIF 2.1.0, validated against the OASIS schema),
`junit.xml`, and `handling.json` (one entry per finding: product, status,
impact, reproducer, fix state; field names follow CSAF/VEX, it is not a CSAF
document). A proved guard does not turn REJECT into ACCEPT: the delivered
build has to be rebuilt and tested again. The pack is a test record against a
stated budget. It is not a certificate and makes no statement about any
standard.

## Why it matters

- QNX's 8.0 System Security Guide: "Most vulnerabilities in resource managers
  belong to one of the following two categories: improper length checking
  leading to buffer overflows [and] improper permission checking"
  ([page](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.security.system/topic/manual/res_managers.html),
  read 27 Nov 2026). Its
  [message-checking page](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.security.system/topic/manual/message_checking.html)
  says the `devctl` `nbytes` is supplied by the client and cannot be trusted.
  Pathfuzz varies length, offset, count and reserved fields inside the
  `devctl` payload; the `io_devctl_t` header length is set by `devctl()` and
  is not varied. Permission checking is not tested.
- [CVE-2026-54436](https://nvd.nist.gov/vuln/detail/CVE-2026-54436) (published
  10 Nov 2026, CVSS 7.4) is a heap buffer overflow in the io-char `devctl`
  handler on QNX SDP 8.0. Ours is a trusted-length overflow of a static buffer
  in a `devctl` handler: the same family (a length trusted from the message),
  not the same CWE. We cite it; we do not reproduce it.
- In QNX's "Under the Hood: SDV Developer Report" (1,100 developers), debugging
  and testing is "the single biggest challenge facing automotive software
  teams, cited by 44% of developers"
  ([press release, 21 Oct 2026](https://qnx.software/en/press-release/2026/qnx-research-finds-automotive-developers-spend-more-than-a-third-of-their-time-on-software-plumbing)).
- On a real-time system the question after "did it crash" is "what did it cost
  the loop that had a deadline". That is the number Pathfuzz reports.

Message fuzzing on QNX is not new
([QNXSecurity](https://github.com/scriptingxss/QNXSecurity) by Plaskett and
Geshev), and other entries in this contest also test QNX 8.0 resource
managers. That a client cannot time out of a silent driver is documented QNX
behaviour and has been written up by others. What we add is what happens after
a finding: its price for a real-time neighbour, a standalone reproducer, and a
guard proved by replay.

## What is built, and where to look

Header reader with unions and nested structs, layout checked by `qcc`;
coverage-guided loop with an on-target agent; stateful sequences; three
outcomes decided by execution; minimised reproducers; bystander cost and
two-lane timeline; guard generation and proof; harness watchdog; clients a
silent driver cannot hold; security-policy fragment and image; acceptance
pack with SARIF, JUnit and a handling record; three planted demo drivers with
clean twins; one unmodified open-source target. The numbered list with file
names, and the list of what is planned and not built, are in
`docs/BUILT.md`. Evidence by row: `EVIDENCE.md`. Every claim tagged:
`CLAIMS.md`. Criterion to file: `JUDGES.md`. Dates of the iterations:
`docs/HISTORY.md`.

## Build and run (target side)

Needs QNX SDP 8.0 and its Linux host tools. On macOS they run in a container:

```sh
tools/qnx-build/create-container.sh   # once, after the SDP is installed
make image                            # mkqnximage -> qemu-target/vm-x86_64 (PF_TARGET_DIR)
build/qemu_run.sh start && build/qemu_run.sh wait
pathfuzz accept --target targets/sensor_rm.json      # about 11 minutes here
pathfuzz accept --target targets/ring_rm.json        # about 11; logbuf_rm 4; a clean twin under 2
build/fetch_third_party.sh eventfd_mgr && pathfuzz accept --target targets/eventfd_mgr.json
build/extract_check.sh                # a header with unguarded SDP includes, checked by qcc
build/silent_selfcheck.sh; build/watchdog_selfcheck.sh   # optional self-checks of the harness
build/qemu_run.sh stop
```

Run timing measurements with one guest up. The security-policy image is a
separate VM: `build/secpol/README.md`.

## Limits

- **Emulator.** Every timing number is from QEMU TCG on Apple silicon, one
  architecture, one image. No hardware and no KVM run exists.
- **Late wake-ups.** The 1 kHz client woke more than 1 ms late on 39 to 69 %
  of its ticks; those ticks are excluded from missed deadlines (see above).
- **Targets.** Three drivers we wrote, each with one planted defect, their
  clean twins, and one unmodified open-source driver (one run, 0 findings,
  no coverage feedback). No SDP service and no closed supplier binary.
- **Header shapes.** Bit-fields and flexible array members are not laid out;
  a format that has one is skipped and named.
- **Guards.** Length, window and limit contracts on `devctl` messages, for a
  driver that can be rebuilt. Proved for the recorded reproducers, not for
  all inputs. A sequence finding gets no guard.
- **Supervisor.** `pf_watchdog` is a test fixture. PLMS and HAM were not used.
  Recovery times follow from its settings (10 ms / 20 ms / 3) and the emulator.
- **Policy.** The security-policy image is checked separately; no pack was
  measured on it and no watchdog ran under it.
- **CI.** The workflow has run locally with `act`, never on GitHub.
- **No model.** Field roles come from a name heuristic and `target.json`.
- **Transport.** root over ssh to a local QEMU guest, host keys not checked:
  fine for a throwaway guest, not for a shared rig.

**Reporting.** Findings in code we did not write go to its owner first; public
text gives counts only (`"private_findings": true`). We do not test other
contest entries.

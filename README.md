# Pathfuzz

**You maintain a QNX 8.0 resource manager. Pathfuzz tells you what one malformed
message costs a 1 kHz client of that driver, hands you a one-file reproducer,
proposes a guard, and shows by replay that the guard stops the recorded
messages.**

One way teams test today: negative tests written by hand, one `devctl` at a
time. Those tests check the reply, not what the message costs a client with a
deadline. Pathfuzz reads the message layout from your header, sends malformed
messages in a coverage-guided loop, and for anything that makes the driver
exit, stop serving or go silent it writes down three things: the smallest
message that does it, what it cost a 1 kHz client of that driver, and whether
a generated input check stops it.

- **Your driver:** copy `targets/sensor_rm.json`, point it at your header and
  device path, run `pathfuzz campaign --dry-run --target <file>`. Unions and
  nested structs are read. Coverage and guards need your header and a build
  you can compile; a binary you cannot rebuild can be started through
  `launch` and is fuzzed blind (run on a stripped build of our own driver,
  below; not on a closed supplier binary). Details: `targets/README.md`.
  Then write `seeds.json` (one valid message per format) and replace the
  copied `contracts` and `secpol` blocks with your own.
- **Live runs need a driver that starts in QEMU.** The tool starts it as
  `./<binary> <device_path>` on a QNX 8.0 x86_64 QEMU guest with no
  peripherals. A driver that needs its controller (CAN, SPI, a camera) needs
  a loopback or simulation mode to start there. The dry run, `extract` and
  `--from-run` need neither the guest nor the SDK.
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

The last three re-read a committed live run; nothing is re-measured. With the
SDK and a QEMU guest, drop `--from-run` and the tool runs live.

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

Each row is one event, read as excess over its own quiet baseline: finding 1
is 42 − 4 = 38 missed deadlines for the 1 kHz client. The "after the guard"
column is measured against the guarded build's own quiet baseline (2–8 in
those runs), so it is the cost of the rebuilt driver, not a change from the
first column's baseline.

Read these numbers with two things in mind.

- **Our client is late in this emulator.** Under emulation our 1 kHz client
  woke more than 1 ms after its slot on 15 to 69 % of its ticks: in the
  27 Nov packs 1168 to 2068 of 3000 per run (39 to 69 %) in every row but
  one, and 452 to 665 (15 to 22 %) in the `ring_rm` no-watchdog row, where it
  was blocked for most of the run; in the 1 Dec packs 36 to 67 % (each
  `VERDICT.txt`). The wake-up delay itself is not charged: each deadline is
  timed from when the request is issued. A tick that woke late still counts
  as missed if its request fails or is slow. So this is not a strictly
  periodic 1 kHz load. This describes our client in our emulated setup; we
  did not isolate the cause, and there is no hardware run.
- **"1972.5" is the length of the run.** Without a supervisor the driver stays
  down, the message arrives 1 s into a 3 s run, and the number is the rest of
  that run.

The result is the contrast: planted build against clean twin, with a watchdog
against without, lane A against lane B. The absolute numbers are the emulator's.

### Blind runs: a binary with no header, and a target we did not write

1 Dec 2026, one run each: 300 inputs, no coverage, started through `launch`,
same meter and budget (`acceptance/sensor_bin/`, `acceptance/devnow/`).

- **Binary only.** Our planted `sensor_rm`, stripped, with no header: 2
  findings, one 16-byte message each (stops serving 45 (41–56) against 0;
  exits 15 (11–23) against 1), REJECT. Our driver, our two seed messages.
- **Third party.** `devnow`, a small read-only example resource manager from
  an individual's public repository
  ([github.com/xtang2010/articles](https://github.com/xtang2010/articles) @
  `b99748e`, BSD-2-Clause, © 2020 its author), built unmodified: 300 inputs,
  0 findings, ACCEPT. It answers reads only, so the run is shallow.

No service shipped in the SDP was run.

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
  answered. The QNX documentation says such a sender waits for the reply
  whatever its timeout, so our harness sends from child processes and reports
  the request as held (`docs/SILENT_DRIVER_2026-11-27.md`).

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
lost 43 ticks. The watchdog declared the driver stuck 33 ms after the message;
lane A's outage lasted 43.3 ms, and the driver was answering 46.5 ms after the
message. Lane B, a client of a different driver, lost no request: in this run
the cost stayed with the faulty driver.

During the measurements the driver runs under `pf_watchdog`, a test fixture
that restarts it when it exits or stops answering its heartbeat. QNX's own
PLMS expects the supervised process to send the heartbeat itself, which a
delivered binary does not do. Recovery times, the driver that goes silent, the
guards and the security-policy image are described in `docs/DETAILS.md`.

## The acceptance pack

```sh
pathfuzz accept --target targets/sensor_rm.json      # live; exit 0 ACCEPT / 1 REJECT / 2 INCONCLUSIVE
pathfuzz regress --pack acceptance/sensor_rm --target targets/sensor_rm_twin.json   # the next build
```

The first command, run live on the QNX 8.0 guest on 3 Dec 2026 (tool at
`e02be19`, QEMU TCG): REJECT, exit 1, the generated guard proved for both
findings. Pack `live/accept_20261203-070606Z__sensor_rm/`, transcript
`docs/TRANSCRIPTS_2026-12-03_live_accept.md`.

`record.json` (tool commit, versions, SHA-256 of image, binaries, header,
seeds, reproducers and guard; campaign; findings; bystander table with late
wake-ups; fix proof; limits), `report.html`, `reproducers/*.c`,
`guards/pf_guard.h`, `timeline/`, `pathfuzz.sarif` (SARIF 2.1.0), `junit.xml`
and `handling.json` (one entry per finding; CSAF/VEX field names, not a CSAF
document). A proved guard does not turn REJECT into ACCEPT: the delivered
build has to be rebuilt and tested again. `regress` replays the pack's
reproducers on that next build: fixed, still affected, or (given its own
pack) new; exit 0 / 1 / 2. Recorded in `regress/`: clean twin 2 of 2 fixed,
planted build 2 of 2 still affected. The pack is a test record, not a certificate.

### A referee for proposed patches

`regress` and `accept` judge a proposed fix the way they judge a delivery, and
`--json` prints one object a script or a coding agent can act on (`AGENTS.md`).
Whatever proposes the patch stays outside the tool; execution decides, and a
person merges. A refused patch is refused for a named reason. Three refusals
and a pass are recorded on the guest for the planted `sensor_rm`
(`sessions/referee_20261201-210810Z`, 1 Dec 2026):

- **Refused by replay.** A cap of 4096 on the length stops the crash and still
  lets a length larger than the 64-byte buffer through: 1 of 2 stored
  reproducers still reproduces, exit 1.
- **Refused by contract.** A patch that bounds the length stops both
  reproducers and never checks the reserved field. The target file of the
  build declares its contracts (`reserved`, `equals`, `max`, `window`);
  `regress` sends messages that break one contract and nothing else, and reads
  the reply. Both were accepted: `CONTRACT BROKEN`, exit 1, naming
  `sensor_config.zero must be 0 (reserved)`.
- **Refused by budget.** A patch with every check that then waits 120 ms in
  the handler: `regress` FIXED, exit 0; `accept` REJECT, exit 1, "refused:
  deadline budget". 0 findings in 300 inputs, but the valid configuration
  message cost the 1 kHz client 106 (99–115) missed deadlines against a quiet
  0 (0–36); the budget is 5. The meter charges every period a late reply
  covers, so this refusal stands on the meter, not the watchdog: re-run with
  the watchdog removed (`sessions/referee_20261201-235716Z`) the same
  candidate cost 132.5 (128–188) — higher, because the unsupervised driver is
  not restarted — and was still REJECT. Run once more live on 3 Dec 2026
  (clean tree at `e1a0e78`), `pathfuzz accept --target
  sessions/referee_20261201-210810Z/round_3/target.json`: 0 findings, the
  three contracts held, REJECT by budget, 122.5 (104–131) against a quiet 0,
  exit 1 (`live/accept_20261203-090635Z__sensor_rm_patch_3/`,
  `docs/TRANSCRIPTS_2026-12-03_live_fix3.md`).
- **Passed.** The complete patch: FIXED, contracts held, ACCEPT, 1 (0–2)
  against 1 (0–3).

We wrote those four candidates to show each path. When we added the contract
probe, after review found that a language-model patch passed earlier on 1 Dec
never checked the reserved field, the probe refused that patch and also our own
earlier "good" candidate (both the tool had passed before the probe existed).
Those two sessions are kept as recorded, except the `model` field of the 19:12
session, which we changed on 1 Dec (0100642) to "a language model, not named";
nothing else in either folder was edited. Each was judged again in a new dated
record (`sessions/recheck_*`).

Six more sessions asked a language model (not named) for a patch to each of
the three planted drivers, twice, from a prompt with the header and its field
comments (including "reserved, must be 0"), the source as delivered and the
findings as bytes, with no fault line. All six patches passed in their first
round.

**Does the prompt decide that? A prompt A/B, 14 sessions (2 Dec 2026).** Same
model command, drivers and tool. Arm A strips the header's field comments and
says nothing about contracts or a budget; arm B is the prompt above. The probe
values for reserved fields are drawn per run and are never in a prompt.

| prompt arm | sessions | first patch refused | first patch passed |
|---|---:|---:|---:|
| A: no field comments, no contract sentence | 7 | 4 | 3 |
| B: field comments and the contract sentence | 7 | 0 | 7 |

All four refusals are on `sensor_rm` (4 of 4 in arm A, 0 of 4 in arm B) and
name the same contract, `sensor_config.zero must be 0 (reserved)`: the patch
stopped both stored reproducers and never checked the reserved field. On
`ring_rm` and `logbuf_rm` the arms did not differ (0 of 3 each). Each refusal
went back to the model as the tool's verdict and reasons, and all four second
patches passed. Only two of those count: in the first two sessions our
feedback also showed the clean twin's lines (a flaw of ours, fixed and kept
on record), so they show nothing about correction.

Read it for what it is: 14 sessions, one model, three small drivers, two
prompt changes made together, and the last four sessions were added on
`sensor_rm` after the first ten had shown where the arms differ. It is not a
rate. The scoreboard is `SESSIONS.md`, generated from the records:

| | proposed | refused by replay | refused by contract | refused by budget | passed |
|---|---:|---:|---:|---:|---:|
| scripted candidates (ours) | 4 | 1 | 1 | 1 | 1 |
| language model, not named | 24 | 0 | 4 | 0 | 20 |

Three small drivers of our own with one planted defect each: this is not a
benchmark of any model. `python3 examples/agent_referee/run_session.py --check
sessions/<name>` re-derives each verdict offline.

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
([QNXSecurity](https://github.com/alexplaskett/QNXSecurity) by Plaskett and
Geshev), and other entries in this contest also test QNX 8.0 resource
managers. That a client cannot time out of a silent driver is documented QNX
behaviour and has been written up by others. What we add is what happens after
a finding: its price for a 1 kHz client of the driver, a standalone
reproducer, and a guard shown by replay to stop the recorded messages.

## What is built, and where to look

Header reader with unions and nested structs, layout checked by `qcc`;
coverage-guided loop with an on-target agent; stateful sequences; three
outcomes decided by execution; minimised reproducers; bystander cost and
two-lane timeline; guard generation and proof; harness watchdog; clients a
silent driver cannot hold; security-policy fragment and image; acceptance
pack with SARIF, JUnit and a handling record; three planted demo drivers with
clean twins; a binary-only run; one unmodified open-source target; `regress`;
a contract probe; `--json` verdicts with the
reason for a refusal, and a session script for patch proposers. Built and
planned, with file names: `docs/BUILT.md`. Evidence by row: `EVIDENCE.md`.
Every claim tagged: `CLAIMS.md`. Criterion to file: `JUDGES.md`. Dates of the
iterations: `docs/HISTORY.md`.

## Build and run (target side)

Needs QNX SDP 8.0 and its Linux host tools. On macOS they run in a container:

```sh
tools/qnx-build/create-container.sh   # once, after the SDP is installed
make image                            # mkqnximage -> qemu-target/vm-x86_64 (PF_TARGET_DIR)
build/qemu_run.sh start && build/qemu_run.sh wait
pathfuzz accept --target targets/sensor_rm.json      # about 11 minutes here (3 Dec run: live/)
pathfuzz accept --target targets/ring_rm.json        # about 11; logbuf_rm 4; a clean twin under 2
build/fetch_third_party.sh devnow && pathfuzz accept --target targets/devnow.json
pathfuzz accept --target targets/sensor_bin.json     # binary only, blind
build/extract_check.sh                # a header with unguarded SDP includes, checked by qcc
build/silent_selfcheck.sh; build/watchdog_selfcheck.sh   # optional self-checks of the harness
build/qemu_run.sh stop
```

Run timing measurements with one guest up. The security-policy image is a separate VM: `build/secpol/README.md`.

## Limits

- **Emulator.** Every timing number is from QEMU TCG on Apple silicon, one
  architecture, one image. No hardware and no KVM run exists. The late
  wake-ups above are our client's, under emulation: the delay is not charged,
  the tick's request still is; cause not isolated.
- **Targets.** Three drivers we wrote, each with one planted defect, their
  clean twins, and one small third-party example resource manager that only
  answers reads (one blind run). No SDP service and no closed supplier binary.
- **Header shapes.** Bit-fields and flexible array members are not laid out; such a format is skipped and named.
- **Guards.** Length, window and limit contracts on `devctl` messages, for a
  driver that can be rebuilt. Proved for the recorded reproducers, not for
  all inputs. A sequence finding gets no guard.
- **Supervisor.** `pf_watchdog` is a test fixture. PLMS and HAM were not used.
  Recovery times follow from its settings (10 ms / 20 ms / 3) and the emulator.
- **Policy.** The security-policy image is checked for what it blocks; no pack or
  watchdog ran on it, and we publish no timing comparison between QNX images.
- **CI.** CI ran locally with `act`, never on GitHub.
- **AI.** No model runs inside the tool or decides a finding or a verdict;
  field roles come from a name heuristic and `target.json`. A language model
  was used outside the tool to propose patches that the tool then checked:
  25 patches in 21 sessions (`SESSIONS.md`). The model is not named.
- **Referee.** Only declared contracts are probed, with a few messages each;
  a check nobody declared can be dropped unseen. The scripted candidates are
  ours. The meter charges every period a late reply covers, failed or slow, so
  the budget refusal stands on the meter (shown without the watchdog); the
  eight committed packs were measured with the earlier meter and are not
  re-measured (below).
- **Transport.** root over ssh to a throwaway local guest, host keys not checked.

**Reporting.** Findings in code we did not write go to its owner first; public text
gives counts only (`"private_findings": true`; the reproducers then go to an
owner bundle beside the pack). We do not test other contest entries.

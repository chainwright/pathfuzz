# Pathfuzz

Robustness testing of QNX 8.0 resource managers by message path.

QNX drivers and system services are **resource managers**: user-space processes
that accept messages (`io_*`, `devctl`) from other processes. QNX's own 8.0
System Security Guide states that most resource-manager vulnerabilities come
from *improper length checking* and *improper permission checking*, and that the
`devctl` `nbytes` value should not be trusted to determine message length.
Pathfuzz exercises exactly those fields automatically, and reports what one bad
message costs a real-time client.

- **Category:** Developer Tooling & Host Tools (host-based tool that tests
  software targeting QNX 8.0).
- **Target platform:** QNX SDP 8.0 on QEMU (x86_64), built with `qcc` (GCC 12.2).
- **Licence:** Apache-2.0 (see `LICENSE`).
- **Status:** the go/no-go spike passed on 11.11 (`docs/SPIKE_RESULT_2026-11.md`):
  on QNX 8.0 in QEMU, one header-derived malformed devctl message faults the
  planted driver, a 16-byte `.c` reproducer replays it, the clean twin stays at
  0, and the 1 kHz client loses 54–69 deadlines per message. `make spike` runs
  the whole loop. Only planted case #1 and the devctl path exist so far.

## Honest scope and prior art

Message fuzzing on QNX is **not new**. Alex Plaskett & Georgi Geshev's
open-source **QNXSecurity** tools (IPCFuzz, MsgFuzz, PPSFuzz, SyscallFuzz; MWR,
~2016) fuzz QNX IPC and target system managers such as PROCMGR and PATHMGR. We
do not claim to be first, and we do not claim novelty for "fuzzing QNX".

What is new here, as far as a careful search found (see
`docs/format_extractor_design.md` and the relevance review in the planning
folder):

1. **Message formats generated from headers.** Pathfuzz reads a driver's own
   message structs (`io_*` / `devctl` layouts) from its C headers and derives
   the field layout, sizes, and which fields look like lengths / offsets /
   counts. Generation is steered by that structure rather than by blind bytes.
2. **One-message reproducers.** Each finding is shrunk to the smallest single
   message that still reproduces it, emitted as a standalone `.c` that builds
   with `qcc`. A finding you cannot replay in one message is not reported.
3. **Real-time cost per finding.** For each finding we measure what it costs a
   healthy 1 kHz client: missed deadlines, maximum blocked time, restart time
   under a supervisor. This answers "why does a real-time OS make this matter".
4. **Harden-and-prove.** A finding is turned into a regression check (a length /
   offset guard patch for source targets, or a `secpol` connection rule — a
   QNX-native control over who may connect), the target is rebuilt, and the same
   reproducer is replayed to show it is now rejected and the campaign is green.

All of this runs on current QNX 8.0 on QEMU and is open source. IPCFuzz is ~10
years old (QNX 6.x era) with an unclear licence.

## What a "finding" is

A finding is decided by **execution**, never by a field label or a model guess:

- **crash** — the target faults (ASan/UBSan report, or an abnormal exit);
- **hang** — the target stops answering and a healthy client's request blocks
  past its deadline;
- **timeout** — the reply never arrives within the time budget.

...and it is only reported once it has a **one-message reproducer**.

## Repository map

```
src/pathfuzz/
  extractor.py   header -> message-format description + field-role labels  [works]
  layout.py      byte layout + devctl codes from the header, checked by qcc    [works]
  campaign.py    Generator (one-field mutations) + Campaign/Transport runner   [devctl path]
  target.py      QEMU guest transport (ssh), fresh driver per message; QemuTransport [works]
  minimiser.py   shrink a finding to a one-message .c reproducer             [works]
  runner.py      the tool end to end: header -> campaign -> reproducer -> cost -> report [works]
  spike.py       the frozen 11.11 go/no-go loop end to end                   [works]
  report.py      the honest results report (targets + controls + findings + cost) [works]
  cli.py         extract / campaign (--dry-run | --run) / report             [works]
tests/           unit tests (stdlib unittest), green by exit code
drivers/         planted-bug test driver (built with qcc; see drivers/README.md)
build/           qcc / CMake build plan for the target-side pieces
docs/            design + case-set + spike + build plan
JUDGES.md EVIDENCE.md CLAIMS.md
```

## Try the part that needs no SDK

```sh
make test                                   # unit tests (stdlib unittest)
python3 -m pathfuzz.cli extract tests/fixtures/sensor_msg.h
python3 -m pathfuzz.cli campaign --dry-run tests/fixtures/sensor_msg.h  # list the variants
python3 -m pathfuzz.cli report runs/spike_*/results.json               # render a past run
```

The live campaign (`python3 -m pathfuzz.cli campaign --run`, or `runner.py`)
needs the SDK and a running guest; it writes `runs/campaign_<ts>/results.{json,md}`.

The extractor expects a **preprocessed** header (the output of `qcc -E` with the
SDP include paths). For a self-contained header it prepends a small prelude of
fixed-width typedefs so pycparser can read it directly.

## Build and run (target side)

`make image` assembles a QNX 8.0 x86_64 QEMU image with `mkqnximage`;
`make spike` boots it headless, builds everything with `qcc` (GCC 12.2), runs the
loop and stops QEMU. On a Mac the SDP host tools run in the `qnx-build` container.
Commands, versions and timings: `docs/SPIKE_RESULT_2026-11.md`.

## Reporting

Findings in third-party or QNX-shipped code are reported privately to the
vendor's security contact. In public the repository states only counts
("N found, N reported"). We do not publicly test other contest entries.

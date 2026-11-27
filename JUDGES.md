# For judges

A map from each judging criterion to where the evidence lives. Numbers are
tagged in `CLAIMS.md`; what is built vs planned is listed in the README
("Built today" / "Planned, not built") and must match this file.

## Category

Developer Tooling & Host Tools — a host tool (macOS/Linux) that tests software
targeting QNX 8.0. Also entered for the bonus **Best use of QNX-specific
Technologies** (resource managers, native message passing, `devctl` handlers,
`dumper` cores, SCHED_FIFO timing). The harden step is a source-level guard
proved by replay. A `secpol`-based variant is not built and not claimed.

## Technological Implementation
*How well is it built; how effectively does it use QNX 8.0?*

- Reads resource-manager message structs from a driver's C header (so far: our
  planted driver) and drives the `devctl`, `io_write` and `io_read` message
  paths over several connections — QNX-specific surfaces, not a generic socket.
- Computes the byte layout and `devctl` command codes from the header and
  **checks them against `qcc`** with a generated `_Static_assert` file.
- Coverage-guided: `qcc -fsanitize-coverage=trace-pc` + our own edge runtime
  (`drivers/common/cov_rt.c`), favoured corpus, field-aware havoc, stateful
  sequences, run by an on-target agent (`drivers/common/pf_agent.c`).
- Oracles by execution: crash (abnormal exit; `dumper` core → `ntox86_64-gdb`
  backtrace to a source line) and hang (probe timeout). ASan builds of the
  resource manager fault at start-up and are not used (`docs/ASAN_OPEN_ITEM.md`).
- Bystander cost: a 1 kHz SCHED_FIFO client measures missed deadlines per
  message, median and range over 10 runs against a quiet baseline, and logs
  every tick for a two-lane timeline (`drivers/common/rt_client.c`,
  `src/pathfuzz/timeline.py`).
- Harden and prove: a guard is generated from the finding and the layout,
  compiled into the driver and proved by replaying the unchanged reproducer
  (`src/pathfuzz/harden.py`).
- Builds with `qcc` (GCC 12.2) for QNX 8.0; runs the target in QEMU.
- 105 host unit tests, no SDK needed; hosted CI re-checks the committed
  evidence offline.
- `-> src/pathfuzz/`, `drivers/`, `build/`, `EVIDENCE.md`.

## Design
*A complete, coherent product experience.*

- The flow covers the finding and what to do about it: find, shrink to one
  message, price against a neighbour, propose a guard, prove it, hand over a
  record with a verdict (`pathfuzz extract | campaign | report | timeline |
  accept`).
- `pathfuzz accept --target target.json --budget N` exits 0 / 1 / 2 and writes
  one folder: `record.json`, a one-page `report.html`, reproducers, the guard,
  raw tick logs. Open `acceptance/sensor_rm/report.html` to see it.
- Results are published per target, including the zero-finding twin.
- One-message `.c` reproducers run unchanged on a QNX 8.0 target, without this
  tool.
- `-> README.md`, `acceptance/`, `src/pathfuzz/{accept,html_report}.py`.

## Potential Impact
*A real problem in a market QNX serves; why a real-time foundation matters.*

- QNX's own security guide names length/permission checking as the main
  resource-manager risk; CVE-2026-54436 (QNX SDP 8.0, io-char `devctl`, published
  10 Nov 2026) is exactly this bug class. QNX ships in 275M+ vehicles plus
  medical, rail, industrial (vendor figure; see `CLAIMS.md`).
- The cost metric states the consequence for a real-time client. In the
  committed run one 16-byte message cost the neighbouring 1 kHz loop 24 missed
  deadlines when the driver exited and 1971 when it stopped answering, against
  a baseline of 4 (QEMU TCG, emulated).
- The second lane puts a number on process isolation: a loop that talks to a
  different driver had no failed request while the driver under test was down.
- The acceptance pack is aimed at the hand-off between a driver supplier and
  an integrator: a budget, a verdict, and the evidence behind it. It is a test
  record, not a certificate.
- Scope today: our own driver with one planted defect and its clean twin. No
  unmodified SDP service has been run.
- `-> EVIDENCE.md`, `CLAIMS.md`, `acceptance/`.

## Innovation & AI Creativity
*Creative, non-obvious use of QNX; genuine understanding.*

- Prior art acknowledged (QNXSecurity). What differs: a compiler-proved layout
  from the header, a one-message standalone reproducer, the real-time cost of
  one message to a healthy neighbour, and a generated guard that is proved by
  replay rather than asserted.
- No AI model is used today; field roles come from a deterministic name
  heuristic (what the unit tests pin). A model-assisted labeller is planned
  (`docs/format_extractor_design.md` §AI role).

## Reproduce it yourself

- No SDK: `make test`, the commands at the top of the README, and
  `build/check_quickstart.sh` (it rebuilds both acceptance packs from the
  recorded runs and requires the same verdicts).
- With the SDK: `docs/build_plan.md` and `docs/spike_go_no_go.md`.

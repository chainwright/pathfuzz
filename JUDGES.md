# For judges

A map from each judging criterion to where the evidence lives. Numbers are
tagged in `CLAIMS.md`; what is built vs planned is listed in the README
("Built today" / "Planned, not built") and must match this file.

## Category

Developer Tooling & Host Tools — a host tool (macOS/Linux) that tests software
targeting QNX 8.0. Also entered for the bonus **Best use of QNX-specific
Technologies** (resource managers, native message passing, `devctl` handlers,
`dumper` cores, SCHED_FIFO timing, kernel timeouts and the unblock rules of
`_NTO_CHF_UNBLOCK`, security policies). The harden step is a source-level
guard proved by replay. Separately, a QNX 8.0 image built with
`mkqnximage --secpol=secure` confines the demo driver and a live check shows
what it blocks; the driver's part of that policy is generated from
`target.json`.

## Technological Implementation
*How well is it built; how effectively does it use QNX 8.0?*

- Reads resource-manager message structs from a driver's C header (so far: our
  three planted drivers) and drives the `devctl`, `io_write` and `io_read` message
  paths over several connections — QNX-specific surfaces, not a generic socket.
- Computes the byte layout and `devctl` command codes from the header and
  **checks them against `qcc`** with a generated `_Static_assert` file.
- Coverage-guided: `qcc -fsanitize-coverage=trace-pc` + our own edge runtime
  (`drivers/common/cov_rt.c`), favoured corpus, field-aware havoc, stateful
  sequences, run by an on-target agent (`drivers/common/pf_agent.c`).
- Oracles by execution: crash (abnormal exit; `dumper` core → `ntox86_64-gdb`
  backtrace to a source line), "stops serving" (a valid probe is answered with
  an error) and "goes silent" (a valid probe is received and never answered).
  ASan builds of the
  resource manager fault at start-up and are not used (`docs/ASAN_OPEN_ITEM.md`).
- Bystander cost: a 1 kHz SCHED_FIFO client measures missed deadlines per
  message, median and range over 10 runs against a quiet baseline, and logs
  every tick for a two-lane timeline (`drivers/common/rt_client.c`,
  `src/pathfuzz/timeline.py`).
- Harden and prove: a guard is generated from the finding and the layout, or
  from a window bound named in `target.json`, compiled into the driver and
  proved by replaying the unchanged reproducer (`src/pathfuzz/harden.py`).
- Recovery: a supervisor written for QNX (`posix_spawn`, `sigtimedwait`,
  `TimerTimeout` on the heartbeat) restarts a driver that exits or stops
  serving; every step is on the monotonic clock of the tick logs
  (`drivers/common/pf_watchdog.c`). Its live self-check documents a QNX detail:
  a client already REPLY-blocked on a frozen driver is not freed by its own
  timeout (`docs/WATCHDOG_SELFCHECK_2026-11-26.md`).
- A driver that goes silent, handled the way QNX requires: the documentation
  says a REPLY-blocked client waits for the server whatever its timeout, and on
  the guest such a client also survived `SIGKILL`. The deadline meter, the
  sender and the campaign agent were rebuilt so that a silent driver cannot
  hold them, and a self-check runs last week's meter next to the new one
  (`docs/SILENT_DRIVER_2026-11-27.md`, `build/silent_selfcheck.sh`).
- Security policy: a second image built with `mkqnximage --secpol`, a policy
  fragment for the driver generated from `target.json` (`pathfuzz secpol`),
  ten checks decided on the booted system, and the bystander measured with the
  policy off, recorded and enforced (`build/secpol_check.sh`,
  `build/secpol_cost.sh`, `docs/secpol_evidence_2026-11-27/`).
- Builds with `qcc` (GCC 12.2) for QNX 8.0; runs the target in QEMU.
- 202 host unit tests, no SDK needed. The CI workflow re-checks the committed
  evidence offline. It has been run locally: with `act`, both Python legs
  green, and in a container with GCC 14.2 and Clang 19.1. It has not run on
  GitHub yet (`docs/CI_LOCAL_2026-11-27.md`).
- `-> src/pathfuzz/`, `drivers/`, `build/`, `EVIDENCE.md`.

## Design
*A complete, coherent product experience.*

- The flow covers the finding and what to do about it: find, shrink to one
  message, price against a neighbour, propose a guard, prove it, hand over a
  record with a verdict (`pathfuzz extract | campaign | report | timeline | secpol |
  accept`).
- `pathfuzz accept --target target.json --budget N` exits 0 / 1 / 2 and writes
  one folder: `record.json`, a one-page `report.html`, reproducers, the guard,
  raw tick logs. Open `acceptance/sensor_rm/report.html` to see it.
- Results are published per target, including the three zero-finding twins.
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
  committed runs one 16-byte message cost the neighbouring 1 kHz loop 15 missed
  deadlines when the driver exited. When the driver stopped serving it cost
  1969 with no supervisor and 39.5 with the watchdog restarting it, against
  baselines of 2.5 to 4.5 (QEMU TCG, emulated). When the third driver went
  silent it cost 117 with the watchdog and 1972 without. The price of having
  no health monitor is in the same table as the price of the defect.
- The silent case is the one a plain client timeout does not cover on QNX. A
  loop that calls such a driver directly does not miss deadlines; it stops,
  and it cannot be killed until the driver is. The tool measures that case
  instead of hanging in it.
- The second lane puts a number on process isolation: a loop that talks to a
  different driver had no failed request while the driver under test was down.
- The acceptance pack is aimed at the hand-off between a driver supplier and
  an integrator: a budget, a verdict, and the evidence behind it. It is a test
  record, not a certificate.
- Scope today: our own three drivers, one planted defect each, and their clean
  twins. No unmodified SDP service has been run.
- `-> EVIDENCE.md`, `CLAIMS.md`, `acceptance/`.

## Innovation & AI Creativity
*Creative, non-obvious use of QNX; genuine understanding.*

- Prior art acknowledged (QNXSecurity). What differs: a compiler-proved layout
  from the header, a one-message standalone reproducer, the real-time cost of
  one message to a healthy neighbour, and a generated guard that is proved by
  replay rather than asserted. The security-policy check ends by showing its
  own limit: the same message still stops the driver when an allowed client
  sends it. The silent-driver work started from an observation we could not
  explain in week 3, was checked against the QNX documentation, and ended in a
  planted case, a harness fix and a test that shows the old harness failing.
- No AI model is used today; field roles come from a deterministic name
  heuristic (what the unit tests pin). A model-assisted labeller is planned
  (`docs/format_extractor_design.md` §AI role).

## Reproduce it yourself

- No SDK: `make test`, the commands at the top of the README, and
  `build/check_quickstart.sh` (it rebuilds all six acceptance packs from the
  recorded runs and requires the same verdicts).
- With the SDK: `docs/build_plan.md` and `docs/spike_go_no_go.md`.

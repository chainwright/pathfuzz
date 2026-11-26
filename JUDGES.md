# For judges

A map from each judging criterion to where the evidence lives. Numbers are
tagged in `CLAIMS.md`; what is built vs planned is listed in the README
("Built today" / "Planned, not built") and must match this file.

## Category

Developer Tooling & Host Tools — a host tool (macOS/Linux) that tests software
targeting QNX 8.0. Also entered for the bonus **Best use of QNX-specific
Technologies** (resource managers, native message passing). A `secpol`-based
harden step is planned but not built, so it is not claimed here.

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
- Builds with `qcc` (GCC 12.2) for QNX 8.0; runs the target in QEMU.
- `-> src/pathfuzz/`, `drivers/`, `build/`, `EVIDENCE.md`.

## Design
*A complete, coherent product experience.*

- One command extracts formats; one runs a campaign; one emits the report
  (`pathfuzz extract | campaign | report`), each working from a fresh clone.
- Honest results table published per target, including zero-finding targets.
- One-message `.c` reproducers a judge or vendor can run unchanged on a QNX 8.0
  target.
- `-> README.md`, `src/pathfuzz/report.py`, `docs/`.

## Potential Impact
*A real problem in a market QNX serves; why a real-time foundation matters.*

- QNX's own security guide names length/permission checking as the main
  resource-manager risk; CVE-2026-54436 (QNX SDP 8.0, io-char `devctl`, published
  10 Nov 2026) is exactly this bug class. QNX ships in 275M+ vehicles plus
  medical, rail, industrial (vendor figure; see `CLAIMS.md`).
- The real-time-cost metric (missed deadlines, blocked time, restart outage)
  states the consequence specifically for a real-time client.
- `-> EVIDENCE.md`, `docs/case_set_plan.md`.

## Innovation & AI Creativity
*Creative, non-obvious use of QNX; genuine understanding.*

- Prior art acknowledged (QNXSecurity). What differs: a compiler-proved layout
  from the header, a one-message standalone reproducer, and the real-time cost
  of one message to a healthy neighbour process.
- No AI model is used today; field roles come from a deterministic name
  heuristic (what the unit tests pin). A model-assisted labeller is planned
  (`docs/format_extractor_design.md` §AI role).

## Reproduce it yourself

- No SDK: `make test`, the `extract` / `campaign --dry-run` / `report` commands
  (see README), and `build/check_quickstart.sh`.
- With the SDK: `docs/build_plan.md` and `docs/spike_go_no_go.md`.

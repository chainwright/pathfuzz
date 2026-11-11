# For judges

A map from each judging criterion to where the evidence lives. (Skeleton; file
paths fill in as the build lands. Numbers are tagged in `CLAIMS.md`.)

## Category

Developer Tooling & Host Tools — a host tool (macOS/Linux) that tests software
targeting QNX 8.0. Also entered for the bonus **Best use of QNX-specific
Technologies** (resource managers, native message passing, `secpol`).

## Technological Implementation
*How well is it built; how effectively does it use QNX 8.0?*

- Reads real QNX resource-manager message structs from headers and drives
  `io_*` / `devctl` message paths — QNX-specific surfaces, not generic sockets.
- Builds with `qcc` (GCC 12.2) for QNX 8.0; runs the target in QEMU.
- Uses ASan/UBSan on 8.0 as crash oracles; `secpol` as a harden step.
- `-> src/pathfuzz/`, `drivers/`, `build/`, `EVIDENCE.md`.

## Design
*A complete, coherent product experience.*

- One command extracts formats; one runs a campaign; one emits the report.
- Honest results table published per target, including zero-finding targets.
- One-message `.c` reproducers a judge or vendor can run unchanged.
- `-> README.md`, `src/pathfuzz/report.py`, `docs/`.

## Potential Impact
*A real problem in a market QNX serves; why a real-time foundation matters.*

- QNX's own security guide names length/permission checking as the main
  resource-manager risk; QNX ships in 275M+ vehicles plus medical, rail,
  industrial (vendor figure; see `CLAIMS.md`).
- The real-time-cost metric (missed deadlines, blocked time, restart time)
  states the consequence specifically for a real-time client.
- `-> EVIDENCE.md`, `docs/case_set_plan.md`.

## Innovation & AI Creativity
*Creative, non-obvious use of QNX; genuine understanding.*

- Prior art acknowledged (QNXSecurity, 2016). The four new parts: formats from
  headers, one-message reproducers, real-time cost per finding, harden-and-prove.
- AI role is bounded: a model may label struct fields (length/offset/count) from
  the header to steer generation. A finding is always decided by execution, not
  by the label. See `docs/format_extractor_design.md` §AI role.

## Reproduce it yourself

- No SDK: `make test` and the `extract` command (see README).
- With the SDK: `docs/build_plan.md` and `docs/spike_go_no_go.md`.

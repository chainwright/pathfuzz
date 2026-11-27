# Targets

One `target.json` per resource manager under test. `pathfuzz campaign --target
targets/<name>.json` runs the coverage-guided loop against it (see
`src/pathfuzz/targetspec.py` for the schema).

- `sensor_rm.json` — our planted-bug driver + clean twin (instrumented), with
  a `guard` build so `pathfuzz accept` can prove the generated guard.
- `sensor_rm_twin.json` — the clean twin as a target of its own (no findings
  expected; `accept` returns ACCEPT).
- `logbuf_rm.json` — the second demo driver: a record store whose planted build
  checks its offset+length window with a 32-bit sum that can wrap. It carries a
  `contracts` entry so the guard generator knows the window limit.
- `logbuf_rm_twin.json` — its clean twin as a target of its own.

Fields added for week 2:

- `budget.max_missed_per_message`: how many 1 ms bystander deadlines one message
  may cost (median excess over the quiet baseline). `accept --budget N` overrides it.
- `guard.build` / `guard.binary`: the command that rebuilds your driver with the
  generated header (`{guard_h}` is replaced by its absolute path) and the name
  of the resulting binary. Without it the fix proof is skipped and said so.
- `bystander_b`: an independent healthy driver binary for lane B of the tick
  timeline (defaults to the clean twin).

Fields added for week 3:

- `watchdog`: `{"period_ms": 10, "deadline_ms": 20, "max_miss": 3}` runs the
  driver under the harness supervisor `pf_watchdog` during the bystander
  measurements. It restarts a driver that exited, and it sends the valid probe
  as a heartbeat: after `max_miss` failed replies in a row, or one heartbeat
  call that never returns, it kills the driver and starts it again. Leave the
  block out to get the plain restart-on-exit loop, where a driver that stops
  serving stays down until the run ends. Recovery times depend on these values.
- `contracts`: bounds the message struct cannot express. One kind exists,
  `window`: `{"format": "logbuf_put", "kind": "window", "offset": "offset",
  "length": "nbytes", "limit": 256, "limit_name": "LOGBUF_CAPACITY"}` says that
  `offset + nbytes` must stay within 256. A finding that breaks it gets a guard
  that asks the question without a sum that can overflow; `limit_name` makes the
  guard assert at compile time that the header agrees with the number.

To test your own driver, copy `sensor_rm.json`, point `header`/`device_path`/
`seeds` at yours, set `build` to compile it instrumented
(`qcc -fsanitize-coverage=trace-pc` linked with `drivers/common/cov_rt.o`) and
name the binaries. For an unmodified / binary-only service set
`"instrument": false` and give a `launch` command; the loop then runs without
coverage feedback on read-only paths and reports counts only.

## Unmodified SDP 8.0 services (planned, owner-gated)

Aiming Pathfuzz at a stock SDP resource manager (e.g. `devc-pty`, `mqueue`,
`pipe`, `devb-ram`, `devc-ser8250` — all present in this SDP image) needs two
things that are not built yet:

1. a **headerless raw-message mode** (binary-only targets have no parseable
   message header and no clean twin, so generation mutates seed `devctl` bytes
   without a layout and the loop runs without coverage feedback); and
2. the **private-disclosure flow**: a crash in vendor code is a real finding
   that must be reported to `security@qnx.com` under the entrant's name, with
   only counts in public text (README "Reporting"). That step needs the owner
   (see the round-1 summary §7.6), so these runs are owner-gated.

Until both are in place we do not ship stock-service `target.json` files or run
an aggressive crash-hunt against system services. The header-based path above
(`sensor_rm.json`, and any user's own driver with a header) is fully working.

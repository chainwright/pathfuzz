# Claims

Every number or assertion the project makes, tagged:

- **[reproducible]** anyone can re-run it from this repo with no SDK and get the
  same result.
- **[live]** measured on the target (QNX 8.0 in QEMU, TCG, emulated) and captured
  in a committed run. Absolute timings will differ on hardware.
- **[vendor]** a figure or statement published by QNX/BlackBerry; cited, not ours.
- **[not built]** explicitly not built; listed so no claim overreaches.

All live results are from our own three test drivers, each with one planted
defect, and from their clean twins. No unmodified SDP service has been run.

## Novelty

- **[not claimed]** First to fuzz QNX / first QNX message fuzzer. Prior art:
  Plaskett & Geshev, QNXSecurity (IPCFuzz/MsgFuzz).
- **[reproducible]** Message formats are derived from the driver's own header and
  the layout and `devctl` codes are checked against `qcc`. `extractor.py`,
  `layout.py`, `tests/test_layout.py`.
- **[live]** Every distinct finding has a one-message `.c` reproducer that builds
  with `qcc` and replays the verdict 3/3 on the planted driver and `ok` 3/3 on
  the clean twin. `acceptance/sensor_rm/reproducers/`,
  `acceptance/logbuf_rm/reproducers/`, `acceptance/ring_rm/reproducers/`,
  `record.json` → `findings`.
- **[live]** Bystander cost of one message, median and range over 10 runs,
  against a quiet baseline. `acceptance/sensor_rm/record.json` → `bystander_table`.
- **[live]** Two-lane per-tick timeline: the client of the driver under test
  breaks at the message; the client of an independent driver has no failed
  request. `acceptance/sensor_rm/timeline/`.
- **[live, planted targets only]** Harden-and-prove with a guard: the generated
  `pf_guard.h` makes every reproducer get an error reply while valid messages
  still pass and the bystander stays inside the budget.
  `acceptance/sensor_rm/record.json`, `acceptance/logbuf_rm/record.json` and
  `acceptance/ring_rm/record.json` → `fix_proof`. Proved for these reproducers
  on drivers we can rebuild; not a proof for all inputs.
- **[live]** A guard for a bound the header cannot express: the `logbuf_rm`
  window (`offset + nbytes <= 256`) is named once in `target.json`, and the
  generated check avoids the overflowing sum. The tool does not discover such
  a limit by itself. `acceptance/logbuf_rm/guards/pf_guard.h`. The same holds
  for a single field against a named limit (`ring_rm`, `min_count <= 16`):
  `acceptance/ring_rm/guards/pf_guard.h`.
- **[live]** Recovery when a driver stops serving: under the harness watchdog
  the driver was restarted in 10 of 10 runs and lane A of the timeline
  recovers. `acceptance/sensor_rm/record.json` → `bystander_table[].recovery`,
  `acceptance/sensor_rm/timeline/`. The watchdog is our test fixture, not PLMS
  and not a production health monitor.
- **[live]** The watchdog also recovers a frozen (`SIGSTOP`) driver, through
  its rule for a heartbeat call that never returns; three runs.
  `docs/WATCHDOG_SELFCHECK_2026-11-26.md`.
- **[live]** A finding where the driver goes silent: the planted `ring_rm`
  build receives a valid request and never answers it. Found by the campaign,
  replayed 3/3, `ok` 3/3 on the clean twin, restarted by the watchdog in 10 of
  10 runs. `acceptance/ring_rm/record.json`.
- **[vendor]** Why a client cannot time out of that state: QNX 8.0
  documentation on `_NTO_CHF_UNBLOCK`, `TimerTimeout()` and the resource-manager
  unblock handling; pages and quotes in `docs/SILENT_DRIVER_2026-11-27.md`.
- **[live]** What the documentation pages we read do not state, observed on
  the guest: a client held by a silent resource manager is not removed by
  `SIGKILL`, is not freed by closing or detaching the connection from another
  thread, and a process holding a descriptor to that driver cannot exit; all
  are released when the driver dies. Five variants, one observation each, in
  the same note.
- **[live]** The harness clients cannot be held by a silent driver. The
  week-3 deadline meter, rebuilt from git history, stalls (no result two
  seconds after its run should have ended); the current one finishes on time
  and counts the misses. Twelve checks, `build/silent_selfcheck.sh`, output in
  the same note.
- **[live]** The change of meter does not visibly move the first driver's
  numbers: 10 alternating pairs, quiet 2.5 vs 2 missed deadlines, "stops
  serving" 44 vs 45. `build/meter_ab.sh`, same note. The `sensor_rm` and
  `logbuf_rm` packs themselves were not re-measured.
- **[live]** A QNX 8.0 image built with `mkqnximage --secpol=secure` confines
  the demo driver: ten checks decided by execution, including a recorded
  reproducer that no longer reaches the planted build from a non-allowed type,
  and the same message still stopping it from an allowed type.
  `docs/secpol_evidence_2026-11-26/`, `build/secpol_check.sh`.
- **[reproducible]** The driver's part of that policy is generated from
  `target.json` (`pathfuzz secpol`). Given the week-3 facts, its statements
  equal the week-3 hand-written fragment. `tests/test_secpol.py`.
- **[live]** Compiled on the same base, the two give the same policy binary
  (same checksum). The image built from the generated fragment, with the one
  ability the reworked clients need (`fork`), passes all ten checks.
  `docs/secpol_evidence_2026-11-27/`.
- **[live]** Bystander numbers on three images (no policy, policy recorded,
  policy enforced), 10 runs per cell: quiet baseline 7 (3–15), 6.5 (2–11),
  6.5 (3–13) missed deadlines; a valid message 5.5 (2–10), 6 (2–11),
  6.5 (1–10). No cost of enforcement that this setup can resolve. The
  "driver exits" row (20, 21.5, 25) is not like for like: the core dumper was
  still running on the enforcing image. Same folder, `build/secpol_cost.sh`.
- **[reproducible]** The guards are plain C: host tests compile them with every
  compiler found (`cc`, `gcc`, `clang`) under `-Wall -Wextra -Werror` and run
  them on the reproducer bytes and valid seeds. `tests/test_harden.py`,
  `tests/test_window.py`. Run under GCC 14.2 and Clang 19.1 on Linux:
  `docs/CI_LOCAL_2026-11-26.md`.
- **[reproducible]** The acceptance verdict can be recomputed offline from the
  recorded evidence. `pathfuzz accept --from-run`, `build/check_quickstart.sh`.
- **[not built]** A policy in the acceptance pack, recovery (a watchdog) under
  the policy, a review of the generated base policy, and a PLMS-supervised
  restart (README, "Planned, not built").

## Counts (0 is published too)

- **[live]** `sensor_rm`, 300 executed inputs: 12 raw findings, 11 reproduced,
  2 distinct (one where the driver exits, attributed to `sensor_rm.c:75`; one
  where it stops serving valid requests). Both come from the single planted
  length defect. `runs/cov_20261127-043556Z/`. Clean twin: 0 findings,
  `runs/cov_20261127-044617Z/`.
- **[live]** `logbuf_rm`, 300 executed inputs: 1 raw finding, 1 reproduced (the
  driver exits, attributed to `logbuf_rm.c:76`). `runs/cov_20261127-044748Z/`.
  Clean twin: 0 findings, `runs/cov_20261127-045157Z/`.
- **[live]** `ring_rm`, 300 executed inputs: 20 raw findings, 17 reproduced,
  1 distinct (the driver goes silent; no source line, the process stays
  alive). `runs/cov_20261127-060024Z/`. Clean twin: 0 findings,
  `runs/cov_20261127-060850Z/`.
- **[live]** `ring_rm`, driver goes silent: 117 missed 1 ms deadlines
  (108–130) vs baseline 2.5 (2–7) under the watchdog; 1972 (1962–1979) vs 4
  (1–8) without it, the request still blocked at the end of 10/10 runs. After
  the guard: 2 (0–4) vs 2 (0–6). Recovery: declared stuck 97.0 ms (92.9–115.0)
  after the message, answering again 17.8 ms (13.2–25.2) after the kill,
  bystander outage 117.0 ms (105.6–128.3). Measured with the week-4 meter.
- **[live]** `sensor_rm`, driver stops serving: 39.5 missed 1 ms deadlines
  (36–49) vs baseline 3 (1–5) under the watchdog; 1969 (1956–1980) vs 2.5 (0–6)
  without it. Driver exits: 15 (10–20) vs 4.5 (1–7). After the guard: 4 (0–15)
  vs 2.5 and 4 (0–9) vs 2. Medians and ranges over 10 runs.
- **[live]** `logbuf_rm`, driver exits: 15.5 (13–22) vs 5.5 (0–11). After the
  guard: 2 (1–6) vs 3.
- **[live]** Recovery of the "stops serving" finding, 10 runs: declared stuck
  31.3 ms (28.2–38.2) after the message, answering again 9.4 ms (8.6–11.1)
  after the kill, bystander outage 38.4 ms (34.9–45.6), no restart in the
  baseline runs. These times follow from the watchdog settings (10 ms / 20 ms /
  3) and the emulator.
- **[live]** Verdicts at budget 5: all three planted drivers REJECT (exit 1),
  all three clean twins ACCEPT (exit 0). `acceptance/*/VERDICT.txt`.
- **[live]** Earlier runs (11 Nov spike, 26 Nov week 1, week 2) are kept in
  `runs/` with their own numbers. The week-2 runs were taken without the
  watchdog; their "stops answering" number (1971) matches this week's
  no-watchdog reference (1969).
- **[not built]** The remaining seven planned defect classes and a found/N
  score (`docs/case_set_plan.md`; #1, #8 and a variant of #5 exist).
- **[not built]** Third-party / unmodified-SDP target table. Any finding there is
  reported privately to the vendor; public text says "N found, N reported".

## Need / market (not ours to prove)

- **[vendor]** QNX 8.0 System Security Guide: most resource-manager
  vulnerabilities come from improper length checking and improper permission
  checking; `devctl` `nbytes` should not be trusted for message length.
- **[vendor]** CVE-2026-54436: heap-based buffer overflow in the io-char
  library's `devctl` handler, QNX SDP 8.0/7.1/7.0, CWE-122, CVSS 7.4, published
  10 Nov 2026 (BlackBerry KB support.blackberry.com/pkb/s/article/141341). Same
  bug class as our planted case. We do not reproduce it.
- **[vendor]** QNX runs in 275M+ vehicles (QNX press release, Counterpoint-
  verified, Dec 2025). No public QNX developer count is asserted.

## What the acceptance pack is not

- **[not claimed]** A certificate, or a statement about any standard or
  regulation. It is a test record against a budget the user chose. An ACCEPT
  bounds what the executed inputs found; it does not show the absence of defects.

## AI use

- **[not built]** A model labeller for header fields. No model is used in the
  code. Field roles come from a deterministic name heuristic, which is what the
  unit tests exercise.

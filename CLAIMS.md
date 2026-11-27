# Claims

Every number or assertion the project makes, tagged:

- **[reproducible]** anyone can re-run it from this repo with no SDK and get the
  same result.
- **[live]** measured on the target (QNX 8.0 in QEMU, TCG, emulated) and captured
  in a committed run. Absolute timings will differ on hardware.
- **[vendor]** a figure published by QNX/BlackBerry; cited, not ours.
- **[not built]** explicitly not built; listed so no claim overreaches.

All live results are from our own test driver with one planted defect and from
its clean twin. No unmodified SDP service has been run.

## Novelty

- **[not claimed]** First to fuzz QNX / first QNX message fuzzer. Prior art:
  Plaskett & Geshev, QNXSecurity (IPCFuzz/MsgFuzz).
- **[reproducible]** Message formats are derived from the driver's own header and
  the layout and `devctl` codes are checked against `qcc`. `extractor.py`,
  `layout.py`, `tests/test_layout.py`.
- **[live]** Every distinct finding has a one-message `.c` reproducer that builds
  with `qcc` and replays the verdict 3/3 on the planted driver and `ok` 3/3 on
  the clean twin. `runs/cov_20261127-032543Z/results.json`,
  `acceptance/sensor_rm/reproducers/`.
- **[live]** Bystander cost of one message, median and range over 10 runs,
  against a quiet baseline. `acceptance/sensor_rm/record.json` → `bystander_table`.
- **[live]** Two-lane per-tick timeline: the client of the driver under test
  breaks at the message; the client of an independent driver has no failed
  request. `acceptance/sensor_rm/timeline/`.
- **[live, planted target only]** Harden-and-prove with a guard: the generated
  `pf_guard.h` makes both reproducers get an error reply while valid messages
  still pass and the bystander stays inside the budget.
  `acceptance/sensor_rm/record.json` → `fix_proof`. Proved for these reproducers
  on a driver we can rebuild; not a proof for all inputs.
- **[reproducible]** The guard is plain C: a host test compiles it and runs it on
  the reproducer bytes and a valid seed. `tests/test_harden.py`.
- **[reproducible]** The acceptance verdict can be recomputed offline from the
  recorded evidence. `pathfuzz accept --from-run`, `build/check_quickstart.sh`.
- **[not built]** `secpol` fragment for binary-only drivers. A probe policy
  compiles with `secpolcompile`, but our image has no security policy support
  enabled, so nothing is enforced and nothing is claimed (README, "Planned, not
  built").

## Counts (0 is published too)

- **[live]** Planted driver, 300 executed inputs: 12 raw findings, 11 reproduced,
  2 distinct (one where the driver exits, attributed to `sensor_rm.c:75`; one
  where it stops answering). Both come from the single planted length defect.
  `runs/cov_20261127-032543Z/`.
- **[live]** Clean twin, 300 executed inputs: 0 findings.
  `runs/cov_20261127-033452Z/`.
- **[live]** Driver exits: 24 missed 1 ms deadlines (21–29) vs baseline 4 (2–9).
  Driver stops answering: 1971 (1966–1984) vs 4 (1–13). After the guard: 4.5
  (0–9) vs 4 and 4.5 (1–7) vs 5.5. Medians and ranges over 10 runs.
- **[live]** Verdicts at budget 5: planted driver REJECT (exit 1), clean twin
  ACCEPT (exit 0). `acceptance/*/VERDICT.txt`.
- **[live]** Earlier runs (11 Nov spike, 26 Nov week-1 run) are kept in `runs/`
  with their own numbers; they stored ranges only, no medians.
- **[not built]** More planted defect classes and a found/N score.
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

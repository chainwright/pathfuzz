# Claims

Every number or assertion the project makes, tagged:

- **[reproducible]** — anyone can re-run it from this repo and get the same result.
- **[live]** — shown working on the target (QEMU), captured in the demo/report.
- **[vendor]** — a figure published by QNX/BlackBerry; cited, not ours.
- **[not claimed]** — explicitly NOT asserted, to avoid overreach.

## Novelty

- **[not claimed]** First to fuzz QNX / first QNX message fuzzer. Prior art:
  Plaskett & Geshev, QNXSecurity (IPCFuzz/MsgFuzz), ~2016.
- **[reproducible]** Message formats are derived from the driver's own headers
  (field layout + length/offset/count labels). See `extractor.py` + tests.
- **[live]** *(planned)* Each finding has a one-message `.c` reproducer that
  builds with `qcc` and replays the verdict.
- **[live]** *(planned)* Real-time cost per finding (missed deadlines of a 1 kHz
  client, max blocked time, restart time).
- **[live]** *(planned)* Harden-and-prove: reproducer rejected after the patch /
  secpol rule; campaign green.

## Counts (filled as the campaign runs; 0 is published too)

- **[live]** *(planned)* Planted defects found: N / 10, false positives on the
  clean twin: M.
- **[live]** *(planned)* Third-party findings: per target, with repo + commit +
  licence. Reported privately to the vendor; public text says "N found, N reported".

## Need / market (not ours to prove)

- **[vendor]** QNX 8.0 System Security Guide: most resource-manager
  vulnerabilities come from improper length checking and improper permission
  checking; `devctl` `nbytes` should not be trusted for message length.
- **[vendor]** QNX runs in 275M+ vehicles (QNX press release, Counterpoint-
  verified, Dec 2025). No public QNX developer count is asserted.
- **[not claimed]** A specific public CVE for a QNX resmgr `devctl`/`io_*`
  length/offset bug. None was found; we do not claim one exists.

## AI use

- **[reproducible]** The model, when used, only labels header fields to steer
  generation. No finding is decided by the model; execution decides. The field
  labeller also runs as a deterministic name-heuristic with no model at all
  (that is what the unit tests exercise).

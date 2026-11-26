# Claims

Every number or assertion the project makes, tagged:

- **[reproducible]** — anyone can re-run it from this repo and get the same result.
- **[live]** — shown working on the target (QEMU), captured in a committed run.
- **[vendor]** — a figure published by QNX/BlackBerry; cited, not ours.
- **[not built]** — explicitly NOT built yet; listed so no claim overreaches.

## Novelty

- **[not claimed]** First to fuzz QNX / first QNX message fuzzer. Prior art:
  Plaskett & Geshev, QNXSecurity (IPCFuzz/MsgFuzz).
- **[reproducible]** Message formats are derived from the driver's own headers
  (field layout + length/offset/count labels), and the layout + `devctl` codes
  are checked against `qcc`. See `extractor.py`, `layout.py` + tests.
- **[live, 1 planted finding]** The finding has a one-message `.c` reproducer
  that builds with `qcc` and replays the verdict (3/3 on the planted driver, ok
  3/3 on the clean twin). `runs/spike_*/repro_1.c`, `runs/campaign_*/repro_1.c`.
- **[live, 1 planted finding]** Real-time cost of that one message (missed
  deadlines of a 1 kHz client, max block, outage). `runs/*/results.json`.
- **[not built]** Harden-and-prove: a guard patch or `secpol` rule that makes the
  reproducer be rejected with the real-time cost back inside budget. No code yet.

## Counts (filled as the campaign runs; 0 is published too)

- **[live]** Planted driver: 5 crashes / 21 messages, 1 minimised reproducer;
  clean twin 0 / 21, 0 harness errors (`runs/campaign_20261111-151712Z/`).
- **[not built]** Full planted case set (target 10) and the found/10 score.
- **[not built]** Third-party / unmodified-SDP target table (repo + commit +
  licence + sent + findings). Any finding is reported privately to the vendor;
  public text says "N found, N reported".

## Need / market (not ours to prove)

- **[vendor]** QNX 8.0 System Security Guide: most resource-manager
  vulnerabilities come from improper length checking and improper permission
  checking; `devctl` `nbytes` should not be trusted for message length.
- **[vendor]** CVE-2026-54436: heap-based buffer overflow in the io-char
  library's `devctl` handler, QNX SDP 8.0/7.1/7.0, CWE-122, CVSS 7.4, published
  10 Nov 2026 (BlackBerry KB support.blackberry.com/pkb/s/article/141341). This
  is the same bug class as planted case #1.
- **[vendor]** QNX runs in 275M+ vehicles (QNX press release, Counterpoint-
  verified, Dec 2025). No public QNX developer count is asserted.

## AI use

- **[not built]** A model labeller for header fields. No model is used in the
  code today; field roles come from a deterministic name heuristic, which is
  what the unit tests exercise. A bounded model-assisted labeller (hint only;
  execution still decides every verdict) is planned
  (`docs/format_extractor_design.md` §AI role).

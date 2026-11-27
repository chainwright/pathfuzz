# Claims

Every number or assertion the project makes, tagged:

- **[reproducible]** anyone can re-run it from this repo with no SDK and get
  the same result.
- **[live]** measured on the target (QNX 8.0 in QEMU, TCG, emulated) and
  captured in a committed run. Absolute timings will differ on hardware.
- **[needs SDK]** decided by `qcc` in the SDK container; no guest needed.
- **[vendor]** published by QNX/BlackBerry; cited, not ours.
- **[not built]**, **[not claimed]**: listed so no claim overreaches.

Live results come from three test drivers we wrote, each with one planted
defect, their clean twins, and one unmodified open-source driver. No service
shipped in the SDP and no closed supplier binary has been run. All packs were
measured on 27 Nov 2026, 08:43–09:18 UTC, in one session (`docs/HISTORY.md`).

## One caveat on every timing number

- **[live]** In this emulator the 1 kHz client itself woke more than 1 ms late
  on 1182 to 2068 of 3000 ticks per run (39 to 69 %) in the rows with a
  supervisor; fewer where its loop was blocked for most of the run. Those
  ticks are counted as `late_wakeups` and are not missed deadlines, because a
  deadline is measured from issue to reply. `acceptance/*/record.json` →
  `timing_note`, `bystander_table[].late_wakeups`.
- **[vendor]** QNX 8.0 aligns timer expiry to a tick of 1 ms by default
  (https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/timing.html,
  read 27 Nov 2026). We attribute the late wake-ups to that tick together with
  QEMU TCG. We did not separate the two.

## Novelty

- **[not claimed]** First to fuzz QNX messages. Prior art: Plaskett and
  Geshev, QNXSecurity (https://github.com/scriptingxss/QNXSecurity).
- **[not claimed]** That a client cannot time out of a silent driver. It is
  documented QNX behaviour and others have written it up.
- **[live]** Bystander cost of one message, median and range over 10 runs,
  against a quiet baseline. `acceptance/*/record.json` → `bystander_table`.
- **[live, planted targets only]** A generated guard proved by replay: every
  reproducer gets an error reply, valid messages still pass, the bystander
  stays inside the budget. `record.json` → `fix_proof`. Not a proof for all
  inputs.
- **[needs SDK]** Message formats come from the driver's header, and layout
  and `devctl` codes are compiled as `_Static_assert`s by `qcc` in every
  coverage-guided run. `record.json` → `campaign.meta.layout_check`
  (14 assertions for `sensor_rm`).
- **[reproducible]** The layout arithmetic itself, including unions and nested
  structs, against the host C compiler. `tests/test_layout.py`,
  `tests/test_shapes.py`.

## What ran, with counts (0 is published too)

- **[live]** `sensor_rm`, 300 inputs, 42 edges: 12 raw findings, 11
  reproduced, 2 distinct (the driver exits, attributed to `sensor_rm.c:75`;
  the driver stops serving). Both come from the one planted defect.
  `runs/cov_20261127-084359Z/`. Twin: 49 edges, 0 findings, `-085517Z`.
- **[live]** `logbuf_rm`, 300 inputs, 30 edges: 1 raw, 1 reproduced (exits,
  `logbuf_rm.c:76`). `-085652Z`. Twin: 31 edges, 0 findings, `-090109Z`.
- **[live]** `ring_rm`, 300 inputs, 31 edges: 21 raw, 18 reproduced, 1
  distinct (goes silent; no source line). `-090313Z`. Twin: 0, `-091345Z`.
- **[live]** `eventfd_mgr` (third party, unmodified, not instrumented): 300
  inputs without coverage feedback (222 writes, 112 reads, 114 opens, 133
  closes), 0 findings, 0 held requests. `-091602Z`. One run.
- **[live]** Every distinct finding replays 3/3 on the planted build and is
  `ok` 3/3 on the clean twin.
- **[live]** Verdicts at budget 5: three planted drivers REJECT, three twins
  and `eventfd_mgr` ACCEPT. `acceptance/*/VERDICT.txt`.

## Missed 1 ms deadlines of the bystander, median (range), 10 runs

- **[live]** `sensor_rm`, stops serving: 42 (38–52) vs baseline 4 (0–8) with
  the watchdog; 1972.5 (1964–1980) vs 5 (1–10) without, which is the rest of a
  3 s run with no recovery. Exits: 11 (7–20) vs 3 (0–8). After the guard:
  3.5 (1–7) vs 4, and 3 (1–4) vs 3.5.
- **[live]** `logbuf_rm`, exits: 12.5 (9–16) vs 2 (0–6). After the guard:
  3 (1–7) vs 1.5.
- **[live]** `ring_rm`, goes silent: 118.5 (104–136) vs 4 (0–6) with the
  watchdog; 1973.5 (1944–1980) vs 4 (1–13) without, the request still blocked
  at the end of 10/10 runs. After the guard: 5 (0–9) vs 6.
- **[live]** Valid messages: `sensor_config` 1 (0–5) vs 3; `logbuf_put`
  5 (1–7) vs 2; `ring_config` 3.5 (2–13) vs 5.5. `eventfd_mgr` with only the
  probe requests: 5 (2–8), no restart.
- **[live]** Recovery, `sensor_rm` stops serving: declared stuck 30.8 ms
  (27.4–37.4) after the message, answering 11.4 ms (9.5–13.2) after the kill,
  bystander outage 41.1 ms (37.1–50.1). `ring_rm`: 99.1 ms (90.3–114.1),
  18.2 ms (11.6–23.8), 116.8 ms (105.0–133.5). Restarted in 10 of 10 runs, no
  restart in any baseline run. These follow from the watchdog settings
  (10 ms / 20 ms / 3) and the emulator.

## Harness and platform

- **[live]** The watchdog recovers a frozen (`SIGSTOP`) driver through its
  rule for a heartbeat call that never returns. Six runs, all outputs kept:
  `docs/WATCHDOG_SELFCHECK_2026-11-27.md` (three earlier runs, one output
  kept: `docs/WATCHDOG_SELFCHECK_2026-11-26.md`).
- **[vendor]** Why a client cannot time out of a silent driver: QNX 8.0
  documentation on `_NTO_CHF_UNBLOCK` and `TimerTimeout()`; pages and quotes
  in `docs/SILENT_DRIVER_2026-11-27.md`.
- **[live]** Observed on the guest, one observation each, not found in the
  pages we read: such a client survives `SIGKILL`, is not freed by closing or
  detaching the connection from another thread, a process holding a
  descriptor to that driver cannot exit, and a process start from one that
  holds such a connection is held too. Same note and `docs/DETAILS.md`.
- **[live]** The harness clients cannot be held: twelve checks,
  `build/silent_selfcheck.sh`, re-run with the iteration-5 tools (12 of 12).
- **[live]** A standalone reproducer built with one `qcc` line shows its
  outcome without the tool: exit 50 on the planted `ring_rm`, exit 10 on the
  twin. `docs/TRANSCRIPTS_2026-11-27.md`.
- **[needs SDK]** A header with unguarded SDP includes, a union, a nested
  struct, `pid_t` and a length called `extent` is read as delivered; 20
  assertions accepted by `qcc`. Same file, `build/extract_check.sh`.
- **[live]** A QNX 8.0 image built with `mkqnximage --secpol=secure` confines
  the demo driver: ten checks decided by execution.
  `docs/secpol_evidence_2026-11-27/`. Measured in iteration 4, not repeated.
- **[live]** Bystander on three images (no policy, recorded, enforced), 10
  runs per cell: quiet 7 (3–15), 6.5 (2–11), 6.5 (3–13). No cost of
  enforcement this setup can resolve. Iteration 4, different steps than the
  packs; the three images are compared with each other only.
- **[reproducible]** The policy fragment is generated from `target.json`.
  `tests/test_secpol.py`.
- **[reproducible]** The guards are plain C, compiled by every host compiler
  found and run on the reproducer bytes. `tests/test_harden.py`,
  `tests/test_window.py`, `tests/test_block.py`.
- **[reproducible]** The verdict of every committed pack is recomputed offline
  from its run; a run of another target is refused.
  `build/check_quickstart.sh`, `tests/test_reach.py`.
- **[reproducible]** `pathfuzz.sarif` in the seven packs validates against
  the OASIS SARIF 2.1.0 schema (checked 27 Nov 2026 with `jsonschema` against
  the schema file downloaded from docs.oasis-open.org, SHA-256 `c3b4bb2d…682e`;
  the schema is not committed). `tests/test_exports.py` repeats it when
  `PF_SARIF_SCHEMA` points at the file.

## Need (not ours to prove)

- **[vendor]** QNX 8.0 System Security Guide, "Resource managers and
  vulnerabilities": "Most vulnerabilities in resource managers belong to one
  of the following two categories: improper length checking leading to buffer
  overflows / improper permission checking".
  https://www.qnx.com/developers/docs/8.0/com.qnx.doc.security.system/topic/manual/res_managers.html
  (page updated August 11, 2025; read 27 Nov 2026). The statement that
  `nbytes` "is supplied by the client and cannot be trusted" is on the sibling
  page `.../manual/message_checking.html`.
- **[vendor]** CVE-2026-54436: heap-based buffer overflow in the io-char
  library's `DCMD_CHR_WAITINFO` `devctl()` handler, QNX SDP 8.0/7.1/7.0,
  CWE-122, CVSS 7.4 (CNA BlackBerry), published 10 Nov 2026.
  https://nvd.nist.gov/vuln/detail/CVE-2026-54436 . The vendor advisory
  (KB 141341) sits behind a login; we read the CVE record, not the advisory.
  Our planted case is a trusted-length overflow of a static buffer: the same
  family, not the same CWE. We do not reproduce the CVE.
- **[vendor]** "Debugging and testing is now the single biggest challenge
  facing automotive software teams, cited by 44% of developers": QNX press
  release of 21 Oct 2026 on its "Under the Hood: SDV Developer Report".
  https://qnx.software/en/press-release/2026/qnx-research-finds-automotive-developers-spend-more-than-a-third-of-their-time-on-software-plumbing
- **[vendor]** "QNX software is used in more than 275 million vehicles on the
  road." https://qnx.software/en/about-qnx/our-story (read 27 Nov 2026).
- **[vendor]** PLMS sends its heartbeat from inside the supervised process
  (`fsp_plms_WatchdogHeartbeat()`), QNX 8.0 PLMS User's Guide,
  https://www.qnx.com/developers/docs/8.0/com.qnx.doc.plms/topic/fsp_plms_watchdogheartbeat.html .
  PLMS is in the installed SDP (`usr/sbin/plms` in the x86_64 target tree). QNX also has HAM
  (https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.sys_arch/topic/ham_HAM.html);
  we used neither.

## What the acceptance pack is not

- **[not claimed]** A certificate, or a statement about any standard or
  regulation. It is a test record against a budget the user chose. An ACCEPT
  bounds what the executed inputs found. `handling.json` uses CSAF/VEX field
  names and is not a CSAF document.

## Not built

- **[not built]** See `docs/BUILT.md`, "Planned, not built". No model is used
  in the code.

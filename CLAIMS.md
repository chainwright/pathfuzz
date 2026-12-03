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
defect, their clean twins, a stripped build of one of them run with no header,
and one unmodified third-party example resource manager that answers reads
only. No service shipped in the
SDP and no closed supplier binary has been run. Six packs were measured on
27 Nov 2026, 08:43–09:18 UTC, in one session; two more (`sensor_bin`,
`devnow`) on 1 Dec 2026, 14:33–14:41 UTC (`docs/HISTORY.md`).

## One caveat on every timing number

- **[live]** Under emulation (QEMU TCG) our 1 kHz client woke more than 1 ms late on
  452 to 2068 of 3000 ticks per run (15 to 69 %) across the six 27 Nov packs:
  1168 to 2068 (39 to 69 %) in every row but one, and 452 to 665 (15 to 22 %)
  in the `ring_rm` no-watchdog row, where its loop was blocked for most of the
  run. In the two 1 Dec packs: 1065 to 2010 (36 to 67 %) for `sensor_bin`,
  1087 to 1786 (36 to 60 %) for `devnow`. Those ticks are counted as
  `late_wakeups`. The wake-up delay itself is not charged: each deadline is
  timed from when the request is issued. A tick that woke late still counts
  as missed if its request fails or is slow (`drivers/common/rt_client.c`).
  `acceptance/*/record.json` → `timing_note`,
  `bystander_table[].late_wakeups` and `.baseline_late_wakeups`; each pack's
  `VERDICT.txt` gives its own range.
- **[not claimed]** A cause for the late wake-ups. We did not isolate it, and
  there is no hardware run.

## Novelty

- **[not claimed]** First to fuzz QNX messages. Prior art: Plaskett and
  Geshev, QNXSecurity (https://github.com/alexplaskett/QNXSecurity).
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
- **[not run here]** `eventfd_mgr` (third party, built unmodified at a pinned
  commit): not evaluated and not in this repository until the organisers say
  whether BlackBerry-published code counts as QNX-provided software under their
  27 Nov forum answer.
- **[live]** `sensor_bin` (our planted `sensor_rm`, stripped, not
  instrumented, no header given to the tool; one run, 1 Dec 2026): 300 inputs,
  no coverage feedback, 7 raw findings, 7 reproduced, 2 distinct (stops
  serving; exits), each minimised to one 16-byte `devctl` message and replayed
  3/3. No twin replay, no source line and no guard in this mode. We wrote the
  driver and its two seed messages. `runs/cov_20261201-143328Z/`.
- **[live]** `devnow`, a small read-only example resource manager from an
  individual's public repository (`github.com/xtang2010/articles` @
  `b99748e`, BSD-2-Clause, © 2020 its author), built unmodified: 300 inputs,
  0 findings, ACCEPT. It answers reads only, so the run is shallow. Not
  instrumented; one run, 1 Dec 2026; 420 reads and 80 closes, no coverage
  feedback, 0 held requests. `runs/cov_20261201-143950Z/`.
- **[live]** Every distinct finding replays 3/3 on the planted build and is
  `ok` 3/3 on the clean twin (the `sensor_bin` findings: 3/3, no twin).
- **[live]** Verdicts at budget 5: three planted drivers and `sensor_bin`
  REJECT, three twins and `devnow` ACCEPT (`eventfd_mgr`: not included,
  above). `acceptance/*/VERDICT.txt`.
- **[not claimed]** That the binary-only path works on a closed supplier
  binary, or that 0 findings on `devnow` says more than these 300 inputs.

- **[live]** `pathfuzz regress`, two runs on 1 Dec 2026: the two stored
  reproducers of the `sensor_rm` pack, three replays each. On the clean twin:
  2 of 2 fixed, none new against the twin's own pack, exit 0. On the planted
  build: 2 of 2 still affected, exit 1. A valid request was answered by both
  builds first. `regress/sensor_rm__*/regress.json`.
- **[live]** A third `regress` run on the clean twin, recorded for the film
  on 1 Dec 2026 (22:00 UTC) together with the guest console: 2 of 2 fixed,
  exit 0. No pack of the new build was given, so new findings were not
  looked for. `regress/live_20261201-220024Z__sensor_rm_twin/`,
  `docs/TRANSCRIPTS_2026-12-01_film.md`.
- **[live]** The README's `accept` on `sensor_rm`, run on the guest for the
  film on 3 Dec 2026 at `e02be19`: REJECT, exit 1; the generated guard,
  compiled in, rejects both reproducers and keeps the valid messages and the
  budget. `live/accept_20261203-070606Z__sensor_rm/`,
  `docs/TRANSCRIPTS_2026-12-03_live_accept.md`.
- **[live]** Our budget candidate (fix 3: every check, then a 120 ms wait),
  run once more on the guest for the film on 3 Dec 2026 at `e1a0e78`: no
  finding, the three contracts held, REJECT by the deadline budget, 122.5
  (104–131) missed deadlines against a quiet 0, exit 1. One take.
  `live/accept_20261203-090635Z__sensor_rm_patch_3/`,
  `docs/TRANSCRIPTS_2026-12-03_live_fix3.md`.
- **[reproducible]** The film's sound: one click per deadline met, a lower
  click per late reply, nothing for a failed request, from the tick logs.
  `tools/ticks_to_clicks.py`, `tests/test_ticks_to_clicks.py`.
- **[reproducible]** Verdict and exit code of both are recomputed offline
  from the recorded replays. `pathfuzz regress --from`, `tests/test_regress.py`.
- **[not claimed]** That "fixed" covers anything but those reproducers, or
  that `regress` was run on a supplier's rebuild: the twin stands in for one.

- **[live]** Referee session with two scripted candidate patches to the
  planted `sensor_rm` (1 Dec 2026, 19:08–19:10 UTC, clean tree at `4fb0049`,
  the tool before the contract probe).
  Patch 1 (a cap of 4096 on the length): `regress` STILL AFFECTED, 1 of 2
  (the stops-serving finding 3/3, the exit finding fixed), exit 1; refused,
  not priced. Patch 2 (length checked against the buffer and the bytes
  received): `regress` FIXED, 2 of 2, exit 0; `accept` on the patched build:
  300 inputs, 47 edges, 0 findings, ACCEPT, exit 0.
  `sessions/referee_20261201-190827Z/`, `runs/cov_20261201-190921Z/`.
- **[live]** Referee session with one patch proposed by a language model
  (1 Dec 2026, 19:12–19:14 UTC, clean tree at `68c6589`, the tool before the
  contract probe): `regress` FIXED, 2 of 2, exit 0; `accept`: 300 inputs,
  0 findings, ACCEPT, exit 0. The prompt, the reply and the diff (the model is
  not named) are in `sessions/referee_20261201-191248Z/round_1/`.
- **[live]** Both judged again by the tool with the contract probe (1 Dec
  2026, 21:07–21:08 UTC, clean tree at `3ec4571`; the stored patched sources,
  nothing proposed). The model's patch: `regress` CONTRACT BROKEN, exit 1,
  refused by contract `sensor_config.zero must be 0 (reserved)`, 2 of 2 probe
  messages accepted; 2 of 2 stored reproducers still fixed.
  `sessions/recheck_20261201-210703Z__referee_20261201-191248Z/`. The scripted
  pair: patch 1 again STILL AFFECTED (1 of 2); patch 2, which had passed, now
  CONTRACT BROKEN for the same contract.
  `sessions/recheck_20261201-210724Z__referee_20261201-190827Z/`. The two
  earlier session folders are kept as recorded, except the `model` field of the
  19:12 session, which we changed on 1 Dec (0100642) to "a language model, not
  named"; nothing else in either folder was edited.
- **[live]** Referee session with four scripted candidates, the current rule
  (1 Dec 2026, 21:08–21:13 UTC, clean tree at `3ec4571`). Patch 1 (4096 cap):
  STILL AFFECTED, 1 of 2, exit 1, refused by replay. Patch 2 (length bounded,
  reserved field unchecked): CONTRACT BROKEN, exit 1, refused by contract
  `sensor_config.zero must be 0 (reserved)`; not priced. Patch 3 (every check,
  then a 120 ms wait in the handler): `regress` FIXED, 2 of 2, 3 contracts
  held, exit 0; `accept` REJECT, exit 1, `refusal` = deadline budget: 0
  findings in 300 inputs, the valid `sensor_config` message 106 (99–115)
  missed deadlines vs baseline 0 (0–36), excess 106, budget 5; the watchdog
  restarted the driver in 10 of 10 runs. Patch 4 (every check): FIXED, 3
  contracts held, exit 0; ACCEPT, exit 0, 1 (0–2) vs 1 (0–3).
  `sessions/referee_20261201-210810Z/`, `runs/cov_20261201-210942Z/`,
  `runs/cov_20261201-211144Z/`.
- **[live]** Six referee sessions with a patch proposed by a language model
  (not named), two each on `sensor_rm`, `ring_rm`, `logbuf_rm` (1 Dec 2026,
  21:13–21:27 UTC, clean tree at `07e2a59`). Each: one round; `regress` FIXED
  (2 of 2, 1 of 1, 1 of 1), all declared contracts held (3, 5, 5), exit 0;
  `accept`: 300 inputs, 0 findings, ACCEPT, exit 0. Scoreboard: 6 proposed,
  0 refused by replay, 0 by contract, 0 by budget, 6 passed. `SESSIONS.md`,
  `sessions/referee_20261201-211337Z/` … `-212528Z/`.
- **[live]** The budget candidate re-run without the watchdog (1 Dec 2026,
  23:57 UTC, clean tree at `e1b7946`; the meter that charges every period a
  late reply covers): `regress` FIXED, exit 0; `accept` REJECT, exit 1,
  `refusal` deadline budget, 0 findings in 300 inputs; the valid
  `sensor_config` message cost 132.5 (128–188) missed deadlines against a
  baseline of 7.5 (0–48), budget 5. Higher than the 106 with the watchdog,
  because the unsupervised driver is not restarted; the refusal stands on the
  meter. `sessions/referee_20261201-235716Z/`, `runs/cov_20261201-235806Z/`.
- **[live]** Prompt A/B, 14 referee sessions with a language model (not
  named) proposing (2 Dec 2026, 00:32-01:10 UTC; ten at clean tree `5233fa9`,
  four at `31da9d3`). Arm A (field comments stripped, no sentence about
  contracts or a budget): 7 sessions, first patch refused in 4, passed in 3.
  Arm B (the earlier prompt): 7 sessions, first patch passed in 7. The four
  refusals are all on `sensor_rm` (4 of 4 in arm A; 0 of 4 in arm B), all
  `regress` CONTRACT BROKEN, exit 1, contract `sensor_config.zero must be 0
  (reserved)`, 2 of 2 probe messages accepted; `ring_rm` 0 of 2 and
  `logbuf_rm` 0 of 1 in both arms. Probe values for reserved and fixed-value
  fields drawn per run (`PF_PROBE_SEED`). All four second patches passed; two
  of them after feedback that, by a flaw of ours, also showed the clean
  twin's lines (sessions `-003205Z`, `-003921Z`), two after the verdict and
  reasons only (`-010019Z`, `-010318Z`). `SESSIONS.md`,
  `sessions/referee_20261202-003205Z/` … `-010824Z/`.
- **[reproducible]** Every verdict, refusal reason and scoreboard row of all
  26 session records is re-derived offline from the stored replays,
  contract probes and runs, and each patch is checked against its hash;
  `SESSIONS.md` is generated from the records and a test fails if it
  differs. `examples/agent_referee/run_session.py --check`,
  `examples/agent_referee/scoreboard.py --check`,
  `tests/test_referee_session.py`.
- **[reproducible]** The contract probe: probe messages built from the
  header and the valid seed, each breaking one contract and nothing else;
  held / dropped decided from the recorded reply and driver state; a build
  that refuses its own valid message fails the control.
  `src/pathfuzz/contracts.py`, `tests/test_contracts.py`.
- **[reproducible]** `accept --json` and `regress --json` print one JSON
  object and keep the exit code; a refusal carries `refusal`.
  `tests/test_regress.py` (`JsonOutput`), `tests/test_contracts.py`.
- **[not claimed]** That a model finds the fix in general, or how often a
  model's patch is wrong: 25 model patches on three small drivers of ours
  with one planted defect each. That the prompt A/B gives a rate or isolates
  a cause: 7 sessions per arm, one model, two prompt changes made together,
  the last four sessions added on `sensor_rm` after the first ten, and the
  difference seen on one driver only. That the scripted candidates are what an
  agent would write (we wrote them to show each path). That a held contract
  is a correct check for every value, or that an undeclared check cannot be
  dropped. That a passed patch is correct beyond the stored reproducers, the
  probe messages and 300 inputs. The budget now charges every period a late
  reply covers, failed or slow (`drivers/common/rt_client.c`), so the refusal
  does not depend on the watchdog: the budget candidate was re-run with the
  watchdog removed and was still REJECT (132.5 vs 5, higher than the 106 with
  it). The eight committed packs were measured with the earlier meter and are
  not re-measured (see `EVIDENCE.md`).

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
- **[live]** `sensor_bin` (blind, 1 Dec): stops serving 45 (41–56) vs
  baseline 0 (0–1) with the watchdog, 1976 (1970–1983) vs 1 (0–2) without;
  exits 15 (11–23) vs 1 (0–2).
- **[live]** Valid messages: `sensor_config` 1 (0–5) vs 3; `logbuf_put`
  5 (1–7) vs 2; `ring_config` 3.5 (2–13) vs 5.5.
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
- **[not claimed]** Any statement about QNX behaviour beyond the cited
  pages. What we built on them: our measuring clients never call the driver
  from the process that reports the result (same note, `docs/DETAILS.md`).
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
- **[not claimed]** Any timing comparison between QNX images. Following the
  organisers' 27 Nov forum answer, we publish none.
- **[reproducible]** The policy fragment is generated from `target.json`.
  `tests/test_secpol.py`.
- **[reproducible]** The guards are plain C, compiled by every host compiler
  found and run on the reproducer bytes. `tests/test_harden.py`,
  `tests/test_window.py`, `tests/test_block.py`; the guard of every target in
  `targets/` and every `limit_name` form, `tests/test_guard_targets.py`.
- **[reproducible]** The verdict of every committed pack is recomputed offline
  from its run; a run of another target is refused.
  `build/check_quickstart.sh`, `tests/test_reach.py`.
- **[reproducible]** `pathfuzz.sarif` in all eight packs validates against
  the OASIS SARIF 2.1.0 schema (checked 1 Dec 2026 with `jsonschema` against
  the schema file downloaded from docs.oasis-open.org, SHA-256 `c3b4bb2d…682e`;
  the schema is not committed, the output is:
  `docs/SARIF_SCHEMA_CHECK_2026-12-01.md`). `build/sarif_schema_check.sh
  <schema>` repeats it, and `tests/test_exports.py` does when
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
  in the code; a language model proposed 25 patches from outside it (above).

# Evidence

What exists and can be checked. A row is here only when the artefact is in the
repository. What is planned and not built: `docs/BUILT.md`.

## Checkable with no SDK

| Evidence | Where | How to check |
|---|---|---|
| Header → message formats and field roles, including unions, nested structs, typedef chains; a length named in `roles` | `src/pathfuzz/extractor.py`, `layout.py`, `tests/test_extractor.py`, `tests/test_shapes.py` | `make test`; `pathfuzz extract tests/fixtures/can_msg.h` |
| The layout arithmetic agrees with a C compiler (host `cc`) | `tests/test_shapes.py` | `make test` |
| Loop logic: corpus, coverage tracker, mutators, sequences, sequence minimiser | `tests/test_engine.py`, `tests/test_loop.py`, `tests/test_reach.py` | `make test` |
| Every `target.json` key is read (`budget.period_us` is recorded only); unknown keys warned; binary-only and headerless targets load; a dry run with `--target` contacts nothing | `tests/test_reach.py`, `tests/test_targetspec.py` | `make test`; `pathfuzz campaign --dry-run --target targets/eventfd_mgr.json` |
| HTML report, tick timeline, restart marker from committed runs | `tests/test_html_report.py`, `tests/test_timeline.py`, `tests/test_watchdog.py` | `pathfuzz report runs/cov_20261127-084359Z/results.json --html r.html`; `pathfuzz timeline acceptance/sensor_rm/timeline/lanes.json` |
| Guard generation; guards compiled and run on the reproducer bytes by every host compiler found | `tests/test_harden.py`, `tests/test_window.py`, `tests/test_block.py`, `tests/test_guard_targets.py` (every target in `targets/`) | `make test`; `build/check_host_gcc.sh` (docker) |
| Late wake-ups are stated in every record, report and verdict file | `tests/test_truth.py`, `tests/test_packs_current.py` | `make test`; `grep -A3 timing_note acceptance/sensor_rm/record.json` |
| Verdicts of all eight packs recomputed offline; a run of another target is refused | `build/check_quickstart.sh`, `tests/test_accept.py`, `tests/test_reach.py` | `./build/check_quickstart.sh` |
| SARIF 2.1.0, JUnit and the handling record are derived from the record; the eight committed SARIF files validate against the OASIS schema | `src/pathfuzz/exports.py`, `tests/test_exports.py`, `docs/SARIF_SCHEMA_CHECK_2026-12-01.md` | `make test`; with the OASIS schema file: `build/sarif_schema_check.sh /path/sarif-schema-2.1.0.json` |
| `regress`: fixed / still affected / not replayed / new, exit codes, a changed reproducer file or another device refused; the two recorded runs recomputed | `src/pathfuzz/regress.py`, `tests/test_regress.py` | `make test`; `pathfuzz regress --from regress/sensor_rm__sensor_rm_twin/regress.json` |
| `--json` verdicts with the reason for a refusal; the contract probe (probe messages, held / dropped, the valid-message control); the 26 recorded session records re-derived from their stored replays, probes and runs, patches checked by hash; `SESSIONS.md` equal to what the records give | `src/pathfuzz/contracts.py`, `examples/agent_referee/run_session.py`, `examples/agent_referee/scoreboard.py`, `tests/test_contracts.py`, `tests/test_referee_session.py`, `tests/test_regress.py` | `make test`; `python3 examples/agent_referee/run_session.py --check sessions/referee_20261201-210810Z`; `python3 examples/agent_referee/scoreboard.py --check` |
| A counts-only pack names its owner bundle; `regress` stops on it with one line and exit 2 | `tests/test_accept.py`, `tests/test_regress.py` | `make test` |
| Policy fragment generated from `target.json` | `tests/test_secpol.py` | `pathfuzz secpol --target targets/sensor_rm.json` |
| The CI file as pinned, run locally with `act` in iteration 4 (202 tests then; 370 now, not re-run under `act`) | `docs/CI_LOCAL_2026-11-27.md` | see that file |

## Measured live (QNX 8.0 on QEMU x86_64, TCG, emulated), iteration 5

All runs: 27 Nov 2026, 08:43–09:18 UTC, one session, one guest, the
meter of iterations 4 to 8 (a failed request is charged for every period it
covered; a late reply that arrives is one missed deadline). The six demo packs ran on a clean tree at `74bc8ab`. All eight
pack folders were re-packed offline
from these stored runs on 1 Dec 2026 at `a4cbf83` (wording of the verdict
texts and exports; nothing re-measured). Each `record.json` names both
commits: `environment.tool_at_run` and `tool`.

| Evidence | Where |
|---|---|
| `qcc` compiled the layout and `devctl` codes of each header as `_Static_assert`s in each run (13 or 14 assertions) | `acceptance/*/record.json` → `campaign.meta.layout_check` |
| The header was read as delivered, with the SDP headers it includes | same → `campaign.meta.header_read` |
| `sensor_rm`: 300 inputs, 42 edges, 2 distinct findings; twin 0 | `runs/cov_20261127-084359Z/`, `-085517Z/` |
| `logbuf_rm`: 300 inputs, 30 edges, 1 finding; twin 0 | `runs/cov_20261127-085652Z/`, `-090109Z/` |
| `ring_rm`: 300 inputs, 31 edges, 1 finding (goes silent); twin 0 | `runs/cov_20261127-090313Z/`, `-091345Z/` |
| `eventfd_mgr` (third party, built unmodified at a pinned commit): not evaluated and not in this repository until the organisers say whether BlackBerry-published code counts as QNX-provided software under their 27 Nov forum answer | — |
| Reproducers, replay 3/3, twin `ok` 3/3; crash attributed to a source line | `acceptance/*/reproducers/`, `record.json` → `findings` |
| Bystander cost, median and range over 10 runs, with late wake-ups per row | `record.json` → `bystander_table` |
| Recovery: restarted 10/10; no-watchdog reference still out 10/10 | `bystander_table[].recovery`, the `reference` rows |
| Per-tick logs for two lanes, before and after the guard | `acceptance/*/timeline/` |
| Guard proofs: reproducers rejected 3/3, valid seeds 2/2, cost inside the budget | `record.json` → `fix_proof`, `guards/pf_guard.h` |
| Verdicts at budget 5: three REJECT, three twins ACCEPT | `acceptance/*/VERDICT.txt` |
| Hashes of image, binaries, header, seeds, target file, reproducers, guard | `record.json` → `target`, `environment` |
| A reproducer built with one `qcc` line and run by hand; a header with unguarded SDP includes checked by `qcc` | `docs/TRANSCRIPTS_2026-11-27.md` |
| Watchdog self-check on a frozen driver, six runs, every output | `docs/WATCHDOG_SELFCHECK_2026-11-27.md` |
| Harness clients on a silent driver, 12 checks (re-run in iteration 5: 12 of 12; the committed output is the iteration-4 one) | `docs/SILENT_DRIVER_2026-11-27.md`, `build/silent_selfcheck.sh` |

## Measured live on 1 Dec 2026 (iteration 6), blind runs

Two runs, 14:33–14:41 UTC, one guest, the same meter, budget and watchdog
settings, clean tree at `ba2377a`. Neither target is instrumented and neither
gives the tool a header: no coverage feedback, no layout check, no guard.

| Evidence | Where |
|---|---|
| `sensor_bin`: our planted `sensor_rm`, stripped (`ntox86_64-strip --strip-all`), started through `launch`; 300 inputs, 2 distinct findings, each one 16-byte message, replay 3/3; REJECT | `runs/cov_20261201-143328Z/`, `acceptance/sensor_bin/` |
| `devnow`, a small read-only example resource manager from an individual's public repository (`github.com/xtang2010/articles` @ `b99748e`, BSD-2-Clause, © 2020 its author), built unmodified: 300 inputs, 0 findings, ACCEPT. It answers reads only, so the run is shallow. Source SHA-256 in the target file | `runs/cov_20261201-143950Z/`, `acceptance/devnow/`, `targets/devnow.json` |
| The fetch checks the commit, the hashes and the licence text in `LICENSE` and in the source header | `build/fetch_third_party.sh` |
| Both packs say which mode ran | `record.json` → `campaign.meta.mode`, `header_read` |
| `regress` (14:47 UTC, clean tree at `2f8f885`): the two reproducers of the `sensor_rm` pack, 3 replays each; clean twin 2 of 2 fixed, planted build 2 of 2 still affected | `regress/sensor_rm__sensor_rm_twin/`, `regress/sensor_rm__sensor_rm/` |
| `regress` once more for the film (22:00 UTC, clean tree at `7662b03`): the same two reproducers on the clean twin, 3 replays each, 2 of 2 fixed, exit 0; no pack of the new build given, so new findings were not looked for. The host terminal and the guest console (`uname -a`, `pidin`) were recorded together | `regress/live_20261201-220024Z__sensor_rm_twin/`, `docs/TRANSCRIPTS_2026-12-01_film.md` |
| `accept` live for the film (3 Dec, 07:05–07:17 UTC, clean tree at `e02be19`): the README command `pathfuzz accept --target targets/sensor_rm.json` on the delivered `sensor_rm`: REJECT, exit 1; 2 distinct findings; the generated guard compiled in rejects both reproducers 3/3 (errno 22), valid messages of both formats accepted, excess 0 against the budget of 5. Re-decided offline from its run with the same verdict | `live/accept_20261203-070606Z__sensor_rm/`, `runs/cov_20261203-070606Z/`, `docs/TRANSCRIPTS_2026-12-03_live_accept.md` |
| `accept` live for the film once more (3 Dec, 09:06–09:08 UTC, clean tree at `e1a0e78`): the budget candidate (our fix 3, `examples/agent_referee/patches/patch_3.diff`, every check then a 120 ms wait) on its stored round-3 target, `pathfuzz accept --target sessions/referee_20261201-210810Z/round_3/target.json`: 0 findings in 300 inputs, the three declared contracts held, REJECT exit 1 by deadline budget; the valid `sensor_config` message cost 122.5 (104–131) missed deadlines vs a quiet 0 (0–0), budget 5 (the 1 Dec session measured 106 (99–115)); the watchdog restarted the driver in 10 of 10 runs. Recorded as one take; re-decided offline from its run with the same verdict | `live/accept_20261203-090635Z__sensor_rm_patch_3/`, `runs/cov_20261203-090635Z/`, `docs/TRANSCRIPTS_2026-12-03_live_fix3.md` |
| The film's fresh-clone screens (the dry run, and `accept --from-run` without the SDK) run again in a fresh clone of `e1a0e78`: the same output (dry run: 3 declared contracts, 10 + 11 = 21 candidate messages, exit 0; re-decision: REJECT, 38 and 8, exit 1) | `docs/TRANSCRIPTS_2026-12-03_fresh_clone.md` |

## Measured live on 1 Dec 2026 (iteration 7), referee sessions, before the contract probe

Two sessions on the guest, 19:08–19:14 UTC, the planted `sensor_rm` with a
patch applied to a copy of its source; same pack, meter, budget and watchdog
settings as above. The repository's driver source is not edited. The tool of
that hour replayed the stored reproducers and priced the build; it did not
probe contracts. Both folders are kept as recorded, except the `model` field
of the 19:12 session, which we changed on 1 Dec (0100642) to "a language
model, not named"; nothing else in either folder was edited.

| Evidence | Where |
|---|---|
| Scripted candidates, clean tree at `4fb0049`. Patch 1: `regress` STILL AFFECTED, 1 of 2, exit 1 (refused, not priced). Patch 2: `regress` FIXED, 2 of 2, exit 0; `accept` 300 inputs, 0 findings, ACCEPT, exit 0 | `sessions/referee_20261201-190827Z/`, `runs/cov_20261201-190921Z/` |
| One patch proposed by a language model, clean tree at `68c6589`: `regress` FIXED, 2 of 2, exit 0; `accept` 300 inputs, 0 findings, ACCEPT, exit 0. Prompt, reply, diff; the model is not named. **Judged again at 21:07 UTC by the tool with the contract probe: refused** (next section) | `sessions/referee_20261201-191248Z/` (`round_1/proposer.json`, `patch.diff`), `runs/cov_20261201-191333Z/` |
| Each session: the patch, the target file of the patched build, both JSON verdicts, a plain log of the commands | `session.json`, `SESSION.md`, `round_*/` |

## Measured live on 1 Dec 2026 (iteration 8), the referee with contract probe and refusal reasons

One guest session, 21:07–21:27 UTC; clean tree for every record (`3ec4571`
for the re-checks and the scripted session, `07e2a59` for the model
sessions). Planted builds of our three demo drivers, a patch applied to a
copy of the source; same packs, meter, budget (5) and watchdog settings as
above. The target file of each patched build declares the contracts
(`round_*/target.json` → `contracts`). Scoreboard: `SESSIONS.md`.

| Evidence | Where |
|---|---|
| Re-check of the 19:12 model session: its stored patch, `regress` CONTRACT BROKEN, exit 1, refused by contract `sensor_config.zero must be 0 (reserved)` (2 of 2 probe messages accepted); the 2 stored reproducers still fixed | `sessions/recheck_20261201-210703Z__referee_20261201-191248Z/` (`round_1/regress/regress.json` → `contract_probe`) |
| Re-check of the 19:08 scripted session: patch 1 STILL AFFECTED (1 of 2), patch 2 (passed at 19:10) CONTRACT BROKEN, same contract | `sessions/recheck_20261201-210724Z__referee_20261201-190827Z/` |
| Four scripted candidates on `sensor_rm`: refused by replay (1 of 2 still affected, exit 1); refused by contract (CONTRACT BROKEN, exit 1, `sensor_config.zero must be 0 (reserved)`); refused by budget (`regress` FIXED exit 0, `accept` REJECT exit 1, `refusal: ["deadline budget"]`, 0 findings in 300 inputs, 106 (99–115) missed vs 0 (0–36), budget 5); passed (FIXED, ACCEPT, 1 (0–2) vs 1 (0–3)) | `sessions/referee_20261201-210810Z/`, `runs/cov_20261201-210942Z/`, `runs/cov_20261201-211144Z/` |
| Six sessions, a language model (not named) proposing, two per driver: each one round, `regress` FIXED with all declared contracts held (3 / 5 / 5), `accept` 300 inputs, 0 findings, ACCEPT. Prompt, reply, diff per round | `sessions/referee_20261201-211337Z/`, `-211555Z/`, `-211817Z/`, `-212047Z/`, `-212307Z/`, `-212528Z/`; `runs/cov_20261201-211435Z/` … `-212629Z/` |
| How the requests of each campaign were answered (accepted / error reply), from the agent's reply status | each `round_*/acceptance/record.json` → `campaign.meta.reply_status` (e.g. 75 accepted, 301 error replies in 376 requests for the passing scripted patch) |
| Every contract probe message with its bytes, reply and driver state | `round_*/regress/regress.json` → `contract_probe`; `round_*/acceptance/record.json` → `contract_probe` |

## Measured live on 1 Dec 2026 (iteration 9), the budget without the watchdog

One session, 23:57 UTC, clean tree at `e1b7946` (the meter that charges every
period a late reply covers). The budget candidate (patch_3, a 120 ms wait)
re-run on the planted `sensor_rm` with the watchdog removed from its target, to
show the deadline-budget refusal stands on the meter, not the watchdog.

| Evidence | Where |
|---|---|
| `regress` FIXED (exit 0); `accept` REJECT (exit 1), `refusal` deadline budget, 0 findings in 300 inputs; the valid `sensor_config` message cost 132.5 (128–188) missed deadlines vs a baseline of 7.5 (0–48), budget 5 (higher than the 106 with the watchdog; the unsupervised driver is not restarted). The round's target has no `watchdog` key | `sessions/referee_20261201-235716Z/`, `runs/cov_20261201-235806Z/` |

## Measured live on 2 Dec 2026 (iteration 10), the prompt A/B

Two guest sessions, 00:32-00:56 UTC (ten referee sessions, clean tree at
`5233fa9`) and 01:00-01:10 UTC (four more, clean tree at `31da9d3`). A language
model (not named) proposes; arm A or B of the prompt (`PF_PROMPT_ARM`); probe
values for reserved and fixed-value fields drawn per run (`PF_PROBE_SEED`).
Same packs, meter, budget (5) and watchdog settings as above; contracts read
from `targets/*.json`.

| Evidence | Where |
|---|---|
| Arm A, 7 sessions (sensor_rm 4, ring_rm 2, logbuf_rm 1): first patch refused in 4 (all sensor_rm; `regress` CONTRACT BROKEN, exit 1, `sensor_config.zero must be 0 (reserved)`, 2 of 2 probes accepted), passed in 3 | `sessions/referee_20261202-003205Z/`, `-003451Z/`, `-003707Z/`, `-003921Z/`, `-004206Z/`, `-010019Z/`, `-010318Z/` |
| Arm B, 7 sessions (same drivers): first patch passed in 7 | `sessions/referee_20261202-004422Z/`, `-004652Z/`, `-004920Z/`, `-005139Z/`, `-005355Z/`, `-010606Z/`, `-010824Z/` |
| The prompt and reply of every round, the arm, what was and was not shown | each `round_*/proposer.json` (`prompt_arm`, `prompt`, `reply`, `shown`, `not_shown`) |
| The per-run probe values (for example `zero = 716937053`) and the replies | each `round_*/regress/regress.json` → `contract_probe` |
| Second patches after a refusal: 4 of 4 passed; in 2 the fed-back prompt held only the verdict, the reasons and a diff of the delivered view | `-010019Z/round_2/`, `-010318Z/round_2/` (`proposer.json` → `feedback_diff`) |

## Measured live in earlier iterations, not repeated

| Evidence | Where |
|---|---|
| Edge coverage on target (`trace-pc` + `cov_rt.c`) | `docs/COVERAGE_NOTE_2026-11-26.md` |
| Iteration-3 meter and current meter side by side on `sensor_rm` | `docs/SILENT_DRIVER_2026-11-27.md`, `build/meter_ab.sh` |
| Security-policy image, ten checks; the same script failing without enforcement | `docs/secpol_evidence_2026-11-26/`, `docs/secpol_evidence_2026-11-27/` |
| Earlier runs and packs | `runs/` (see `docs/HISTORY.md`); the earlier packs are in git history at `b5f4252` |

## Honesty notes

- Every timing number is emulated (QEMU TCG). The quiet baseline is not zero
  (medians of 2 to 5.5 in these packs), so the cost charged to a message is
  the median excess over the baseline, with the range beside each median.
- Under emulation our 1 kHz client woke more than 1 ms late on 15 to 69 % of
  its ticks: in the 27 Nov packs 39 to 69 % in every row but one and 15 to
  22 % in the `ring_rm` no-watchdog row; in the two 1 Dec packs 36 to 67 %.
  The wake-up delay itself is not charged: each deadline is timed from when
  the request is issued. A tick that woke late still counts as missed if its
  request fails or is slow. We did not isolate the cause. See the README,
  "What the committed runs found".
- The packs said until 1 Dec that late ticks "are not counted as missed".
  That sentence was wrong about our own client (`rt_client.c` counts a late
  wake-up and still times that tick's request), and it is corrected in every
  pack. No number changed.
- "After the guard" is not perfectly clean: 1 to 3 late replies per lane
  remain in those timeline runs. They appear in both lanes and in quiet runs,
  so we attribute them to the emulator; there is no hardware control.
- The two `sensor_rm` findings share one root cause. "Stops serving" means the
  driver stays alive and answers every valid request with an error.
- The no-watchdog numbers (1972.5, 1973.5) are the rest of a 3 s run with no
  recovery: they measure the run length.
- The `ring_rm` finding needs two requests to show: the malformed one, which
  is answered normally, then any valid one. The pack prices the malformed
  message with the bystander's own requests as the second; the standalone
  reproducer sends the second itself.
- In the `sensor_rm` no-watchdog rows the record shows `blocked` ticks (61 to
  154 per run). Those are failed requests that were outstanding for more than
  one period while the driver was down, as the current meter counts them; the
  driver did not go silent there. The limits text in that pack speaks of a
  request that was not answered, which fits `ring_rm` better than this case.
- `sensor_bin` is a driver we wrote, and we wrote its two seed messages from
  our own header. What the run shows is that the `launch` path, with no header
  and no coverage, reaches the planted defect in 300 inputs; it says nothing
  about a binary whose message format we do not know.
- `devnow`: one run, reads only, no lane B and no twin. It has no write or
  `devctl` handler of its own, so 0 findings bounds very little; only the
  probe was priced. Its source is not in this repository.
- `regress` was shown on our own planted driver and its clean twin, which
  stands in for a supplier's rebuild. It measures no timing, and no run so
  far produced a "new" or "not replayed" row on the guest: those are covered
  by host tests only. A mixed result (one finding fixed, one still affected)
  was seen on the guest for the 4096-cap candidate: in the first referee
  session, its re-check and the four-candidate session.
- The referee sessions. The four scripted candidates were written by us, one
  per path (too loose, a declared check forgotten, correct but slow,
  complete), so their refusals show that the referee tells them apart, not a
  discovery. The refusals we did not plan are the two re-checks: the contract
  probe turned down the model patch of 19:12 and our own second candidate of
  19:08, both passed by the tool before the probe existed.
- The six model sessions of 1 Dec all passed in round 1. Their prompt says in
  one sentence that declared contracts are probed and a deadline budget is
  measured (it does not list them) and keeps the header's field comments; the
  19:12 prompt had no such sentence and gave the fault line. The model is
  called through a local command that is not in this repository;
  `examples/agent_referee/llm_proposer.py` builds the prompt and takes any
  such command. Two further calls were made before those sessions to test the
  wrapper (a one-word reply, and the reply format on `ring_rm`); that patch
  was not judged and is not recorded. One more one-word call was made
  before the A/B (2 Dec, about 00:30 UTC).
- The prompt A/B (iteration 10). What it shows: with the field comments and
  the contract sentence removed, the first patch for `sensor_rm` dropped the
  reserved-field check in 4 of 4 sessions and the probe refused it; with them,
  0 of 4. What it does not show: a rate (7 sessions per arm); which of the two
  prompt changes matters (they were made together); anything on `ring_rm` or
  `logbuf_rm`, where the arms did not differ (0 of 3 each); anything about
  another model. The last four sessions (two per arm) were added on
  `sensor_rm` after the first ten had shown where the arms differ, so the
  split by driver was chosen with the result in view. That the same model
  answered every call is what the wrapper was asked for; the records cannot
  show it.
- A flaw of ours in the first ten A/B sessions, found by the test that scans
  recorded prompts. From round 2 on, the earlier patch was fed back as the
  session's `patch.diff`, which is taken against the repository file; its
  removed lines include the clean twin's checks. The two round-2 passes of
  `-003205Z` and `-003921Z` therefore saw the answer. Both records are kept
  as they are. The proposer now feeds back a diff of the delivered view and
  says so in `proposer.json` (`feedback_diff`); the two later refusals
  (`-010019Z`, `-010318Z`) were corrected in round 2 from the verdict and
  reasons, which name the contract. First-round results are not affected: a
  first-round prompt has no diff. The six 1 Dec sessions had one round each.
- Held-out probe values cover `reserved` and `equals` contracts only; `max`
  and `window` probes are still one over the limit and the field maximum.
- The contract probe sends two messages per contract (two for a window) and
  one valid message per format. "Held" means those were turned down and the
  driver kept serving; it does not say which line refused them, and a
  contract that is not declared in the target file is not probed. The field
  contracts of the three demo drivers are now declared in their committed
  target files (`targets/{sensor_rm,ring_rm,logbuf_rm}.json` -> `contracts`),
  the single source the session script reads (`contracts_of` in
  `examples/agent_referee/run_session.py`), so a user's own `regress`,
  `accept` or `campaign --dry-run` on the demo target probes the same
  contracts (r6 P0-6). The 27 Nov campaigns ran before these contracts were
  declared, so each committed pack records that its target file changed since
  its run (`target.inputs_check` = "changed since the run: target_json"); the
  change is the `contracts` declaration only, the campaign inputs (header,
  seeds, build) are unchanged and no number or verdict changed (handled the
  way week 9b handled the rebuilt-binary hashes: re-packed offline, not
  re-measured). An offline `accept --from-run` now finds the run's version
  of the target file in git history and, when the only difference is the
  `contracts` key, packs without `--allow-changed-inputs` and says so in
  `inputs_check`; any other change is still refused (`contracts_only_change`
  in `src/pathfuzz/accept.py`, tests in `tests/test_accept.py`).
- The budget refusal: the candidate sleeps 120 ms, the client's requests time
  out (50 ms each) and, with the watchdog, the driver is restarted (10 of 10
  runs). The meter now charges every period a late reply covers, whether the
  request fails or finally arrives slowly (`rt_client.c`), so a slow handler
  is charged by the meter without needing a timeout or the watchdog. To show
  the refusal does not depend on the watchdog, the same candidate was re-run
  with the watchdog removed from its target: still REJECT by budget, 132.5
  (128–188) excess vs 5 — higher than the 106 with the watchdog, because the
  unsupervised driver is not restarted (`sessions/referee_20261201-235716Z/`).
- The meter change affects the eight committed packs. Their stored tick logs
  contain late successful replies longer than one period (for example
  `acceptance/sensor_rm_twin/timeline/ticks_valid_B.log` ticks 1483–1484 at
  4.3–4.8 ms), which the new rule would charge as the periods they cover. A
  live re-measure with the new `rt_client` would therefore raise the quiet
  baselines and twin costs by a few deadlines each. The packs were **not**
  re-measured: each still records the binary that produced it, measured with
  the earlier meter (as in week 9b). The new meter's effect is shown only by
  the no-watchdog budget session above.
- pf_agent was rebuilt for the reply status (SHA-256 `8d0ca1ec…` →
  `fa3a0626…`) and rt_client for the comment edit of `e7d7dda` and the
  meter change (`08b56365…` → `ebbb948d…` → `44b39504…`). The eight packs in
  `acceptance/` were not re-measured: each still records the binaries that
  produced it. An offline re-pack of all eight from their stored runs reads
  the stored bystander numbers, so it reproduces the same `record.json` (apart
  from the generation time, the tool commit and the export hashes) and the
  same `VERDICT.txt`. The records of iteration 8 carry the pf_agent/rt_client
  hashes of that iteration (`environment.binaries`).
- The two 14:47 UTC records in `regress/` were written on 1 Dec before the packs were
  re-packed, so they name the `sensor_rm` pack by its 27 Nov generation time.
  The reproducer files they replayed are unchanged (same SHA-256).
- Every bystander number was taken with the driver under the harness watchdog
  and with the system core dumper stopped; both are in each record.
- Recovery times are a property of the watchdog settings and the emulator.
- The security-policy image is checked for what it blocks. We publish no
  timing comparison between QNX images (organisers' forum answer, 27 Nov).
- The fix proof covers the listed reproducers on a rebuildable driver.
- The crash outcome is the abnormal exit of a non-sanitizer build
  (`docs/ASAN_OPEN_ITEM.md`).
- CVE-2026-54436 is cited as the same family of defect (a length trusted from
  the message), not the same CWE; it is not reproduced here.

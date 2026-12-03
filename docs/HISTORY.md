# History: the iterations, with their real dates

Earlier texts in this repository called the work steps "week 1" to "week 4".
They were not calendar weeks. They were work sessions on two days, and the
labels have been changed to "iteration N" everywhere. This table is the map.
Times are UTC, taken from the commit dates and from the run folder names.

| iteration | when (UTC) | commits | what it added |
|---|---|---|---|
| spike | 11 Nov 2026, 13:55–15:19 | `978129c`..`4b4e15a` | go/no-go: one malformed message faults a driver on QNX 8.0 in QEMU; one-message reproducer; 1 kHz bystander. Record: `docs/SPIKE_RESULT_2026-11.md` |
| 1 | 26 Nov, 18:35–20:01 | `c4d3df2`..`c98fdfb` | coverage runtime and on-target agent, coverage-guided loop, minimise and reproduce every finding, crash backtrace, `target.json` |
| 2 | 27 Nov, 03:03–03:41 | `0458183`..`6dc6e32` | HTML report, per-tick two-lane timeline, guard generated and proved by replay, `pathfuzz accept` |
| 3 | 27 Nov, 03:57–05:04 | `08d373b`..`c2c37a1` | harness watchdog and recovery statistics, second demo driver (`logbuf_rm`), security-policy image with a ten-point check |
| 4 | 27 Nov, 05:59–06:44 | `7a6e0c2`..`b5f4252` | third demo driver that goes silent (`ring_rm`), harness clients that cannot be held, policy fragment generated from `target.json`, CI file run locally with `act` |
| 5 | 27 Nov, from 08:02 | `5a9e936`.. | the fixes after an internal review: late wake-ups disclosed, qcc layout check in the coverage-guided path, header shapes of real drivers, binary-only and headerless targets, one unmodified open-source target, SARIF / JUnit / handling record, all packs re-measured with one meter |
| 6 | 1 Dec, from 14:17 | `0ac5de3`.. | a generator fix (no scalar boundary on an array field); two blind runs: our planted `sensor_rm` as a stripped binary with no header, and `devnow`, a small read-only example resource manager from an individual's public repository; `pathfuzz regress` |
| 7 | 1 Dec, from 18:57 | `fb9d7f1`.. | text and hand-over fixes after an internal review: the late wake-up rule corrected in every pack (re-packed offline, nothing re-measured), an owner bundle for a counts-only pack, `regress` stops on a counts-only pack, `--json` verdicts and `AGENTS.md`, two recorded sessions in which `regress` and `accept` referee proposed patches (two scripted candidates; one patch from a language model), one-line setup errors, `campaign --run` refuses to start without `--target` |
| 8 | 1 Dec, from 20:37 | `4b8d8f9`.. | the referee says why it refuses: the agent records the reply status of every request; declared field contracts (`reserved`, `equals`, `max`, `window`) are probed by `regress` and `accept`, and a dropped check is refused by name; a build with no finding that is over the deadline budget gets its own reason; the session script covers all three demo drivers; one scripted session with a refusal by replay, by contract and by budget and a pass; six sessions with a patch from a language model (all passed); both sessions of iteration 7 judged again in new records (their passed patches are refused by contract); `SESSIONS.md` generated from the records; the guest is booted from the flat disk image |
| 9 | 1 Dec, from 23:26 | `89f872e`.. | text fixes after an internal review; the meter also charges every period a late reply that arrives covered (`e1b7946`), and the budget candidate was run again without the watchdog (`sessions/referee_20261201-235716Z`); the field contracts of the three demo drivers moved into `targets/*.json` and are listed by the dry run; the three planted packs re-packed offline for the changed target files (nothing re-measured) |
| 10 | 2 Dec, from 00:32 | `5233fa9`.. | a prompt A/B for a language-model proposer: 14 recorded sessions, probe values drawn per run; a flaw in what was fed back in round 2 found and fixed (`31da9d3`) |
| 11 | 3 Dec, from 07:00 | `e02be19` | a guard-generator fix: since iteration 9 the live `accept` on `sensor_rm` and `logbuf_rm` stopped at exit 2, because the target's `limit_name` "sizeof data[]" was written into the generated guard as C and the guarded build failed. A `limit_name` is now C only as a macro of the header or a `sizeof` of a field; any other text is a label. A test emits and compiles the guard of every target in `targets/`. Both commands run live again on the guest: REJECT, exit 1, every guard proof passed (run records kept outside the repository) |
| 12 | 3 Dec, from 09:06 | `e1a0e78`.. | no tool code changed: the budget candidate (fix 3) judged by `accept` live on the guest once more, recorded as one take (REJECT by budget, 122.5 vs 5, exit 1; `live/accept_20261203-090635Z__sensor_rm_patch_3/`); `tools/ticks_to_clicks.py`, the film's click track from a tick log, with its test; the fresh-clone screens re-run and written down (`docs/TRANSCRIPTS_2026-12-03_fresh_clone.md`) |

Iterations 1 to 5 span about 15 hours of wall-clock time on 26 and 27
November 2026. Nothing here was iterated over calendar weeks.

Where a note says "the iteration-3 meter" it means `rt_client.c` as it was at
commit `c2c37a1`: the 1 kHz loop ran in the measuring process itself. The
meter from `3d9912f` on runs the loop in a child process and charges
every period that a failed request covered; every pack in `acceptance/` was
measured with it. From `e1b7946` (iteration 9) it also charges the periods
covered by a late reply that arrives. The packs were not re-measured with
that change; their stored tick logs hold such replies, so their quiet
baselines would come out a few deadlines higher (`EVIDENCE.md`).

The run folders in `runs/` from before iteration 5 are kept as they were
recorded, with their own numbers:

- `spike_*`, `campaign_20261111-*`: the spike.
- `cov_20261126-195528Z`: iteration 1.
- `cov_20261127-032543Z`, `-033452Z`: iteration 2, taken without the watchdog.
- `cov_20261127-043556Z`, `-044617Z`, `-044748Z`, `-045157Z`: iteration 3
  (`sensor_rm`, `logbuf_rm` and twins), the iteration-3 meter.
- `cov_20261127-060024Z`, `-060850Z`: iteration 4 (`ring_rm` and twin), the
  meter from `3d9912f`.

Six acceptance packs in `acceptance/` are from iteration 5: all of them were
measured in one session with the meter from `3d9912f`. `sensor_bin` and `devnow` are
from iteration 6, measured with the same meter (`EVIDENCE.md` names the runs).
All eight were re-packed offline in iteration 7 from those stored runs; iteration 8
did not touch them. In iteration 9 the three planted packs were re-packed offline
once more, because their target files now declare the field contracts; no number
changed, and each record says its target file changed since its run.

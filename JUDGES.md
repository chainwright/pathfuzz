# For judges

A map from each judging criterion to where the evidence lives. Numbers are
tagged in `CLAIMS.md`; what is built and what is planned is listed in
`docs/BUILT.md` and must match this file.

| Criterion | Open first | Then |
|---|---|---|
| Technological Implementation | `acceptance/sensor_rm/report.html` | `src/pathfuzz/`, `drivers/common/`, `docs/TRANSCRIPTS_2026-11-27.md` |
| Design | `README.md` (first screen), `targets/README.md` | `acceptance/sensor_rm/` (the whole pack) |
| Potential Impact | README "Why it matters" | `acceptance/*/handling.json` |
| Innovation & AI Creativity | README table, `AGENTS.md`, `SESSIONS.md` | `sessions/`, `src/pathfuzz/contracts.py`, `docs/DETAILS.md`, `docs/SILENT_DRIVER_2026-11-27.md` |
| QNX evidence | `EVIDENCE.md` "Measured live" | `acceptance/*/record.json`, `runs/` |

## Category

Developer Tooling & Host Tools — a host tool (tested on macOS; the SDK runs in
a container) that tests software targeting QNX 8.0. Also entered for the bonus **Best use of QNX-specific
Technologies** (resource managers, native message passing, `devctl` handlers,
`dumper` cores, SCHED_FIFO timing, kernel timeouts and the unblock rules of
`_NTO_CHF_UNBLOCK`, security policies). The harden step is a source-level
guard proved by replay. Separately, a QNX 8.0 image built with
`mkqnximage --secpol=secure` confines the demo driver and a live check shows
what it blocks; the driver's part of that policy is generated from
`target.json`.

## Technological Implementation
*How well is it built; how effectively does it use QNX 8.0?*

- Reads resource-manager message structs from a driver's C header as delivered
  (unions, nested structs, the SDP's own typedefs) and drives the `devctl`,
  `io_write` and `io_read` message paths over several connections. A driver
  without a header is driven by op-sequence seeds.
- Computes the byte layout and `devctl` command codes from the header and
  compiles them as `_Static_assert`s with `qcc` in every coverage-guided run
  (recorded per run: `campaign.meta.layout_check`).
- Coverage-guided: `qcc -fsanitize-coverage=trace-pc` + our own edge runtime
  (`drivers/common/cov_rt.c`), favoured corpus, field-aware havoc, stateful
  sequences, run by an on-target agent (`drivers/common/pf_agent.c`).
- Oracles by execution: crash (abnormal exit; `dumper` core → `ntox86_64-gdb`
  backtrace to a source line), "stops serving" (a valid probe is answered with
  an error) and "goes silent" (a valid probe is received and never answered).
  Our ASan build of our own driver did not start in our emulated setup
  (cause not isolated; a trivial ASan program worked), so the crash oracle is
  the exit signal (`docs/ASAN_OPEN_ITEM.md`).
- Bystander cost: a nominal 1 kHz SCHED_FIFO client of the driver measures
  missed deadlines per message, median and range over 10 runs against a quiet
  baseline, and logs every tick for a two-lane timeline. Under emulation
  (QEMU TCG) our client woke more than 1 ms late on 15 to 69 % of its ticks
  (per pack: `VERDICT.txt`). The wake-up delay itself is not charged: each
  deadline is timed from when the request is issued. A tick that woke late
  still counts as missed if its request fails or is slow. We did not isolate
  the cause (README, "What the committed runs found")
  (`drivers/common/rt_client.c`, `src/pathfuzz/timeline.py`).
- Harden and prove: a guard is generated from the finding and the layout, or
  from a window bound named in `target.json`, compiled into the driver and
  proved by replaying the unchanged reproducer (`src/pathfuzz/harden.py`).
- Recovery: a supervisor written for QNX (`posix_spawn`, `sigtimedwait`,
  `TimerTimeout` on the heartbeat) restarts a driver that exits or stops
  serving; every step is on the monotonic clock of the tick logs
  (`drivers/common/pf_watchdog.c`). Its live self-check, six runs, shows it
  recovering a driver frozen with `SIGSTOP` through its "call never returned"
  rule (`docs/WATCHDOG_SELFCHECK_2026-11-27.md`).
- A driver that goes silent, handled the way the QNX documentation describes:
  a client whose request has been received waits for the server's reply,
  whatever its timeout. So our deadline meter, sender and campaign agent never
  call the driver from the process that reports the result, and a self-check
  runs our iteration-3 meter next to the new one
  (`docs/SILENT_DRIVER_2026-11-27.md`, `build/silent_selfcheck.sh`).
- Security policy: a second image built with `mkqnximage --secpol`, a policy
  fragment for the driver generated from `target.json` (`pathfuzz secpol`),
  and ten checks of our generated fragment for our driver: what it lets our
  clients do and what it refuses, decided on the booted system
  (`build/secpol_check.sh`, `docs/secpol_evidence_2026-11-27/`). We publish no
  timing comparison between QNX images.
- Builds with `qcc` (GCC 12.2) for QNX 8.0; runs the target in QEMU.
- 370 host unit tests, no SDK needed. The CI workflow re-checks the committed
  evidence offline. It has been run locally: with `act`, both Python legs
  green, and in a container with GCC 14.2 and Clang 19.1 (both in iteration 4,
  with 202 tests). It has not run on GitHub yet (`docs/CI_LOCAL_2026-11-27.md`).
- `-> src/pathfuzz/`, `drivers/`, `build/`, `EVIDENCE.md`.

## Design
*A complete, coherent product experience.*

- The flow covers the finding and what to do about it: find, shrink to one
  message, price for a 1 kHz client of the driver, propose a guard, prove it
  on the recorded messages, hand over a
  record with a verdict (`pathfuzz extract | campaign | report | timeline | secpol |
  accept | regress`).
- `pathfuzz regress --pack <pack> --target <new build>` replays the pack's
  reproducers on the next build and exits 0 / 1 / 2: fixed, still affected,
  or new against that build's own pack (`regress/`, three recorded runs).
- `pathfuzz accept --target target.json` exits 0 / 1 / 2 and writes one
  folder: `record.json`, a one-page `report.html`, reproducers, the guard, raw
  tick logs, `pathfuzz.sarif`, `junit.xml`, `handling.json`. Open
  `acceptance/sensor_rm/report.html` to see it.
- `pathfuzz campaign --dry-run --target <file>` shows what a live run would
  use and contacts nothing. A live command needs `--target`; a setup error is
  one line and exit 2.
- `accept --json` and `regress --json` print one JSON object for a script or
  a coding agent; `AGENTS.md` says how to call the tool and how to read the
  verdict.
- Results are published per target, including the zero-finding ones: three
  clean twins and `devnow`, a small read-only example resource manager from
  an individual's public repository.
- A one-message `.c` reproducer, built with one `qcc` line and run by hand on
  the guest, shows the outcome without this tool
  (`docs/TRANSCRIPTS_2026-11-27.md`).
- `-> README.md`, `acceptance/`, `src/pathfuzz/{accept,html_report}.py`.

## Potential Impact
*A real problem in a market QNX serves; why a real-time foundation matters.*

- QNX's own security guide names length and permission checking as the two
  main sources of resource-manager vulnerabilities. CVE-2026-54436 (QNX SDP
  8.0, io-char `devctl`, published 10 Nov 2026) is a heap overflow from the
  same family as our planted case, a length trusted from the message; not the
  same CWE. In QNX's own developer report, debugging and testing is the
  biggest challenge named, by 44% of developers. QNX software is in more than
  275 million vehicles (vendor figure). Links: `CLAIMS.md`.
- The cost metric states the consequence for a real-time client. In the
  committed runs (QEMU TCG, emulated) a 1 kHz client of the driver missed 11
  deadlines against a baseline of 3 when one 16-byte message made the driver
  exit (cost 8). When the driver stopped serving and the watchdog restarted
  it: 42 against 4 (cost 38). When the third driver went silent, with the
  watchdog: 118.5 against 4 (cost 114.5). With no supervisor the client
  missed the rest of the 3 s run in both cases (about 1970). The price of
  having no health monitor is in the same table as the price of the defect.
- The silent case is the one a plain client timeout does not cover (QNX
  documentation, pages in `docs/SILENT_DRIVER_2026-11-27.md`). A loop that
  calls such a driver directly does not miss deadlines; it stops until the
  driver replies or dies. The tool measures that case instead of hanging in it.
- Lane B, a client of a different driver, lost no request: the cost stays
  with the faulty driver in these timeline runs (one run per finding).
- The acceptance pack is aimed at the hand-off between a driver supplier and
  an integrator: a budget, a verdict, and the evidence behind it. It is a test
  record, not a certificate.
- The pack carries SARIF, JUnit and a per-finding handling record, so the
  result can go into a code-scanning view, a CI system and a supplier ticket
  without being retyped.
- Scope today: our own three drivers, one planted defect each, and their
  clean twins. Two blind runs on 1 Dec: one of those drivers as a stripped
  binary with no header (2 findings, REJECT, `acceptance/sensor_bin/`), and
  `devnow`, a small read-only example resource manager from an individual's
  public repository (`github.com/xtang2010/articles` @ `b99748e`,
  BSD-2-Clause, © 2020 its author), built unmodified: 300 inputs, 0 findings,
  ACCEPT (`acceptance/devnow/`). It answers reads only, so the run is
  shallow. No SDP service and no closed supplier binary has been run.
- `-> EVIDENCE.md`, `CLAIMS.md`, `acceptance/`.

## Innovation & AI Creativity
*Creative, non-obvious use of QNX; genuine understanding.*

- Prior art acknowledged (QNXSecurity; other entries in this contest test
  resource managers too). What we lead with is the real-time cost of one
  message to a 1 kHz client of the driver, in missed deadlines, next to the
  cost of having no supervisor. Then a one-message standalone reproducer and a
  generated guard that is proved by replay rather than asserted. The security-policy check ends by showing its
  own limit: the same message still stops the driver when an allowed client
  sends it. That a client cannot time out of a silent driver is documented
  QNX behaviour and not our finding; our part is a harness that measures that
  case instead of stopping in it, and a test that shows the earlier harness
  stopping.
- AI use, stated plainly. No model runs inside Pathfuzz, and no model decides
  a finding or a verdict; field roles come from a deterministic name
  heuristic (what the unit tests pin). What a model does here is propose a
  patch from outside, and the tool checks it and says why it refuses. On the
  guest, 1 Dec 2026 (`sessions/`, scoreboard in `SESSIONS.md`):
  - four fixed candidates for the planted `sensor_rm`, fed by a script
    (`sessions/referee_20261201-210810Z/`): a cap we wrote to be too loose is
    refused by replay (1 of 2 still affected, exit 1); one that never checks
    the reserved field is refused by the contract probe (`CONTRACT BROKEN`,
    naming `sensor_config.zero must be 0 (reserved)`, exit 1); one that is
    complete and waits 120 ms is refused by the deadline budget (`regress`
    FIXED, exit 0; `accept` REJECT, exit 1; 106 missed deadlines against a
    budget of 5, no finding; run once more live on 3 Dec for the film: 122.5,
    REJECT, exit 1, `live/accept_20261203-090635Z__sensor_rm_patch_3/`); the
    last passes;
  - six sessions in which a language model (not named) proposed a patch to
    `sensor_rm`, `ring_rm` and `logbuf_rm`, two each. The prompt has the
    header with its field comments (including "reserved, must be 0"), the
    source as delivered and the findings as bytes; no fault line and no
    function name. All six passed in the first round: FIXED, contracts
    held, ACCEPT. Prompt, reply and diff are in each `round_1/`;
  - a prompt A/B, 14 sessions on 2 Dec (`SESSIONS.md`): arm A strips the
    header's field comments and the sentence about contracts and the budget,
    arm B keeps them. First patch refused: arm A 4 of 7, arm B 0 of 7. All
    four refusals are on `sensor_rm`, by the contract probe, for the reserved
    field the patch never checked; the other two drivers showed no
    difference. After the refusal was fed back, the second patch passed (two
    of the four count; in the other two our feedback also showed the answer,
    a flaw that is fixed and kept on record). Seven sessions per arm, one
    model, two prompt changes at once: an observation, not a rate;
  - the two sessions recorded earlier that day, before the contract probe,
    are kept as recorded (except the `model` field of the 19:12 session,
    changed on 1 Dec, 0100642, to "a language model, not named") and were
    judged again
    (`sessions/recheck_20261201-210703Z__referee_20261201-191248Z/`,
    `sessions/recheck_20261201-210724Z__referee_20261201-190827Z/`). The
    model patch the tool had passed (`sessions/referee_20261201-191248Z/`)
    is now refused by contract: it never checked the reserved field. So is
    the scripted candidate we had called the good one.
  Nothing is merged by the tool: the session ends with a record for a person.
  A model-assisted field labeller is planned, not built
  (`docs/format_extractor_design.md` §AI role).

## Reproduce it yourself

- No SDK: `make test`, the commands at the top of the README, and
  `build/check_quickstart.sh` (it rebuilds all eight packs from the
  recorded runs, requires the same verdicts, and recomputes the two recorded
  `regress` runs).
- With the SDK: `docs/build_plan.md` and `docs/spike_go_no_go.md`.

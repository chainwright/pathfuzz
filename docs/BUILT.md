# What is built, and what is not

"Built" means it ran on QNX 8.0 in QEMU (x86_64, TCG) or is covered by the
host tests, and the evidence is in `EVIDENCE.md`. "Iteration N" is explained
in `docs/HISTORY.md`.

## Built

1. **Message layout from the header, checked by the compiler.** Sizes, offsets
   and `devctl` codes are computed from the header and compiled as
   `_Static_assert`s with `qcc` in every `campaign --target` and `accept`
   (`layout.py`, `extractor.py`, `cov_runner.read_header`). Unions, nested
   structs, anonymous members, typedef chains and enums are read. The header
   is taken as delivered, with the system headers it includes.
2. **Coverage-guided loop.** `qcc -fsanitize-coverage=trace-pc` and our own
   edge runtime (`drivers/common/cov_rt.c`), an on-target agent
   (`pf_agent.c`), a favoured corpus and the edges-over-time curve
   (`engine.py`, `cov_runner.py`, `corpus.py`, `coverage.py`).
3. **Two generators**: one field at a time (`campaign.py`) and a field-aware
   mutator over the checked layout (`mutator.py`). `roles` in `target.json`
   overrides the name heuristic.
4. **Stateful sequences** of open, close, `devctl`, write and read over up to
   four connections (`sequence.py`).
5. **Three outcomes decided by execution**: the driver exits (core via
   `dumper`, backtrace via `ntox86_64-gdb`), stops serving, or goes silent.
   A request held while the driver still answers a new client is counted as
   `held`, not as a finding.
6. **Every distinct finding minimised** and written as a standalone `.c`,
   replayed on a fresh driver and on the clean twin (`confirm.py`,
   `minimiser.py`). Findings that are a read, a write or several requests are
   kept and minimised as sequences. The reproducer sends from a child process
   and then checks with one valid request whether the driver still answers.
7. **Bystander cost**, median and range over repeated runs against a quiet
   baseline, with the client's own late wake-ups recorded next to it
   (`rt_client.c`, `report.py`, `accept.timing_note`).
8. **Two-lane per-tick timeline**, terminal strip and SVG (`timeline.py`).
9. **Harden and prove**: a guard from the finding and the layout, or from a
   window or limit named in `target.json`, proved by replay on the rebuilt
   driver (`harden.py`).
10. **Acceptance pack and verdict**, live or re-evaluated offline from a
    recorded run, which must be a run of the same target with the same inputs
    (`accept.py`). With `pathfuzz.sarif`, `junit.xml` and `handling.json`
    (`exports.py`) and a one-page HTML report (`html_report.py`).
11. **`target.json`** for source drivers, for binaries started through
    `launch`, and for drivers without a header (op-sequence seeds)
    (`targetspec.py`, `targets/README.md`). A dry run shows the resolved
    configuration and contacts nothing.
12. **Harness watchdog** with recovery statistics, a no-watchdog reference and
    a live self-check (`pf_watchdog.c`, `watchdog.py`,
    `build/watchdog_selfcheck.sh`).
13. **Harness clients a silent driver cannot hold** (`rt_client.c`,
    `pf_send.c`, `pf_agent.c`) with a live self-check against the iteration-3
    meter (`build/silent_selfcheck.sh`).
14. **Three planted defect classes**, each in its own driver with a clean
    twin: a trusted length (`sensor_rm`), a window check that wraps
    (`logbuf_rm`), a value that makes a wait endless (`ring_rm`).
15. **One unmodified open-source target with published counts**, fetched at
    a pinned commit, checked by hash and licence text, built with `qcc` and
    run through `launch`: `devnow`, a small read-only example resource manager
    from an individual's public repository (`github.com/xtang2010/articles` @
    `b99748e`, BSD-2-Clause, © 2020 its author), built unmodified: 300 inputs,
    0 findings, ACCEPT. It answers reads only, so the run is shallow
    (`targets/devnow.json`, `acceptance/devnow/`).
    A second open-source target spec, the eventfd manager of
    `gitlab.com/qnx/projects/shim-demo` (`targets/eventfd_mgr.json`), is not
    evaluated here until the organisers say whether BlackBerry-published code
    counts as QNX-provided software. And **one binary-only run**: our planted `sensor_rm`, stripped, with
    no header (`targets/sensor_bin.json`, `acceptance/sensor_bin/`).
16. **Security-policy image** that confines the demo driver, its fragment
    generated from `target.json`, and a ten-point live check of what it
    blocks (`secpol.py`, `build/make_secpol_image.sh`,
    `build/secpol_check.sh`). No timing comparison between QNX images is
    published.
17. **Host checks under GCC and Clang** and the CI file run locally with
    `act` (`docs/CI_LOCAL_2026-11-26.md`, `docs/CI_LOCAL_2026-11-27.md`).
18. **`pathfuzz regress`**: the stored reproducers of a pack, checked against
    their recorded hashes, rebuilt with `qcc` and replayed on a new build:
    fixed, still affected, not replayed; new when the new build's own pack is
    given. Recorded on the planted `sensor_rm` and its clean twin
    (`regress.py`, `regress/`). It measures no timing.
19. **A referee for proposed patches**: `accept --json` and `regress --json`
    (one JSON object, same exit code, `refusal` with the reason), `AGENTS.md`,
    and `examples/agent_referee/run_session.py`, which takes a patch to one of
    the three demo drivers from a proposer outside the tool (fixed
    candidates, or any command), builds the patched driver, and lets
    `regress` and `accept` decide. A refusal is by replay, by contract or by
    deadline budget. Recorded on the guest (`sessions/`, `SESSIONS.md`): four
    scripted candidates (one refused for each reason, one passed), six
    patches proposed by a language model (all passed), and the two sessions
    of the earlier tool judged again (both of their passed patches refused
    by contract).
    **Contract probe** (`contracts.py`): a target file declares `reserved`,
    `equals`, `max` and `window` contracts; each is probed on the build under
    test with messages that break it and nothing else, and a build that
    accepts one is refused by name. **Reply status** (`pf_agent.c`): every
    request of an executed input is recorded as accepted, error reply, no
    reply or server gone, next to the unchanged verdict classes.
20. **Hand-over of a counts-only pack**: a pack written with
    `private_findings: true` names an owner bundle beside it (the full pack),
    and `regress` stops on the counts-only pack before anything is built or
    sent (`accept.py`, `regress.py`). Host tests only; no private pack with
    findings has been produced on the guest.

## Planned, not built

These do not exist in code and are not part of any claim.

- **A live gate in CI.** The CI file runs the host tests and re-checks the
  committed evidence. It has no QNX and no QEMU, and it has never run on
  GitHub. The SARIF and JUnit files exist; nothing uploads them yet.
- **A policy in the pack, recovery under the policy.** The generated fragment
  is not part of the pack; the ability lists are copied by hand from what
  `secpolgenerate` recorded; the base policy was not reviewed; no watchdog ran
  on the policy image.
- **PLMS- or HAM-supervised restart.**
- **High-resolution timers for our 1 kHz client** (`timer_settime()` with
  `TIMER_TOLERANCE`), as one way to look for the cause of its late wake-ups,
  which we have not isolated.
- **Budget overrun as a finding inside the loop.** Only findings and valid
  seed messages are priced.
- **Guards beyond length, window and limit contracts**; guards for sequence
  findings and for the `io_*` paths; limits found without `target.json`.
- **Coverage for a binary-only target.** Such a target runs blind.
- **ASan / UBSan oracle.** The ASan build of the resource manager faults at
  start-up in this setup (`docs/ASAN_OPEN_ITEM.md`); it ran only in the spike.
- **`trace-cmp`.** The runtime accepts the callbacks and ignores them.
- **A model that labels header fields.** No model is used in the tool.
- **An agent loop inside the tool, automatic merging, a hosted agent
  integration.** The proposer stays outside; a person merges.
- **SDP services, closed supplier binaries, more open-source targets.**
- **More planted defect classes.** Three of the ten in `docs/case_set_plan.md`.
- **Hardware timing, KVM, a second architecture.**
- **A board-farm transport** (configurable host and user, checked host keys).

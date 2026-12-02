# For coding agents

Pathfuzz is a referee for driver patches. You propose a change to a QNX 8.0
resource manager; Pathfuzz builds it, replays the stored reproducers on it,
probes the field contracts its target file declares and measures a 1 kHz
client of the driver against a deadline budget. The verdict comes from
execution on the target, never from reading the diff.

No model runs inside Pathfuzz. Whatever proposes the patch, an agent, a script
or a person, sits outside the tool and is checked by it.

## The rule

After you edit a driver that has an acceptance pack:

```sh
pathfuzz regress --pack acceptance/<name> --target <target.json of your build> --json
```

- Report "fixed" only when the exit code is `0`.
- Exit `1` means the patch is refused. `refusal` says why:
  - `replay`: at least one stored reproducer still reproduces. Read
    `findings[].replays_on_new_build`.
  - `contract`: the stored reproducers are gone, but the build no longer
    enforces a contract its target file declares (a reserved field that must
    be 0, a length that must fit its buffer), or it now turns down its own
    valid message. The verdict is `CONTRACT BROKEN` and `reasons` names the
    contract. Do not "fix" a finding by deleting a check or by refusing
    everything.
  Change the patch and run it again.
- Exit `2` means nothing was concluded. Say so; do not report it as a pass.

Then price the patched build:

```sh
pathfuzz accept --target <target.json of your build> --json --out <folder>
```

- Exit `0` (ACCEPT): no finding in the executed inputs, every declared
  contract held, and every priced message kept the client inside the budget.
- Exit `1` (REJECT): `refusal` lists why, any of `finding` (a message made
  the build exit or stop serving; the pack in `pack` has the reproducers),
  `deadline budget` (no finding, but a priced message cost the 1 kHz client
  more missed deadlines than the budget: a patch that stops the crash and
  keeps every client waiting is refused here) and `contract`. `reasons` has
  the sentences.

The meter charges every period a late reply covers, whether the request fails
or finally arrives slowly, so a slow handler is caught without needing the
watchdog. The budget candidate (`sessions/referee_20261201-210810Z`, a handler
that waits 120 ms) was re-run with the watchdog removed from its target
(`sessions/referee_20261201-235716Z`) and was still REJECT by budget: 132.5
excess missed deadlines vs 5, higher than the 106 with the watchdog, because
the unsupervised driver is not restarted. See `CLAIMS.md` and `EVIDENCE.md`.

A patch passes when both commands exit `0`. A person merges it. You do not.

## What the JSON says

With `--json`, stdout is exactly one JSON object. Progress and the text report
go to stderr. The process exit code equals `exit_code`.

| field | `regress` | `accept` |
|---|---|---|
| `verdict` | `FIXED`, `STILL AFFECTED`, `CONTRACT BROKEN`, `NEW FINDINGS`, `INCONCLUSIVE` | `ACCEPT`, `REJECT`, `INCONCLUSIVE` |
| `exit_code` | 0 / 1 / 2 | 0 / 1 / 2 |
| `refusal` | `replay`, `contract`, `new finding` (when the target declares contracts) | `finding`, `deadline budget`, `contract` |
| `reasons` | one sentence per reason; a refusal by contract or budget starts with `refused:` | the same |
| `contracts`, `contract_probe` | names held and dropped; every probe message with its reply | `contracts`: names held and dropped (the probes are in the pack record) |
| `findings` | one row per stored finding: `status`, `stored_outcome`, `replays_on_new_build`, `reproducer` | the number of findings |
| `counts` | `fixed`, `still affected`, `not replayed`, `new` | n/a |
| `control` | the valid request sent first, and its verdict | n/a |
| `budget`, `executed_inputs` | n/a | the budget used and the inputs executed |
| `pack`, `record`, `owner_bundle` | n/a | where the evidence was written |

Outcomes in the replays: `ok`, `crash` (the driver exited), `hang` (it stopped
serving or went silent). `ok` says the driver survived, not that it took the
request: whether a request was accepted or answered with an error is the reply
status, which the contract probe reads.

## What you can run without the SDK

These re-read committed evidence. Nothing is built and no target is contacted.

```sh
export PYTHONPATH=src
python3 -m pathfuzz.cli regress --from regress/sensor_rm__sensor_rm/regress.json --json        # exit 1
python3 -m pathfuzz.cli regress --from regress/sensor_rm__sensor_rm_twin/regress.json --json   # exit 0
python3 -m pathfuzz.cli accept --target targets/sensor_rm.json \
    --from-run runs/cov_20261127-084359Z --out /tmp/acceptance --json                         # exit 1
python3 -m pathfuzz.cli campaign --dry-run --target targets/sensor_rm.json
```

Live commands (no `--from`, no `--from-run`) need the QNX SDP 8.0 container and
a running QEMU guest: see "Build and run" in `README.md`.

## Limits you must carry into your report

- `FIXED` means the stored reproducers no longer reproduce in three replays
  and the declared contracts were held by a handful of probe messages each.
  It is not a proof for other inputs. Say "the stored reproducers no longer
  reproduce", not "the bug is fixed".
- Only declared contracts are probed. A target file without `contracts` gets
  no probe, and a check nobody declared can be dropped unseen.
- `regress` does not look for new findings unless you give `--new-pack` with
  the pack `accept` wrote for your build. Without it, say that new findings
  were not looked for.
- Every timing number is from an emulator (QEMU TCG). Quote the label with
  the number.
- A counts-only pack (`private_findings: true`) has no reproducers. `regress`
  stops on it with exit `2`; use the owner bundle beside it (`<pack>.owner`).

## What you must not do

- Do not edit `acceptance/`, `regress/`, `runs/` or a reproducer to make a
  verdict change. The reproducer files are checked against their recorded
  SHA-256, and a changed one is refused.
- Do not raise the budget in a target file, and do not remove a seed, to turn
  a REJECT into an ACCEPT.
- Do not point the tool at code that is not yours to test. Services shipped in
  the QNX SDP are not targets of this project.
- Do not merge. The output of a session is a record for a person.

## Recorded sessions

`examples/agent_referee/run_session.py` runs the loop above on one of the
three demo drivers (`--driver sensor_rm | ring_rm | logbuf_rm`, the planted
build): a proposer supplies a patch, `regress` and `accept` decide, and the
session is written to `sessions/` with the reason for every refusal. The
proposer is either the four fixed candidate patches for `sensor_rm` in
`examples/agent_referee/patches/` or any command you name with
`--proposer-cmd` (it gets the source file, the header, the pack and the
earlier verdicts). `--recheck` judges the stored patches of an earlier session
again with the tool as it is now and writes a new record.

```sh
python3 examples/agent_referee/run_session.py --check sessions/<name>   # offline, no SDK
python3 examples/agent_referee/scoreboard.py                            # offline: SESSIONS.md
python3 examples/agent_referee/run_session.py                           # live: SDK and guest
```

The scoreboard of every recorded session is `SESSIONS.md`; what each one shows
is listed in `EVIDENCE.md`.

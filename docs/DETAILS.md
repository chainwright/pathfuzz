# Details

The longer sections that used to be in the README: recovery, the driver that
goes silent, harden and prove, and confinement with a security policy. The
numbers are from the iteration-5 packs in `acceptance/` (27 Nov 2026,
08:43–09:15 UTC, QEMU TCG, emulated, 10 runs per row) unless a section says
otherwise. "Iteration N" is explained in `docs/HISTORY.md`.

Every missed-deadline number below shares one caveat, stated once in the README
under "Limits": in this emulator the 1 kHz client itself woke more than 1 ms
late on roughly 40 to 70 % of its ticks, and those ticks are not counted as
missed.

## Recovery when a driver stops serving

A driver that exits is easy to restart. One that stays alive and stops serving
is not, and in iteration 2 that finding kept lane A down until the run ended. The
harness now runs the driver under its own supervisor, `pf_watchdog`
(`drivers/common/pf_watchdog.c`). It sends the target's valid probe as a
heartbeat every 10 ms with 20 ms to reply. After 3 failed replies in a row, or
one heartbeat call that never returns, it kills the driver and starts it again.
Every step is logged on the same clock as the tick logs.

For the `sensor_rm` finding, over 10 runs (`acceptance/sensor_rm/record.json`):

| | median (range) |
|---|---:|
| message to "declared stuck" | 30.8 ms (27.4–37.4) |
| driver killed to answering again | 11.4 ms (9.5–13.2) |
| outage seen by the 1 kHz bystander | 41.1 ms (37.1–50.1) |
| runs where the driver was restarted | 10 of 10 |
| restarts in the quiet baseline runs | 0 |

Without the watchdog the same message costs 1972.5 missed deadlines (median):
that is the rest of a 3 s run in which the message arrives after 1 s and
nothing restarts the driver. It is still down at the end of all 10 runs, so
the number measures the length of the run, not the driver. The times above follow from
the three settings in `target.json` and from the emulator; they are not a
property of the driver.

Why not QNX's own supervisors: PLMS ships in this SDP, but its watchdog expects
the supervised process to send the heartbeat itself (`fsp_plms_WatchdogHeartbeat()`
from `libplms`; QNX 8.0 PLMS User's Guide,
https://www.qnx.com/developers/docs/8.0/com.qnx.doc.plms/topic/fsp_plms_watchdogheartbeat.html,
read 27 Nov 2026). A driver handed over as a binary does not do that, so the
harness probes from outside. QNX also has the High Availability Manager, which
can restart a process that dies; we did not build on it or measure it.
`pf_watchdog` is a test fixture standing in for a health monitor.

`build/watchdog_selfcheck.sh` tests the fixture on a healthy driver frozen with
`SIGSTOP`. No heartbeat fails there. The call stays REPLY-blocked and its
timeout does not bring it back, so only the "call never returned" rule
recovers the driver: it declares it stuck after 118 to 128 ms and it answers
again after 126 to 138 ms (three runs on 27 Nov, 04:5x UTC; the output of run 1
is committed, the other two were read off the terminal). Record:
`docs/WATCHDOG_SELFCHECK_2026-11-26.md`.

## When a driver goes silent

The third demo driver, `ring_rm`, buffers samples and answers a read once
`min_count` of them are there. The planted build stores `min_count` as it
arrives. A value above the ring's capacity can never be met, so the next read
is received and never answered, and every later request queues behind it. The
message that sets the value gets a normal reply. The request that hangs is
somebody else's valid one.

This case needed a fix in the harness first. On QNX a client whose request has
already been received is not released by its own timeout. The resource-manager
library creates its channel with `_NTO_CHF_UNBLOCK`, so a timeout or a signal
only sends the server a pulse, and the client waits until the server replies.
That is documented behaviour; `docs/SILENT_DRIVER_2026-11-27.md` lists the
pages. On the guest we also saw what those pages do not spell out: `kill -9`
does not remove such a client, closing or detaching the connection from
another thread does not free it, and a process that only holds an open
descriptor to the silent driver cannot exit. Everything is released when the
driver dies.

So the iteration-3 deadline meter, which called the driver from its own loop with a
50 ms timeout, would have stalled on this driver and reported nothing. The
harness clients were rebuilt so that they cannot be held:

- `rt_client` runs the 1 kHz loop in a child process. The parent owns the
  result, has no connection to the driver, and always finishes on time. Every
  period from a blocked request until requests are answered again is a missed
  deadline.
- `pf_send` sends through a child and reports `"blocked": true`.
- `pf_agent` kills the driver when one of its calls is held, and reports the
  input as a hang.

`build/silent_selfcheck.sh` shows both sides live. The iteration-3 meter, rebuilt
from git history, is still running two seconds after its run should have
ended, in state `REPLY`, and survives `SIGKILL`. The current one finishes on
time with 1475 of 2000 deadlines counted as missed and the request marked as
still blocked. Under the watchdog the driver is restarted and the same client
is answered again 113 ms after the message. Twelve checks, all passing; the
output is in the note above.

For the `ring_rm` finding, over 10 runs (`acceptance/ring_rm/record.json`):

| | median (range) |
|---|---:|
| message to "declared stuck" | 99.1 ms (90.3–114.1) |
| driver killed to answering again | 18.2 ms (11.6–23.8) |
| outage seen by the 1 kHz bystander | 116.8 ms (105.0–133.5) |
| runs where the driver was restarted | 10 of 10 |
| restarts in the quiet baseline runs | 0 |

Detection takes about three times as long as for `sensor_rm`. There the broken
driver answers at once with an error, and three errors are counted in 30 ms.
Here each heartbeat has to run into its 20 ms timeout first. Without the
watchdog the bystander's request is still blocked at the end of all 10 runs:
1973.5 missed deadlines, again the rest of the 3 s run.

The change of meter did not move the earlier numbers in a way we can see:
`build/meter_ab.sh` ran the old and the new meter side by side on `sensor_rm`,
10 alternating pairs, and got 2.5 against 2 missed deadlines on a quiet driver
and 44 against 45 with the "stops serving" message. In iteration 5 all six
packs were measured again with the current meter in one session, so every
number in `acceptance/` now comes from the same meter.

## Harden and prove

For each finding the tool compares the minimised message with the layout and
looks for a broken length contract: a length field larger than the buffer it
governs, or larger than the bytes that actually arrived. From that it writes
`pf_guard.h`, a few lines of validation to run before the handler reads the
payload:

```c
if (m->nbytes > sizeof(m->data))
    return EINVAL;   /* nbytes exceeds the buffer it governs */
if (m->nbytes > received - offsetof(struct sensor_config, data))
    return EINVAL;   /* nbytes exceeds the bytes received */
```

Then it proves the guard by execution. The driver is rebuilt with the guard
(`-DPF_GUARD_H=...`, an opt-in hook in our driver), the unchanged reproducer is
replayed three times, the valid seeds are sent, and the bystander cost is
measured again. "Proved" means all of: the reproducer gets an error reply and
the driver keeps answering; valid messages are still accepted; the bystander's
median excess is inside the budget.

Some bounds are not in the message struct at all. The second demo driver,
`logbuf_rm`, stores a record at `offset` inside a 256-byte store. Its length
field is checked correctly; the planted build then computes `offset + nbytes`
in 32 bits, and a large offset wraps the sum back under the limit. No length
contract is broken, so the header alone gives the tool nothing to guard. One
line in `target.json` names the window (`contracts`, see `targets/README.md`),
and the guard asks the question without a sum that can overflow:

```c
_Static_assert(LOGBUF_CAPACITY == 256, "target.json limit differs from LOGBUF_CAPACITY in the header");
...
if (m->offset > LOGBUF_CAPACITY || m->nbytes > LOGBUF_CAPACITY - m->offset)
    return EINVAL;   /* offset + nbytes leaves the window */
```

It was proved the same way: reproducer rejected 3/3, both valid seeds accepted,
bystander cost 3 (1–7) against a baseline of 1.5.

The `ring_rm` finding breaks a third kind of bound: one field against a limit
that lives in the driver. `target.json` names it (`"kind": "max"`), and the
guard is one comparison, `m->min_count > RING_CAPACITY`, again with a
`_Static_assert` that the header agrees with the number. Proved: reproducer
rejected 3/3, both valid seeds accepted, bystander cost 5 (0–9) against a
baseline of 6.

What this is not: a proof for all inputs, or a fix for a driver you cannot
rebuild. A finding that breaks no contract the header or `target.json` can
express gets no guard and is reported as not covered. The `ring_rm` guard
removes the trigger; the wait inside the handler is still there.

## Confinement with a security policy

A guard needs the source. For a driver you cannot rebuild, QNX security
policies can at least narrow who may reach it. `build/make_secpol_image.sh`
builds a second QNX 8.0 image the SDP's own way (`mkqnximage --secpol=develop`
to record what the booted system needs, then `--secpol=secure --policy=...`).
The part of the policy that concerns the driver is generated:
`pathfuzz secpol --target targets/sensor_rm.json` writes the types and rules
from the `secpol` block of the target file (the path the driver attaches, the
abilities recorded for the binaries, the launcher type).
`build/secpol_check.sh` then decides ten checks by execution on the booted
image. Everything runs as uid 0; only the policy type differs.

- The policy is loaded and enforcing, and the driver runs as `pf_driver_t`.
- A `pf_client_t` process sends the valid probe and gets a normal reply.
- A `pf_other_t` process, and the root login shell, are refused at `open`
  (errno 1).
- The driver type cannot register a second path (`resmgr_attach: Permission
  denied`); the same binary under a type that is allowed that path can.
- The recorded reproducer of the "driver exits" finding, sent from
  `pf_other_t`, never reaches the planted build, which keeps serving.
- The same message from `pf_client_t` still stops the planted build.

The last check is the limit, shown on purpose: a policy narrows who can send a
message. It does not repair the handler. The same script fails on the
non-enforcing image, which is how we know the refusals come from the policy.
Logs: `docs/secpol_evidence_2026-11-26/` (iteration 3, hand-written fragment) and
`docs/secpol_evidence_2026-11-27/` (generated fragment, all ten checks pass).

Until iteration 4 the fragment was written by hand. Given the same facts, the
generator's output compiles to the same policy binary as that file did (same
checksum). Then the facts changed: the reworked clients send through a child
process, the iteration-3 policy refused the `fork`, and seven of the ten checks
failed. The recording image was rebuilt, `secpolgenerate` listed `fork` for
the client type, and that one ability went into `target.json`.

Does enforcement cost the allowed client anything? `build/secpol_cost.sh` runs
the same bystander steps on three images, 10 runs per cell, with a plain
restart loop as the supervisor on all of them:

| missed 1 ms deadlines in 3 s, median (range) | no policy | policy recorded, not enforced | policy enforced |
|---|---:|---:|---:|
| no message | 7 (3–15) | 6.5 (2–11) | 6.5 (3–13) |
| a valid `sensor_config` message | 5.5 (2–10) | 6 (2–11) | 6.5 (1–10) |
| the recorded "driver exits" message, planted build | 20 (16–26) | 21.5 (17–28) | 25 (18–28) |

With no message and with a valid one, the medians lie within one missed
deadline of each other and the ranges overlap. This setup cannot resolve a
cost of enforcement for the allowed client. The last row is not like for like:
on the enforcing image the system core dumper was still running after the
script's attempt to stop it (we take the policy to be the reason), while it
was stopped on the other two. No watchdog ran under the
policy. Details and limits: `docs/secpol_evidence_2026-11-27/README.md`.


## Held requests, and what the agent learned about starting a process

A further thing the guest showed in iteration 5: starting a new process from a
process that holds a connection to the silent driver is held as well. The
campaign agent wanted to ask "does the driver still answer somebody else?" at
the moment one of its calls was held, by starting a small sender. That start
never returned, with the descriptor marked close-on-exec too. The agent now
forks its helper when it starts, before it has any connection to the driver.
One observation, not found in the documentation pages we read.

That question matters for a target we did not write. A request that is not
answered is not always a defect: a read with nothing to read may wait by
design. So when a call is held, the agent's helper sends the valid probe on a
fresh connection. If it is answered, the input is counted as `held` and is not
a finding. If it is not, the driver has stopped serving and the input is a
finding.

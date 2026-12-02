# Details

The longer sections that used to be in the README: recovery, the driver that
goes silent, harden and prove, and confinement with a security policy. The
numbers are from the iteration-5 packs in `acceptance/` (27 Nov 2026,
08:43–09:15 UTC, QEMU TCG, emulated, 10 runs per row) unless a section says
otherwise. "Iteration N" is explained in `docs/HISTORY.md`.

Every missed-deadline number below shares one caveat, stated once in the README
under "What the committed runs found": under emulation our 1 kHz client woke
more than 1 ms late on 15 to 69 % of its ticks (39 to 69 % in every row but
the `ring_rm` no-watchdog one). The wake-up delay itself is not charged: each
deadline is timed from when the request is issued. A tick that woke late
still counts as missed if its request fails or is slow. We did not isolate
the cause.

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
`SIGSTOP`. No heartbeat fails there: the watchdog's heartbeat call does not
come back, so only its "call never returned" rule recovers the driver. In six
runs on 27 Nov 2026, 09:18 UTC, it declared the driver stuck 219.1 to 226.4 ms
after the last probe and had it answering again 227.3 to 234.3 ms after it,
every output committed: `docs/WATCHDOG_SELFCHECK_2026-11-27.md`. (The
iteration-3 record, `docs/WATCHDOG_SELFCHECK_2026-11-26.md`, has three runs at
about 100 ms less; the 27 Nov note attributes the difference to the sender's wait,
not measured separately.)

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
pages. So our measuring clients never call the driver from the process that
reports the result.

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

`build/silent_selfcheck.sh` shows both sides live. Our iteration-3 meter, rebuilt
from git history, is still running two seconds after its run should have
ended and has reported nothing. The current one finishes on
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
packs were measured again with that meter in one session, so every
number in `acceptance/` comes from the same meter. (Since 1 Dec the meter
also charges the periods a late reply that arrives covered; the packs were
not re-measured with it: `docs/HISTORY.md`.)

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
image. They check our generated fragment for our driver: what it lets our own
test processes do and what it refuses. They are not a test of the
security-policy feature itself. Everything runs as uid 0; only the policy
type differs.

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
message. It does not repair the handler. Our script fails on our
image built without enforcement, which is how we know the refusals come from
the policy file.
Logs: `docs/secpol_evidence_2026-11-26/` (iteration 3, hand-written fragment) and
`docs/secpol_evidence_2026-11-27/` (generated fragment, all ten checks pass).

Until iteration 4 the fragment was written by hand. Given the same facts, the
generator's output compiles to the same policy binary as that file did (same
checksum). Then the facts changed: the reworked clients send through a child
process, the iteration-3 policy refused the `fork`, and seven of the ten checks
failed. The recording image was rebuilt, `secpolgenerate` listed `fork` for
the client type, and that one ability went into `target.json`.

The policy image is checked for what it blocks (the ten checks above, decided
by execution). Following the organisers' 27 Nov 2026 forum answer, we publish
no timing comparison between QNX images.

## Held requests

The campaign agent needs to ask "does the driver still answer somebody else?"
at the moment one of its calls is held. It forks a helper for that when it
starts, before it has any connection to the driver, so the helper never
shares a held connection.

That question matters for a target we did not write. A request that is not
answered is not always a defect: a read with nothing to read may wait by
design. So when a call is held, the agent's helper sends the valid probe on a
fresh connection. If it is answered, the input is counted as `held` and is not
a finding. If it is not, the driver has stopped serving and the input is a
finding.

# A driver that goes silent, and what releases its clients (27 Nov 2026)

Iteration 3 ended with an observation we had not checked against documentation: a
client that is waiting for a reply from a frozen driver is not released by its
own timeout. This note records what the QNX 8.0 documentation says, what we
measured on the guest, and what changed in the harness because of it.

Everything here was run against our own test driver `ring_rm` (planted build),
on QNX 8.0 in QEMU (TCG, emulated).

## What the documentation says

All pages are from the QNX SDP 8.0 documentation at
`https://www.qnx.com/developers/docs/8.0/` and carried "Page updated:
November 05, 2026" when read on 26 Nov 2026. Quotes are short and verbatim.

| Question | Source page | What it says |
|---|---|---|
| What does `_NTO_CHF_UNBLOCK` do? | `com.qnx.doc.neutrino.lib_ref/topic/c/channelcreate.html` | "Deliver a pulse when a thread that's REPLY-blocked on a channel attempts to unblock before its message is replied to." The cause can be "a signal or a kernel timeout". |
| Does the client unblock? | `com.qnx.doc.neutrino.getting_started/topic/s1_msg_ntochfunblock.html` | The flag works by "_not_ allowing the client to unblock" until the server agrees. "In either case, the server _must_ reply to the client, otherwise the client will remain blocked." |
| What does a timeout do then? | `com.qnx.doc.neutrino.lib_ref/topic/t/timertimeout.html` | "MsgSend*() doesn't unblock if the server has already received the message via MsgReceive*()"; "the kernel sends an unblock pulse to the server, and it's up to the server to do a MsgReply*()". The timeout is one-shot and covers the next kernel call only. |
| Do resource managers have the flag? | `com.qnx.doc.neutrino.resmgr/topic/signals_HANDLING_UNBLOCKING.html` | "Because the library set the _NTO_CHF_UNBLOCK flag when it called ChannelCreate()". Without an unblock handler, "having your client thread left REPLY-blocked on the server is expected behavior." |
| And a client that is only SEND-blocked? | same page | "the server doesn't need to know that the client is aborting the request, because the server hasn't yet received it." |
| Does detaching the connection help? | `com.qnx.doc.neutrino.lib_ref/topic/c/connectdetach.html` | For a SEND-blocked client "the send fails and returns with an error." For a REPLY-blocked one "the kernel sends an unblock pulse to the server." |
| What ends it? | `com.qnx.doc.neutrino.lib_ref/topic/m/msgsend.html` | `ESRCH`: "The server died while the calling thread was SEND-blocked or REPLY-blocked." |

So the iteration-3 reading was right. Once a resource manager has received a
request, the sender waits for the server. A timeout, a signal or a detach turns
into a pulse that a stuck server never reads.

Not found in the pages above: any statement about `SIGKILL`, or about whether
a process can exit while one of its threads is REPLY-blocked. We did not read
the reference pages for `iofunc_unblock_default()` or `dispatch_create()`.
Those two questions were answered by running it.

## What we measured

The planted `ring_rm` build was sent the message that makes it go silent, then
a small client sent the valid read. `pidin` shows the driver's dispatch thread
in `CONDVAR` and the client in `REPLY`. Five variants, each observed for two
seconds:

| Variant | Result |
|---|---|
| Request with a 50 ms `TimerTimeout` on send and reply | Still `REPLY` after 2 s. `kill -9` does not remove the process. It disappears when the driver is killed. |
| Request in a second thread, then `close(fd)` from the first | The request stays in `REPLY`, and the closing thread goes `SEND`-blocked on the driver as well. |
| Request in a second thread, then `ConnectDetach()` | Returns 0. The request thread stays in `REPLY`, and the process cannot exit. |
| Request in a second thread, then `main` returns | `main` returns, the output is written, the process stays, with the request thread in `REPLY`. |
| Request in a forked child, parent keeps its own descriptor | The child stays in `REPLY` through `kill -9`. The parent blocks in `SEND` at exit, on the close of its own descriptor. |

Two things follow that the documentation pages above do not spell out. A
process with a request held by a silent resource manager cannot be killed, and
a process that merely holds an open descriptor to it cannot exit, because the
close is a message too. Both are released the moment the driver dies.

## What changed in the harness

A client cannot free itself, so the harness clients no longer rely on doing so.

- `rt_client` (the 1 kHz meter) runs its loop in a child process that owns the
  connection. The parent shares the result through an anonymous mapping and
  has no connection of its own. If the loop is still inside a request when the
  run time is over, the parent counts every period since that request as a
  missed deadline, sets `blocked_at_end`, prints the result and exits on time.
- `pf_send` (one message, also used as the probe) does the same with a child,
  and reports `"blocked": true` when the request was received and not answered.
- `pf_agent` (the campaign loop) owns the driver, so a second thread watches
  each call into it and kills the driver when a call is held for 800 ms. The
  input is reported as a hang.
- `pf_watchdog` already had a rule for a heartbeat call that never returns.

One counting rule changed with this. A request that fails after being
outstanding for more than one period is now charged for every period it
covered. Before, it counted as one miss and the loop ran its backlog late. The
packs of `sensor_rm` and `logbuf_rm` were measured before this change and were
not re-measured; the last section compares the two meters on one of them.

A first version of the rule compared against the nominal tick time instead of
the request's own latency. Under emulation the loop often wakes late, so that
version also skipped periods after fast failures and overstated a trial run of
`sensor_rm` (50 missed, 47 to 53, three runs). It was corrected before any
recorded run.

Not changed: the standalone reproducer `.c` files send their one message with a
plain timeout. For this finding that message gets a normal reply. A reproducer
whose own message is the one left unanswered would wait until the driver is
killed.

## Self-check

`build/silent_selfcheck.sh` rebuilds the iteration-3 `rt_client` from git history
(commit `c2c37a1`) and runs both clients against the silent driver, with the
minimised message of the committed finding (`acceptance/ring_rm/`). Each run is
2 s with the message at 0.5 s. Run at 2026-11-27T06:10:32Z, complete output:

```
$ build/silent_selfcheck.sh
OLD_SEND={"result":"ok","errno":0,"ret_val":0,"bytes":16,"elapsed_us":149,"t0_ns":…}
OLD_ALIVE_2S_AFTER_END=1
OLD_STATE=REPLY 
OLD_RESULT_BYTES=0
OLD_SURVIVES_SIGKILL=1
OLD_GONE_AFTER_DRIVER_KILL=1
NEW_ALIVE_HALF_S_AFTER_END=0
NEW_RT={"ticks":2000,"ok":525,"failed":1475,"missed_deadlines":1475,"late_wakeups":294,"max_block_us":1472990,"mean_ok_latency_us":143,"outages":1,"max_outage_ms":1472.991,"outage_open_at_end":true,"first_fail_at_ms":527.009,"last_errno":260,"reopens":0,"elapsed_ms":2000.000,"period_us":1000,"deadline_us":1000,"blocked_ticks":1474,"blocked_at_end":true}
NEW_LEFT_BEFORE_DRIVER_KILL=REPLY 
NEW_LEFT_AFTER_DRIVER_KILL=0
WD_SEND={"result":"ok","errno":0,"ret_val":0,"bytes":16,"elapsed_us":260,"t0_ns":…}
WD_RT={"ticks":2000,"ok":1888,"failed":112,"missed_deadlines":114,"late_wakeups":757,"max_block_us":101218,"mean_ok_latency_us":159,"outages":1,"max_outage_ms":113.296,"outage_open_at_end":false,"first_fail_at_ms":516.278,"last_errno":2,"reopens":10,"elapsed_ms":2000.978,"period_us":1000,"deadline_us":1000,"blocked_ticks":102,"blocked_at_end":false}
PROBE_RC=20
PROBE={"result":"timeout","errno":260,"ret_val":0,"bytes":16,"elapsed_us":652275,"t0_ns":…,"blocked":true,"blocked_in":"request"}
PROBE_LEFT=REPLY 
PROBE_LEFT_AFTER_DRIVER_KILL=0
PASS the message itself gets a normal reply -- ok
PASS iteration-3 rt_client stalls: still running 2 s after its 2 s run should have ended, no result -- alive=1 result bytes=0
PASS its thread is REPLY-blocked on the driver -- REPLY
PASS SIGKILL does not remove it while the driver is silent -- 1
PASS it is gone once the driver is killed -- 1
PASS current rt_client finishes on time with a result -- alive 0.5 s after the end=0, elapsed 2000.0 ms
PASS it counts the missed deadlines and reports the request as still blocked -- missed 1475 of 2000, blocked_ticks 1474, ok 525
PASS the blocked child process is gone once the driver is killed -- before: REPLY after: 0
      +31.93 ms  miss n=1 rc=260
      +66.22 ms  miss n=2 rc=260
      +99.92 ms  miss n=3 rc=260
     +100.30 ms  hang_detected misses=3 blocked=0
     +100.44 ms  kill pid=67219478
     +102.73 ms  exit pid=67219478 status=137 cause=watchdog
     +107.77 ms  spawn pid=67248150
     +113.36 ms  up 
PASS under the watchdog the silent driver is killed and restarted once -- declared stuck 100.299 ms after the message, answering again after 113.362 ms
PASS the same client counts the misses and is answered again -- missed 114, outage 113.296 ms, blocked_ticks 102, ok 1888
PASS pf_send as the probe returns and reports the blocked request -- rc=20 result=timeout after 652.3 ms
PASS its blocked child is gone once the driver is killed -- before: REPLY after: 0
silent_selfcheck: all checks passed
exit=0
```

## Does the new meter move the earlier numbers?

The packs of `sensor_rm` and `logbuf_rm` were measured with the iteration-3 meter
and were not re-measured. `build/meter_ab.sh` runs both meters on the same
guest in alternating order: a quiet driver, and the committed "stops serving"
message of `sensor_rm`, each under the watchdog, 10 runs per cell. Run at
2026-11-27T06:11:11Z:

```
$ build/meter_ab.sh 10
quiet iteration-3 meter  runs 10  missed [2, 3, 4, 4, 0, 1, 3, 2, 3, 2]  median 2.5 (range 0-4)  outage ms median 0  mean latency us median 169  blocked_ticks median n/a
quiet current meter runs 10  missed [0, 2, 3, 2, 7, 1, 1, 6, 4, 0]  median 2 (range 0-7)  outage ms median 0  mean latency us median 173  blocked_ticks median 0
stops iteration-3 meter  runs 10  missed [50, 48, 41, 41, 63, 43, 51, 45, 39, 37]  median 44 (range 37-63)  outage ms median 42.935  mean latency us median 157  blocked_ticks median n/a
stops current meter runs 10  missed [46, 39, 48, 41, 44, 46, 43, 48, 44, 47]  median 45 (range 39-48)  outage ms median 44.322  mean latency us median 165.5  blocked_ticks median 0
```

Read plainly: the medians differ by half a missed deadline when quiet and by
one with the message, well inside the spread of either meter, and the new rule
charged no extra period (`blocked_ticks` 0) because that driver fails fast.
Both meters put the "stops serving" message at 44 to 45 missed deadlines in
this session; the pack committed at that time, measured about 1.5 hours earlier in another session, had 39.5 (36–49). (The iteration-5 pack, measured with the current meter, has 42 (38–52).)
That difference is between sessions, not between meters.

Not checked: `logbuf_rm` and the "driver exits" finding with both meters side
by side. A request that is in flight when a driver dies can take longer than
one period to fail, and the new rule would then add the periods it covered.

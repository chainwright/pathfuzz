# A driver that goes silent, and what releases its clients (27 Nov 2026)

Week 3 ended with an observation we had not checked against documentation: a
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

So the week-3 reading was right. Once a resource manager has received a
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
covered. Before, it counted as one miss and the loop ran its backlog late. No
committed run of `sensor_rm` or `logbuf_rm` contains such a request, because
those drivers fail fast; their numbers were not re-measured.

Not changed: the standalone reproducer `.c` files send their one message with a
plain timeout. For this finding that message gets a normal reply. A reproducer
whose own message is the one left unanswered would wait until the driver is
killed.

## Self-check

`build/silent_selfcheck.sh` rebuilds the week-3 `rt_client` from git history
(commit `c2c37a1`) and runs both clients against the silent driver. Each run is
2 s with the message at 0.5 s.

Run at 2026-11-27T05:57:41Z, complete output:

```
$ build/silent_selfcheck.sh
OLD_SEND={"result":"ok","errno":0,"ret_val":0,"bytes":16,"elapsed_us":195,"t0_ns":…}
OLD_ALIVE_2S_AFTER_END=1
OLD_STATE=REPLY 
OLD_RESULT_BYTES=0
OLD_SURVIVES_SIGKILL=1
OLD_GONE_AFTER_DRIVER_KILL=1
NEW_ALIVE_HALF_S_AFTER_END=0
NEW_RT={"ticks":2000,"ok":522,"failed":1478,"missed_deadlines":1478,"late_wakeups":215,"max_block_us":1476191,"mean_ok_latency_us":98,"outages":1,"max_outage_ms":1476.192,"outage_open_at_end":true,"first_fail_at_ms":523.808,"last_errno":260,"reopens":0,"elapsed_ms":2000.000,"period_us":1000,"deadline_us":1000,"blocked_ticks":1477,"blocked_at_end":true}
NEW_LEFT_BEFORE_DRIVER_KILL=REPLY 
NEW_LEFT_AFTER_DRIVER_KILL=0
WD_SEND={"result":"ok","errno":0,"ret_val":0,"bytes":16,"elapsed_us":392,"t0_ns":…}
WD_RT={"ticks":2000,"ok":1895,"failed":105,"missed_deadlines":109,"late_wakeups":1224,"max_block_us":92772,"mean_ok_latency_us":153,"outages":1,"max_outage_ms":106.400,"outage_open_at_end":false,"first_fail_at_ms":531.984,"last_errno":2,"reopens":9,"elapsed_ms":2000.244,"period_us":1000,"deadline_us":1000,"blocked_ticks":96,"blocked_at_end":false}
PROBE_RC=20
PROBE={"result":"timeout","errno":260,"ret_val":0,"bytes":16,"elapsed_us":652789,"t0_ns":…,"blocked":true,"blocked_in":"request"}
PROBE_LEFT=REPLY 
PROBE_LEFT_AFTER_DRIVER_KILL=0
PASS the message itself gets a normal reply -- ok
PASS week-3 rt_client stalls: still running 2 s after its 2 s run should have ended, no result -- alive=1 result bytes=0
PASS its thread is REPLY-blocked on the driver -- REPLY
PASS SIGKILL does not remove it while the driver is silent -- 1
PASS it is gone once the driver is killed -- 1
PASS current rt_client finishes on time with a result -- alive 0.5 s after the end=0, elapsed 2000.0 ms
PASS it counts the missed deadlines and reports the request as still blocked -- missed 1478 of 2000, blocked_ticks 1477, ok 522
PASS the blocked child process is gone once the driver is killed -- before: REPLY after: 0
      +25.09 ms  miss n=1 rc=260
      +58.08 ms  miss n=2 rc=260
      +90.78 ms  miss n=3 rc=260
      +92.38 ms  hang_detected misses=3 blocked=0
      +92.49 ms  kill pid=4915222
      +95.24 ms  exit pid=4915222 status=137 cause=watchdog
     +100.40 ms  spawn pid=4943894
     +106.69 ms  up 
PASS under the watchdog the silent driver is killed and restarted once -- declared stuck 92.382 ms after the message, answering again after 106.691 ms
PASS the same client counts the misses and is answered again -- missed 109, outage 106.4 ms, blocked_ticks 96, ok 1895
PASS pf_send as the probe returns and reports the blocked request -- rc=20 result=timeout after 652.8 ms
PASS its blocked child is gone once the driver is killed -- before: REPLY after: 0
silent_selfcheck: all checks passed
exit=0
```

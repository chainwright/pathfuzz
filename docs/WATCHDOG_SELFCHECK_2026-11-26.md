# Watchdog self-check: a frozen driver (26 Nov 2026)

`build/watchdog_selfcheck.sh` checks the harness supervisor itself, live on the
guest (QNX 8.0, QEMU TCG). It is not a finding about any driver.

A healthy driver is started under `pf_watchdog` (probe every 10 ms, 20 ms to
reply, 3 misses) and then frozen with `SIGSTOP`. The planted `sensor_rm` finding
never exercises this case: there the broken driver answers every valid request
with an error, so the heartbeats fail quickly and are simply counted.

What the run shows:

- A frozen driver produces **no failed heartbeat at all**. The watchdog's
  heartbeat thread sits in state `REPLY` on the driver's pid (the `WD_THREAD`
  lines, from `pidin`), and its 20 ms kernel timeout does not bring the call
  back. Our reading: the frozen driver's thread was waiting in receive, so the
  request is handed over and the client is REPLY-blocked at once; from that
  state a client timeout becomes a request to the server to release the
  client, and a frozen server does not serve it. We did not confirm this
  against kernel documentation in this session; the observation stands either
  way. (Checked about two hours later, in the next session: the QNX 8.0 documentation says the same. Sources
  and a planted driver that produces the case: `SILENT_DRIVER_2026-11-27.md`.)
- The watchdog therefore recovers through its second rule: the same heartbeat
  call seen still pending on two checks a deadline apart. It kills the driver,
  starts a new one, and a valid probe is answered again.
- Three runs in a row passed. Time from the last probe before the freeze to
  "declared stuck": 128.237, 124.34, 118.215 ms; to "answering again":
  137.94, 134.671, 126.34 ms. These include the few milliseconds between
  that probe and the `kill -STOP`, so they are upper bounds, and they follow
  from the settings (3 × (10 + 20) ms, plus one more deadline).

What it means for the numbers elsewhere: a 1 kHz client that is already
REPLY-blocked on a silent driver is not freed by its own timeout either. In
that case the bystander's outage lasts until something kills the driver. The
priced "driver stops serving" finding is not that case, and at the time of
this run no finding in the repository was. Since 27 Nov the `ring_rm` finding
is exactly that case, and the 1 kHz client no longer depends on its timeout.

A first attempt of this check failed for a setup reason (the probe on the guest
belonged to the other demo driver, which answers it with an error). The script
now says so in its header, and the failure is how we know its first check can
fail.

## Run 1, complete output

```
run 1 at 2026-11-27T04:54:38Z
$ build/watchdog_selfcheck.sh logbuf_rm_noasan 10:20:3
DRIVER_PID=86175766
BEFORE={"result":"ok","errno":0,"ret_val":0,"bytes":16,"elapsed_us":87,"t0_ns":…}
STOP_RC=0
WD_THREAD=pf_watchdog 1 SIGWAITINFO 
WD_THREAD=pf_watchdog 2 REPLY 86175766 
DRIVER_PID_AFTER=86253590
AFTER={"result":"ok","errno":0,"ret_val":0,"bytes":16,"elapsed_us":74,"t0_ns":…}
     +128.24 ms  hang_detected misses=0 blocked=1
     +128.30 ms  kill pid=86175766
     +129.40 ms  exit pid=86175766 status=137 cause=watchdog
     +133.04 ms  spawn pid=86253590
     +137.94 ms  up 
PASS healthy driver answers before the freeze -- ok
PASS driver frozen with SIGSTOP -- rc=0
PASS the heartbeat call neither failed nor timed out (it stayed blocked) -- failed heartbeats: []
PASS declared stuck by the blocked-call rule and killed by the watchdog -- cause=watchdog blocked_call=True, 128.237 ms after the last probe before the freeze
PASS one restart, answering heartbeats again -- restarts=1, 137.94 ms after the last probe before the freeze
PASS a new driver process is serving -- pid 86175766 -> 86253590
PASS valid probe answered after recovery -- ok
watchdog_selfcheck: all checks passed
exit=0
```

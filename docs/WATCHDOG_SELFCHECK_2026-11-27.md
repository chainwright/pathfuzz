# Watchdog self-check, iteration 5: six runs, every output kept

The iteration-3 record (`WATCHDOG_SELFCHECK_2026-11-26.md`) reported three runs
and kept the output of one. This file keeps all of them. `build/watchdog_selfcheck.sh
sensor_rm_noasan` was run six times on 27 Nov 2026, 09:18 UTC, on the standard
guest (QEMU TCG, emulated), at commit `f227f2a` plus documentation edits.

All seven checks passed in all six runs. A healthy driver frozen with `SIGSTOP`
makes no heartbeat fail; the call stays blocked; the "call never returned" rule
declares the driver stuck, the watchdog kills it and a new process answers.

| runs | probe on the guest | declared stuck | answering again |
|---|---|---:|---:|
| 1–3 | the driver's own valid `devctl` | 219.8 to 223.7 ms | 229.5 to 231.8 ms |
| 4–6 | one 8-byte `write` (left by the previous target) | 219.1 to 226.4 ms | 227.3 to 234.3 ms |

Both columns are measured from the last probe before the freeze. They are about
100 ms longer than in the iteration-3 record (118 to 128 ms and 126 to 138 ms).
We attribute that to the sender, not to the watchdog: since iteration 4
`pf_send` waits up to 100 ms for its child process before it returns, so the
script freezes the driver about 100 ms after the probe it counts from. We did
not measure that wait separately. The numbers are upper bounds in both records.

## Runs 1–3 (the driver's own probe), complete output

```
===== run 1 2026-11-27T09:18:51Z
DRIVER_PID=234049558
BEFORE={"result":"ok","errno":0,"ret_val":0,"bytes":16,"elapsed_us":95,"t0_ns":…}
STOP_RC=0
WD_THREAD=pf_watchdog 1 SIGWAITINFO 
WD_THREAD=pf_watchdog 2 REPLY 234049558 
DRIVER_PID_AFTER=234131478
AFTER={"result":"ok","errno":0,"ret_val":0,"bytes":16,"elapsed_us":126,"t0_ns":…}
     +223.75 ms  hang_detected misses=0 blocked=1
     +223.81 ms  kill pid=234049558
     +225.01 ms  exit pid=234049558 status=137 cause=watchdog
     +228.56 ms  spawn pid=234131478
     +231.76 ms  up 
PASS healthy driver answers before the freeze -- ok
PASS driver frozen with SIGSTOP -- rc=0
PASS the heartbeat call neither failed nor timed out (it stayed blocked) -- failed heartbeats: []
PASS declared stuck by the blocked-call rule and killed by the watchdog -- cause=watchdog blocked_call=True, 223.749 ms after the last probe before the freeze
PASS one restart, answering heartbeats again -- restarts=1, 231.759 ms after the last probe before the freeze
PASS a new driver process is serving -- pid 234049558 -> 234131478
PASS valid probe answered after recovery -- ok
watchdog_selfcheck: all checks passed
exit 0
===== run 2 2026-11-27T09:18:54Z
DRIVER_PID=234307606
BEFORE={"result":"ok","errno":0,"ret_val":0,"bytes":16,"elapsed_us":87,"t0_ns":…}
STOP_RC=0
WD_THREAD=pf_watchdog 1 SIGWAITINFO 
WD_THREAD=pf_watchdog 2 REPLY 234307606 
DRIVER_PID_AFTER=234389526
AFTER={"result":"ok","errno":0,"ret_val":0,"bytes":16,"elapsed_us":104,"t0_ns":…}
     +219.83 ms  hang_detected misses=0 blocked=1
     +219.88 ms  kill pid=234307606
     +221.45 ms  exit pid=234307606 status=137 cause=watchdog
     +224.55 ms  spawn pid=234389526
     +229.48 ms  up 
PASS healthy driver answers before the freeze -- ok
PASS driver frozen with SIGSTOP -- rc=0
PASS the heartbeat call neither failed nor timed out (it stayed blocked) -- failed heartbeats: []
PASS declared stuck by the blocked-call rule and killed by the watchdog -- cause=watchdog blocked_call=True, 219.826 ms after the last probe before the freeze
PASS one restart, answering heartbeats again -- restarts=1, 229.48 ms after the last probe before the freeze
PASS a new driver process is serving -- pid 234307606 -> 234389526
PASS valid probe answered after recovery -- ok
watchdog_selfcheck: all checks passed
exit 0
===== run 3 2026-11-27T09:18:57Z
DRIVER_PID=234565654
BEFORE={"result":"ok","errno":0,"ret_val":0,"bytes":16,"elapsed_us":91,"t0_ns":…}
STOP_RC=0
WD_THREAD=pf_watchdog 1 SIGWAITINFO 
WD_THREAD=pf_watchdog 2 REPLY 234565654 
DRIVER_PID_AFTER=234647574
AFTER={"result":"ok","errno":0,"ret_val":0,"bytes":16,"elapsed_us":85,"t0_ns":…}
     +222.99 ms  hang_detected misses=0 blocked=1
     +223.03 ms  kill pid=234565654
     +223.94 ms  exit pid=234565654 status=137 cause=watchdog
     +226.78 ms  spawn pid=234647574
     +230.97 ms  up 
PASS healthy driver answers before the freeze -- ok
PASS driver frozen with SIGSTOP -- rc=0
PASS the heartbeat call neither failed nor timed out (it stayed blocked) -- failed heartbeats: []
PASS declared stuck by the blocked-call rule and killed by the watchdog -- cause=watchdog blocked_call=True, 222.994 ms after the last probe before the freeze
PASS one restart, answering heartbeats again -- restarts=1, 230.973 ms after the last probe before the freeze
PASS a new driver process is serving -- pid 234565654 -> 234647574
PASS valid probe answered after recovery -- ok
watchdog_selfcheck: all checks passed
exit 0
```

## Runs 4–6 (a `write` as the probe), complete output

```
===== run 1 2026-11-27T09:18:32Z
DRIVER_PID=233230358
BEFORE={"result":"ok","errno":0,"ret_val":0,"bytes":8,"elapsed_us":84,"t0_ns":…}
STOP_RC=0
WD_THREAD=pf_watchdog 1 SIGWAITINFO 
WD_THREAD=pf_watchdog 2 REPLY 233230358 
DRIVER_PID_AFTER=233312278
AFTER={"result":"ok","errno":0,"ret_val":0,"bytes":8,"elapsed_us":85,"t0_ns":…}
     +225.47 ms  hang_detected misses=0 blocked=1
     +225.53 ms  kill pid=233230358
     +226.34 ms  exit pid=233230358 status=137 cause=watchdog
     +228.75 ms  spawn pid=233312278
     +231.91 ms  up 
PASS healthy driver answers before the freeze -- ok
PASS driver frozen with SIGSTOP -- rc=0
PASS the heartbeat call neither failed nor timed out (it stayed blocked) -- failed heartbeats: []
PASS declared stuck by the blocked-call rule and killed by the watchdog -- cause=watchdog blocked_call=True, 225.475 ms after the last probe before the freeze
PASS one restart, answering heartbeats again -- restarts=1, 231.906 ms after the last probe before the freeze
PASS a new driver process is serving -- pid 233230358 -> 233312278
PASS valid probe answered after recovery -- ok
watchdog_selfcheck: all checks passed
exit 0
===== run 2 2026-11-27T09:18:35Z
DRIVER_PID=233488406
BEFORE={"result":"ok","errno":0,"ret_val":0,"bytes":8,"elapsed_us":89,"t0_ns":…}
STOP_RC=0
WD_THREAD=pf_watchdog 1 SIGWAITINFO 
WD_THREAD=pf_watchdog 2 REPLY 233488406 
DRIVER_PID_AFTER=233570326
AFTER={"result":"ok","errno":0,"ret_val":0,"bytes":8,"elapsed_us":102,"t0_ns":…}
     +226.35 ms  hang_detected misses=0 blocked=1
     +226.40 ms  kill pid=233488406
     +227.36 ms  exit pid=233488406 status=137 cause=watchdog
     +230.42 ms  spawn pid=233570326
     +234.29 ms  up 
PASS healthy driver answers before the freeze -- ok
PASS driver frozen with SIGSTOP -- rc=0
PASS the heartbeat call neither failed nor timed out (it stayed blocked) -- failed heartbeats: []
PASS declared stuck by the blocked-call rule and killed by the watchdog -- cause=watchdog blocked_call=True, 226.351 ms after the last probe before the freeze
PASS one restart, answering heartbeats again -- restarts=1, 234.29 ms after the last probe before the freeze
PASS a new driver process is serving -- pid 233488406 -> 233570326
PASS valid probe answered after recovery -- ok
watchdog_selfcheck: all checks passed
exit 0
===== run 3 2026-11-27T09:18:38Z
DRIVER_PID=233746454
BEFORE={"result":"ok","errno":0,"ret_val":0,"bytes":8,"elapsed_us":86,"t0_ns":…}
STOP_RC=0
WD_THREAD=pf_watchdog 1 SIGWAITINFO 
WD_THREAD=pf_watchdog 2 REPLY 233746454 
DRIVER_PID_AFTER=233828374
AFTER={"result":"ok","errno":0,"ret_val":0,"bytes":8,"elapsed_us":88,"t0_ns":…}
     +219.14 ms  hang_detected misses=0 blocked=1
     +219.33 ms  kill pid=233746454
     +220.36 ms  exit pid=233746454 status=137 cause=watchdog
     +223.35 ms  spawn pid=233828374
     +227.26 ms  up 
PASS healthy driver answers before the freeze -- ok
PASS driver frozen with SIGSTOP -- rc=0
PASS the heartbeat call neither failed nor timed out (it stayed blocked) -- failed heartbeats: []
PASS declared stuck by the blocked-call rule and killed by the watchdog -- cause=watchdog blocked_call=True, 219.142 ms after the last probe before the freeze
PASS one restart, answering heartbeats again -- restarts=1, 227.256 ms after the last probe before the freeze
PASS a new driver process is serving -- pid 233746454 -> 233828374
PASS valid probe answered after recovery -- ok
watchdog_selfcheck: all checks passed
exit 0
```

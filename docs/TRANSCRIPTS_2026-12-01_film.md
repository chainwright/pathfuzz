# Transcript of the film's live run (1 Dec 2026, QNX 8.0 guest in QEMU, TCG)

This file backs the two live screens of the Pathfuzz film: the host terminal
that runs `pathfuzz regress` on the clean twin, and the guest console recorded
at the same time. Both were recorded once, together, on 1 Dec 2026 from
22:00:24 UTC, on a clean tree at `7662b03`. The run's record is
`regress/live_20261201-220024Z__sensor_rm_twin/`.

How it was recorded: two terminal recorders were started in the same second.
The typing on the host terminal is scripted and the command runs for real.
The guest console is an ssh shell on the guest; the guest shell echoes each
command as one piece. The Enter key on the `pidin` line was held back until a
second ssh connection, off camera, saw the stored reproducer running. The
film cuts the waiting time; nothing below is edited apart from trailing
spaces, and the host prompt is shortened to `$`.

## 1. Host terminal

Enter was pressed 6.6 s after the recording started, and the verdict was
printed 12.8 s later.

```
$ pathfuzz regress --pack acceptance/sensor_rm --target targets/sensor_rm_twin.json --out regress/live_20261201-220024Z__sensor_rm_twin
prepare: header as delivered, with the system headers it includes; layout and devctl codes checked against qcc (14 assertions)
prepare: built + pushed for target 'sensor_rm_twin' (7 files)
control: valid request on sensor_rm_noasan -> ok
finding 1: ['ok', 'ok', 'ok']
finding 2: ['ok', 'ok', 'ok']
FIXED  (stored reproducers of acceptance/sensor_rm replayed on sensor_rm_noasan; QEMU TCG, emulated)
 - 2 of 2 stored finding(s) no longer reproduce
 - no pack of the new build was given: new findings were not looked for

stored pack: acceptance/sensor_rm (sensor_rm, REJECT, 2 finding(s))
new build:   sensor_rm_noasan from targets/sensor_rm_twin.json, sha256 92ebd1366e5f
control:     a valid request on the new build -> ok

finding 1 (stored: hang, 16 bytes): FIXED  [ok ok ok]
finding 2 (stored: crash, 16 bytes): FIXED  [ok ok ok]
new findings: not looked for (give --new-pack with the new build's own pack)

limit: "fixed" means the stored reproducers no longer reproduce in these replays. It is not a proof for other inputs and says nothing about the defect class.
limit: New findings are only known when a pack of the new build is given; a replay cannot find one.
limit: Replays run in an emulator (QEMU TCG). No timing is measured here: pricing a build is `pathfuzz accept`.
wrote regress/live_20261201-220024Z__sensor_rm_twin/regress.json and REGRESS.txt
$ echo $?
0
$
```

## 2. Guest console, same 24 seconds

`uname -a` was answered 1.7 s after the recording started. The `pidin` line
ran 12.1 s after the start (22:00:36 UTC), between the host lines
`prepare: built + pushed` and `finding 1`: the first stored reproducer was
being replayed.

```
# uname -a
QNX pathfuzz 8.0.0 2026/06/05-16:26:03EDT x86pc x86_64
# pidin -f an | grep -E 'pf_|sensor|regress_'
 5271576 ./sensor_rm_noasan
 5287961 ./regress_1
# exit
```

`sensor_rm_noasan` is the clean twin, the driver under test. `regress_1` is
the stored reproducer of finding 1, built with `qcc` from
`acceptance/sensor_rm/reproducers/repro_1.c`. No timing client runs during a
`regress`: it measures no deadlines.

## 3. Our processes during the run, from the second connection

One line per sighting (UTC time of the poll, pid, name). Polls that listed
none of our processes are left out. `pf_send` is our helper that delivers
one devctl message.

```
22:00:34Z  4857879 ./sensor_rm_noasan
22:00:36Z  5271576 ./sensor_rm_noasan
22:00:36Z  5287961 ./regress_1
22:00:36Z  5271576 ./sensor_rm_noasan
22:00:37Z  5615640 ./sensor_rm_noasan
22:00:37Z  5627929 ./regress_1
22:00:37Z  5615640 ./sensor_rm_noasan
22:00:38Z  5947415 ./sensor_rm_noasan
22:00:38Z  5959705 ./regress_1
22:00:38Z  5947415 ./sensor_rm_noasan
22:00:40Z  6418450 ./sensor_rm_noasan
22:00:40Z  6430741 ./regress_2
22:00:40Z  6418450 ./sensor_rm_noasan
22:00:40Z  6520853 ./pf_send
22:00:41Z  6742039 ./sensor_rm_noasan
22:00:42Z  7036949 ./sensor_rm_noasan
22:00:42Z  7049238 ./regress_2
22:00:42Z  7036949 ./sensor_rm_noasan
```

## Limits

- One run, in an emulator (QEMU TCG). Nothing here is a timing measurement.
- The clean twin stands in for a supplier's rebuild.
- No pack of the new build was given, so new findings were not looked for in
  this run; the earlier record `regress/sensor_rm__sensor_rm_twin/` did that.
- One rehearsal of the same command ran a few minutes earlier with the same
  verdict; its output went to a scratch folder and is not kept.

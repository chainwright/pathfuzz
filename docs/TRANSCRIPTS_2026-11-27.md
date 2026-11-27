# Two bare transcripts (27 Nov 2026, QNX 8.0 guest in QEMU, TCG)

## 1. A reproducer built with plain `qcc` and run by hand

The committed file `acceptance/ring_rm/reproducers/repro_1.c` (SHA-256
`87ea5187…8632`, in `record.json`) was compiled in the SDK container with one
`qcc` line and copied to the guest. The driver was started by hand. No Pathfuzz
tool is involved after the build. The program takes the device path from the
target file as its default (`/dev/ring`), sends its one message from a child
process, then sends one valid request on a fresh connection and reports
whether the driver still answers.

```
$ qcc -Vgcc_ntox86_64 -o repro acceptance/ring_rm/reproducers/repro_1.c
qcc exit 0
# guest: QNX pathfuzz 8.0.0 2026/06/05-16:26:03EDT x86pc x86_64
# planted build (ring_rm_p3_noasan) started by hand on /dev/ring
$ ./repro
request: ok (errno 0)
valid request afterwards: not_answered
{"result":"ok","errno":0,"bytes":16,"t0_ns":3512380714000,"blocked":false,"after":"not_answered"}
exit status 50
# clean twin (ring_rm_noasan) started by hand on /dev/ring
$ ./repro
request: error_reply (errno 22)
valid request afterwards: answered
{"result":"error_reply","errno":22,"bytes":16,"t0_ns":3516001989000,"blocked":false,"after":"answered"}
exit status 10
```

On the planted build the message itself gets a normal reply, and the next valid
request is never answered: exit status 50. On the clean twin the message is
rejected (errno 22) and the driver keeps answering: exit status 10.

## 2. A header with unguarded SDP includes, read as delivered

`build/extract_check.sh` on `tests/fixtures/sdp/amp_msg.h`: the header includes
`<stdint.h>`, `<sys/types.h>` and `<devctl.h>` without any guard, uses `pid_t`,
`off_t`, an enum, a union, a nested struct and an array of structs, and has a
length called `extent` (named in `roles`). `qcc -E` preprocesses it with the
system headers; the extractor keeps only the header's own structs; the computed
sizes, offsets and `devctl` codes are compiled as `_Static_assert`s by `qcc`.

```
prepare: header as delivered, with the system headers it includes; layout and devctl codes checked against qcc (20 assertions)
message amp_gain: 4 bytes
      0 +2   scalar    channel
      2 +2   scalar    db_tenths
message amp_set_filter: 64 bytes
      0 +4   scalar    owner
      4 +2   length    extent
      8 +4   scalar    mode
     16 +24  payload   u.raw
     16 +4   scalar    u.biquad.freq_hz
     20 +4   scalar    u.biquad.q_milli
     24 +8   scalar    u.biquad.stamp
     40 +16  payload   gains
     56 +8   scalar    position
message amp_status: 16 bytes
      0 +4   scalar    flags
      4 +4   scalar    word
      4 +4   length    bytes
      8 +8   scalar    uptime_ns
devctl set_filter = 0x80400561
devctl status = 0x40100562
header read: header as delivered, with the system headers it includes
qcc check: qcc -c (_Static_assert) - 20 assertions, all accepted
EXTRACT CHECK OK
```

## 3. The no-SDK commands in a bare virtual environment

27 Nov 2026, a fresh `git clone` of commit `a7ec53b`, a new `python3 -m venv`
(Python 3.9, stock pip 21.2.4), nothing installed but `pycparser`:

```
$ python3 -m pip install pycparser
$ export PYTHONPATH=src
$ python3 -m pathfuzz.cli extract drivers/sensor_rm/sensor_msg.h          -> message sensor_config ...
$ python3 -m pathfuzz.cli campaign --dry-run --target targets/sensor_rm.json -> dry run: nothing was built, pushed or sent
$ python3 -m pathfuzz.cli report runs/cov_20261127-084359Z/results.json --html r.html -> wrote r.html
$ python3 -m pathfuzz.cli timeline acceptance/sensor_rm/timeline/lanes.json -> Lane B: 2999 on time · 1 late · 0 failed
$ python3 -m pathfuzz.cli accept --target targets/sensor_rm.json --from-run runs/cov_20261127-084359Z --out /tmp/acc
REJECT  (budget 5 missed deadlines / message, from target.json; QEMU TCG, emulated)
$ python3 -m pip install --upgrade pip && python3 -m pip install -e . && pathfuzz --help
usage: pathfuzz [-h] {extract,campaign,report,accept,timeline,secpol} ...
$ make test                     -> Ran 270 tests, OK (skipped=1)
$ ./build/check_quickstart.sh   -> QUICKSTART OK
```

The lines after `->` are the last or first line of each command's output, not
the whole output. In this environment `pip install -e .` also returned 0 with
the stock pip 21.2.4 before the upgrade; the review that asked for the upgrade
line saw it fail on its machine, so the line stays.

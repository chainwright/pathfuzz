# Spike result, 11.11.2026: **GO**

The 16.11 go/no-go loop (`docs/spike_go_no_go.md`) passed on 11.11, five days
early, in two independent runs. One header-derived, malformed-but-well-formed
devctl message faults the planted driver every time; a 16-byte standalone `.c`
reproducer built with `qcc` replays it on a fresh driver instance; the clean twin
gives 0 findings on the same 21 messages; and a healthy 1 kHz client loses 51–66 requests
(54–69 missed 1 ms deadlines) per message.

Evidence: `runs/spike_20261111-145020Z/` and `runs/spike_20261111-145317Z/`
(`results.json`, `spike.log`, `repro_1.c`). The second run was started from a
stopped VM by `make spike` and stopped the VM at the end.

## Criteria (both runs identical)

| Criterion (docs/spike_go_no_go.md) | Result |
|---|---|
| `qcc` builds the planted driver and both clients for `gcc_ntox86_64` | yes: driver (twin + planted, each with/without ASan), `pf_send`, `rt_client`, `repro_1` |
| The driver runs in QEMU and answers a well-formed message | yes: both seed messages (`sensor_config`, `sensor_read`) -> `ok` on twin and planted |
| One malformed message gives a crash or a hang | yes: 5 of 21 messages crash the planted driver (SIGSEGV, exit status 139) |
| Reproducible by a standalone one-message client on a fresh instance | yes: `repro_1` (16 bytes) crash 3/3; the original message crashed 3/3 in stability replays |
| Clean twin: 0 findings | yes: 0/21, 0 harness errors; `repro_1` against the twin -> `ok` 3/3 |
| rt-client timing impact recorded | yes, table below |
| Whole loop from a written script, no manual steps | yes: `make spike` (boot -> extract -> build -> campaign -> minimise -> reproducer -> cost -> verdict -> stop) |
| (not required) coverage retrieval | not attempted today |

## The finding

- Format `struct sensor_config` (80 bytes), devctl `DCMD_SENSOR_CONFIG` = `0x80500551`.
  Both the layout and the command code come from the header: `qcc -E` output ->
  `extractor` (field roles) -> `layout` (offsets) -> the expanded `__DIOT` macro
  evaluated with the computed `sizeof`. A `_Static_assert` file compiled with
  `qcc` confirms every offset, size and code matches the compiler.
- The extractor labels `nbytes` as **length** governing `data[64]`. The generator
  changes only that field of a valid seed, starting at `64 + 1`.
- Crashing values (planted build): `nbytes = 0x41, 0x80, 0x10000, 0x7fffffff,
  0xffffffff`. Not crashing: `0x40` (fits), `0`, `1`, and every
  reserved/offset/count/size change (those paths keep their checks in both builds).
- Minimised by truncation (verdict-preserving binary search, each step on a fresh
  driver): 80 -> **16 bytes** `43530100 00000000 41000000 00000000`
  (type, version, dcmd, nbytes=65, zero; no data at all). Below 16 bytes the
  driver rejects the message (the fixed part is checked in both builds), which is
  why 15 does not reproduce.
- Attribution: in the planted build `cfg_data[64]` sits at `.bss+0x20a0`,
  directly followed by the driver's `iofunc_attr_t attr` (`0x20e0`), per
  `nm -n`. One byte past the end corrupts that attribute structure and its next
  use faults. The clean twin rejects the same message with `EINVAL`.

## Real-time cost (1 kHz client, driver under a restart supervisor)

3 s per run, message sent at t = 1.0 s, 3 runs each, per run. Deadline 1 ms
counted from the moment each request is issued (see "Timing caveat").

| Run | failed requests | missed deadlines | max blocked | outage after first failure | driver exits |
|---|---|---|---|---|---|
| baseline, twin, no message | 0 / 0 / 0 · 0 / 0 / 0 | 14 / 7 / 1 · 4 / 0 / 0 | 16.0 / 4.3 / 2.0 · 2.3 / 1.0 / 0.9 ms | — | none |
| baseline, planted, no message | 0 ×6 | 0 / 4 / 2 · 1 / 1 / 0 | ≤ 2.3 ms | — | none |
| twin + reproducer | 0 ×6 | 2 / 2 / 1 · 0 / 0 / 0 | ≤ 1.8 ms | — | none |
| **planted + reproducer** | **51 / 57 / 57 · 66 / 55 / 59** | **54 / 69 / 58 · 67 / 56 / 60** | **45.1 / 38.4 / 43.8 · 45.0 / 37.5 / 44.3 ms** | 18.5 / 18.8 / 13.5 · 19.3 / 18.3 / 13.0 ms | 1 × SIGSEGV (139) each |

(`·` separates the two spike runs.) Reading: the request in flight when the
driver dies is blocked for about 38–45 ms (process teardown in the guest), then
the client gets `ENOENT` for about 13–19 ms until the supervisor's new instance
re-attaches the path. **One 16-byte message costs the client 54–69 missed 1 ms
deadlines**, against 0–14 in the baselines.

### Timing caveat (QEMU/TCG on Apple silicon)

The guest is x86_64 under TCG (no hardware acceleration). Its timer wakes the
client late on ~87–93 % of ticks (`late_wakeups` in `results.json`), so wake-up
jitter is reported separately and not charged to the target; a miss is a failed
request or a request whose own service time exceeds 1 ms. Baseline misses (0–14
per 3000) and the one 16 ms baseline block are emulator noise. Absolute
millisecond values will differ on hardware or KVM; the contrast between planted
and twin is the result, not the absolute numbers.

## Exact commands

```sh
# one-time: image (mkqnximage in the qnx-build container) -> ../qemu-target/vm-x86_64
make image                     # = build/make_image.sh, ~16 s
# the spike, from a stopped VM to a verdict (126 s wall time on the M4):
make spike                     # = build/spike.sh: qemu_run.sh start/wait -> python3 -m pathfuzz.spike -> stop
# pieces
build/qemu_run.sh start|wait|stop|status         # QEMU headless, ssh on 127.0.0.1:10022
build/guest.sh run '<cmd>' / put <files> <dir>   # ssh/scp to the guest
build/build_in_container.sh make -C drivers      # qcc build -> build/out/gcc_ntox86_64/
build/extract_header.sh drivers/sensor_rm/sensor_msg.h build/out/extract \
    config=DCMD_SENSOR_CONFIG read=DCMD_SENSOR_READ
make test                                        # 25 host unit tests, no SDK
```

QEMU command (from `build/qemu_run.sh`):
`qemu-system-x86_64 -accel tcg,thread=multi -cpu max -smp 2 -m 3200M -drive file=output/disk-qemu.vmdk,if=ide -kernel output/ifs.bin -netdev user,id=net0,hostfwd=tcp:127.0.0.1:10022-:22 -device virtio-net-pci,netdev=net0 -object rng-random,... -device virtio-rng-pci,... -display none -serial file:output/serial.log -daemonize`

mkqnximage: `--type=qemu --arch=x86_64 --ssh-ident=<key>.pub --noprompt --cpu=2 --hostname=pathfuzz --sanitizers=yes --build`

## Versions

| Item | Value |
|---|---|
| Host | Mac mini M4, macOS (Darwin 25.2.0 arm64), 16 GB |
| QEMU | 11.1.3 (Homebrew) |
| QNX SDP | 8.0 (`~/qnx800`), guest `QNX pathfuzz 8.0.0 2026/06/05-16:26:03EDT x86pc x86_64` |
| Compiler | `qcc` -> GCC 12.2.0, `gcc_ntox86_64` (also `gcc_ntoaarch64le` available) |
| Build env | colima 0.10.3 (vz, 2 CPU / 3 GiB), container `qnx-build` (ubuntu 20.04 amd64, emulated) |
| Python | 3.9 (host), pycparser |

## Timings

| Step | Time |
|---|---|
| header extract + qcc layout check | 0.6 s |
| qcc build of 7 binaries + push | 2.0–2.4 s |
| seed control + ASan probe | 23.5 s (20 s of it are the two ASan probe timeouts) |
| campaign, 21 messages × 2 builds, fresh driver each | 31 s (~0.7 s per message) |
| finding -> stability -> minimise -> `.c` -> build -> 6 replays | 12.6–12.9 s |
| real-time cost, 12 runs × 3 s | 41 s |
| **whole spike** | **111 s; `make spike` from a stopped VM: 126 s** |

Image build and boot to ssh are QNX tooling steps and are not timed
separately here.

## Problems found and how they were handled

1. **aarch64 + hvf is not available yet.** mkqnximage for `--arch=aarch64le`
   stops at `Host file 'startup-qemu-virt' not available`: the QEMU virt BSP
   package is not installed. Fell back to x86_64 under TCG as the plan allows.
   Installing that BSP needs the QNX Software Center (owner's signed-in session).
   TCG speed was not a bottleneck: ~0.7 s per message including a fresh driver.
2. **sshd did not start** (`/usr/libexec/sshd-auth does not exist`): the SDP's
   OpenSSH needs `sshd-auth`, which this mkqnximage version doesn't pack. Fixed
   with a local IFS snippet (`build/make_image.sh`).
3. **The ASan build cannot be used as an oracle yet (open item).** The QNX ASan
   runtime needs ≥ 3 GB guest RAM and ASLR off (`on -ad`). With both, a trivial
   ASan program works and reports a global overflow correctly, but **every ASan
   build of the resource manager, the clean twin included, faults on the first
   message it receives** (even the path lookup), with a nested ASan report. Not
   caused by the interceptors (`replace_intrin=0`, `replace_str=0`), stack or
   globals instrumentation (`--param asan-stack=0` / `asan-globals=0`). The spike
   therefore uses the criterion's other branch (abnormal exit) on non-sanitizer
   builds; the ASan probe is kept in the spike and recorded each run. Next: try
   on aarch64, try `-cpu` without the newest x86 features, read the SDP's ASan
   notes; ASLR-off also has to be part of any ASan run.
   **Investigated 11.11 (`docs/ASAN_OPEN_ITEM.md`):** with `handle_segv=0` the
   instrumented twin dies with a plain `Memory fault` (status 139) at the
   receive-loop entry, before any client message — a genuine SIGSEGV, not an
   ASan false alarm; ASan's reporter then nests, so no backtrace is obtainable.
   The same runtime reports a trivial global overflow correctly. Conclusion:
   ASan cannot be the oracle in this setup; the crash oracle is the abnormal
   exit on non-sanitizer builds, and no sanitizer report is claimed.
4. **Transient compiler faults in the emulated container.** `cc1` (and once
   `mkifs`) died with SIGSEGV under amd64 user-mode emulation; a rerun succeeds.
   `build/build_in_container.sh` retries up to 3 times and logs every retry to
   `build/out/container_retries.log` (none in the two recorded runs).
   `colima --vz-rosetta` is the next thing to try if it gets frequent.
5. **libasan is not packed into the image** even with `--sanitizers=yes`; the
   spike pushes `libasan.so.8` to `/data/pf/lib`.
6. **Pre-existing repo bug:** `.gitignore` had `drivers/**/sensor_rm`, which
   ignored the driver's whole source directory, so `sensor_rm.c` /
   `sensor_msg.h` were never committed on day 0. Fixed; they are in this commit.

## What this does and does not show

- Shows: the end-to-end path works on QNX 8.0 from a Mac: header-derived message
  formats -> one-field mutations -> execution verdict on a fresh driver ->
  minimised one-message `.c` reproducer -> real-time cost, with a clean-twin
  negative control at 0.
- Does not show: anything about third-party drivers (not run yet), the other 9
  planted cases (only case #1 is written), io_write/io_read paths (devctl only),
  coverage, or the harden step. The planted defect is ours; the number of interest
  for judges is still a finding in someone else's code (PLAN §5, 22–25.11).

## Verdict

**GO.** Continue with PLAN §5 from 16–19.11 (public repo, the other planted
cases, io_* builders), keeping the ASan oracle as an open item and the aarch64
BSP as an owner step in QSC.

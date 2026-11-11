# Build plan (target side: qcc / CMake)

The host side is pure Python (`src/pathfuzz/`, no build). The target side — the
planted driver, the per-finding reproducers, and the 1 kHz cost-meter client —
builds with the QNX toolchain. This is the plan; it is gated on the SDK install.

## Toolchain

- QNX SDP 8.0, GCC 12.2, via `qcc`. Source `~/qnx800/qnxsdp-env.sh` first.
- Primary target: `-Vgcc_ntox86_64` (QEMU x86_64, TCG on the M4).
- Secondary: `-Vgcc_ntoaarch64le` (try native speed under `-accel hvf` if QNX
  boots there; see PLAN 13.11).
- Sanitizers on 8.0: `-fsanitize=address` (and `-fsanitize=undefined` where
  supported) for the crash oracle.
- Coverage (if the spike probe passes): `--coverage` / `-ftest-coverage` and
  `__gcov_dump` via a private devctl.

## Layout

```
drivers/
  sensor_rm/
    sensor_rm.c        planted-bug resource manager (defects behind -D PLANT_n)
    sensor_msg.h       its message structs (the extractor reads the -E of this)
    Makefile           qcc recipe (QNX recursive-make style)
  common/
    rt_client.c        1 kHz healthy client used by the cost meter
build/
  CMakeLists.txt       optional CMake front-end (see below)
  toolchain-qnx.cmake  CMake toolchain file pointing at qcc
```

## Option 1 — QNX recursive Makefiles (primary)

QNX ships a recursive `make` system (`qtargets.mk`, `common.mk`,
`<variant>/Makefile`). A driver's `common.mk` sets `NAME`, `USEFILE`, and the
install directory; the per-variant dir selects `gcc_ntox86_64`. This is the path
of least resistance because the codelab and course drivers already use it, so
building the third-party targets reuses their own build files unchanged.

Top-level `make` targets we expose from the repo root `Makefile`:

- `make test`         — host unit tests (works today, no SDK).
- `make drivers`      — `qcc` build of `drivers/` (needs the SDK).
- `make image`        — `mkqnximage` assembles a QEMU image with the drivers.
- `make spike`        — runs the 16.11 go/no-go script (needs SDK + QEMU).

The SDK-dependent targets fail early with a clear message when
`~/qnx800/qnxsdp-env.sh` is absent, so a fresh checkout still runs `make test`.

## Option 2 — CMake front-end (secondary, for judges who prefer it)

A thin CMake layer with a QNX toolchain file:

```cmake
# build/toolchain-qnx.cmake  (sketch)
set(CMAKE_SYSTEM_NAME QNX)
set(arch gcc_ntox86_64)
set(CMAKE_C_COMPILER qcc)
set(CMAKE_C_COMPILER_TARGET ${arch})
set(CMAKE_C_FLAGS_INIT "-V${arch} -Wall -Wextra")
# sanitizers added per build type
```

Invoked as `cmake -DCMAKE_TOOLCHAIN_FILE=build/toolchain-qnx.cmake`. Kept as a
convenience; the Makefile path is authoritative because it matches how the
third-party targets build.

## Build gate

Everything above needs `qcc`. Until the SDK is installed, these targets are
documented and stubbed, not run. The host extractor, the report renderer and the
unit tests have no such dependency and are the day-0 deliverable.

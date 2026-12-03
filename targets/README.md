# Targets

A target file tells Pathfuzz what to test. One file, one driver. Every key
that is read is used, with one exception: `budget.period_us` is recorded only,
and the client runs at 1 kHz. A key the tool does not know is reported as a
warning.

```sh
pathfuzz campaign --dry-run --target targets/<name>.json   # what a live run would use; contacts nothing
pathfuzz campaign --target targets/<name>.json             # live: needs the SDK container and a guest
pathfuzz accept   --target targets/<name>.json             # live: campaign + prices + pack + verdict
```

## What is here

| file | driver | who wrote it |
|---|---|---|
| `sensor_rm.json`, `logbuf_rm.json`, `ring_rm.json` | our three demo drivers, one planted defect each | us (planted) |
| `*_twin.json` | the same drivers without the defect | us (clean twin) |
| `devnow.json` | `devnow`, a small read-only example resource manager from an individual's public repository (`github.com/xtang2010/articles` @ `b99748e`, BSD-2-Clause, © 2020 its author), built unmodified; started through `launch` | third party, BSD-2-Clause |
| `sensor_bin.json` | a stripped, uninstrumented build of our planted `sensor_rm`, given to the tool as a binary only: no header, no coverage | us (planted), run blind |

## Your own driver, from source

1. Copy `sensor_rm.json`. Set `name`, `header`, `device_path`, `seeds`. The
   file can live in your own tree: a relative path in it is looked up beside
   the target file first, then in the Pathfuzz folder. The `build` line runs
   in the SDK container, in the Pathfuzz folder.
2. `dcmd_macros` maps a short name to each `devctl` macro of your header.
3. Write `seeds.json`: one valid message per format, field by field (see
   `drivers/sensor_rm/seeds.json`). Flag one as `"probe": true`; it is the
   request the hang check, the watchdog and the 1 kHz bystander send.
4. `build` is the shell line that builds your binaries in the SDK container.
   `driver_instrumented` is the build with `-fsanitize-coverage=trace-pc`
   linked with `drivers/common/cov_rt.o`; `confirm_buggy` is the plain build.
5. Run the dry run, then the campaign. A live command always needs
   `--target`; `campaign --run` without one refuses to start. A setup error
   (a missing file, a build or guest command that failed) is one line and
   exit 2; `PF_TRACEBACK=1` shows the traceback.

The header is read as delivered. It may include system headers; the tool
preprocesses it with `qcc -E` and keeps only the structs defined in the header
itself. No edit of the header is needed. `include_dirs` adds `-I` directories.

Supported in a message struct: fixed-width and plain C integers, typedef
chains, enums, pointers, arrays, nested structs, unions (each arm is laid out
and mutated), anonymous members, arrays of structs (as opaque bytes). Not
supported: bit-fields and flexible array members. A format that contains one
is skipped with a line that names the field; the others still run. Every
computed size, offset and `devctl` code is then compiled as a `_Static_assert`
with `qcc`, so a wrong layout stops the run instead of producing wrong bytes.

Field roles come from the field name (`nbytes`, `offset`, `count`...). When a
length has another name, say so:

```json
"roles": {"can_set_filter.extent": "length"}
```

`pathfuzz extract <header>` lists the integer fields it could not label.

Your driver is started as `./<binary> <device_path>`. If it takes its path
another way, give the start command in `launch` (below).

The guest is QNX 8.0 on x86_64 QEMU with no peripherals. A driver that needs
its controller to start (CAN, SPI, a camera) needs a loopback or simulation
mode for these runs; the tool does not stub hardware. Replace the copied
`contracts` and `secpol` blocks with your own.

The fix proof needs a way to rebuild your driver with the generated header:
`guard.build` (with `{guard_h}`) and `guard.binary`. Without it you still get
findings, reproducers and prices, and no guard.

## A driver you only have the binary of

```json
{
  "name": "amp0",
  "origin": "third-party",
  "device_path": "/dev/amp0",
  "seeds": "vendor/amp0.seeds.json",
  "instrument": false,
  "launch": "./amp_drv -v",
  "push": ["vendor/amp_drv"],
  "read_only": true,
  "private_findings": false
}
```

- `launch` is the command that starts it on the guest, in the harness
  directory. `{device_path}` is substituted if you write it.
- `push` lists the host files copied to the guest.
- `instrument: false`: there is no coverage feedback. The loop mutates the
  seeds and their sequences blindly. Expect less depth than on an
  instrumented build; the report says which mode ran.
- Without a `header`, seeds are op sequences in the wire form of
  `src/pathfuzz/sequence.py` (`"ops": ["W 0 0 0100", "R 0 8 0"]`), and the
  probe is one `devctl`, read or write. With a header (only the public
  `devctl` codes, for instance) seeds are field values as above.
- `read_only: true`: no `io_write` is generated, and a seed that writes is
  refused.
- There is no clean twin and no guard. Lane B of the timeline is left out,
  because a driver that attaches one fixed path cannot run twice.
- `private_findings: false` keeps the reproducers in the pack. A supplier
  ticket and `pathfuzz regress` on the supplier's next build both need them.
- Set `private_findings: true` when the pack itself will be published and the
  code is not yours. The pack then carries counts only, and the full pack
  (reproducers, findings, prices) is written beside it as `<pack>.owner/`,
  named in `VERDICT.txt`. That owner bundle is what you send to the owner and
  what `regress --pack` takes; on the counts-only pack `regress` stops with
  one line and exit 2. The bundle never contains the driver binary.

What this does not give you: the binary-only path has been run by us on
`devnow.json` (built from public source, not instrumented, started through
`launch`) and on `sensor_bin.json` (our own planted driver, stripped, no
header). A closed binary from a supplier has not been tried.

## All keys

| key | meaning |
|---|---|
| `name` | label in reports; must match the run when a pack is rebuilt offline |
| `origin`, `licence`, `upstream` | provenance shown in reports (`planted`, `clean twin`, `own`, `third-party`) |
| `header`, `include_dirs`, `dcmd_macros`, `roles` | the message header and how to read it |
| `device_path` | where the driver attaches; passed to every guest tool and to the reproducers |
| `seeds` | valid messages (`values`) or op sequences (`ops`); one is the `probe` |
| `build` | build line, run in the SDK container |
| `instrument`, `driver_instrumented`, `confirm_buggy`, `confirm_twin` | the binaries of a source target |
| `launch`, `push`, `process_names` | start command, files to copy, extra process names to clear |
| `read_only` | generate no `io_write` |
| `guard` | `{build, binary}` for the fix proof |
| `contracts` | what the messages promise and the header cannot express: `window` (offset + length against a limit), `max` (one field against a limit), `reserved` (a field that must be 0), `equals` (a field that must have one value). `regress` and `accept` probe each one on the build under test and refuse a build that does not enforce it, naming the contract; the guard generator uses `window` and `max`. A `window` or `max` may add `limit_name`, the name a refusal prints after the number. The guard uses it as C only in two forms: a macro `#define`d in the target's header (`RING_CAPACITY`), tied to `limit` by a `_Static_assert`, or `sizeof` of a field of the same message (`sizeof data[]`, `sizeof data`, `sizeof(data)`), compared with that field's size when the guard is generated. Any other text is a label: the guard uses the number |
| `bystander_b` | binary for lane B (default: the clean twin) |
| `watchdog` | `{period_ms, deadline_ms, max_miss}` of the harness supervisor; absent = a plain restart loop |
| `budget` | `{period_us, max_missed_per_message}`; the default of `accept`, which `--budget N` overrides. `period_us` is recorded only: the client runs at 1 kHz |
| `private_findings` | counts only in the pack; the full pack goes to `<pack>.owner/` |
| `secpol` | facts for `pathfuzz secpol` |

## Targets we did not write

A third-party source is never copied into this repository. Its target file
names the upstream URL, the commit and the file hash; `build/fetch_third_party.sh`
fetches that commit into `build/out/third_party/`, checks the hashes and the
licence text, and the target's `build` line compiles it unchanged.

Findings in code we did not write are reported to its owner first. Public
text states counts only, which is what `private_findings` enforces.

QNX services shipped in the SDP are not targets here. We have not run any.

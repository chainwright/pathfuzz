# Security-policy confinement of the demo driver: evidence, 26 Nov 2026

Target: QNX 8.0.0 x86_64 (`QNX pfsecpol 8.0.0 2026/06/05-16:26:03EDT x86pc x86_64`), image built with the SDP's `mkqnximage --secpol=secure --policy=...`, run under QEMU (TCG) on an Apple-silicon Mac. Times in the logs are UTC (26 Nov evening US Central = 27 Nov UTC).

Scripts: `build/make_secpol_image.sh`, `build/secpol_check.sh`, `build/secpol/` (policy, guest script, how-to).

## What was shown by execution

First full run: `06_check_run_host.log` (verdicts) and `06_check_run_guest.log` (every guest command with its output); latest: `09_*`. All processes involved run as uid 0; only the policy type differs.

| Check | Observed |
|---|---|
| (a) policy loaded and enforcing | `/proc/boot/secpol.bin` 6832 bytes, `secpol -Q` → `policy id:85b4c8a1 (immutable)`, no `secpolgenerate`, `on -T pf_undefined_t` → `Undefined type`, exit 1 |
| (b) driver typed and attached | `pidin %_` shows `sensor_rm_noasan` as `pf_driver_t`; `/dev/pf_sensor` present |
| (c) allowed client | `on -T pf_client_t pf_send ...` → `"result":"ok"` |
| (d) other type refused | `on -T pf_other_t pf_send ...` → `open_failed`, errno 1 (EPERM) |
| (d2) root login shell refused | same command from `user_root_t` (uid 0) → `open_failed`, errno 1 |
| (e) driver type confined | second instance as `pf_driver_t` on `/dev/pf_sensor_b` → `resmgr_attach: Permission denied`; path absent (client open → errno 2, ENOENT); first instance keeps serving |
| (f1) control for (d) | same binary, uid, arguments as `pf_client_t` → ok |
| (f2) control for (e) | same binary as `pf_driver_b_t` (its `allow_attach` names that path) attaches `/dev/pf_sensor_b`; probe → ok |

| (g) reproducer from another type | planted build `sensor_rm_p1_noasan` as `pf_driver_t`; the recorded reproducer message of the "driver exits" finding sent from `pf_other_t` → `open_failed`, errno 1; the driver still answers `pf_client_t` |
| (h) the limit, shown | the same message from `pf_client_t` (allowed) is delivered: `server_gone`, and the next probe finds no driver (errno 2). The policy narrows who can send; it does not repair the handler |

Checks (g) and (h) were added after the first eight and are in the latest run only:
`09_rerun_with_reproducer_host.log` / `09_rerun_with_reproducer_guest.log` (27 Nov 04:33 UTC, a
fresh boot of the same secure image, all ten checks PASS). Logs `06`–`08` predate them.

Absolute host paths in the host logs were shortened to `<repo>` and `<workdir>` after the
runs; nothing else in the logs was edited.

Two more things back the attribution to the policy:

- `07_same_check_on_develop_image_*.log`: the identical script against the generation image (`--secpol=develop`, where `secpolgenerate` grants and records). There (d), (d2), (e), (f1), (f2) and (a) FAIL: the other type gets `ok`, and `pf_driver_t` attaches the second path. So the script can fail, and the refusals appear only when the policy is enforced.
- `08_repeat_and_policy_identity.log`: a second run on the same boot (same verdicts), and `cksum` of `/proc/boot/secpol.bin` in the guest equal to the host-compiled `base_generated.secpol + pathfuzz.secpol` (2619087352, 6832 bytes).

## Files

- `01_build_gen.log` — a generation-image build (`make_secpol_image.sh gen`). The image the policy was actually collected from was built a few minutes later with the same command to get a fresh data partition; that output was not kept.
- `02_boot_gen_serial.log` — serial log of a generation-image boot (one repeated line collapsed to a count).
- `03_generation_run_host.log`, `03_generation_run_guest.log` — `secpol_check.sh gen` and `collect_policy.sh` on the generation image.
- `04_build_secure.log` — build of the enforcing image.
- `05_boot_secure_serial.log` — its serial log, complete.
- `06_check_run_host.log`, `06_check_run_guest.log` — the check, including `uname -a`, `secpol -f reference` for each type and `pidin` with types.
- `07_*`, `08_*` — see above.

## What this does and does not establish

- It narrows who can reach the driver and where the driver can register. It does not repair any defect in the driver's message handlers: a process of an allowed type can still send whatever it likes to `/dev/pf_sensor`.
- Only the non-instrumented twin build (`sensor_rm_noasan`) was run under the policy. The sanitizer and coverage builds were not tried; they would probably need more abilities.
- (e) demonstrates one restriction (path registration). Individual abilities the driver type lacks were not probed one by one.
- The root login type is the launcher: it can start processes of `pf_client_t`. The test shows that type labels are enforced, not that a root shell on this development image is locked out of the driver by every route.
- The base policy is whatever `secpolgenerate` saw during one boot plus this test. Services or code paths not exercised then (other users, `rootish`, qconn sessions, USB, shutdown) are not covered and may be refused on the secure image. No review of the generated base for least privilege was done.
- The collected raw policy also contains `user_root_t` connecting to the driver channels: an earlier version of the guest script looked at the device path from the login shell. `collect_policy.sh` drops all `pf_*` references from the base, and (d2) confirms the shipped policy has no such rule.
- One image, one boot per phase, emulator only (QEMU TCG, 2 CPUs). No hardware, no aarch64, no timing claims.
- No stock service was tested; the image was only booted with its normal services.

## Environment notes (met while building; both handled in `make_secpol_image.sh`)

- `mkqnximage` orders start-up snippets by file name and needs `~` to sort after digits. With the container's `en_US.UTF-8` locale the main start-up script ran before the policy step; first boot showed `on: Unable to open policy file /proc/boot/secpol.bin` for every service and no ssh. Building with `LC_ALL=C` fixes the order. (That first serial log was overwritten by the next boot; the line is quoted from the session.)
- One build produced an empty `output/build/startup.sh` while `mkqnximage` still exited 0, and later builds did not regenerate it (boot: `Unable to start "/proc/boot/startup.sh" (8)`). The script now cleans `output/` in its own VM dir before each build and verifies the generated files.
- `sed: couldn't open temporary file output/build/sed...: Permission denied` appears in every build on this bind mount (the in-place edit of the dhcpcd hook files). The same leftovers exist in the non-secpol VM dir; networking works regardless.

# Policy fragment from target.json: evidence, 27 Nov 2026 (UTC)

Target: QNX 8.0.0 x86_64 under QEMU (TCG, 2 CPUs) on an Apple-silicon Mac. The
runs were made on the evening of 26 Nov US Central, which is 27 Nov UTC; the
folder carries the UTC date. Scripts: `build/make_secpol_image.sh`,
`build/secpol_check.sh`, `src/pathfuzz/secpol.py`.

## 1. The fragment is generated

`pathfuzz secpol --target targets/sensor_rm.json` writes the four `pf_*` types
and their rules from the `secpol` block of the target file.
`make_secpol_image.sh secure` calls it; there is no hand-written fragment in
the build any more. The iteration-3 file is kept as a test fixture
(`tests/fixtures/pathfuzz_w3_handwritten.secpol`).

- Same facts, same policy. Fed the iteration-3 facts, the generator's output and the
  iteration-3 hand-written fragment compile, on the same base, to the same binary:
  `cksum` 2619087352, 6832 bytes, `cmp` identical (`03_policy_identity.log`;
  `tests/test_secpol.py` compares the statements on every test run).
- The facts changed this week. The harness clients now send through a child
  process (`docs/SILENT_DRIVER_2026-11-27.md`). With the iteration-3 policy the new
  `pf_send` stopped at `fork: Operation not permitted` and 7 of the 10 checks
  failed (`00_week3_policy_new_client_host.log`). The generation image was rebuilt, the new binaries were run under
  their types, and `secpolgenerate` recorded `fork` for `pf_client_t`
  (`01c_generator_output.secpol`). That one ability was added to
  `client_abilities` in `targets/sensor_rm.json`. Nothing else changed.
- The image built from the generated fragment passes all ten checks
  (`02_check_generated_host.log`, transcript in `02_check_generated_guest.log`).
  Policy id `8058a8b7 (immutable)`; `cksum` of `/proc/boot/secpol.bin` in the
  guest equals the host-compiled file (2915557646, 6848 bytes).

`pathfuzz_generated.secpol` is the fragment as built into that image.

## 2. Timing

None is published here. The policy image is checked for what it blocks (ten
checks, decided by execution, section 1). Following the organisers' 27 Nov
2026 forum answer, we publish no timing comparison between QNX images.

What this evidence does not cover:

- No watchdog ran under the policy, so there is no recovery check for a
  driver that stops serving or goes silent on the enforcing image. The
  supervisor would need its own type and rules.
- Only the non-instrumented `sensor_rm` builds ran under the policy.
- One boot per image, emulator only.

## Files

- `00_week3_policy_new_client_host.log`: the iteration-3 policy meeting the new client.
- `01_build_gen.log`, `01b_generation_run_guest.log`, `01c_generator_output.secpol`:
  the generation image, the run that exercised the new binaries on it, and the
  generator's raw output.
- `02_build_secure.log`, `02_check_generated_host.log`, `02_check_generated_guest.log`,
  `pathfuzz_generated.secpol`: the enforcing image and its ten checks.
- `03_policy_identity.log`: checksums.

Host paths in the logs were shortened to `<repo>` and `<workdir>`. The base policy
(`build/secpol/base_generated.secpol`) is the iteration-3 file, unchanged; it was not
reviewed for least privilege.

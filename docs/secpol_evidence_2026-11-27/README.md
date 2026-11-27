# Policy fragment from target.json, and the bystander under the policy: evidence, 27 Nov 2026 (UTC)

Target: QNX 8.0.0 x86_64 under QEMU (TCG, 2 CPUs) on an Apple-silicon Mac. The
runs were made on the evening of 26 Nov US Central, which is 27 Nov UTC; the
folder carries the UTC date. Scripts: `build/make_secpol_image.sh`,
`build/secpol_check.sh`, `build/secpol_cost.sh`, `src/pathfuzz/secpol.py`.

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

## 2. The bystander on three images

`build/secpol_cost.sh` runs the same steps on each image: a fresh driver under
a restart-on-exit shell loop, the 1 kHz client for 3 s, one message at 1.0 s.
On the two policy images the driver runs as `pf_driver_t` and the client and
the sender as `pf_client_t`; on the standard image the same commands run
without types. No watchdog is used here, so the images differ only in the
policy. 10 runs per cell, median (range).

Missed 1 ms deadlines in a 3 s run:

| message | no policy (standard image) | policy recorded, not enforced (`--secpol=develop`) | policy enforced (`--secpol=secure`) |
|---|---:|---:|---:|
| no message | 7 (3–15) | 6.5 (2–11) | 6.5 (3–13) |
| valid `sensor_config` message | 5.5 (2–10) | 6 (2–11) | 6.5 (1–10) |
| recorded "driver exits" message, planted build | 20 (16–26) | 21.5 (17–28) | 25 (18–28) |

Mean latency of an answered request, µs:

| message | no policy | recorded | enforced |
|---|---:|---:|---:|
| no message | 196.5 (183–206) | 213 (192–218) | 200.5 (190–208) |
| valid message | 190 (175–201) | 196.5 (187–205) | 190 (161–200) |
| "driver exits" message | 184 (175–198) | 192 (175–210) | 190 (173–204) |

| | no policy | recorded | enforced |
|---|---:|---:|---:|
| outage after the "driver exits" message, ms | 15.969 (12.932–19.268) | 17.298 (12.73–18.886) | 18.748 (16.239–23.172) |

What this shows: with no message and with a valid message the three medians lie
within one missed deadline of each other, and the ranges overlap almost
completely. Enforcing the policy made no difference to the allowed client that
this setup can resolve. The budget used elsewhere in the repository (5 missed
deadlines over the quiet baseline) holds on the enforcing image for the valid
message: its median is at the baseline.

What it does not show:

- The quiet baseline in these runs (median 6.5 to 7) is higher than in the
  acceptance packs (2 to 5.5). The steps differ (shell loop instead of the
  watchdog, the path is looked at through `ls` first) and the session differs.
  Compare the columns with each other, not with the packs.
- The "driver exits" row is not like for like. On the enforcing image the
  system core dumper was still running after the script's attempt to stop it
  (we take the policy to be the reason; not examined), and it was stopped on
  the other two (`info.dumper` in each record). The 4 to 5 extra
  missed deadlines in that cell may come from that, from the policy, or from
  noise; this run does not separate them.
- The policy image and the standard image are two different `mkqnximage`
  builds with different host names and service sets, not one image with a
  switch.
- No watchdog ran under the policy, so there is no recovery measurement for a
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
- `04_budget_<image>.json`: the statistics per image; `04_budget_<image>.raw.log`: every
  run's result line as the guest printed it.

Host paths in the logs were shortened to `<repo>` and `<workdir>`. The base policy
(`build/secpol/base_generated.secpol`) is the iteration-3 file, unchanged; it was not
reviewed for least privilege.

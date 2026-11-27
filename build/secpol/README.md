# Security policy for the Pathfuzz demo driver

Files

- The fragment with the four `pf_*` types is not a file here. `pathfuzz secpol --target targets/sensor_rm.json` writes it from the `secpol` block of the target file, and `make_secpol_image.sh secure` calls that (output: `build/out/secpol/pathfuzz_generated.secpol`; a recorded copy is in `docs/secpol_evidence_2026-11-27/`). The iteration-3 hand-written version is kept as `tests/fixtures/pathfuzz_w3_handwritten.secpol` for the equality test.
- `base_generated.secpol` — rules for the stock services of the mkqnximage image (slogger2, devb, io-sock, sshd, the root ssh login ...). Machine-made, do not edit: it is `generated_raw.secpol` with every `pf_*` statement removed by `collect_policy.sh`.
- `generated_raw.secpol` — verbatim output of `/dev/secpolgenerate/policy` on the generation image, kept for comparison.
- `collect_policy.sh` — fetches the generator output from the booted generation image and writes the two files above.
- `guest_check.sh` — the guest half of `build/secpol_check.sh`.
- `guest_cost.sh` — the guest half of `build/secpol_cost.sh` (bystander measurement, with or without types).

How the base was produced (26 Nov 2026, QNX SDP 8.0, x86_64, QEMU TCG)

    export PF_TARGET_DIR=<dir with keys/ and the VM dirs>
    export PF_VM_DIR=$PF_TARGET_DIR/vm-x86_64-secpol PF_SSH_PORT=10023
    build/make_secpol_image.sh gen        # mkqnximage --secpol=develop
    build/qemu_run.sh start && build/qemu_run.sh wait
    build/secpol_check.sh gen             # start driver, send probe, start control twin
    build/secpol/collect_policy.sh        # -> generated_raw.secpol, base_generated.secpol
    build/qemu_run.sh stop

Then the enforcing image and the test

    build/make_secpol_image.sh secure     # mkqnximage --secpol=secure --policy=base+fragment
    build/qemu_run.sh start && build/qemu_run.sh wait
    build/secpol_check.sh                 # PASS/FAIL per check, non-zero exit on any FAIL
    build/secpol_cost.sh typed secure     # bystander numbers on this image, 10 runs per row
    build/qemu_run.sh stop

Notes on the policy

- Every `pf_*` process in the test runs as uid 0. What it may do is decided by its type alone.
- `pf_driver_t`: `allow_attach` for `/dev/pf_sensor` only; abilities `pathspace`, `public_channel`, `prot_exec`, `map_fixed`; nothing for non-root ids; no channel connections of its own.
- The ability lists live in `targets/sensor_rm.json` (`secpol`). They are what `secpolgenerate` recorded for the binaries. Since iteration 4 the clients send through a child process, so `pf_client_t` also has `fork`.
- `pf_client_t` may connect to the driver channels. `pf_other_t` is the same type without that rule.
- `pf_driver_b_t` exists only as a control: same abilities, different `allow_attach` path.
- The root ssh login type (`user_root_t`) is the launcher in this test image: it may `on -T` into the four types (`settypeid` plus the `gain_priv` the compiler asks for) but has no connect rule to the driver itself. On a product image the launcher would be the start-up type, and no interactive login would hold that right.
- Recorded results and limits: `docs/secpol_evidence_2026-11-26/README.md` (iteration 3, hand-written fragment) and `docs/secpol_evidence_2026-11-27/README.md` (generated fragment, bystander numbers).

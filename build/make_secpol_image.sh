#!/bin/sh
# Build the QNX 8.0 x86_64 QEMU image that confines the Pathfuzz demo driver
# with a security policy (secpol). Separate VM dir, so the normal image made by
# build/make_image.sh is left alone.
#
#   build/make_secpol_image.sh gen      phase 1: policy-generation image
#                                       (mkqnximage --secpol=develop; secpolgenerate
#                                       records what the booted system uses)
#   build/make_secpol_image.sh secure   phase 2: enforcing image
#                                       (mkqnximage --secpol=secure --policy=<combined>)
#
#   -> $PF_TARGET_DIR/vm-x86_64-secpol/output/{ifs.bin,disk-qemu.vmdk}
#   (PF_TARGET_DIR defaults to qemu-target/ next to the repo, as in make_image.sh.)
#
# The policy that phase 2 compiles is the concatenation of
#   build/secpol/base_generated.secpol   what secpolgenerate recorded on the
#                                        phase-1 image (see build/secpol/README.md
#                                        for how it was produced), and
#   build/out/secpol/pathfuzz_generated.secpol
#                                        the Pathfuzz fragment, generated here
#                                        from the 'secpol' block of target.json
#                                        (PF_SECPOL_TARGET, default
#                                        targets/sensor_rm.json) by `pathfuzz secpol`.
# mkqnximage takes one --policy file, so the two are joined into
# build/out/secpol/policy_combined.secpol first (and test-compiled with
# secpolcompile so a syntax error stops here, not at boot).
#
# Boot either phase with:
#   PF_VM_DIR=$PF_TARGET_DIR/vm-x86_64-secpol PF_SSH_PORT=10023 build/qemu_run.sh start
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
TGT=${PF_TARGET_DIR:-$(cd "$HERE/.." && pwd)/qemu-target}
VM=${PF_SECPOL_VM_DIR:-$TGT/vm-x86_64-secpol}
OUT=$HERE/out/secpol
PHASE=${1:-}

mkdir -p "$TGT/keys" "$VM/local/snippets" "$OUT"
[ -f "$TGT/keys/id_ed25519" ] || ssh-keygen -q -t ed25519 -N '' -C pathfuzz-qemu -f "$TGT/keys/id_ed25519"

# Same addition as make_image.sh: the SDP 8.0 sshd needs sshd-auth.
SNIP=$VM/local/snippets/ifs_files.custom
grep -q sshd-auth "$SNIP" 2>/dev/null || printf '\n# pathfuzz: sshd in SDP 8.0 needs sshd-auth at its default path\n/usr/libexec/sshd-auth=usr/libexec/sshd-auth\n' >> "$SNIP"

# Run an SDK command in the container, retrying the transient emulator faults
# (same reason as build/build_in_container.sh, but in an arbitrary directory).
#
# LC_ALL=C is required, not cosmetic: mkqnximage orders its start-up snippets by
# file name (ifs_start.50.*, ifs_start.60.opt_secpol, ifs_start.~30.builtin, ...)
# and relies on '~' sorting after digits. Under the container's en_US.UTF-8
# collation '~' is ignored, so startup.sh ran BEFORE secpolgenerate/secpolpush
# and every `on -T` failed with "Unable to open policy file" (seen 26.11).
sdk() {
  dir=$1; shift
  n=1
  while :; do
    if docker exec -w "$dir" qnx-build bash -lc "export LC_ALL=C; . ~/qnx800/qnxsdp-env.sh >/dev/null && $*"; then return 0; fi
    rc=$?
    [ $n -ge 3 ] && return $rc
    echo "make_secpol_image: attempt $n failed (rc=$rc), retrying: $*" >&2
    n=$((n+1))
  done
}

COMMON="--type=qemu --arch=x86_64 --ssh-ident=$TGT/keys/id_ed25519.pub --noprompt --cpu=2 --hostname=pfsecpol"

# mkqnximage exits 0 even when one of its emulated helper tools died half-way:
# on 26.11 a build left an EMPTY output/build/startup.sh, later builds did not
# regenerate it, and the image booted to "Unable to start /proc/boot/startup.sh".
# So every build starts from a clean output/ (only inside this VM dir; local/
# with the options, host keys and snippets is kept), the generated inputs are
# checked, and the build is repeated (up to 3 times) if any of them is empty.
build_checked() { # build_checked <extra generated files...> -- <mkqnximage options>
  need="startup.sh post_startup.sh mount_fs.sh start_net.sh ifs.build system.build data.build passwd"
  while [ "$1" != "--" ]; do need="$need $1"; shift; done; shift
  case "$VM" in */vm-x86_64-secpol*) ;; *) echo "refusing to clean unexpected VM dir $VM"; exit 1 ;; esac
  if [ -f "$VM/output/qemu.pid" ] && kill -0 "$(cat "$VM/output/qemu.pid")" 2>/dev/null; then
    echo "the secpol guest is running; stop it first (PF_VM_DIR=$VM build/qemu_run.sh stop)"; exit 1
  fi
  n=1
  while :; do
    rm -rf "$VM/output"
    sdk "$VM" "mkqnximage $COMMON $* --build" | tail -5
    bad=""
    for f in $need; do [ -s "$VM/output/build/$f" ] || bad="$bad $f"; done
    [ -s "$VM/output/ifs.bin" ] || bad="$bad ifs.bin"
    [ -z "$bad" ] && return 0
    echo "make_secpol_image: build $n left empty/missing files:$bad" >&2
    [ $n -ge 3 ] && return 1
    n=$((n+1))
  done
}

case "$PHASE" in
gen)
  build_checked secpolgen_start.sh saved-state -- --secpol=develop --policy=none
  ;;
secure)
  BASE=$HERE/secpol/base_generated.secpol
  FRAG=$OUT/pathfuzz_generated.secpol
  PYTHONPATH="$HERE/../src" python3 -m pathfuzz.cli secpol \
    --target "${PF_SECPOL_TARGET:-$HERE/../targets/sensor_rm.json}" -o "$FRAG"
  [ -f "$BASE" ] || { echo "missing $BASE (run phase gen, boot it, then build/secpol_check.sh gen and build/secpol/collect_policy.sh)"; exit 1; }
  COMB=$OUT/policy_combined.secpol
  { echo "# GENERATED by build/make_secpol_image.sh: base_generated.secpol + pathfuzz_generated.secpol"
    cat "$BASE"; echo; cat "$FRAG"; } > "$COMB.new"
  # keep the old file (and its mtime) when nothing changed
  if cmp -s "$COMB.new" "$COMB" 2>/dev/null; then rm -f "$COMB.new"; else mv "$COMB.new" "$COMB"; fi
  sdk "$OUT" "secpolcompile -o policy_combined.bin policy_combined.secpol"
  build_checked secpol.bin -- --secpol=secure --policy=$COMB
  cmp "$OUT/policy_combined.bin" "$VM/output/build/secpol.bin" \
    || { echo "image policy differs from the test-compiled policy"; exit 1; }
  ;;
*) echo "usage: $0 gen|secure"; exit 2 ;;
esac
ls -la "$VM/output/ifs.bin" "$VM/output/disk-qemu.vmdk"

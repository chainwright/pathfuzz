#!/bin/sh
# Assemble the QNX 8.0 x86_64 QEMU image with mkqnximage (inside qnx-build).
#
#   build/make_image.sh            -> $PF_TARGET_DIR/vm-x86_64/output/{ifs.bin,disk-qemu*}
#   (PF_TARGET_DIR defaults to qemu-target/ inside the repo.)
#
# Notes (11.11):
# - aarch64le is not possible with the current SDP install: mkqnximage needs
#   `startup-qemu-virt`, which ships in the QEMU virt BSP package (not installed).
# - The SDP 8.0 sshd needs /usr/libexec/sshd-auth, which this mkqnximage version
#   does not pack; we add it through local/snippets/ifs_files.custom (absolute
#   path, otherwise it lands in /proc/boot).
# - --sanitizers=yes does not put libasan into the image; the spike pushes it.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
TGT=${PF_TARGET_DIR:-$(cd "$HERE/.." && pwd)/qemu-target}
VM=$TGT/vm-x86_64
mkdir -p "$TGT/keys" "$VM/local/snippets"
[ -f "$TGT/keys/id_ed25519" ] || ssh-keygen -q -t ed25519 -N '' -C pathfuzz-qemu -f "$TGT/keys/id_ed25519"
SNIP=$VM/local/snippets/ifs_files.custom
grep -q sshd-auth "$SNIP" 2>/dev/null || printf '\n# pathfuzz: sshd in SDP 8.0 needs sshd-auth at its default path\n/usr/libexec/sshd-auth=usr/libexec/sshd-auth\n' >> "$SNIP"
docker exec -w "$VM" qnx-build bash -lc ". ~/qnx800/qnxsdp-env.sh >/dev/null && \
  mkqnximage --type=qemu --arch=x86_64 --ssh-ident=$TGT/keys/id_ed25519.pub \
             --noprompt --cpu=2 --hostname=pathfuzz --sanitizers=yes --build" | tail -3
ls -la "$VM/output/ifs.bin" "$VM/output/disk-qemu.vmdk"

#!/usr/bin/env bash
# "Flash" for QEMU: install the freshly built root filesystem, boot settings and kernel into the slot.
set -eo pipefail
. "$(dirname "$0")/env.sh"
for f in "$ROOTFS" "$QEMUBOOT" "$KERNEL"; do
    [ -e "$f" ] || { echo "flash: missing build output $f" >&2; exit 1; }
done
mkdir -p "$SLOT_DIR"
cp -L "$ROOTFS" "$SLOT_ROOTFS.tmp" && mv "$SLOT_ROOTFS.tmp" "$SLOT_ROOTFS"
cp -L "$QEMUBOOT" "$SLOT_QB"
cp -L "$KERNEL" "$SLOT_KERNEL"
echo "flash: $ROOTFS -> $SLOT_DIR (root filesystem, boot settings, kernel)"

#!/usr/bin/env bash
# "Flash" for QEMU: copy the freshly built root filesystem, and the boot settings runqemu needs, into the slot.
set -eo pipefail
. "$(dirname "$0")/env.sh"
[ -e "$ROOTFS" ] || { echo "flash: no built image at $ROOTFS" >&2; exit 1; }
[ -e "$QEMUBOOT" ] || { echo "flash: no boot settings at $QEMUBOOT" >&2; exit 1; }
mkdir -p "$SLOTS"
cp -L "$ROOTFS" "$SLOT_ROOTFS.tmp" && mv "$SLOT_ROOTFS.tmp" "$SLOT_ROOTFS"
cp -L "$QEMUBOOT" "$SLOT_QB"
echo "flash: $ROOTFS -> $SLOT_ROOTFS"

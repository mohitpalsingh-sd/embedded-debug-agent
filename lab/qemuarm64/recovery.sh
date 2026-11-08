#!/usr/bin/env bash
# Restore the known-good image into the slot.
set -eo pipefail
. "$(dirname "$0")/env.sh"
[ -e "$GOLDEN_ROOTFS" ] || { echo "recovery: no golden image yet; run ./capture.sh golden first" >&2; exit 1; }
cp "$GOLDEN_ROOTFS" "$SLOT_ROOTFS"
cp "$GOLDEN_QB" "$SLOT_QB"
echo "recovery: golden image restored to $SLOT_ROOTFS"

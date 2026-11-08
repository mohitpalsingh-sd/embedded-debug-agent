#!/usr/bin/env bash
# Restore the known-good image into the slot.
set -eo pipefail
. "$(dirname "$0")/env.sh"
[ -e "$SLOTS/golden.ext4" ] || { echo "recovery: no golden image yet; run ./capture.sh golden first" >&2; exit 1; }
cp "$SLOTS/golden.ext4" "$SLOTS/current.ext4"
cp "$SLOTS/golden.qemuboot.conf" "$SLOTS/current.qemuboot.conf"
echo "recovery: golden image restored to $SLOTS/current.ext4"

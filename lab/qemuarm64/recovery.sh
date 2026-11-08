#!/usr/bin/env bash
# Restore the known-good slot.
set -eo pipefail
. "$(dirname "$0")/env.sh"
[ -d "$GOLDEN_DIR" ] || { echo "recovery: no golden slot yet; run ./capture.sh golden first" >&2; exit 1; }
rm -rf "$SLOT_DIR"
cp -r "$GOLDEN_DIR" "$SLOT_DIR"
echo "recovery: golden slot restored to $SLOT_DIR"

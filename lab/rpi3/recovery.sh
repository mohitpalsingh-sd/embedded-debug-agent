#!/usr/bin/env bash
# Write the known-good image to an SD card. Run by a person.   ./recovery.sh /dev/sdX
set -eo pipefail
. "$(dirname "$0")/env.sh"
DEV="${1:-}"
[ -n "$DEV" ] || { echo "usage: $0 /dev/sdX" >&2; exit 2; }
[ -e "$GOLDEN_WIC" ] || { echo "recovery: no golden image yet; flash the golden branch once with ./flash.sh" >&2; exit 1; }
check_card "$DEV" || exit 2
write_card "$GOLDEN_WIC" "$GOLDEN_BMAP" "$DEV"

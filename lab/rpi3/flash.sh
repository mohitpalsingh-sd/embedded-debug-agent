#!/usr/bin/env bash
# Write the freshly built image to an SD card. Run by a person, never by the agent: it needs the card's device
# name, a typed confirmation and sudo.   ./flash.sh /dev/sdX
# When the layer is on the golden branch, the image is also kept as the known-good image for recovery.sh.
set -eo pipefail
. "$(dirname "$0")/env.sh"
DEV="${1:-}"
[ -n "$DEV" ] || { echo "usage: $0 /dev/sdX   (the SD card in a USB reader; find it with: lsblk -d -o NAME,SIZE,RM,TRAN,MODEL)" >&2; exit 2; }
check_card "$DEV" || exit 2
for f in "$WIC" "$WIC_BMAP"; do [ -e "$f" ] || { echo "flash: missing build output $f" >&2; exit 1; }; done
if [ "$(git -C "$LAYER" rev-parse --abbrev-ref HEAD 2>/dev/null)" = golden ]; then
    mkdir -p "$SLOTS"
    cp -L "$WIC" "$GOLDEN_WIC" && cp -L "$WIC_BMAP" "$GOLDEN_BMAP"
    echo "flash: golden image kept as $GOLDEN_WIC"
fi
write_card "$WIC" "$WIC_BMAP" "$DEV"

#!/usr/bin/env bash
# Build, flash and boot one branch of the lab layer, saving its console log under logs/real/.
#   ./capture.sh golden               healthy baseline; also saves the golden slot image for recovery
#   ./capture.sh missing-modem-conf   branch fault/missing-modem-conf
set -eo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
. "$HERE/env.sh"
NAME="${1:?usage: capture.sh golden|<fault-name>}"
if [ "$NAME" = golden ]; then BRANCH=golden; else BRANCH="fault/$NAME"; fi
git -C "$LAYER" checkout -q "$BRANCH"
"$HERE/build.sh"
"$HERE/flash.sh"
if [ "$NAME" = golden ]; then
    cp "$SLOT_ROOTFS" "$GOLDEN_ROOTFS"
    cp "$SLOT_QB" "$GOLDEN_QB"
fi
"$HERE/boot-and-capture.sh" "$LOGS/real/$NAME.log"

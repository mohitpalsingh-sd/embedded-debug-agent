#!/usr/bin/env bash
# Build one branch of the lab layer for the Pi, write the card, and record the boot into logs/real-pi/<name>.log.
#   ./capture.sh golden /dev/sdX
#   ./capture.sh missing-modem-conf /dev/sdX      (branch fault/missing-modem-conf)
# The card has to move from the reader to the Pi in the middle, so this waits for you.
set -eo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
. "$HERE/env.sh"
NAME="${1:?usage: capture.sh golden|<fault-name> /dev/sdX}"
DEV="${2:?usage: capture.sh golden|<fault-name> /dev/sdX}"
if [ "$NAME" = golden ]; then BRANCH=golden; else BRANCH="fault/$NAME"; fi
git -C "$LAYER" checkout -q "$BRANCH"
"$HERE/build.sh"
"$HERE/flash.sh" "$DEV"
printf 'Put the card in the Pi (power off), then press Enter here and power the Pi on: ' >&2
read -r _
"$HERE/boot-and-capture.sh" "$LOGS/real-pi/$NAME.log"

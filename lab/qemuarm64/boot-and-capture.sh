#!/usr/bin/env bash
# Boot the image in the slot, record the serial console for a fixed time, then stop QEMU. Prints the log path.
# The slot image is never modified (runqemu "snapshot"). The default 210 s covers systemd's 90 s device timeout.
#   ./boot-and-capture.sh [LOGFILE] [SECONDS]
set -eo pipefail
. "$(dirname "$0")/env.sh"
LOG="${1:-$LOGS/boot-$(date +%Y%m%dT%H%M%S).log}"
SECS="${2:-${CAPTURE_SECONDS:-210}}"
[ -e "$SLOTS/current.ext4" ] || { echo "boot: nothing in the slot; run ./flash.sh first" >&2; exit 1; }
mkdir -p "$(dirname "$LOG")"
yocto_env
setsid runqemu "$MACHINE_NAME" "$SLOTS/current.ext4" nographic slirp snapshot </dev/null >"$LOG" 2>&1 &
QPID=$!
sleep "$SECS"
kill -TERM -- "-$QPID" 2>/dev/null || true
sleep 3
kill -KILL -- "-$QPID" 2>/dev/null || true
echo "$LOG"

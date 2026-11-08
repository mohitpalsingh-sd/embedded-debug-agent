#!/usr/bin/env bash
# Boot the slot, record the serial console for a fixed time, then stop QEMU. Prints the log path.
# The slot is never modified (runqemu "snapshot"). The default 210 s covers systemd's 90 s device timeout.
# If runqemu itself reports an error, stop at once and fail, instead of waiting out the window.
#   ./boot-and-capture.sh [LOGFILE] [SECONDS]
set -eo pipefail
. "$(dirname "$0")/env.sh"
LOG="${1:-$LOGS/boot-$(date +%Y%m%dT%H%M%S).log}"
SECS="${2:-${CAPTURE_SECONDS:-210}}"
for f in "$SLOT_ROOTFS" "$SLOT_QB" "$SLOT_KERNEL"; do
    [ -e "$f" ] || { echo "boot: slot incomplete ($f missing); run ./flash.sh first" >&2; exit 1; }
done
mkdir -p "$(dirname "$LOG")"
yocto_env
# Start QEMU in its own process group, so stop() ends it and everything it started. Done with Python's
# os.setsid() because the setsid command exists on Linux but not on macOS.
python3 -c 'import os, sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])' \
    "${RUNQEMU:-runqemu}" "$SLOT_QB" "$SLOT_ROOTFS" nographic slirp snapshot </dev/null >"$LOG" 2>&1 &
QPID=$!
stop() { kill -TERM -- "-$QPID" 2>/dev/null || true; sleep 3; kill -KILL -- "-$QPID" 2>/dev/null || true; }
waited=0
while [ "$waited" -lt "$SECS" ]; do
    sleep 5
    waited=$((waited + 5))
    if grep -q "runqemu - ERROR" "$LOG"; then
        stop
        echo "boot: runqemu failed:" >&2
        grep "runqemu - ERROR" "$LOG" >&2
        exit 1
    fi
done
stop
echo "$LOG"

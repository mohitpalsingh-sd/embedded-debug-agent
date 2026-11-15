#!/usr/bin/env bash
# Record the Pi's serial console for a fixed time while you power it on. Prints the log path last.
#   ./boot-and-capture.sh [LOGFILE] [SECONDS]      (default 180 s; nothing else may have the port open)
set -eo pipefail
. "$(dirname "$0")/env.sh"
LOG="${1:-$LOGS/real-pi/boot-$(date +%Y%m%dT%H%M%S).log}"
SECS="${2:-${CAPTURE_SECONDS:-180}}"
[ -c "$TTY" ] || { echo "boot: no serial port at $TTY (is the USB-TTL cable plugged in?)" >&2; exit 1; }
mkdir -p "$(dirname "$LOG")"
stty -F "$TTY" "$BAUD" raw -echo
echo ">>> recording $TTY for $SECS s into $LOG: power the Pi on now" >&2
{ timeout "$SECS" cat "$TTY" || true; } | tee "$LOG"
echo "$LOG"

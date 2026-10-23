#!/bin/sh
# tier: T1 (read-only). Dumps memory pressure and systemd failure state. Changes nothing.
echo "== meminfo"; cat /proc/meminfo 2>/dev/null | head -8
echo "== vmstat"; cat /proc/vmstat 2>/dev/null | grep -E '^(pgmajfault|oom_kill) '
echo "== failed units"; systemctl --failed --no-pager --no-legend 2>/dev/null || echo "(no systemd)"
echo "== last boot banner"; dmesg 2>/dev/null | grep -m1 'Linux version'
echo "== os-release"; cat /etc/os-release 2>/dev/null | grep -E '^(PRETTY_NAME|VERSION_ID|BUILD_ID)='

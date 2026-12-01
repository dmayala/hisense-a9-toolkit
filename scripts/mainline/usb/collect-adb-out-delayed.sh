#!/system/bin/sh
# Start before the transfer; all diagnostic input remains read-only.
# Staging directory must also contain collect-adb-out-queue.sh and
# collect-adb-stall.sh. The single output file is intentionally never replaced.
trap '' HUP
umask 077
delay=${1:-45}
case "$delay" in ''|*[!0-9]*) exit 2 ;; esac
[ "$#" -le 2 ] && [ "$delay" -le 180 ] || exit 2
registers=0
case "${2:-}" in '' ) ;; --registers) registers=1 ;; *) exit 2 ;; esac
HERE=${0%/*}
log=${USB_DIAG_ROOT:-}/data/local/tmp/adb-out-queue-delayed.txt
[ -r "$HERE/collect-adb-out-queue.sh" ] &&
    [ -r "$HERE/collect-adb-stall.sh" ] || exit 2
[ ! -e "$log" ] && [ ! -L "$log" ] || exit 2
set -C
exec > "$log" 2>/dev/null || exit 2
set +C
printf 'delayed_capture_version=2\ndelay_seconds=%s\n' "$delay"
# Quick local accounting baseline before the delay; timestamps show its ordering
# relative to the push. This baseline does not read registers or open endpoints.
sh "$HERE/collect-adb-out-queue.sh" --events-only 2>/dev/null
baseline_rc=$?
printf 'event_baseline_rc=%s\n' "$baseline_rc"
sleep "$delay" || exit 2
if [ "$registers" = 1 ]; then
    sh "$HERE/collect-adb-out-queue.sh" --registers 2>/dev/null
else
    sh "$HERE/collect-adb-out-queue.sh" 2>/dev/null
fi
rc=$?
printf 'delayed_capture_rc=%s\ndelayed_capture_complete=1\n' "$rc"
exit "$rc"

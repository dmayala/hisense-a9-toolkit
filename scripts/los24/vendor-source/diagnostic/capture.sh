#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Private per-boot evidence. No reboot interception, security changes or keys.
umask 077
base=/data/vendor/rc1m-boot-diagnostic
printf 'RC1M_DIAG_SCRIPT_ENTER\n' >/dev/kmsg 2>/dev/null
/system/bin/mkdir -p "$base" || exit 1
if [ "${1-}" = --probe ]; then
    printf 'RC1M_DIAG_PROBE_STARTED\n' >"$base/probe.txt" || exit 1
    /system/bin/cat /proc/self/attr/current >>"$base/probe.txt" 2>&1
    printf 'RC1M_DIAG_PROBE_PERSISTED\n' >/dev/kmsg 2>/dev/null
    /system/bin/sync
    exit 0
fi
# The ramdisk logger labels its active boot only. Retained older boot dirs may
# still be unlabeled. Fix only its root-owned 0700 history, without reading logs,
# deleting evidence, following symlinks, or touching /metadata. Bound the work.
logroot=/kdebuginfo/mainline
if [ ! -L "$logroot" ] && [ "$(/system/bin/stat -c %u:%a "$logroot" 2>/dev/null)" = 0:700 ]; then
    labeled=0
    for old in "$logroot"/boot-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]; do
        [ "$labeled" -lt 64 ] || break
        [ ! -L "$old" ] && [ -d "$old" ] || continue
        [ "$(/system/bin/stat -c %u:%a "$old" 2>/dev/null)" = 0:700 ] || continue
        /system/bin/chcon -hR u:object_r:vendor_data_file:s0 "$old" 2>/dev/null || :
        labeled=$((labeled+1))
    done
fi
boot=$(/system/bin/cat /proc/sys/kernel/random/boot_id) || exit 1
case "$boot" in ''|*[!0-9a-f-]*) exit 1;; esac
run="$base/$boot"
/system/bin/mkdir -p "$run" || exit 1
exec >>"$run/capture-status.txt" 2>&1
printf 'capture starting\n'
# Per-boot bounds: logcat four 8 MiB files, kmsg at most 64 MiB.
/system/bin/logcat -b all -v threadtime -f "$run/logcat.txt" -r 8192 -n 3 2>"$run/logcat.stderr" &
lp=$!
(ulimit -f 65536; exec /system/bin/cat /dev/kmsg) >>"$run/kmsg.txt" 2>"$run/kmsg.stderr" &
kp=$!
finish() {
    [ -n "$lp" ] && kill "$lp" 2>/dev/null
    [ -n "$kp" ] && kill "$kp" 2>/dev/null
    /system/bin/sync
}
trap finish EXIT
trap 'exit 0' TERM INT
last=
# Twenty minutes bounded capture, then leave persistent evidence for recovery.
i=0
while [ "$i" -lt 600 ]; do
    now=
    for key in sys.powerctl sys.boot_completed apexd.status ro.crypto.state init.svc.zygote init.svc.surfaceflinger init.svc.servicemanager init.svc.hwservicemanager init.svc.vold init.svc.apexd init.svc.logd; do
        value=$(/system/bin/getprop "$key")
        now="$now $key=$value"
    done
    if [ "$now" != "$last" ]; then printf '%s %s\n' "$(/system/bin/cat /proc/uptime)" "$now";last=$now;fi
    if [ -n "$lp" ] && ! kill -0 "$lp" 2>/dev/null; then wait "$lp"; printf 'logcat exited rc=%s\n' "$?";lp=;fi
    if [ -n "$kp" ] && ! kill -0 "$kp" 2>/dev/null; then wait "$kp"; printf 'kmsg exited rc=%s\n' "$?";kp=;fi
    /system/bin/sync
    /system/bin/sleep 2
    i=$((i+1))
done
printf 'capture time limit reached\n'

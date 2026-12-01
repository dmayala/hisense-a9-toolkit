#!/system/bin/sh
# Detached, bounded unplugged POC. Root reads telemetry; ordinary shell reads
# Android services and renews the existing deadman lease. No charging writes.
set -eu
umask 077
role=$1
dir=$2
deadline=$3
arm=${6:-0}
case "$arm" in 0|1) ;; *) exit 2;; esac
if [ "$arm" = 1 ]; then unplug_window=${5:-21000}; else unplug_window=${5:-600}; fi
clock=/data/local/tmp/a9-drain-clock
case "$dir" in /data/local/tmp/a9-drain-*) ;; *) exit 2;; esac
case "$deadline" in ''|*[!0-9]*) exit 2;; esac
[ "$deadline" -le 21600 ] || exit 2
case "$unplug_window" in ''|0*|*[!0-9]*) exit 2;; esac
[ "$unplug_window" -le 21600 ] || exit 2
up() { read -r value rest < /proc/uptime; echo "${value%%.*}"; }
live() { [ "$(up)" -lt "$deadline" ] && [ ! -e "$dir/stop" ]; }
number() {
    value=$(cat "$1" 2>/dev/null) || value=-1
    case "$value" in -[0-9]*|[0-9]*) ;;
        *) value=-1;; esac
    printf '%s\n' "$value"
}
startup=1
reason=framework_slot
startup_failure() {
    # Fixed tokens only; the host may safely include these in the verdict.
    [ "$startup" = 0 ] || { printf '%s\n' "$reason" > "$dir/$role-failed"; chmod 0644 "$dir/$role-failed"; }
}
trap startup_failure EXIT

if [ "$role" = framework ]; then
    # This domain can run app_process; the native root diagnostic domain cannot.
    [ "$(getprop ro.boot.slot_suffix)" = _b ] || exit 1
    reason=framework_lease_path
    stay=${4:-}
    case "$stay" in /dev/a9-row29-hold/stay|/data/local/tmp/a9-stay) ;; *) exit 1;; esac
    reason=framework_lease_touch
    touch "$stay"
    reason=framework_ready
    echo 1 > "$dir/framework-ready"
    startup=0
    last=-1; last_heartbeat=-1
    while live; do
        heartbeat=$(cat "$dir/heartbeat" 2>/dev/null) || heartbeat=-1
        if [ "$heartbeat" != -1 ] && [ "$heartbeat" != "$last_heartbeat" ]; then
            live || break
            touch "$stay"
            last_heartbeat=$heartbeat
        fi
        seq=$(cat "$dir/request" 2>/dev/null) || seq=-1
        if [ "$seq" != -1 ] && [ "$seq" != "$last" ]; then
            wifi=0; screen=0
            if [ "$seq" = 0 ]; then
                # Android may wake on USB removal after host screen preparation.
                # Use its normal sleep request, then confirm it before baseline.
                timeout 5 input keyevent KEYCODE_SLEEP >/dev/null 2>&1 || :
                screen_end=$(( $(up) + 15 ))
                while [ "$(up)" -lt "$screen_end" ]; do
                    timeout 5 dumpsys power 2>/dev/null | grep -Eq 'mWakefulness=(Asleep|Dozing)' && break
                    sleep 1
                done
            fi
            timeout 10 cmd wifi status 2>/dev/null | grep -Eiq '^wi-?fi is connected([[:space:]]|$)' && wifi=1
            timeout 10 dumpsys power 2>/dev/null | grep -Eq 'mWakefulness=(Asleep|Dozing)' && screen=1
            printf 'seq %s\nwifi %s\nscreen_off %s\n' "$seq" "$wifi" "$screen" > "$dir/framework.tmp"
            mv "$dir/framework.tmp" "$dir/framework"
            # Requests arrive on BOOTTIME alarms every three minutes. The
            # original 600s freshness bound still stops a hung/finished logger.
            live || break
            touch "$stay"
            last=$seq
        fi
        sleep 1
    done
    exit 0
fi

reason=root_identity
[ "$role" = root ] && [ "$(id -u)" = 0 ] || exit 2
exec > "$dir/samples.log" 2>/dev/null
# Numeric-only log is readable by the owning shell for adb pull on replug.
chmod 0644 "$dir/samples.log"
measure=/sys/class/power_supply/battery/drain_measure
owned=0
finish_logger() {
    startup_failure
    if [ "$owned" = 1 ]; then
        echo 0 > "$measure" || echo failure 8
    fi
    if [ -e "$dir/suspend-owned" ]; then
        drain_suspend_restore || echo failure 10
    fi
    echo done > "$dir/status"
    touch "$dir/stop"
}
trap finish_logger EXIT
reason=root_deadline
[ "$(cat /sys/module/a9_boot_deadline/parameters/boot_completed)" = 1 ] || exit 1
reason=root_alarm
"$clock" --alarm-check || exit 1
reason=root_usb
usb=/sys/class/power_supply/a9-usb/present
[ -r "$usb" ] || usb=/sys/class/power_supply/usb/present
[ "$(cat "$usb")" = 1 ] || exit 1
reason=root_suspend_contract
suspend_state=$dir/suspend-owned
. "$dir/suspend.sh"
heartbeat() {
    up > "$dir/heartbeat"
    chmod 0644 "$dir/heartbeat"
}
floor_ok() {
    value=$(number /sys/class/power_supply/battery/drain_capacity)
    [ "$value" -gt 35 ]
}
idle_until_replug() {
    echo awaiting_replug > "$dir/status"
    while live; do
        [ "$(cat "$usb")" != 1 ] || return 0
        floor_ok || { echo failure 6; return 1; }
        heartbeat
        next=$(( $(up) + 60 ))
        [ "$next" -lt "$deadline" ] || next=$deadline
        "$clock" --wait-until "$next"
    done
}
stop_measure() {
    [ "$owned" = 1 ] || return 0
    echo 0 > "$measure" || { echo failure 8; return 1; }
    owned=0
}
# The driver harvests actual FIFO/partial QG samples through suspend. Arming
# this relative integral does not suspend USB input or change charging.
reason=root_measure_arm
[ -w "$measure" ] || { echo failure 7; exit 1; }
reason=root_ready
echo running > "$dir/status"
echo 1 > "$dir/armed"
startup=0
wait_end=$(( $(up) + unplug_window ))
while [ "$(cat "$usb")" != 0 ]; do
    if ! live || [ "$(up)" -ge "$wait_end" ]; then
        if [ "$arm" = 1 ]; then echo not_run 1; exit 0; fi
        echo failure 1; exit 1
    fi
    if [ "$arm" = 1 ]; then
        floor_ok || { echo failure 6; exit 1; }
        heartbeat
        next=$(( $(up) + 30 ))
        [ "$next" -lt "$deadline" ] || next=$deadline
    else next=$(( $(up) + 2 )); fi
    "$clock" --wait-until "$next"
done

# The gauge's existing 70-minute bound covers measurement, not the human's
# configurable unplug wait. Start its relative integral only after USB leaves.
if [ "$arm" = 1 ] && [ "$(( $(up) + 3691 ))" -ge "$deadline" ]; then
    echo not_run 2
    idle_until_replug
    exit 0
fi
echo 1 > "$measure" || { echo failure 7; exit 1; }
owned=1
started=$(up)
finish=$((started + 3601))
[ "$((finish + 30))" -lt "$deadline" ] || { echo failure 2; exit 1; }
seq=0
while live; do
    [ "$(cat "$usb")" = 0 ] || { echo failure 3; exit 1; }
    echo "$seq" > "$dir/request"
    # Root's umask is 077; the ordinary shell helper must read this numeric cue.
    chmod 0644 "$dir/request"
    ready=0; attempt=0; attempts=12
    [ "$seq" != 0 ] || attempts=30  # Initial normal screen-off confirmation.
    while [ "$attempt" -lt "$attempts" ]; do
        if grep -qx "seq $seq" "$dir/framework" 2>/dev/null; then ready=1; break; fi
        attempt=$((attempt + 1))
        sleep 2
    done
    [ "$ready" = 1 ] || { echo failure 4; exit 1; }
    if [ "$arm" = 1 ] && [ "$seq" = 0 ] && grep -qx 'wifi 0' "$dir/framework"; then
        stop_measure || exit 1
        drain_suspend_release || { echo failure 9; exit 1; }
        echo not_run 3
        idle_until_replug
        exit 0
    fi
    # Recheck after framework sampling so replug cannot contaminate an endpoint.
    [ "$(cat "$usb")" = 0 ] || { echo failure 3; exit 1; }
    if [ "$seq" = 0 ]; then
        grep -qx 'screen_off 1' "$dir/framework" || { echo failure 11; exit 1; }
        drain_suspend_release || { echo failure 9; exit 1; }
        started=$(up)
        finish=$((started + 3601))
        [ "$((finish + 30))" -lt "$deadline" ] || { echo failure 2; exit 1; }
    fi
    echo "sample $seq"
    "$clock"
    echo usb_present 0
    drain_lock_read || { echo failure 9; exit 1; }
    echo "test_awake_held $drain_lock_held"
    if cat /sys/class/power_supply/battery/drain_snapshot > "$dir/qg-snapshot"; then
        cat "$dir/qg-snapshot"
        echo counter_valid 1
        echo counter_qg 1
    else
        echo failure 7
        exit 1
    fi
    value=$(sed -n 's/^capacity //p' "$dir/qg-snapshot")
    [ "$value" -gt 35 ] || { echo failure 6; exit 1; }
    cat "$dir/framework"
    for field in success fail failed_freeze failed_prepare failed_suspend failed_suspend_late failed_suspend_noirq failed_resume failed_resume_early failed_resume_noirq; do
        printf 'suspend_%s %s\n' "$field" "$(number /sys/power/suspend_stats/$field)"
    done
    if head -c 262144 /sys/kernel/debug/wakeup_sources > "$dir/wakeup-$seq.txt" && [ -s "$dir/wakeup-$seq.txt" ]; then
        echo wakeup_sources 1
    else
        # Some images expose class entries but have no debugfs mount.
        fields=0
        for entry in /sys/class/wakeup/wakeup*; do
            [ -d "$entry" ] || continue
            for field in name active_count event_count wakeup_count total_time_ms prevent_suspend_time_ms; do
                if value=$(cat "$entry/$field" 2>/dev/null); then
                    printf '%s %s %s\n' "${entry##*/}" "$field" "$value"
                    fields=$((fields + 1))
                fi
            done
        done > "$dir/wakeup-$seq.txt"
        if [ "$fields" -gt 0 ]; then echo wakeup_sources 1; else echo wakeup_sources 0; fi
        echo "wakeup_fields $fields"
    fi
    chmod 0644 "$dir/wakeup-$seq.txt"
    echo sample_end
    if [ "$(up)" -ge "$finish" ]; then
        echo complete 1
        if [ "$arm" = 1 ]; then
            stop_measure || exit 1
            idle_until_replug
        fi
        exit 0
    fi
    next=$((started + (seq + 1) * 180))
    [ "$next" -le "$finish" ] || next=$finish
    "$clock" --wait-until "$next"
    seq=$((seq + 1))
done
echo failure 5
exit 1

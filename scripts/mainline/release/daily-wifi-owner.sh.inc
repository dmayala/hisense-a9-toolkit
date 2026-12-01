# Autonomous owner. Every generation uses the same verified confined RAM-only
# helpers. A failed generation is rearmed only after complete quiescence.
terminated() { setprop vendor.a9ml.wifi.session.stop 1; }
trap terminated HUP INT TERM
wait_controller() {
    daily_ctl=$1
    while :; do
        wait "$daily_ctl"; daily_rc=$?
        kill -0 "$daily_ctl" 2>/dev/null || return "$daily_rc"
    done
}
while [ "$(getprop vendor.a9ml.wifi.session.stop)" != 1 ]; do
    state recovering
    if /system/bin/sh "$SELF_CTL" daily-rearm > "$STATE/recovery.out" 2>&1; then
        state starting
        note 'daily prepare'
        /system/bin/sh "$SELF_CTL" prepare "$strace_sha" "$iw_sha" "$awk_sha" > "$STATE/prepare.out" 2>&1 &
        wait_controller "$!"
        daily_rc=$?
        if [ "$daily_rc" = 0 ] && [ "$(getprop vendor.a9ml.wifi.session.stop)" != 1 ]; then
            note 'daily automatic MPSS start and framework handoff'
            /system/bin/sh "$SELF_CTL" daily-serve "$identity" > "$STATE/run.out" 2>&1 &
            wait_controller "$!"
            daily_rc=$?
        fi
        note "daily radio operation ended rc=$daily_rc"
    else
        note 'daily cleanup pending; retaining RAM and waiting for quiescence'
    fi
    [ "$(getprop vendor.a9ml.wifi.session.stop)" != 1 ] || break
    state recovering
    sleep 10
done
# Do not change Android's persisted Wi-Fi preference during shutdown.
/system/bin/sh "$SELF_CTL" stop > "$STATE/stop.out" 2>&1 || :
state ended
note 'daily owner stopped'

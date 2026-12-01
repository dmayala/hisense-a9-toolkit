# Shared by the detached root logger and the attached restoration watchdog.
# Init owns the fixed test inhibitor; diagnostics get read access, not a
# generic wake-lock write or a forced /sys/power/state operation.
drain_lock_read() {
    drain_locks=$(cat /sys/power/wake_lock) || return 1
    drain_lock_held=0
    for drain_name in $drain_locks; do
        [ "$drain_name" != a9ml_test_awake ] || drain_lock_held=1
    done
}
drain_suspend_set() {
    if [ "$1" = 1 ]; then
        setprop vendor.a9ml.drain.suspend 0 || return 1
    fi
    setprop vendor.a9ml.drain.suspend "$1" || return 1
    for drain_attempt in 1 2 3 4 5; do
        drain_lock_read || return 1
        if [ "$(getprop vendor.a9ml.drain.suspend_ready)" = "$1" ] &&
           [ "$drain_lock_held" = "$((1-$1))" ]; then return 0; fi
        sleep 1
    done
    return 1
}
drain_suspend_release() {
    case "$suspend_state" in /data/local/tmp/a9-drain-*) ;; *) return 1;; esac
    drain_lock_read || return 1
    # Save ownership before requesting the change, including a failed release.
    printf '%s\n' "$drain_lock_held" > "$suspend_state" || return 1
    [ "$drain_lock_held" = 1 ] || return 0
    drain_suspend_set 1
}
drain_suspend_restore() {
    [ -e "$suspend_state" ] || return 0
    read -r drain_owned < "$suspend_state" || return 1
    case "$drain_owned" in
        0) return 0;;
        1) drain_suspend_set 0 || return 1;;
        *) return 1;;
    esac
    echo 0 > "$suspend_state"
}

    daily-serve)
        [ "$#" = 2 ] || die 'image identity pin required'
        case "$2" in ''|*[!0-9a-f]*) die 'invalid image identity pin';; esac
        [ "${#2}" = 64 ] || die 'invalid image identity pin length'
        [ "$(cat "$D/stage")" = prepared ] || die 'confined radio preparation required'
        record=$(process_record "$$") || die 'controller identity unavailable'
        set -- "$2" $record
        printf '%s %s\n' "$$" "$3" > "$D/run-owner"
        echo daily > "$D/daily-mode"
        printf '%s\n' "$1" > "$D/identity-reviewed.sha256"
        # There are no live-store snapshots in the daily path.
        echo skipped > "$D/stores-post-complete"
        trap 'run_exit $?' EXIT
        trap 'exit 1' HUP INT TERM
        /system/bin/sh "$SELF" --offline-proof || die 'offline confinement audit failed'
        # Preserve the proven bounded teardown allocation, independent of uptime.
        read -r daily_cost < "$D/audit-cost" || die 'audit calibration absent'
        case "$daily_cost" in ''|*[!0-9]*) die 'invalid audit calibration';; esac
        daily_cleanup=$((6 + 2 * daily_cost))
        [ "$daily_cleanup" -lt 34 ] || die 'cleanup calibration cannot be supported'
        echo "$daily_cleanup" > "$D/cleanup-budget-verified"
        for daily_monitor in guardian watchdog; do
            nohup /system/bin/sh "$SELF" "--$daily_monitor" </dev/null >"$D/$daily_monitor.log" 2>&1 &
            daily_pid=$!
            echo "$daily_pid" > "$D/$daily_monitor.pid"
            record=$(process_record "$daily_pid") || die 'monitor identity unavailable'
            set -- $record
            printf '%s %s\n' "$daily_pid" "$2" > "$D/$daily_monitor.owner"
        done
        daily_wait=0
        while [ ! -e "$D/watchdog-ready" ] || [ ! -e "$D/guardian-ready" ]; do
            [ "$daily_wait" -lt 10 ] || die 'fault monitor readiness failed'
            daily_wait=$((daily_wait+1)); sleep 1
        done
        daily_rc=0
        /system/bin/sh "$SELF" --start I_AUTHORIZE_ONE_MPSS_START &&
            /system/bin/sh "$SELF" --session-body || daily_rc=$?
        [ "$daily_rc" = 0 ] || echo controller-stage-failed >> "$D/fault"
        /system/bin/sh "$SELF" stop || daily_rc=1
        exit "$daily_rc"
        ;;
    daily-rearm)
        [ -e "$D" ] || exit 0
        [ -d "$D" ] && [ ! -L "$D" ] && [ "$(stat -c '%u:%a' "$D")" = 0:700 ] || die 'unsafe radio RAM path'
        # Do not race a surviving owner after an init service restart.
        for daily_owner in "$D/prepare-owner" "$D/run-owner"; do
            [ -f "$daily_owner" ] || continue
            read -r daily_pid daily_birth < "$daily_owner" || die 'owner identity unavailable'
            if record=$(process_record "$daily_pid"); then
                set -- $record
                [ "$2" != "$daily_birth" ] || [ "$3" = Z ] || die 'previous controller still active'
            else
                [ ! -d "/proc/$daily_pid" ] || die 'controller identity uncertain'
            fi
        done
        /system/bin/sh "$SELF" stop || :
        [ -e "$D/complete" ] && [ -e "$D/cleanup-finished" ] || die 'cleanup not proven'
        offline
        [ ! -e "$D/start-write-pending" ] || [ -e "$D/start-write-returned" ] || die 'uncertain MPSS writer; retaining RAM'
        # Every worker gets a birth-identity marker before prepare completes.
        # An interrupted, unjoined fork is uncertain and retains its RAM mount.
        [ ! -e "$D/workers-begin" ] || [ -e "$D/prepare-finished" ] || [ -e "$D/prepare-cleaned" ] || die 'preparation not joined'
        for daily_monitor in guardian watchdog; do
            if [ -f "$D/$daily_monitor.pid" ] && [ ! -f "$D/$daily_monitor.owner" ]; then
                read -r daily_pid < "$D/$daily_monitor.pid" || die 'monitor PID unavailable'
                [ ! -d "/proc/$daily_pid" ] || die 'monitor birth identity missing'
            fi
        done
        for daily_owner in "$D"/*.worker-owner "$D/guardian.owner" "$D/watchdog.owner"; do
            [ -f "$daily_owner" ] || continue
            read -r daily_pid daily_birth < "$daily_owner" || die 'worker identity unavailable'
            if record=$(process_record "$daily_pid"); then
                set -- $record
                [ "$2" != "$daily_birth" ] || [ "$3" = Z ] || die 'previous worker still active'
            else
                [ ! -d "/proc/$daily_pid" ] || die 'worker identity uncertain'
            fi
        done
        for role in $ROLES; do
            if [ -f "$D/$role.tracer" ]; then
                read -r daily_pid < "$D/$role.tracer" || die 'tracer identity unavailable'
                read -r daily_birth < "$D/$role.tracer-start" || die 'tracer birth unavailable'
                if record=$(process_record "$daily_pid"); then
                    set -- $record
                    [ "$2" != "$daily_birth" ] || [ "$3" = Z ] || die 'previous tracer still active'
                else
                    [ ! -d "/proc/$daily_pid" ] || die 'tracer identity uncertain'
                fi
            fi
            if [ -f "$D/$role.identity" ]; then
                load_identity "$role" || die 'tracee identity unavailable'
                if record=$(process_record "$owned_child"); then
                    set -- $record
                    [ "$2" != "$owned_child_start" ] || [ "$3" = Z ] || die 'previous companion still active'
                else
                    [ ! -d "/proc/$owned_child" ] || die 'companion identity uncertain'
                fi
            fi
        done
        # MPSS removal makes ath10k enter recovery. Its core identity is logged
        # only at registration, and failed recovery eventually wedges the same
        # device. A new modem generation therefore needs a new SNOC instance,
        # not just fresh companion RAM. Retire it only after the old owner,
        # writers, tracers and companions have joined and MPSS is offline.
        # prepare reloads it through the existing verified module loader.
        if [ -d /sys/module/ath10k_snoc ]; then
            timeout --foreground -s KILL 10 rmmod ath10k_snoc || die 'previous WLAN driver still busy; retaining RAM'
            [ ! -d /sys/module/ath10k_snoc ] || die 'previous WLAN driver not retired; retaining RAM'
        fi
        [ "$(stat -f -c %T "$D")" = tmpfs ] || die 'radio evidence is not RAM'
        daily_mounts=$(awk -v p="$D" '$5==p {n++} index($5,p "/")==1 {bad=1} END {if(bad) exit 1; print n+0}' /proc/self/mountinfo) || die 'nested radio mounts'
        case "$daily_mounts" in
            1) umount "$D" || die 'radio RAM still busy'
               rmdir "$D" || die 'radio mountpoint not empty';;
            0) rm -rf "$D" || die 'unmounted RAM diagnostics not removable';;
            *) die 'stacked radio RAM mounts';;
        esac
        echo 'A9_WIFI_DAILY previous generation quiescent; fresh RAM retry enabled'
        ;;

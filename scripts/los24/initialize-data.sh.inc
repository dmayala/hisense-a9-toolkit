    # This branch replaces mount-only for ONE bootstrap boot. No retry/fallback.
    firmware_ready || { log "read-only Keymaster firmware unavailable"; exit 1; }
    setprop vendor.a9.data.ready 0 || exit 1
    trace data initialize_entered
    [ "$(getprop ro.boot.slot_suffix)" = _a ] || exit 1
    metadata=$(awk '$2=="/metadata" {n++; d=$1; if($3!="ext4" || $4 !~ /(^|,)rw(,|$)/) bad=1}
        END {if(n==1 && !bad) print d; else exit 1}' /proc/mounts) || exit 1
    [ -b "$metadata" ] && [ -b /dev/block/by-name/metadata ] || exit 1
    mounted_id=$(bounded /system/bin/stat -Lc '%t:%T' "$metadata") || exit 1
    physical_id=$(bounded /system/bin/stat -Lc '%t:%T' /dev/block/by-name/metadata) || exit 1
    [ -n "$mounted_id" ] && [ "$mounted_id" = "$physical_id" ] || exit 1
    if awk '$2=="/data" {found=1} END {exit !found}' /proc/mounts; then
        log "unexpected initial data mount"; exit 1
    fi
    [ ! -e /metadata/vold/metadata_encryption/key ] && [ ! -L /metadata/vold/metadata_encryption/key ] || exit 1
    [ ! -e /metadata/a9-los24-initialize ] && [ ! -L /metadata/a9-los24-initialize ] || {
        log "initialization already claimed; owner reconciliation required"; exit 1;
    }
    [ "$(getprop ro.crypto.dm_default_key.options_format.version)" = 2 ] &&
    [ "$(getprop external_storage.casefold.enabled)" = false ] &&
    [ "$(getprop vold.has_compress)" != true ] || exit 1
    # Properties below are read, never manufactured. Targeted lshal debug
    # resolves a live HAL and calls IBase::debug, without binder PID logs.
    available=0
    for attempt in 1 2 3 4 5 6; do
        if [ "$(getprop vendor.sys.listeners.registered)" = true ] &&
           [ "$(getprop init.svc.vendor.qseecomd)" = running ] &&
           [ "$(getprop init.svc.vendor.keymaster-4-1)" = running ] &&
           [ "$(getprop init.svc.vold)" = running ]; then
            /system/bin/timeout -s KILL 3 /system/bin/lshal debug android.hardware.keymaster@4.1::IKeymasterDevice/default >/dev/null 2>&1 &&
            /system/bin/timeout -s KILL 3 /system/bin/service check vold | grep -q ': found$' && { available=1; break; }
        fi
        sleep 1
    done
    [ "$available" = 1 ] || { log "metadata/QSEE/Keymaster/vold not ready"; exit 1; }
    # mkdir is an exclusive claim; helper fsyncs started, its directory AND
    # physical metadata's parent before returning. Toybox sync() is not fsync.
    bounded /vendor/bin/a9-initialize-marker start || exit 1
    trace data encrypt_request
    /system/bin/timeout -s KILL 60 /system/bin/vdc cryptfs encryptFstab /dev/block/by-name/userdata /data true f2fs false 0 "" ""
    status=$?
    trace data_rc "$status"
    [ "$status" = 0 ] || { fbe_failure_trace; exit "$status"; }
    [ -d /metadata/vold/metadata_encryption/key ] || exit 1
    dev=$(awk '$2=="/data" {n++; d=$1; if($3!="f2fs" || $4 !~ /(^|,)rw(,|$)/) bad=1}
        END {if(n==1 && !bad) print d; else exit 1}' /proc/mounts) || exit 1
    name=$(bounded /system/bin/readlink -f "$dev") || exit 1
    name=${name##*/}
    case "$name" in dm-[0-9]*) ;; *) exit 1 ;; esac
    # dmctl/libdm accepts the logical mapper NAME, not the kernel dm-N basename.
    dmname=$(bounded /system/bin/cat /sys/class/block/"$name"/dm/name) || exit 1
    [ "$dmname" = userdata ] || exit 1
    physical=$(bounded /system/bin/readlink -f /dev/block/by-name/userdata) || exit 1
    physical=${physical##*/}
    set -- /sys/class/block/"$name"/slaves/*
    [ "$#" = 1 ] && [ -e "$1" ] && [ "${1##*/}" = "$physical" ] || exit 1
    # Table contents (potential key material) stay in this process; never log
    # or persist them. Check actual default-key AND hardware-wrapped option.
    table=$(bounded /system/bin/dmctl table "$dmname") || exit 1
    printf '%s\n' "$table" | awk '
        NR==1 {next}
        {n++; if($2!="default-key," || $0 !~ /(^|[ ,])wrappedkey_v0([ ,]|$)/) bad=1}
        END {exit !(n==1 && !bad)}' || exit 1
    unset table
    # Recovery-compatible on-disk features, both f2fs superblock copies.
    for offset in 3204 7300; do
        feature=$(bounded /system/bin/dd if="$dev" bs=1 skip="$offset" count=4 2>/dev/null | /system/bin/od -An -t u4) || exit 1
        [ "$feature" -eq 1177 ] 2>/dev/null || exit 1
    done
    # Preserve donor status publication, AFTER the real wrapped mapping proof.
    [ "$(getprop ro.crypto.state)" = encrypted ] || setprop ro.crypto.state encrypted || exit 1
    [ "$(getprop ro.crypto.type)" = file ] || setprop ro.crypto.type file || exit 1
    [ "$(getprop ro.crypto.state)" = encrypted ] && [ "$(getprop ro.crypto.type)" = file ] || exit 1
    bounded /vendor/bin/a9-initialize-marker complete || exit 1
    trace data initialize_complete
    # user0 setup follows post-fs-data; waiting for it here would deadlock init.
    setprop vendor.a9.data.ready 1 || exit 1

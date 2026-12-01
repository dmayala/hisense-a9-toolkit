#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Fresh-storage dispatch only. Existing keys retain a9ml-wrapped-start.sh data.
log() { echo "a9ml-wrapped-init: $*" > /dev/kmsg; }
trace() { setprop "vendor.a9.trace.$1" "$2"; }
metadata_ready() { grep -q ' /metadata ext4 ' /proc/mounts; }
case "$1" in
metadata-select)
    trace metadata_init failed || exit 1
    magic=$(/system/bin/timeout -s KILL 10 /system/bin/od -An -tx1 -j 1080 -N 2 /dev/block/by-name/metadata) || exit 1
    set -- $magic
    if [ "$#" = 2 ] && [ "$1" = 53 ] && [ "$2" = ef ]; then
        # Retain the original bounded mount/restorecon helper for existing fs.
        trace metadata_init existing || exit 1
    else
        # fs_mgr's formattable/wiped test owns formatting, not this probe.
        trace metadata_init fresh || exit 1
    fi
    ;;
metadata-verify)
    metadata_ready || { log "fs_mgr metadata mount failed"; exit 1; }
    /system/bin/timeout -s KILL 15 /system/bin/restorecon /metadata || exit 1
    if [ -d /metadata/lost+found ]; then
        /system/bin/timeout -s KILL 15 /system/bin/restorecon /metadata/lost+found || exit 1
    fi
    ;;
select)
    trace data_init failed || exit 1
    metadata_ready || { log "real metadata missing"; exit 1; }
    if [ -d /metadata/vold/metadata_encryption/key ]; then
        trace data_init existing
        exit "$?"
    fi
    # Missing keys select fs_mgr, never unconditional encryptFstab/format.
    # fs_mgr decides whether plaintext, wiped, interrupted or encrypted.
    case "$(getprop ro.boot.slot_suffix)" in _a|_b) ;; *) exit 1 ;; esac
    awk '
        function has(options, key) {return index("," options ",", "," key ",") != 0}
        $5=="/vendor" {
            n++; good=has($6,"ro")
            for(i=7;i<=NF;i++) if($i=="-") {
                good=good && $(i+1)=="ext4" && has($(i+3),"ro")
                break
            }
        }
        END {exit !(n==1 && good)}' /proc/self/mountinfo || exit 1
    [ -r /vendor/firmware_mnt/image/keymaster64.mdt ] || exit 1
    if awk '$2=="/data" {found=1} END {exit !found}' /proc/mounts; then
        log "unexpected initial data mount"; exit 1
    fi
    /system/bin/timeout -s KILL 45 /system/bin/sh "$0" keymaster-wait || {
        log "Keymaster registration unavailable/timed out"; exit 1;
    }
    trace data_init fresh || exit 1
    log "fresh storage delegated to fs_mgr"
    ;;
keymaster-wait)
    # QSEE/Keymaster were started in fs. Wait for actual HIDL registration,
    # not merely init.svc=running. No key generation or debug output here.
    while :; do
        if [ "$(getprop hwservicemanager.ready)" = true ] &&
            /system/bin/timeout -s KILL 2 /system/bin/lshal debug \
                android.hardware.keymaster@4.1::IKeymasterDevice/default > /dev/null 2>&1; then
            exit 0
        fi
        sleep 1
    done
    ;;
verify)
    setprop vendor.a9.data.ready 0 || exit 1
    metadata_ready || exit 1
    [ -d /metadata/vold/metadata_encryption/key ] || { log "metadata key creation failed"; exit 1; }
    awk '$2=="/data" {n++; if($3=="f2fs") f++} END {exit !(n==1 && f==1)}' /proc/mounts || {
        log "fs_mgr returned without one real f2fs data mount"; exit 1;
    }
    [ "$(getprop ro.crypto.metadata.enabled)" = true ] || { log "metadata encryption missing"; exit 1; }
    [ "$(getprop ro.crypto.state)" = encrypted ] || setprop ro.crypto.state encrypted || exit 1
    [ "$(getprop ro.crypto.type)" = file ] || setprop ro.crypto.type file || exit 1
    [ "$(getprop ro.crypto.state)" = encrypted ] && [ "$(getprop ro.crypto.type)" = file ] || exit 1
    trace data f2fs_mounted || exit 1
    setprop vendor.a9.data.ready 1 || exit 1
    log "fresh wrapped data mounted; platform post-fs-data owns FBE initialization"
    ;;
*) exit 2 ;;
esac

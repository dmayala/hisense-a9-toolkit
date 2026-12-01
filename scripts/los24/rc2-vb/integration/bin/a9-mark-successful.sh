#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Use Android's client and the installed CAF QTI AIDL HAL; never edit GPT ourselves.
fail() {
    /system/bin/log -p e -t a9-boot-success "R52: $1"
    exit 1
}

[ "$(/system/bin/getprop sys.boot_completed)" = 1 ] || fail 'boot not completed'
case "$(/system/bin/getprop ro.boot.slot_suffix)" in
_a) index=0 ;;
_b) index=1 ;;
*) fail 'unknown slot' ;;
esac

# User builds ship no bootctl (PRODUCT_PACKAGES_DEBUG). vold's checkpoint commit
# (fstab checkpoint=fs, cp_commitChanges) already marks the slot successful through
# the same BootControl HAL, so this fallback is a no-op there rather than a failure.
[ -x /system/bin/bootctl ] || {
    /system/bin/log -p i -t a9-boot-success 'bootctl absent; vold checkpoint commit marks the slot'
    exit 0
}

ctl() {
    /system/bin/timeout -s KILL 8 /system/bin/bootctl "$@"
}

slot=$(ctl get-current-slot) || fail 'current slot query failed'
[ "$slot" = "$index" ] || fail 'BootControl current slot does not match slot_suffix'
ctl mark-boot-successful || fail 'markBootSuccessful failed'
successful=$(ctl is-slot-marked-successful "$index") || fail 'success readback failed'
[ "$successful" = 1 ] || fail 'current slot is not marked successful'
/system/bin/log -p i -t a9-boot-success "R52: slot $index marked successful after boot_completed"

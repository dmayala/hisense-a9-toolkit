#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Use Android's client and the installed CAF QTI AIDL HAL; never edit GPT ourselves.
fail() {
    /system/bin/log -p e -t a9-boot-success "R52: $1"
    exit 1
}

[ "$(/system/bin/getprop sys.boot_completed)" = 1 ] || fail 'boot not completed'
[ "$(/system/bin/getprop ro.boot.slot_suffix)" = _a ] || fail 'not slot A'

ctl() {
    /system/bin/timeout -s KILL 8 /system/bin/bootctl "$@"
}

slot=$(ctl get-current-slot) || fail 'current slot query failed'
[ "$slot" = 0 ] || fail 'BootControl current slot is not A'
ctl mark-boot-successful || fail 'markBootSuccessful failed'
successful=$(ctl is-slot-marked-successful 0) || fail 'success readback failed'
[ "$successful" = 1 ] || fail 'slot A is not marked successful'
/system/bin/log -p i -t a9-boot-success 'R52: slot A marked successful after boot_completed'

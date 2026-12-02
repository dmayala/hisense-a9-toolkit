#!/usr/bin/env bash
# persist-adb.sh: on an adbsafe (root) boot, make adb survive a PUBLIC boot of this /data.
# Sets device_provisioned / user_setup_complete, then toggles adb_enabled 0 -> 1 so UsbDeviceManager
# persists persist.sys.usb.config=adb. The toggle runs DETACHED on the phone: turning adb off drops
# the host connection and kills a foreground `adb shell`, which then never runs the "1" (r236,
# 2026-12-02: phone stuck MTP-only until the user re-enabled it). Waits for adb to return, verifies.
# Usage: persist-adb.sh        (exit 0 = persist.sys.usb.config contains adb and adb_enabled=1)
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=gate-lib.sh
. "$HERE/gate-lib.sh"
[ "$(adbsh "id -u")" = 0 ] || { echo "REFUSE: needs the adbsafe root shell" >&2; exit 1; }
adbq shell 'settings put global device_provisioned 1; settings put secure user_setup_complete 1' || exit 1
adbq shell "nohup sh -c 'settings put global adb_enabled 0; sleep 3; settings put global adb_enabled 1' >/dev/null 2>&1 &"
sleep 5
for _ in $(seq 1 30); do [ "$(timeout 8 "$ADB" get-state 2>/dev/null)" = device ] && break; sleep 3; done
[ "$(timeout 8 "$ADB" get-state 2>/dev/null)" = device ] || { echo "adb did not come back: re-enable USB debugging on the screen, or reboot (adbsafe re-enables adb)" >&2; exit 1; }
sleep 2
uc=$(adbsh "getprop persist.sys.usb.config"); ae=$(adbsh "settings get global adb_enabled")
case ",$uc," in *,adb,*) :;; *) echo "FAIL: persist.sys.usb.config='$uc'" >&2; exit 1;; esac
[ "$ae" = 1 ] || { echo "FAIL: adb_enabled='$ae'" >&2; exit 1; }
echo "ok: persist.sys.usb.config=$uc adb_enabled=1 (the gate re-verifies from the property file in TWRP)"

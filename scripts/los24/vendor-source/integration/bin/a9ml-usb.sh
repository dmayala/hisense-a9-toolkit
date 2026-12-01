#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# UDC discovery and generation-deduplicated USB state/wake compatibility.
# Release: normal framework USB configuration only.
usb_fb_done=1

i=0
while [ -z "$(ls /sys/class/udc 2>/dev/null)" ] && [ "$i" -lt 60 ]; do
    sleep 1
    i=$((i+1))
done
UDC=$(ls /sys/class/udc 2>/dev/null | head -n1)
[ -n "$UDC" ] || exit 1
setprop sys.usb.controller "$UDC"
G=/config/usb_gadget/g1
# State notifications are independent of the boot-only fallback. The observer
# never changes functions, configuration or UDC binding.
usb_state_pid=
trap '[ -z "$usb_state_pid" ] || { kill "$usb_state_pid" 2>/dev/null; wait "$usb_state_pid" 2>/dev/null; }' EXIT
trap 'exit 0' HUP INT TERM
while :; do
    if [ -z "$usb_state_pid" ] || ! kill -0 "$usb_state_pid" 2>/dev/null; then
        [ -z "$usb_state_pid" ] || wait "$usb_state_pid" 2>/dev/null
        /vendor/bin/a9ml-usb-state "$UDC" &
        usb_state_pid=$!
    fi
    # After boot there is nothing to poll in configfs. wait is a shell builtin;
    # a dead observer wakes this owner immediately and is restarted above.
    if [ "$usb_fb_done" = 1 ]; then
        wait "$usb_state_pid"
        usb_state_pid=
        continue
    fi
    sleep 2
done

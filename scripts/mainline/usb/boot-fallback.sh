# Begin bounded USB fallback
# One boot-only attempt: 60s from helper start, or 20s after observing boot_completed.
# Seeing any normal binding retires this fallback for the rest of the boot.
read -r usb_fb_started usb_fb_idle < /proc/uptime
usb_fb_started=${usb_fb_started%%.*}
usb_fb_boot=-1
usb_fb_done=0
a9ml_usb_boot_fallback() {
    [ "$usb_fb_done" = 0 ] || return 0
    if [ -n "$1" ]; then
        usb_fb_done=1
        return 0
    fi
    read -r usb_fb_now usb_fb_idle < /proc/uptime || return 0
    usb_fb_now=${usb_fb_now%%.*}
    if [ "$usb_fb_boot" = -1 ] && [ "$(getprop sys.boot_completed)" = 1 ]; then
        usb_fb_boot=$usb_fb_now
    fi
    if [ "$((usb_fb_now - usb_fb_started))" -lt 60 ]; then
        [ "$usb_fb_boot" -ge 0 ] && [ "$((usb_fb_now - usb_fb_boot))" -ge 20 ] || return 0
    fi
    usb_fb_done=1
    # Recheck the live file: the caller's poll may precede init's normal bind.
    usb_fb_bound=$(cat "$G/UDC" 2>/dev/null) || return 0
    [ -z "$usb_fb_bound" ] || return 0
    case "$(getprop sys.usb.config)" in
        ''|none) setprop sys.usb.config adb ;;
    esac
    # Setting config can itself let init bind. Never write over that binding.
    usb_fb_bound=$(cat "$G/UDC" 2>/dev/null) || return 0
    [ -z "$usb_fb_bound" ] || return 0
    echo 'a9ml: usb fallback bind' > /dev/kmsg
    # Like the former hardware.rc write: a controller name only, never unbind.
    printf '%s\n' "$UDC" > "$G/UDC"
}
# End bounded USB fallback

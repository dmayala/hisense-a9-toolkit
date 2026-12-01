#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Lazy framework starts pass the same first-run gate as explicit init starts.
# Fixed roles only: no caller-controlled executable, options, paths or eval.
set -eu
[ "$#" -eq 1 ] || exit 1
case "$1" in hal|supplicant|hostapd) ;; *) exit 1 ;; esac
[ "$(/system/bin/getprop ro.a9ml.wifi.android)" = 1 ] || exit 1
if [ "$1" = hal ]; then
    while [ "$(/system/bin/getprop vendor.a9ml.wifi.android.ready)" != 1 ]; do
        /system/bin/sleep 1
    done
else
    [ "$(/system/bin/getprop vendor.a9ml.wifi.android.ready)" = 1 ] || exit 1
fi
[ -d /sys/class/net/wlan0/phy80211 ] || exit 1
case "$1" in
    hal)
        LD_LIBRARY_PATH=/vendor/lib64/a9-wifi/hal:/vendor/lib64 exec /vendor/bin/hw/android.hardware.wifi-service ;;
    supplicant)
        LD_LIBRARY_PATH=/vendor/lib64/a9-wifi/supplicant:/vendor/lib64 exec /vendor/bin/hw/wpa_supplicant -Dnl80211 -O/data/vendor/wifi/wpa/sockets -m/vendor/etc/wifi/p2p_supplicant.conf -g@android:wpa_wlan0 ;;
    hostapd)
        # Framework lazy interface start; readiness/phy gates above still apply.
        LD_LIBRARY_PATH=/vendor/lib64/a9-wifi/supplicant:/vendor/lib64 exec /vendor/bin/hw/hostapd ;;
esac

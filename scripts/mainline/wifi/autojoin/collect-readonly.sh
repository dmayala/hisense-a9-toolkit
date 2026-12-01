#!/system/bin/sh
# agent runs this in an existing root shell. No service/property/network writes,
# scans, association, mounts, or raw dumps. Output is an allowlist of counters,
# booleans, enums and anonymous per-network policy fields, never identifiers.
# --watch: 120 snapshots two seconds apart to retain first-generation DIAG state.
set -u
case "${1:-}" in ''|--watch) ;; *) exit 2;; esac
[ "$#" -le 1 ] || exit 2

radio_snapshot() {
    read -r up idle < /proc/uptime
    case "$up" in ''|*[!0-9.]*) up=unknown;; esac
    echo "uptime=$up"
    for property in vendor.a9ml.wifi.session.state vendor.a9ml.wifi.android.ready \
        vendor.a9ml.cellular.stock.ready init.svc.vendor.qcrild init.svc.vendor.qcrild2 \
        init.svc.vendor.imsqmidaemon init.svc.wpa_supplicant init.svc.vendor.a9ml_wifi_hal; do
        value=$(getprop "$property")
        case "$value" in 0|1|armed|starting|serving|recovering|ending|ended|failed|running|stopped|restarting) ;; *) value=unavailable;; esac
        echo "$property=$value"
    done
    for path in /sys/class/remoteproc/remoteproc*; do
        [ -f "$path/name" ] && [ "$(cat "$path/name")" = modem ] || continue
        value=$(cat "$path/state")
        case "$value" in running|offline|crashed|attached|detached|suspended) ;; *) value=unknown;; esac
        echo "modem=$value"
    done
    diag=/mnt/a9-wifi/trial/diag-router.log
    if [ -r "$diag" ]; then
        awk '
            /^A9_WIFI_READY diag-router$/ {ready++}
            /^A9_WIFI_DIAG command-peer-connected$/ {peer++}
            /^A9_WIFI_DIAG first-control / {control++}
            /^A9_WIFI_DIAG_HANDSHAKE / {handshake++}
            /^A9_WIFI_DIAG_NOTE dropped / {drops++; if($0 ~ /step=features-emit /) emit++}
            /^A9_WIFI_FAULT / {fault++}
            END {printf "diag ready=%d command_peer=%d first_control=%d handshake=%d drops=%d emit_failures=%d faults=%d\n", ready,peer,control,handshake,drops,emit,fault}
        ' "$diag"
    else echo 'diag=unavailable'; fi
    for role in rmtfs tqftpserv diag-router; do
        value=none
        if [ -r "/mnt/a9-wifi/trial/$role.exit" ]; then
            read -r value < "/mnt/a9-wifi/trial/$role.exit"
            case "$value" in ''|*[!0-9]*) value=unknown;; esac
        fi
        echo "companion_exit_$role=$value"
    done
}

framework_snapshot() {
    value=$(timeout --foreground -s KILL 10 /system/bin/cmd device_config get wifi software_pno_enabled 2>/dev/null) || value=unavailable
    case "$value" in true|false|null) ;; *) value=unavailable;; esac
    echo "software_pno_enabled=$value"
    if timeout --foreground -s KILL 10 /system/bin/cmd overlay list --user 0 com.android.wifi.resources 2>/dev/null |
       grep -Eq '^\[x\] com[.]hisense[.]a9[.]wifi[.]overlay$'; then
        echo 'a9_wifi_overlay=enabled'
    else echo 'a9_wifi_overlay=not-confirmed'; fi
    # Match fields, then reconstruct output from known names and bool values.
    timeout --foreground -s KILL 15 /system/bin/dumpsys wifi 2>/dev/null | awk '
        /startConnectivityScan:|mScreenOn|mAutoJoinEnabled|mPnoScanStarted|mWifiEnabled/ {
            line=$0
            while(match(line, /(screenOn|mScreenOn|wifiEnabled|mWifiEnabled|mAutoJoinEnabled|mAutoJoinEnabledExternal|mPnoScanEnabledByFramework|mPnoScanStarted|noPotentialNetworkAvailable)=(true|false)/)) {
                print "framework " substr(line,RSTART,RLENGTH)
                line=substr(line,RSTART+RLENGTH)
            }
        }
        /PNO is not available/ {pno++}
        /PnoScanListener onFailure: reason: -3/ {unsupported++}
        /Starting Software PNO/ {sw++}
        END {printf "framework_log pno_unavailable=%d pno_unsupported=%d software_pno_starts=%d\n", pno,unsupported,sw}
    '
    for store in /data/misc/apexdata/com.android.wifi/WifiConfigStore.xml \
                 /data/misc_ce/0/apexdata/com.android.wifi/WifiConfigStore.xml; do
        [ -r "$store" ] || continue
        case "$store" in /data/misc_ce/*) echo 'store=user';; *) echo 'store=shared';; esac
        # XML tokenization also works when several elements share one line.
        # No names, configuration keys, addresses or credential fields pass.
        awk 'BEGIN {RS="<"}
            /^Network>/ {network++}
            /^(string|boolean|int) name="(SelectionStatus|DisableReason|HasEverConnected|AutoJoinEnabled|MacRandomizationSetting|HiddenSSID)"/ {
                line=$0; key=line; sub(/^[^"]*"/, "", key); sub(/".*/, "", key)
                if(line ~ /^string/) {sub(/^[^>]*>/, "", line); sub(/<.*/, "", line)}
                else {sub(/^.*value="/, "", line); sub(/".*/, "", line)}
                valid=0
                if(key=="MacRandomizationSetting" && line ~ /^[0-3]$/) valid=1
                if(key ~ /^(HasEverConnected|AutoJoinEnabled|HiddenSSID)$/ && line ~ /^(true|false)$/) valid=1
                if(key ~ /^(SelectionStatus|DisableReason)$/ && line ~ /^(NETWORK_SELECTION_[A-Z_]+|DISABLED_[A-Z_]+)$/) valid=1
                if(valid)
                    printf "network[%d] %s=%s\n", network,key,line
            }
            END {printf "network_count=%d\n", network}
        ' "$store"
    done
}

if [ "${1:-}" = --watch ]; then
    n=0
    while [ "$n" -lt 120 ]; do
        radio_snapshot
        n=$((n+1)); sleep 2
    done
else radio_snapshot; fi
framework_snapshot

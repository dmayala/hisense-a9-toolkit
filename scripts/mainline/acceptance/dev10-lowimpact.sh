#!/usr/bin/env bash
# Host entry point. The quoted payload below runs in Android sh as root.
# Only --delta writes on the phone: an atomic counter baseline in local/tmp.
set +x
set +v
set -euo pipefail
usage() {
    echo 'Usage: dev10-lowimpact.sh OUTPUT_DIR [--delta]'
    echo 'Creates a new private host directory; --delta compares/updates the phone baseline.'
}
if [[ ${1:-} == --help && $# == 1 ]]; then usage; exit 0; fi
if [[ $# -lt 1 || $# -gt 2 || ( $# == 2 && $2 != --delta ) || $1 == -* ]]; then
    usage >&2; exit 2
fi
mode=snapshot
[[ ${2:-} != --delta ]] || mode="delta"
out=$1
for tool in adb timeout awk; do
    command -v "$tool" >/dev/null || { echo 'collector FAIL reason=host_tools_unavailable'; exit 2; }
done
umask 077
# Never overwrite a previous capture. No device serial selection or discovery.
mkdir -- "$out" 2>/dev/null || { echo 'collector FAIL reason=new_output_directory_required'; exit 2; }
transport_rc=0
# No remote files/scripts are staged. Raw stderr can contain transport identifiers.
timeout 180 adb shell -T su -c "sh -s -- $mode" > "$out/report.txt" 2>/dev/null <<'DEVICE' || transport_rc=$?
set +x
set +v
exec 2>/dev/null
set -u
PATH=/system/bin:/system/xbin
export PATH LC_ALL=C
umask 077
[ "$#" = 1 ] || { echo 'collector FAIL reason=arguments'; exit 2; }
case "$1" in snapshot|delta) MODE=$1;; *) echo 'collector FAIL reason=arguments'; exit 2;; esac
[ "$(id -u)" = 0 ] || { echo 'collector FAIL reason=root_required'; exit 2; }
for tool in timeout awk head; do
    command -v "$tool" >/dev/null || { echo 'collector FAIL reason=device_tools_unavailable'; exit 2; }
done
# Queries are bounded and failed partial output is discarded. Nothing mounts
# debugfs or reads registers, logcat, client names, gadget strings or addresses.
query() {
    RC=0
    RAW=$(timeout 3 "$@" 2>/dev/null) || RC=$?
    [ "$RC" = 0 ] || RAW=
}
uint() { case "$1" in ''|*[!0-9]*) return 1;; esac; [ "${#1}" -le 15 ]; }
number() {
    query head -c 4096 "$2"
    if [ "$RC" = 0 ] && printf '%s\n' "$RAW" | awk -v lo="$3" -v hi="$4" '
        NR==1 && /^-?[0-9]+$/ && length($0)<=15 && $0+0>=lo && $0+0<=hi {ok=1; next}
        {ok=0} END {exit !ok}'; then
        printf '%s=%s\n' "$1" "$RAW"; return 0
    fi
    printf '%s INFO reason=unavailable_or_invalid query=%s\n' "$1" "$RC"
    return 1
}
prop_number() {
    query getprop "$1"
    if uint "$RAW" && [ "$RAW" -le "$2" ]; then
        printf '%s=%s\n' "$1" "$RAW"; return 0
    fi
    printf '%s INFO reason=unavailable_or_invalid query=%s\n' "$1" "$RC"
    return 1
}
echo 'collector INFO version=dev10_lowimpact_v2 build_verified=0 scope=passive_observation'
echo 'section=06_frontlight'
# Mainline exposes the two center channels. Edge channels are not required.
leds=0
for channel in a9:warm:center a9:white:center; do
    if number "$channel.brightness" "/sys/class/leds/$channel/brightness" 0 2200; then leds=$((leds+1)); fi
    if number "$channel.max_brightness" "/sys/class/leds/$channel/max_brightness" 1 2200; then leds=$((leds+1)); fi
done
# Known framework compatibility properties only; no full property dump.
props=0
for key in open short touch type; do
    limit=2200
    case "$key" in type) limit=97;; esac
    if prop_number "sys.linevibrator_$key" "$limit"; then props=$((props+1)); fi
done
# This haptic property is absent on mainline and is not frontlight evidence.
prop_number sys.linevibrator_on 3 || :
if [ "$leds" = 4 ] && [ "$props" = 4 ]; then
    echo '06_frontlight PASS scope=current_center_led_and_property_readback'
else
    echo '06_frontlight FAIL reason=incomplete_readback'
fi
echo '06_frontlight INFO optical_response=unobserved no_slider_changes=1'

echo 'section=08_aod'
for service in power display; do
    RC=0
    RAW=$(timeout 10 dumpsys -t 8 "$service" 2>/dev/null) || RC=$?
    [ "$RC" = 0 ] || RAW=
    # Emit original matching field lines only. Dumps contain wake-lock tags,
    # app/window titles and display identifiers, so never export a whole dump.
    printf '%s\n' "$RAW" | awk -v service="$service" -v rc="$RC" '
      /^[ \t]*(mWakefulness|mScreenState|mDisplayState|mDozeState|mDozeScreenState|mDozeScreenStateOverride|mGlobalDisplayState|mState|state|mActualDisplayState|mScreenStateOverride)=(Awake|Asleep|Dozing|Dreaming|ON|OFF|DOZE|DOZE_SUSPEND|UNKNOWN|ON_SUSPEND|VR|[0-6])[ \t]*$/ {print; states++}
      /^[ \t]*(mDozing|mDozeAfterScreenOff|mColorFadeEnabled|mDisplayReady|mDozeEnabled)=(true|false)[ \t]*$/ {print; n++}
      /^[ \t]*Display Power: state=(ON|OFF|DOZE|DOZE_SUSPEND|UNKNOWN|ON_SUSPEND|VR)[ \t]*$/ {print; states++}
      END {print "08_" service, (rc==0 && states>0?"PASS":"FAIL"), "query=" rc, "scope=selected_power_display_state"}'
done
prop_number sys.linevibrator_type 97 || :
query getprop debug.a9.colorfade
case "$RAW" in
    true|false|0|1) printf 'debug.a9.colorfade=%s\n' "$RAW";;
    '') echo 'debug.a9.colorfade INFO value=unset_or_unavailable';;
    *) echo 'debug.a9.colorfade INFO value=unrecognized';;
esac
echo '08_aod INFO sentinel_96=overlay sentinel_97=framework_shader clock_ticks=unobserved user_state_not_changed=1'

echo 'section=09_cpu_thermal'
# SM6115 policies: CPUs 0-3 and 4-7. Eleven samples span ten one-second
# intervals, with no load generator, frequency/governor or thermal writes.
samples=
i=0
while [ "$i" -le 10 ]; do
    for policy in 0 4; do
        query head -c 4096 "/sys/devices/system/cpu/cpufreq/policy$policy/scaling_cur_freq"
        if uint "$RAW" && [ "$RAW" -gt 0 ] && [ "$RAW" -le 10000000 ]; then
            printf 'sample=%s policy=%s scaling_cur_freq_khz=%s\n' "$i" "$policy" "$RAW"
            samples="$samples
$policy $RAW"
        else
            printf '09_cpu INFO sample=%s policy=%s reason=unavailable_or_invalid query=%s\n' "$i" "$policy" "$RC"
        fi
    done
    [ "$i" = 10 ] || sleep 1
    i=$((i+1))
done
printf '%s\n' "$samples" | awk '
  NF==2 {p=$1; v=$2+0; if(!n[p] || v<lo[p]) lo[p]=v; if(!n[p] || v>hi[p]) hi[p]=v; n[p]++}
  END {for(i=0;i<2;i++) {p=(i?4:0); print "09_cpu_policy" p, (n[p]==11?"PASS":"FAIL"), "samples=" n[p]+0, "min_khz=" (n[p]?lo[p]:"unknown"), "max_khz=" (n[p]?hi[p]:"unknown"), "scope=passive_frequency_readback"}}'
zones=0
for node in /sys/class/thermal/thermal_zone*; do
    index=${node##*thermal_zone}
    uint "$index" || continue
    if number "thermal_zone$index.temp_millic" "$node/temp" -40000 200000; then zones=$((zones+1)); fi
done
cooling=0
for node in /sys/class/thermal/cooling_device*; do
    index=${node##*cooling_device}
    uint "$index" || continue
    if number "cooling_device$index.cur_state" "$node/cur_state" 0 100000; then cooling=$((cooling+1)); fi
done
if [ "$zones" -gt 0 ] && [ "$cooling" -gt 0 ]; then
    echo '09_thermal PASS scope=zone_temperature_and_cooling_state'
else
    echo '09_thermal FAIL reason=missing_temperature_or_cooling_readback'
fi
echo '09_cpu INFO frequency_changes_and_thermal_mitigation=not_required_for_readback_pass'

echo 'section=10_suspend'
# Boot start is an internal numeric comparison token; never export boot IDs.
# shellcheck disable=SC2016 # These are awk fields, not shell expansions.
query awk '$1=="btime" && $2 ~ /^[0-9]+$/ {print $2}' /proc/stat
BOOT=$RAW
# shellcheck disable=SC2016 # These are awk fields, not shell expansions.
query awk 'NR==1 && $1 ~ /^[0-9]+[.][0-9]+$/ {printf "%.0f\n", int($1)}' /proc/uptime
UPTIME=$RAW
CURRENT="version 1
boot $BOOT
uptime $UPTIME"
stats=0
for field in success fail failed_freeze failed_prepare failed_suspend failed_suspend_late failed_suspend_noirq failed_resume_noirq failed_resume_early failed_resume; do
    query head -c 4096 "/sys/power/suspend_stats/$field"
    if uint "$RAW"; then
        printf 'suspend_stats.%s=%s\n' "$field" "$RAW"
        CURRENT="$CURRENT
$field $RAW"
        case "$field" in success|fail) stats=$((stats+1));; esac
    else
        printf '10_suspend INFO field=%s reason=unavailable_or_invalid query=%s\n' "$field" "$RC"
    fi
done
number suspend_stats.last_failed_errno /sys/power/suspend_stats/last_failed_errno -4095 0 || :
query head -c 4096 /sys/power/suspend_stats/last_failed_step
case "$RAW" in
    freeze|prepare|suspend|suspend_late|suspend_noirq|resume_noirq|resume_early|resume|complete)
        printf 'suspend_stats.last_failed_step=%s\n' "$RAW";;
    *) echo '10_suspend INFO last_failed_step=unavailable_or_unrecognized';;
esac
# last_failed_dev and wakeup-source names may contain identifiers. Preserve
# numeric evidence, use exact known kernel names or anonymous row ordinals.
echo '10_suspend INFO last_failed_dev=withheld'
if [ "$stats" = 2 ]; then echo '10_suspend PASS scope=cumulative_success_fail_readback';
else echo '10_suspend FAIL reason=missing_success_or_fail'; fi
# Sysfs wakeup attributes work without mounting debugfs. Optional time fields
# stay unknown when missing; active_count and name are required for each row.
wake_rows=
for node in /sys/class/wakeup/wakeup*; do
    index=${node##*wakeup}
    uint "$index" || continue
    [ -d "$node" ] || continue
    query head -c 4096 "$node/name"
    if [ "$RC" != 0 ] || [ -z "$RAW" ]; then
        printf '10_wakeup_sources INFO row=%s reason=name_unavailable\n' "$index"
        continue
    fi
    # Only fixed kernel names leave the phone. In particular, never emit an
    # arbitrary name that could embed a MAC, SSID, account or device serial.
    case "$RAW" in
        PowerManagerService.Display|PowerManagerService.WakeLocks|qcom_rx_wakelock|wlan|wlan_wow_wl|wlan_extscan_wl|alarmtimer|epollwakeup|deleted|eventpoll|usb|smd_pkt|IPA_WS)
            holder=$RAW;;
        *) holder=other;;
    esac
    query head -c 4096 "$node/active_count"
    if ! uint "$RAW"; then
        printf '10_wakeup_sources INFO row=%s reason=active_count_unavailable_or_invalid query=%s\n' "$index" "$RC"
        continue
    fi
    active=$RAW
    query head -c 4096 "$node/total_time_ms"
    if uint "$RAW"; then total=$RAW; else total=unknown; fi
    query head -c 4096 "$node/prevent_suspend_time_ms"
    if uint "$RAW"; then prevent=$RAW; else prevent=unknown; fi
    wake_rows="$wake_rows
$index $holder $active $total $prevent"
done
printf '%s\n' "$wake_rows" | awk '
  NF==5 {
    n++; row[n]=$1; names[n]=$2; active[n]=$3; total[n]=$4; prevent[n]=$5
    # Missing optional counters rank as zero; their evidence remains unknown.
    t[n]=(total[n]=="unknown"?0:total[n]+0)
    p[n]=(prevent[n]=="unknown"?0:prevent[n]+0)
  }
  END {
    print "10_wakeup_sources", (n>0?"PASS":"FAIL"), "source=sysfs holders=" n+0, "scope=top_numeric_holders"
    # Cumulative held time first, total time next, active count as tie breaker.
    for(rank=1;rank<=10 && rank<=n;rank++) {
      best=0
      for(j=1;j<=n;j++) if(!used[j] && (!best || p[j]>p[best] ||
        (p[j]==p[best] && t[j]>t[best]) ||
        (p[j]==p[best] && t[j]==t[best] && active[j]+0>active[best]+0))) best=j
      used[best]=1
      printf "wakeup_source rank=%d row=%s holder=%s active_count=%s total_time_ms=%s prevent_suspend_time_ms=%s\n", rank,row[best],names[best],active[best],total[best],prevent[best]
    }
  }'
echo '10_suspend INFO wakeup_time_units=ms wakeup_scope=cumulative_sysfs_counters delta_scope=suspend_counters_only'
if [ "$MODE" = delta ]; then
    STATE=/data/local/tmp/dev10-lowimpact.state
    if [ "$stats" != 2 ] || ! uint "$BOOT" || ! uint "$UPTIME"; then
        echo '10_suspend_delta FAIL reason=current_counters_or_boot_context_unavailable baseline_updated=0'
    elif [ -L "$STATE" ] || [ -d "$STATE" ]; then
        echo '10_suspend_delta FAIL reason=state_path_not_regular baseline_updated=0'
    else
        if [ -e "$STATE" ]; then
            query head -c 4096 "$STATE"
            if [ "$RC" != 0 ]; then RAW=unreadable; fi
            printf '%s\n__CURRENT__\n%s\n' "$RAW" "$CURRENT" | awk '
              $0=="__CURRENT__" {current=1; next}
              {
                if(NF!=2 || $1 !~ /^(version|boot|uptime|success|fail|failed_freeze|failed_prepare|failed_suspend|failed_suspend_late|failed_suspend_noirq|failed_resume_noirq|failed_resume_early|failed_resume)$/ || $2 !~ /^[0-9]+$/ || length($2)>15) {bad=1; next}
                if(current) {now[$1]=$2+0; fresh[$1]++} else {old[$1]=$2+0; seen[$1]++; if(seen[$1]>1) bad=1}
              }
              END {
                split("version boot uptime success fail",required," ")
                for(i=1;i<=5;i++) if(seen[required[i]]!=1 || fresh[required[i]]!=1) bad=1
                if(bad || old["version"]!=1) {print "10_suspend_delta FAIL reason=invalid_previous_baseline baseline_replaced=1"; exit}
                if(old["boot"]!=now["boot"] || now["uptime"]<old["uptime"]) {print "10_suspend_delta INFO reason=boot_changed baseline_reset=1"; exit}
                for(k in now) if(k ~ /^(success|fail|failed_)/ && k in old && now[k]<old[k]) {print "10_suspend_delta FAIL reason=counter_reset baseline_reset=1"; exit}
                printf "10_suspend_delta %s elapsed_seconds=%.0f success_delta=%.0f fail_delta=%.0f scope=since_previous_delta_call\n", (now["fail"]>old["fail"]?"FAIL":(now["success"]>old["success"]?"PASS":"INFO")),now["uptime"]-old["uptime"],now["success"]-old["success"],now["fail"]-old["fail"]
                for(k in now) if(k ~ /^failed_/ && k in old) printf "suspend_delta.%s=%.0f\n",k,now[k]-old[k]
              }'
        else
            echo '10_suspend_delta INFO reason=first_call baseline_created=1'
        fi
        # Atomic rename prevents a partial baseline after disconnection. This
        # never follows an existing state-file symlink. Calls must be serialized.
        TMP=$(mktemp /data/local/tmp/dev10-lowimpact.state.XXXXXX) || TMP=
        if [ -n "$TMP" ]; then
            trap 'rm -f "$TMP"' EXIT
            trap 'exit 1' HUP INT TERM
            if printf '%s\n' "$CURRENT" > "$TMP" && mv -f "$TMP" "$STATE"; then
                echo '10_suspend_delta INFO baseline_updated=1'
            else
                echo '10_suspend_delta FAIL reason=state_write baseline_updated=0'
            fi
            rm -f "$TMP"
            trap - EXIT HUP INT TERM
        else
            echo '10_suspend_delta FAIL reason=state_create baseline_updated=0'
        fi
    fi
else
    echo '10_suspend_delta INFO mode=snapshot baseline_updated=0'
fi

echo 'section=11b_usb'
udcs=0
for node in /sys/class/udc/*; do
    [ -d "$node" ] || continue
    # Never print controller names, gadget strings, interface names or addresses.
    query head -c 4096 "$node/state"
    case "$RAW" in
        'not attached'|attached|powered|reconnecting|unauthenticated|default|addressed|configured|suspended)
            udcs=$((udcs+1)); printf 'udc.%s.state=%s\n' "$udcs" "$RAW";;
        *) echo '11b_udc INFO reason=unavailable_or_unrecognized';;
    esac
    query head -c 4096 "$node/device/power/runtime_status"
    case "$RAW" in active|suspended|suspending|resuming|unsupported) printf 'dwc3.runtime_status=%s\n' "$RAW";;
        *) echo '11b_dwc3 INFO runtime_status=unavailable_or_unrecognized';; esac
done
for node in /sys/kernel/debug/usb/*.dwc3/link_state /sys/kernel/debug/*dwc3*/link_state; do
    [ -f "$node" ] || continue
    query head -c 4096 "$node"
    case "$RAW" in U0|U1|U2|U3|SS.Disabled|SS.Inactive|Rx.Detect|Polling|Recovery|Hot.Reset|Compliance|Loopback|Reset|Resume|On|Sleep|Suspend|Disconnected|EarlySuspend)
        printf 'dwc3.link_state=%s\n' "$RAW";;
        *) echo '11b_dwc3 INFO link_state=unavailable_or_unrecognized';; esac
done
query head -c 4096 /config/usb_gadget/g1/UDC
if [ "$RC" = 0 ]; then
    if [ -n "$RAW" ]; then echo 'gadget.bound=1'; else echo 'gadget.bound=0'; fi
else echo '11b_gadget INFO bound=unavailable'; fi
query head -c 4096 /sys/class/android_usb/android0/state
case "$RAW" in CONFIGURED|CONNECTED|DISCONNECTED|SUSPENDED) printf 'gadget.android_state=%s\n' "$RAW";;
    *) echo '11b_gadget INFO android_state=unavailable_or_unrecognized';; esac
if [ "$udcs" -gt 0 ]; then echo '11b_usb PASS scope=udc_state_readback';
else echo '11b_usb FAIL reason=udc_state_unavailable'; fi
echo '11b_usb INFO asleep_continuity=unobserved adb_can_wake_or_hold_phone=1 reconnect_changes_usb_state=1'
echo 'collector_complete=1'
exit 0
DEVICE
# A single aggregate capture plus one evidence file per parity section. Only
# selected numeric/enum source fields leave the phone, even in these raw files.
awk -v out="$out" '
  /^section=/ {
    file=""
    if($0=="section=06_frontlight") file="06-frontlight.txt"
    if($0=="section=08_aod") file="08-aod.txt"
    if($0=="section=09_cpu_thermal") file="09-cpu-thermal.txt"
    if($0=="section=10_suspend") file="10-suspend.txt"
    if($0=="section=11b_usb") file="11b-usb.txt"
  }
  file!="" {print > (out "/" file)}
  /^(06_|08_|09_|10_|11b_|collector )/ {print}
  $0=="collector_complete=1" {complete=1}
  END {exit !complete}' "$out/report.txt" || {
    echo 'collector FAIL reason=incomplete_capture'; exit 1;
}
if [[ $transport_rc != 0 ]]; then echo 'collector FAIL reason=transport_or_deadline'; exit 1; fi
echo 'collector PASS scope=complete_capture functional_acceptance=pending'

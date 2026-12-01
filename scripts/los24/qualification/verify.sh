#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Read-only Android shell snapshot. Run via adb shell sh -s < rendered script.
# No service starts, settings writes, playback, log clearing or private values.
set +x
export LC_ALL=C
state() { printf '%s=%s\n' "$1" "$2"; }
prop() {
    value=$(getprop "$1" 2>/dev/null)
    case "$value" in "$2"|"$3"|"$4") state "$1" "$value";; *) state "$1" UNEXPECTED_OR_UNAVAILABLE;; esac
}
number() {
    if [ -r "$2" ]; then
        value=$(cat "$2" 2>/dev/null)
        case "$value" in ''|*[!0-9-]*) state "$1" UNAVAILABLE;; *) state "$1" "$value";; esac
    else state "$1" UNAVAILABLE; fi
}
state verifier read-only
state shell_uid "$(id -u)"
hash_file() {
    if [ -r "$2" ]; then
        actual=$(sha256sum < "$2" | cut -d' ' -f1)
        state "file_sha256.$1" "$actual"
        if [ "$actual" = "$3" ]; then state "file_match.$1" 1; else state "file_match.$1" 0; fi
    else state "file_match.$1" UNAVAILABLE; fi
}
@FILE_RULES@
for spec in 'ro.debuggable 0' 'ro.adb.secure 1' 'ro.build.type user' 'ro.secure 1' 'ro.force.debuggable 0' \
    'sys.boot_completed 1' 'ro.boot.slot_suffix _a' 'ro.crypto.state encrypted' 'ro.crypto.type file' \
    'ro.vendor.a9.data.mode real-wrapped' 'vendor.a9.data.ready 1' 'vendor.a9.sensors.ready 1' \
    'vendor.a9.audio.ready 1' 'vendor.a9ml.wifi.session.state serving' 'vendor.a9ml.wifi.android.ready 1'; do
    set -- $spec; prop "$1" "$2" '' ''
done
enforce=$(getenforce 2>/dev/null)
case "$enforce" in Enforcing|Permissive) state selinux "$enforce";; *) state selinux UNAVAILABLE;; esac
if [ -r /sys/fs/selinux/policy ]; then
    state running_policy_sha256 "$(sha256sum < /sys/fs/selinux/policy | cut -d' ' -f1)"
    # First two ebitmaps of the selected policy-v30 binary: policycaps then
    # permissive domains. Count each 32-bit half exactly; no AWK 64-bit loss.
    head -c 4096 /sys/fs/selinux/policy 2>/dev/null | od -An -tu4 -v | awk '
    {for(i=1;i<=NF;i++) a[++n]=$i}
    function fail(){print "permissive_domains=UNAVAILABLE";exit}
    function bits(x, c){c=0;while(x>0){c+=x%2;x=int(x/2)}return c}
    END {
        if(a[1]!=4185718668 || a[2]!=8 || a[3]!=1277183315 || a[4]!=2020961897 || a[5]!=30) fail()
        p=9;count=0
        for(map=0;map<2;map++) {
            if(p+2>n || a[p]!=64) fail()
            nodes=a[p+2];p+=3
            if(nodes>int((n-p+1)/3)) fail()
            for(j=0;j<nodes;j++){if(map==1)count+=bits(a[p+1])+bits(a[p+2]);p+=3}
        }
        print "permissive_domains=" count
    }'
else state permissive_domains UNAVAILABLE; fi
found=0
for file in /system/bin/su /system/xbin/su /vendor/bin/su /sbin/su /sbin/magisk /system/bin/magisk /vendor/bin/a9ml-adbd /adb_keys /vendor/etc/adb_keys; do
    if [ -e "$file" ] || [ -L "$file" ]; then found=$((found+1)); fi
done
if command -v su >/dev/null 2>&1; then found=$((found+1)); fi
state forbidden_readable_paths "$found"
if package=$(pm path com.topjohnwu.magisk 2>/dev/null); then
    if [ -n "$package" ]; then state magisk_app_installed 1; else state magisk_app_installed 0; fi
else state magisk_app_installed UNAVAILABLE; fi
if processes=$(ps -A -o NAME 2>/dev/null); then
    printf '%s\n' "$processes" | awk '/^(magisk.*|supersu|daemonsu|a9ml-adbd)$/ {n++} END {print "forbidden_processes="n+0}'
else state forbidden_processes UNAVAILABLE; fi
# The rendered rules come from the exact validated final init/APEX inventory.
getprop | awk '
BEGIN {
@SERVICE_RULES@
}
/^\[init.svc\./ {
    gsub(/[\[\]]/,"");split($0,p,": ");name=substr(p[1],10);status=p[2]
    if(!(name in expected)){unknown++;next}
    if(status!="running" && status!="stopped" && status!="restarting" && status!="stopping"){bad++;next}
    print "service."name"="status
    if(status=="restarting" || (expected[name]=="disabled" && status=="running"))bad++
    seen++
}
END {print "init_services_seen="seen+0;print "unexpected_init_services="unknown+0;print "init_service_errors="bad+0}'
if text=$(cmd wifi status 2>/dev/null); then
    printf '%s\n' "$text" | awk '/Wifi is enabled/{enabled=1}/Wifi is connected/{connected=1}/Wifi is/{seen=1}
    END {if(!seen){print "wifi_enabled=UNAVAILABLE";print "wifi_connected=UNAVAILABLE"}else{print "wifi_enabled="enabled+0;print "wifi_connected="connected+0}}'
else state wifi_enabled UNAVAILABLE;state wifi_connected UNAVAILABLE; fi
if text=$(dumpsys bluetooth_manager 2>/dev/null); then
    printf '%s\n' "$text" | awk '/state: ON|state=ON|mState=12|state: 12/{on=1}/state:|state=|mState=/{seen=1}
    END {print "bluetooth_on="(seen?on+0:"UNAVAILABLE")}'
else state bluetooth_on UNAVAILABLE; fi
if text=$(dumpsys sensorservice 2>/dev/null); then
    printf '%s\n' "$text" | awk '/Sensor List:/{list=1;seen=1;next}/Fusion States:|Recent Sensor events:|Active sensors:/{list=0}
    list && /0x[0-9a-fA-F]+.*\|/{sensors++}
    END {print "reported_sensor_count="(seen?sensors+0:"UNAVAILABLE")}'
else state reported_sensor_count UNAVAILABLE; fi
for path in /sys/class/drm/card*-*/eink/status; do
    [ -r "$path" ] || continue
    awk '{for(i=1;i<NF;i++)if($i~/^(enable|waveform|template|updates|frames|dry|aborted|stall_fault|rail_fault|commit_fail|aborts)$/ && $(i+1)~/^[0-9]+$/)print "eink."$i"="$(i+1)}' "$path"
done
if text=$(dumpsys power 2>/dev/null); then
    printf '%s\n' "$text" | awk '/mWakefulness=/{split($0,a,"=");gsub(/[[:space:]]/,"",a[2]);if(a[2]~/^(Awake|Asleep|Dozing|Dreaming)$/)print "wakefulness="a[2]}'
fi
if text=$(dumpsys display 2>/dev/null); then
    printf '%s\n' "$text" | awk '/mGlobalDisplayState=/{split($0,a,"=");gsub(/[[:space:]]/,"",a[2]);if(a[2]~/^(ON|OFF|DOZE|DOZE_SUSPEND)$/)print "display_state="a[2]}'
fi
if text=$(dumpsys media.audio_flinger 2>/dev/null); then
    printf '%s\n' "$text" | awk '/Standby: (yes|no)/{threads++;if($0~/Standby: no/)awake++}
    END {print "audio_output_threads="threads+0;print "audio_nonstandby_threads="awake+0}'
else state audio_nonstandby_threads UNAVAILABLE; fi
pcm_seen=0;pcm_running=0
for path in /proc/asound/card*/pcm*p/sub*/status; do
    [ -r "$path" ] || continue
    pcm_seen=$((pcm_seen+1))
    if grep -q 'state: RUNNING' "$path"; then pcm_running=$((pcm_running+1)); fi
done
state audio_playback_status_files "$pcm_seen";state audio_running_playback_pcm "$pcm_running"
if crashes=$(logcat -b crash -d -v brief 2>/dev/null); then
    printf '%s\n' "$crashes" | awk '/FATAL EXCEPTION|Fatal signal|Abort message:/{n++} END {print "crash_events="n+0}'
else state crash_events UNAVAILABLE; fi
for field in success fail failed_freeze failed_prepare failed_suspend failed_suspend_late failed_suspend_noirq failed_resume failed_resume_early failed_resume_noirq; do
    number "suspend.$field" "/sys/power/suspend_stats/$field"
done
if [ -r /sys/kernel/debug/suspend_stats ]; then
    awk '$1~/^(success:|fail:|failed_freeze:|failed_prepare:|failed_suspend:|failed_resume:)$/ && $2~/^[0-9]+$/ {gsub(/:/,"",$1);print "suspend."$1"="$2}' /sys/kernel/debug/suspend_stats
fi
number battery_capacity /sys/class/power_supply/battery/capacity
battery=$(cat /sys/class/power_supply/battery/status 2>/dev/null)
case "$battery" in Charging|Discharging|Full|'Not charging') state battery_status "$battery";; *) state battery_status UNAVAILABLE;; esac
number usb_online /sys/class/power_supply/usb/online
udcs=0
for path in /sys/class/udc/*/state; do
    [ -r "$path" ] || continue;udcs=$((udcs+1));udc=$(cat "$path" 2>/dev/null)
    case "$udc" in configured|attached|powered|default|addressed|suspended|'not attached') state udc_state "$udc";; *) state udc_state UNAVAILABLE;; esac
done
state udc_count "$udcs"
awk '$2=="/data" {seen++;if($3=="f2fs")f2fs++;if($1~/^\/dev\/block\/dm-/)dm++}
END {print "data_mounts="seen+0;print "data_f2fs="f2fs+0;print "data_dm_backed="dm+0}' /proc/mounts
if [ -r /vendor/etc/fstab.default ]; then
    awk '$0!~/^[[:space:]]*#/ && $2=="/data" {n++;if($0~/fileencryption=.*wrappedkey/)wrapped++;if($0~/metadata_encryption=/)metadata++}
    END {print "data_fstab_entries="n+0;print "wrapped_fbe_fstab="wrapped+0;print "metadata_encryption_fstab="metadata+0}' /vendor/etc/fstab.default
fi
prop sys.user.0.ce_available true false ''
if text=$(cmd user is-user-unlocked 0 2>/dev/null); then
    case "$text" in true|false) state user0_unlocked "$text";; *) state user0_unlocked UNAVAILABLE;; esac
else state user0_unlocked UNAVAILABLE; fi
awk '{print "uptime_seconds="int($1)}' /proc/uptime
# btime is a boot event timestamp, not a persistent device identifier.
awk '$1=="btime" {print "boot_started_epoch="$2}' /proc/stat
echo 'pin_unlock_proof=MANUAL_REQUIRED'
echo 'optical_eink_aod_proof=MANUAL_REQUIRED'

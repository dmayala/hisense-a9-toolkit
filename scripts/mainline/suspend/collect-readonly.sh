#!/system/bin/sh
# One read-only snapshot. Run manually in agent's existing privileged shell.
# No property/service changes, mounts, tracing, wake locks, PM writes or alarms.
# A9_SUSPEND_ROOT is a host-fixture prefix only; omit it on the phone.
set -eu
R=${A9_SUSPEND_ROOT:-}
export LC_ALL=C
FILTER='
function known(s) {
 return s ~ /^(a9ml_test_awake|a9ml_idle2_awake|android0|alarmtimer|PowerManagerService[.]Display|PowerManagerService[.]WakeLocks|PowerManagerService[.]Booting|wlan|wlan_wow|qcom_rx_wakelock|pm8xxx_pwrkey|qpnp_rtc|rtc0|eventpoll|sync|timerfd|4a8c000[.]serial|4e00000[.]usb|4ef8800[.]usb|17c10000[.]watchdog|phy0)$/
}
function tag(s) {
 return known(s) || s ~ /^(ActivityManager-Sleep|WifiSuspend|WifiSuspendProtected|WifiLock|WifiConnectivityManager|WifiScanner|AudioMix|AudioIn|AudioOffload|NetworkStats|SyncManager|RILJ|RILJ_ACK_WL|NlpWakeLock|NlpCollectorWakeLock|[*]alarm[*])$/ || s == "*alarm*"
}
function num(s) { return s ~ /^[0-9]+$/ }
function dev(s) {
 if (s ~ /^(phy0|4e00000[.]usb|4ef8800[.]usb|4a8c000[.]serial|17c10000[.]watchdog|alarmtimer)$/) return s
 return "other"
}
mode=="wake" && $1=="name" { header=1; next }
mode=="wake" && $1=="__INCOMPLETE" { incomplete++; next }
mode=="wake" && header && NF==10 {
 valid=1; for(i=2;i<=10;i++) if(!num($i)) valid=0
 if(!valid) { malformed++; next }
 rows++; active+=($6+0>0)
 if(known($1)) {
  printf "source=%s activations=%s events=%s wakeups=%s expirations=%s active_ms=%s total_ms=%s max_ms=%s last_change_ms=%s prevent_ms=%s\n",$1,$2,$3,$4,$5,$6,$7,$8,$9,$10
 } else { other++; otheractive+=($6+0>0) }
 next
}
mode=="wake" && NF { malformed++ }
mode=="locks" {
 for(i=1;i<=NF;i++) { n++; if(known($i)) held[$i]++; else unknown++ }
}
mode=="power" && /__COLLECT_RC=/ { split($0,a,"="); rc=(num(a[2])?a[2]:"unavailable"); next }
mode=="power" && /^[ \t]*Wake Locks: size=[0-9]+/ {
 inwake=1; seen=1; s=$0; sub(/^.*size=/,"",s); sub(/[^0-9].*$/,"",s); reported=s; next
}
mode=="power" {
 if(inwake && NF && $0 !~ /^[ \t]/) inwake=0
 if(inwake && /[A-Z_]+_WAKE_LOCK/) {
  locks++; s=$0; q=sprintf("%c",39); start=index(s,q); quote=q
  if(!start) { quote=sprintf("%c",34); start=index(s,quote) }
  if(start) { s=substr(s,start+1); end=index(s,quote); s=substr(s,1,end-1) } else s=""
  if(tag(s)) { tags[s]++; if(/ DISABLED/) disabled[s]++ } else { otherlocks++; if(/ DISABLED/) otherdisabled++ }
 }
 if(match($0,/mWakefulness=(Awake|Asleep|Dozing|Dreaming)/)) {
  s=substr($0,RSTART,RLENGTH); print s
 }
 if(match($0,/mHolding(WakeLock|Display)SuspendBlocker=(true|false)/)) print substr($0,RSTART,RLENGTH)
 if(match($0,/m(HalAutoSuspendModeEnabled|WakefulnessChanging|StayOn|IsPowered)=(true|false)/)) print substr($0,RSTART,RLENGTH)
 # Native PowerManagerService suspend blockers, references only.
 if(match($0,/PowerManagerService[.](WakeLocks|Display|Booting): ref count=[0-9]+/)) print substr($0,RSTART,RLENGTH)
}
mode=="stats" {
 s=$0; gsub(/^[ \t]+/,"",s)
 if(s ~ /^(success|fail|failed_freeze|failed_prepare|failed_suspend|failed_suspend_late|failed_suspend_noirq|failed_resume|failed_resume_early|failed_resume_noirq):[ \t]*[0-9]+$/) {
  gsub(/[ \t]+/,"",s); print s; n++
 }
 if(s ~ /^last_failed_dev:/) { sub(/^last_failed_dev:[ \t]*/,"",s); if(s!="") print "last_failed_dev=" dev(s); else pending=1 }
 else if(pending && NF) { print "last_failed_dev=" dev($1); pending=0 }
 if(s ~ /^last_failed_errno:/) { sub(/^last_failed_errno:[ \t]*/,"",s); if(s ~ /^-?[0-9]+$/) print "last_failed_errno=" s }
 if(s ~ /^last_failed_step:/) { sub(/^last_failed_step:[ \t]*/,"",s); if(s ~ /^(freeze|prepare|suspend|suspend_late|suspend_noirq|resume|resume_early|resume_noirq)$/) print "last_failed_step=" s }
}
END {
 if(mode=="wake") printf "header=%d rows=%d active_elapsed_positive=%d other_rows=%d other_active=%d incomplete=%d malformed=%d\n",header,rows,active,other,otheractive,incomplete,malformed
 if(mode=="locks") {
  for(s in held) printf "held_tag=%s count=%d\n",s,held[s]
  printf "held_total=%d held_other=%d\n",n,unknown
 }
 if(mode=="power") {
  for(s in tags) printf "wake_lock_tag=%s count=%d disabled=%d\n",s,tags[s],disabled[s]
  printf "power_rc=%s wake_lock_header=%d reported=%s parsed=%d other_tags=%d other_disabled=%d\n",(rc==""?"unavailable":rc),seen,(reported==""?"unavailable":reported),locks,otherlocks,otherdisabled
 }
 if(mode=="stats") printf "numeric_stats=%d\n",n
}'
filter() { awk -v mode="$1" "$FILTER"; }
numeric() {
    value=
    if [ -r "$R$2" ] && IFS= read -r value < "$R$2"; then
        case "$value" in ''|*[!0-9-]*) ;; *) printf '%s=%s\n' "$1" "$value"; return;; esac
    fi
    printf '%s=unavailable\n' "$1"
}
printf 'a9_suspend_readonly_v1\n'
for table in /sys/kernel/debug/wakeup_sources /d/wakeup_sources; do
    printf 'table=%s\n' "$table"
    if [ -r "$R$table" ]; then filter wake < "$R$table"; else echo 'available=0'; fi
done
# Always collect the sysfs fallback too: debugfs may be unreadable under policy.
echo 'table=/sys/class/wakeup'
if [ -r "$R/sys/class/wakeup" ] && [ -x "$R/sys/class/wakeup" ]; then echo 'class_accessible=1'; else echo 'class_accessible=0'; fi
{
    echo 'name activations events wakeups expirations active_ms total_ms max_ms last_change_ms prevent_ms'
    for node in "$R"/sys/class/wakeup/wakeup*; do
        [ -d "$node" ] || continue
        name=
        if ! IFS= read -r name 2>/dev/null < "$node/name"; then echo __INCOMPLETE; continue; fi
        row=$name
        good=1
        for field in active_count event_count wakeup_count expire_count active_time_ms total_time_ms max_time_ms last_change_ms prevent_suspend_time_ms; do
            value=
            if ! IFS= read -r value 2>/dev/null < "$node/$field"; then good=0; break; fi
            case "$value" in ''|*[!0-9]*) good=0; break;; esac
            row="$row $value"
        done
        if [ "$good" = 1 ]; then printf '%s\n' "$row"; else echo __INCOMPLETE; fi
    done
} | filter wake
echo 'table=/sys/power/wake_lock'
if [ -r "$R/sys/power/wake_lock" ]; then filter locks < "$R/sys/power/wake_lock"; else echo 'available=0'; fi
echo 'table=suspend_stats'
for field in success fail failed_freeze failed_prepare failed_suspend failed_suspend_late failed_suspend_noirq failed_resume failed_resume_early failed_resume_noirq; do
    numeric "$field" "/sys/power/suspend_stats/$field"
done
for field in last_failed_dev last_failed_errno last_failed_step; do
    if [ -r "$R/sys/power/suspend_stats/$field" ]; then
        { printf '%s: ' "$field"; cat "$R/sys/power/suspend_stats/$field"; } | filter stats
    fi
done
for table in /sys/kernel/debug/suspend_stats /d/suspend_stats; do
    if [ -r "$R$table" ]; then printf 'table=%s\n' "$table"; filter stats < "$R$table"; fi
done
for field in state mem_sleep autosleep; do
    printf '%s=' "$field"
    if [ -r "$R/sys/power/$field" ]; then
        awk '{for(i=1;i<=NF;i++) if($i ~ /^\[?(freeze|mem|disk|standby|s2idle|shallow|deep|off)\]?$/) printf "%s ",$i; print ""}' "$R/sys/power/$field"
    else echo unavailable; fi
done
for pair in cpuidle_off:/sys/module/cpuidle/parameters/off watchdog_guard:/sys/module/qcom_wdt/parameters/a9_guard; do
    value=
    if [ -r "$R${pair#*:}" ]; then IFS= read -r value < "$R${pair#*:}" || :; fi
    case "$value" in Y|y|1) value=1;; N|n|0) value=0;; *) value=unavailable;; esac
    printf '%s=%s\n' "${pair%%:*}" "$value"
done
echo 'table=cpu0_idle'
for state in state0 state1 state2; do
    for field in usage time rejected disable s2idle/usage s2idle/time; do
        numeric "cpu0_${state}_$field" "/sys/devices/system/cpu/cpu0/cpuidle/$state/$field"
    done
done
echo 'table=power'
# Bound binder wait; stdout is sanitized in-stream and never saved raw.
{ if timeout 10 dumpsys power 2>/dev/null; then rc=0; else rc=$?; fi; printf '\n__COLLECT_RC=%s\n' "$rc"; } | filter power
echo 'table=service_states'
for service in system_suspend a9ml_wifi_session a9ml_usb a9_eink_compat a9ml-stock-radio-prepare a9ml-cellular-prepare adbd vendor.qcrild vendor.qcrild2; do
    value=$(getprop "init.svc.$service" 2>/dev/null)
    case "$value" in running|stopped|restarting|stopping) ;; *) value=unavailable;; esac
    printf '%s=%s\n' "$service" "$value"
done
# Counts only: never expose PIDs, command lines or FD targets.
holders=0
for proc in "$R"/proc/[0-9]*; do
    found=0
    for fd in "$proc"/fd/*; do
        target=$(readlink "$fd" 2>/dev/null) || continue
        [ "$target" != /dev/cpu_dma_latency ] || found=1
    done
    holders=$((holders + found))
done
printf 'cpu_latency_fd_holders_visible=%s\n' "$holders"
echo 'snapshot_end=1'

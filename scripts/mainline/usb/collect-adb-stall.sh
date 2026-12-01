#!/system/bin/sh
# Read-only, one-shot snapshot. agent runs this through an existing root channel.
# stdout only: no adb, writes, mounts, tracing changes, reconnects or wake votes.
# USB_DIAG_ROOT is only for host fixtures. Never print raw logs/properties/FDs.
R=${USB_DIAG_ROOT:-}
logs=0
case "${1:-}" in
    '') ;;
    --logs) logs=1 ;;
    *) echo 'usage: collect-adb-stall.sh [--logs]' >&2; exit 2 ;;
esac

# Builtin reads avoid one dynamically linked cat process per Android process
# and per sysfs field. Read only the first line of these scalar files.
scalar() {
    scalar_value=
    [ -r "$1" ] || return 1
    { IFS= read -r scalar_value < "$1"; } 2>/dev/null
    [ -n "$scalar_value" ]
}

stamp() {
    local first rest
    if { read -r first rest < "$R/proc/uptime"; } 2>/dev/null; then
        case "$first" in ''|*[!0-9.]*) ;; *) printf '%s=%s\n' "$1" "$first" ;; esac
    fi
}

value() {
    local label=$1 file=$2 v
    if [ -r "$file" ]; then
        # Every admitted value is an enum or a single number, never free text.
        scalar "$file"; v=$scalar_value
        case "$v" in
            ''|*[!a-zA-Z0-9_.\ -]*) printf '%s=unavailable\n' "$label" ;;
            *) printf '%s=%s\n' "$label" "$v" ;;
        esac
    else
        printf '%s=unavailable\n' "$label"
    fi
}

# /proc/sys numeric handlers return EOF once the file position is nonzero.
# mksh read consumes a byte at a time and can retain only the first digit.
# Keep these two reads buffered; do not use scalar() on sysctl files.
number() {
    local v
    v=$(awk 'NR==1 {print; exit}' "$2" 2>/dev/null)
    case "$v" in
        ''|*[!0-9]*) printf '%s=unavailable\n' "$1" ;;
        *) printf '%s=%s\n' "$1" "$v" ;;
    esac
}

pm() {
    local label=$1 base=$2 attr
    for attr in control runtime_status runtime_usage runtime_active_time runtime_suspended_time autosuspend_delay_ms wakeup; do
        value "$label.$attr" "$base/power/$attr"
    done
}

printf 'usb_stall_snapshot_version=3\n'
stamp uptime_seconds
printf 'logs_requested=%s\n' "$logs"
for prop in sys.usb.configfs sys.usb.ffs.ready init.svc.adbd init.svc.a9ml_usb; do
    v=$(getprop "$prop" 2>/dev/null)
    case "$v" in
        0|1|2|running|stopped|restarting) printf '%s=%s\n' "$prop" "$v" ;;
        *) printf '%s=unavailable\n' "$prop" ;;
    esac
done
value android_usb_state "$R/sys/class/android_usb/android0/state"
g="$R/config/usb_gadget/g1"
if [ -r "$g/UDC" ]; then
    if scalar "$g/UDC"; then echo gadget_bound=1; else echo gadget_bound=0; fi
fi
for f in adb mtp ptp; do
    value "ffs.$f.descriptors_ready" "$g/functions/ffs.$f/ready"
    for ep in ep0 ep1 ep2; do
        if [ -e "$R/dev/usb-ffs/$f/$ep" ]; then echo "ffs.$f.$ep=present"; else echo "ffs.$f.$ep=absent"; fi
    done
done
i=0
for udc in "$R"/sys/class/udc/*; do
    [ -d "$udc" ] || continue
    i=$((i+1))
    for attr in state current_speed maximum_speed; do value "udc.$i.$attr" "$udc/$attr"; done
done
echo "udc_count=$i"
for dev in "$R/sys/bus/platform/devices/4e00000.usb" "$R/sys/bus/platform/devices/4ef8800.usb" "$R/sys/bus/platform/devices/1613000.phy"; do
    case "$dev" in
        */4e00000.usb) label=dwc3 ;;
        */4ef8800.usb) label=qcom_glue ;;
        *) label=qusb2 ;;
    esac
    pm "$label" "$dev"
done
for attr in success fail failed_freeze failed_suspend failed_resume last_failed_errno; do
    value "suspend.$attr" "$R/sys/power/suspend_stats/$attr"
done
awk '/^(MemAvailable|Slab|SUnreclaim|Dirty|Writeback):/ {print "memory." $1 " " $2 " kB"}' "$R/proc/meminfo" 2>/dev/null
number aio_current "$R/proc/sys/fs/aio-nr"
number aio_max "$R/proc/sys/fs/aio-max-nr"
awk '$1 == "android0" {for(i=2;i<=NF;i++) if($i !~ /^[0-9]+$/) next; print "android0_wakeup_stats=" substr($0,index($0,$2)); found=1} END {if(!found) print "android0_wakeup_stats=unavailable"}' "$R/sys/kernel/debug/wakeup_sources" 2>/dev/null

# Include only the USB-related IRQ counters, never arbitrary interrupt names.
awk '/dwc3|qusb|hs_phy|ss_phy/ {sum=0; for(i=2;i<=NF && $i ~ /^[0-9]+$/;i++) sum+=$i; print "usb_irq_counter=" sum}' "$R/proc/interrupts" 2>/dev/null

# The transfer_type callback alone reads software EP_ENABLED/descriptor state
# under the DWC3 spinlock. No MMIO or PM vote. Every other DWC3 debugfs file is
# deliberately excluded. Endpoint numbers are controller slots, not identities.
for endpoint in "$R"/sys/kernel/debug/usb/4e00000.usb/ep[0-9]*; do
    [ -d "$endpoint" ] || continue
    slot=${endpoint##*/}
    case "$slot" in ep[0-9]in|ep[0-9]out|ep[0-9][0-9]in|ep[0-9][0-9]out) ;; *) continue ;; esac
    if scalar "$endpoint/transfer_type"; then
        case "$scalar_value" in
            control|bulk|interrupt|isochronous) kind=$scalar_value ;;
            --) kind=disabled ;;
            *) kind=unavailable ;;
        esac
    else kind=unavailable; fi
    printf 'dwc3.%s.transfer_type=%s\n' "$slot" "$kind"
done

# Classify exact known FD targets internally, never emit raw paths, socket
# inode numbers, PID/TID/FD numbers, cmdline, environ, maps or syscall registers.
fd_kind() {
    local target
    target=$(readlink "$1" 2>/dev/null)
    case "$target" in
        /dev/usb-ffs/adb/ep0) fd_category=ffs_adb_ep0 ;;
        /dev/usb-ffs/adb/ep1) fd_category=ffs_adb_ep1 ;;
        /dev/usb-ffs/adb/ep2) fd_category=ffs_adb_ep2 ;;
        'anon_inode:[eventfd]') fd_category=eventfd ;;
        'anon_inode:[eventpoll]') fd_category=eventpoll ;;
        socket:*) fd_category=socket ;;
        '') fd_category=unavailable ;;
        *) fd_category=other ;;
    esac
}

n=0
for proc in "$R"/proc/[0-9]*; do
    scalar "$proc/comm" || continue
    case "$scalar_value" in adbd|a9ml-adbd) ;; *) continue ;; esac
    n=$((n+1))
    awk '/^(State|Threads|VmRSS|VmSize):/ {print "adbd.'"$n"'." $0}' "$proc/status" 2>/dev/null
    t=0
    for task in "$proc"/task/[0-9]*; do
        [ -d "$task" ] || continue
        t=$((t+1)); [ "$t" -le 64 ] || break
        role=other
        if scalar "$task/comm"; then
            case "$scalar_value" in
                adbd|a9ml-adbd) role=main ;;
                UsbFfs-worker) role=usb_worker ;;
                UsbFfs-monitor) role=usb_monitor ;;
                'sync svc '*|sync) role=sync ;;
                'shell svc '*|shell) role=shell ;;
            esac
        fi
        printf 'adbd.%s.thread.%s.role=%s\n' "$n" "$t" "$role"
        value "adbd.$n.thread.$t.wait" "$task/wchan"
        if [ -r "$task/stack" ]; then
            awk -v prefix="adbd.$n.thread.$t.stack=" '{for(i=1;i<=NF;i++) if($i ~ /^[a-zA-Z_][a-zA-Z_0-9.]*\+0x[0-9a-f]+\/0x[0-9a-f]+$/) {sub(/\+.*/,"",$i); print prefix $i}}' "$task/stack" 2>/dev/null
        fi
        # AArch64 syscall numbers only. First argument is used solely to
        # classify a read/write FD; all addresses and other arguments discarded.
        nr= arg= rest=
        syscall=unavailable
        if { read -r nr arg rest < "$task/syscall"; } 2>/dev/null; then
            case "$nr" in
                63) syscall=read ;; 64) syscall=write ;;
                2) syscall=io_submit ;; 4) syscall=io_getevents ;;
                22) syscall=epoll_pwait ;; 73) syscall=ppoll ;;
                98) syscall=futex ;; -1|running) syscall=running ;;
                *) syscall=other ;;
            esac
        fi
        printf 'adbd.%s.thread.%s.syscall=%s\n' "$n" "$t" "$syscall"
        case "$syscall" in read|write)
            # Kernel formats arguments in hex. Validate before shell arithmetic.
            case "$arg" in 0x*) hex=${arg#0x} ;; *) hex= ;; esac
            case "$hex" in ''|*[!0-9a-fA-F]*) fd_category=unavailable ;;
                *) if [ "${#hex}" -le 6 ]; then
                       fd_kind "$proc/fd/$((0x$hex))"
                   else fd_category=unavailable; fi ;;
            esac
            printf 'adbd.%s.thread.%s.syscall_fd_kind=%s\n' "$n" "$t" "$fd_category"
            ;;
        esac
    done
    # FD metadata does not open an endpoint or consume eventfd/FunctionFS data.
    # Counts are observations, not proof that an endpoint is enabled or queued.
    f=0
    for fd in "$proc"/fd/[0-9]*; do
        [ -L "$fd" ] || continue
        f=$((f+1)); [ "$f" -le 128 ] || break
        fd_kind "$fd"
        printf 'adbd.%s.fd.%s.kind=%s\n' "$n" "$f" "$fd_category"
        if [ "$fd_category" = eventfd ]; then
            awk -v prefix="adbd.$n.fd.$f.eventfd_count_hex=" '$1=="eventfd-count:" && $2 ~ /^[0-9a-fA-F]+$/ {print prefix $2}' "$proc/fdinfo/${fd##*/}" 2>/dev/null
        fi
    done
    printf 'adbd.%s.fd_scan_limit=128\n' "$n"
done
echo "adbd_process_count=$n"
stamp fast_end_uptime_seconds

if [ "$logs" = 1 ]; then
# Emit event categories/counts and kernel timestamps only. A log line may
# contain a USB serial, MAC, file name or data; never pass it through.
{ timeout 2 dmesg 2>/dev/null; printf "\nUSB_DIAG_LOG_RC %s\n" "$?"; } | awk '
$1=="USB_DIAG_LOG_RC" && $2 ~ /^[0-9]+$/ {print "kernel_log_rc=" $2; next}
function event(kind) {
    counts[kind]++
    time="unknown"
    if ($1=="[" && $2 ~ /^[0-9.]+\]$/) {time=$2;sub(/\]$/,"",time)}
    else if ($1 ~ /^\[[0-9.]+\]$/) {time=$1;gsub(/[][]/,"",time)}
    last[kind]=time
    for(j=1;j<NF;j++) if($j=="error" && $(j+1) ~ /^-[0-9]+$/) err[kind]=$(j+1)
}
/PM: suspend entry/ {event("suspend_entry")}
/PM: suspend exit/ {event("suspend_exit")}
/HS-PHY not in L2/ {event("phy_not_l2")}
/failed to enable ep0/ {event("ep0_enable_failed")}
/(dwc3|4e00000.usb|4ef8800.usb)/ && /failed to resume/ {event("usb_pm_resume_failed")}
/not queued to ep0/ {event("ep0_cancel_not_queued")}
/(dwc3|qusb|functionfs|f_fs)/ && /(timed out|timeout)/ {event("usb_timeout")}
/(dwc3|qusb|functionfs|f_fs)/ && /(BUSERR|bus error)/ {event("usb_bus_error")}
/(dwc3|qusb|functionfs|f_fs)/ && /(failed|error)/ {event("usb_other_error")}
/(arm-smmu|iommu)/ && /(fault|Unhandled)/ {event("iommu_fault")}
/A9USB_R20 restore/ {event("qscratch_restore")}
/Out of memory:|oom-kill:/ {event("oom")}
END {for(k in counts) print "kernel." k ".count=" counts[k] " last_seconds=" last[k] ((k in err) ? " last_errno=" err[k] : "")}'

# Read existing logs without enabling verbose USB tracing (which can include
# commands/data). Keep only categories, never the original message or tag text.
{ timeout 2 logcat -d -b main,system,crash -v brief -t 512 -s adbd:V android.hardware.usb.gadget-service.a9:V 2>/dev/null; printf "\nUSB_DIAG_LOG_RC %s\n" "$?"; } | awk '
$1=="USB_DIAG_LOG_RC" && $2 ~ /^[0-9]+$/ {print "logcat_rc=" $2; next}
/failed to submit read/ {c["aio_read_submit_failed"]++}
/failed to submit write/ {c["aio_write_submit_failed"]++}
/io_getevents failed/ {c["aio_reap_failed"]++}
/read failed/ {c["usb_read_failed"]++}
/write failed/ {c["usb_write_failed"]++}
/monitor thread finished/ {c["ffs_monitor_finished"]++}
/FUNCTIONFS_DISABLE/ {c["ffs_disable"]++}
/FUNCTIONFS_UNBIND/ {c["ffs_unbind"]++}
/setCurrentUsbFunctions/ {c["hal_function_switch"]++}
/waiting to re-bind/ {c["hal_rebind"]++}
/failed|error/ {
    if (/Cannot allocate memory/) c["errno_enomem"]++
    if (/Cannot send after transport endpoint shutdown/) c["errno_eshutdown"]++
    if (/No such device/) c["errno_enodev"]++
    if (/Input\/output error/) c["errno_eio"]++
    if (/Operation not permitted|Permission denied/) c["errno_permission"]++
}
END {for(k in c) print "logcat." k ".count=" c[k]}'
else
    echo kernel_log_rc=skipped
    echo logcat_rc=skipped
fi
stamp end_uptime_seconds
echo usb_stall_snapshot_complete=1

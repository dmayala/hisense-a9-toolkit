#!/system/bin/sh
# Owner-run one-shot read-only discriminator. Requires the software_state patch.
# Default: software/counters only. --registers opts into the gated read-only
# hardware_state node (temporary in-use pin, no resume or register writes).
# No host client, tracing, endpoint opens, mounts or signals.
R=${USB_DIAG_ROOT:-}
HERE=${0%/*}
registers=0
events_only=0
case "$#:${1:-}" in
    0:) ;;
    1:--registers) registers=1 ;;
    1:--events-only) events_only=1 ;;
    *) exit 2 ;;
esac

stamp() {
    local first rest
    if { read -r first rest < "$R/proc/uptime"; } 2>/dev/null; then
        case "$first" in ''|*[!0-9.]*) ;; *) printf '%s=%s\n' "$1" "$first" ;; esac
    fi
}

directory=
for candidate in "$R/sys/kernel/debug/usb/4e00000.usb" "$R/d/usb/4e00000.usb"; do
    [ -d "$candidate" ] || continue
    directory=$candidate
    break
done
available=0
for file in "$directory"/ep[0-9]*out/software_state; do
    [ -n "$directory" ] && [ -r "$file" ] && available=1
done
printf 'out_queue_capture_version=5\nsoftware_state_available=%s\nregisters_requested=%s\n' "$available" "$registers"
if [ "$available" != 1 ]; then
    # Inspect this process's mount namespace, never mount debugfs ourselves.
    # Missing/denied/empty mountinfo is unknown, not evidence of no mount.
    mount_state=unknown
    if [ -r "$R/proc/self/mountinfo" ]; then
        mount_state=$(awk '
        {for(i=7;i<=NF;i++)if($i=="-" && i+3<=NF){
            valid=1;if($(i+1)=="debugfs")mounted=1;break}}
        END {print mounted ? "mounted" : valid ? "not_mounted" : "unknown"}
        ' "$R/proc/self/mountinfo" 2>/dev/null)
    fi
    case "$mount_state" in
        not_mounted) reason=debugfs_not_mounted ;;
        mounted) reason=software_state_missing_or_unreadable ;;
        *) reason=debugfs_mount_state_unavailable ;;
    esac
    printf 'software_state_unavailable_reason=%s\n' "$reason"
    exit 2
fi

queues() {
    local file slot
    stamp "queue.$1.uptime_seconds"
    for file in "$directory"/ep[0-9]*out/software_state; do
        [ -r "$file" ] || continue
        slot=${file%/software_state}; slot=${slot##*/}
        case "$slot" in ep[0-9]out|ep[0-9][0-9]out) ;; *) continue ;; esac
        awk -v prefix="queue.$1.$slot." '
        BEGIN {n=split("software_state_version ring_data_slots ring_alloc_slots active flags pending started cancelled limited trbs pending_sgs first_trbs first_sgs first_mapped first_length first_actual ring_present enqueue dequeue hwo hwo_ioc hwo_chain indices_valid window_slots window_hwo outside_hwo head_present head_matches_request head_hwo head_ioc head_chain head_type head_remaining head_status link_hwo link_type link_target_valid resource_index software_connected software_pullups software_suspended software_link_state pending_events event_buffer_present event_pending event_count event_lpos event_length",k," ");for(i=1;i<=n;i++)allowed[k[i]]=1}
        {for(i=1;i<=NF;i++){if(split($i,a,"=")!=2 || !(a[1] in allowed) || a[2]!~/^[0-9]+$/){bad=1;break}}}
        !bad {for(i=1;i<=NF;i++){split($i,a,"=");print prefix a[1] "=" a[2]}}
        END {if(bad)print prefix "malformed=1"}' "$file" 2>/dev/null
    done
}

command_nodes=0
hardware_nodes=0
for file in "$directory"/ep[0-9]*out/command_state; do
    [ -r "$file" ] && command_nodes=1
done
for file in "$directory"/ep[0-9]*out/hardware_state; do
    [ -r "$file" ] && hardware_nodes=1
done
printf 'command_state_node_available=%s\nhardware_state_node_available=%s\n' "$command_nodes" "$hardware_nodes"

parse_diagnostic() {
    awk -v prefix="$2" -v keys="$3" '
    BEGIN {n=split(keys,k," ");for(i=1;i<=n;i++)allowed[k[i]]=1}
    {for(i=1;i<=NF;i++){if(split($i,a,"=")!=2 || !(a[1] in allowed) || a[2]!~/^[0-9]+$/){bad=1;break}}}
    !bad {for(i=1;i<=NF;i++){split($i,a,"=");print prefix a[1] "=" a[2]}}
    END {if(bad)print prefix "malformed=1"}' "$1" 2>/dev/null
}

diagnostics() {
    local endpoint slot kind
    stamp "diagnostic.$1.uptime_seconds"
    for endpoint in "$directory"/ep[0-9]*in "$directory"/ep[0-9]*out; do
        [ -d "$endpoint" ] || continue
        slot=${endpoint##*/}
        case "$slot" in ep[0-9]in|ep[0-9][0-9]in|ep[0-9]out|ep[0-9][0-9]out) ;; *) continue ;; esac
        kind=
        { IFS= read -r kind < "$endpoint/transfer_type"; } 2>/dev/null
        [ "$kind" = bulk ] || continue
        if [ -r "$endpoint/command_state" ]; then
            parse_diagnostic "$endpoint/command_state" "command.$1.$slot." "command_state_version record_available counter_epoch_ns commands updates update_polled update_polled_ok update_unconfirmed update_errors update_timeouts update_status_errors starts ends last_update_ns last_update_polls last_update_errno last_update_status_valid last_update_status last_update_resource prepares reclaims enqueue_wraps dequeue_wraps ring_resets transfer_events last_transfer_ns last_transfer_type last_transfer_status skipped successful_starts last_start_ns last_start_dequeue last_start_resource start_reclaims start_skips start_dequeue_wraps"
        fi
        if [ "$registers" = 1 ] && [ -r "$endpoint/hardware_state" ]; then
            parse_diagnostic "$endpoint/hardware_state" "hardware.$1.$slot." "hardware_state_version hardware_state_available hardware_state_reason pm_reference_taken hardware_link_state hardware_speed hardware_frame device_halted core_idle rx_fifo_empty device_not_ready run_stop core_soft_reset endpoint_enabled phy_susphy phy_enblslpm hardware_event_count event_irq_masked event_ehb hardware_event_size hardware_cmd_type hardware_cmd_active hardware_cmd_status hardware_cmd_resource imod_interval hardware_imod config_gsnpsid config_gctl config_guctl config_guctl1 config_guctl2 config_gsbuscfg0 config_gsbuscfg1 config_grxthrcfg config_grxfifosiz0 config_gtxfifosiz0 config_gtxfifosiz1 config_clock_gating_disabled"
        fi
    done
}

# Lifetime memory-only accounting; strict schemas prevent raw/unexpected output.
event_diagnostics() {
    local node
    stamp "event.$1.uptime_seconds"
    node="$directory/event_accounting"
    if [ ! -r "$node" ]; then
        printf 'event.%s.available=0\n' "$1"
        return
    fi
    printf 'event.%s.available=1\n' "$1"
    awk -v prefix="event.$1." -v counters="irq_calls irq_pm_deferred irq_pending_skips irq_empty irq_invalid_count event_batches event_copied_bytes event_acked_bytes event_parsed_bytes event_buffer_wraps event_process_calls event_resets event_discarded_bytes event_device event_endpoint event_unknown event_overflow event_erratic out_transfer_events out_reclaims out_updates out_starts out_givebacks out_completed_bytes out_zero out_short out_errors map_calls map_zero map_premapped map_sg_calls map_sg_fail map_single_calls map_single_fail map_invalid_buffer map_ok map_sg_original_nents map_sg_mapped_nents unmap_calls unmap_zero unmap_premapped unmap_sg unmap_single unmap_no_mapping map_duplicate unmap_unmatched map_ledger_overflow map_tracked unmap_tracked map_outstanding map_highwater iommu_map_sg_calls iommu_map_sg_ok iommu_map_sg_fail iommu_unmap_sg_calls smmu_context_faults smmu_global_faults iommu_report_faults ffs_read_entries ffs_async_reads ffs_sync_reads ffs_wait_ep_errors ffs_buffer_fail ffs_req_alloc_fail ffs_req_alloc_ok ffs_req_frees ffs_queue_attempts ffs_queue_ok ffs_queue_errors ffs_usb_callbacks ffs_usb_error ffs_usb_bytes ffs_worker_enter ffs_worker_exit ffs_copy_errors ffs_aio_complete ffs_eventfd_signals ffs_io_errors aio_adbd_getreq aio_adbd_alloc_fail aio_adbd_slots_fail aio_adbd_submit_one aio_adbd_submit_ok aio_adbd_submit_error aio_ffs_complete aio_ffs_eventfd touch_probe_enter touch_probe_ok touch_probe_error touch_input_registered touch_hsync_calls touch_hsync_ok touch_hsync_errors touch_hsync_writes touch_last_errno touch_last_status event_cleanup out_ring_resets iommu_last_map_errno iommu_usb_filter_match touch_bound touch_input_live touch_input_unregistered touch_last_probe_errno start_out_givebacks start_out_completed_bytes start_map_ok start_unmap_tracked start_event_acked_bytes start_event_parsed_bytes start_map_outstanding start_ns start_resource start_origin aio_adbd_getreq_ok aio_ffs_destroy iommu_iova_alloc_ok iommu_iova_alloc_fail iommu_iova_rollback iommu_iova_map_bytes iommu_iova_unmap_bytes" '
    BEGIN {
      n=split(counters " event_accounting_version history_capacity map_capacity history_total map_sequence",a," ");for(i=1;i<=n;i++)counter[a[i]]=1
      n=split("history_slot sequence ns kind a b c",a," ");for(i=1;i<=n;i++)hist[a[i]]=1
      n=split("dma_slot request_sequence ns length original_nents mapped_nents iommu_backed",a," ");for(i=1;i<=n;i++)dma[a[i]]=1
      n=split("aio_slot samples switches ns nr_events max_reqs global_available cached_available completed_events head tail",a," ");for(i=1;i<=n;i++)aio[a[i]]=1
    }
    {
      row="";slot="";bad=0
      if($1~/^history_slot=/){row="history";split($1,z,"=");slot=z[2];if(slot!~/^[0-9]+$/ || slot>63)bad=1}
      else if($1~/^dma_slot=/){row="dma";split($1,z,"=");slot=z[2];if(slot!~/^[0-9]+$/ || slot>63)bad=1}
      else if($1~/^aio_slot=/){row="aio";split($1,z,"=");slot=z[2];if(slot!~/^[0-9]+$/ || slot>2)bad=1}
      for(i=1;i<=NF;i++) {
        if(split($i,v,"=")!=2 || v[2]!~/^[0-9]+$/ ||
          (row=="" && !(v[1] in counter)) || (row=="history" && !(v[1] in hist)) ||
          (row=="dma" && !(v[1] in dma)) || (row=="aio" && !(v[1] in aio)))bad=1
      }
      if(bad){print prefix "malformed=1";next}
      for(i=1;i<=NF;i++){split($i,v,"=");print prefix (row==""?"":row "." slot ".") v[1] "=" v[2]}
    }' "$node" 2>/dev/null
}

# Read dmesg without clearing it. Emit only fixed numeric A9 touch messages;
# never raw dmesg, addresses, firmware IDs, input unique strings or fault IOVAs.
touch_dmesg() {
    {
        if [ -n "$R" ]; then
            cat "$R/proc/a9-diag-dmesg" 2>/dev/null
        else
            dmesg 2>/dev/null
        fi
        printf '\n__A9_DMESG_RC=%s\n' "$?"
    } | awk '
    /^__A9_DMESG_RC=[0-9]+$/ {split($0,a,"=");rc=a[2];next}
    {
      t="";msg=""
      if(match($0,/^\[[ ]*[0-9]+\.[0-9]+\]/)){t=substr($0,RSTART,RLENGTH);gsub(/[^0-9.]/,"",t)}
      p=index($0,"A9_MXT_DIAG ")
      if(p){v=substr($0,p);if(v~/^A9_MXT_DIAG (probe_errno=[0-9]+|input_registered=1)$/)msg=v}
      p=index($0,"A9_MXT_HSYNC_LOST ")
      if(p){v=substr($0,p);if(v~/^A9_MXT_HSYNC_LOST T6=0x[0-9a-fA-F][0-9a-fA-F] recovery=[0-4]\/4 ret=-?[0-9]+$/)msg=v}
      if(msg!=""){total++;j=(total-1)%64;lines[j]=msg;times[j]=t}
    }
    END {
      print "touch.dmesg_rc=" (rc==""?"unavailable":rc)
      print "touch.dmesg_matches=" total+0
      first=total>64?total-64:0
      for(i=first;i<total;i++){j=i%64;print "touch.log." (i-first+1) ".message=" lines[j];if(times[j]!="")print "touch.log." (i-first+1) ".uptime_seconds=" times[j]}
    }'
}

if [ "$events_only" = 1 ]; then
    event_diagnostics pre_delay
    touch_dmesg
    echo event_baseline_complete=1
    exit 0
fi

queues before
event_diagnostics before
diagnostics before
# Existing per-thread USB/sync roles and PM/liveness, without optional logs.
sh "$HERE/collect-adb-stall.sh" 2>/dev/null

# One awk process reads selected kernel-worker stacks. Emit only symbol names
# from stacks containing the FunctionFS user-copy callback, never PIDs/addresses.
set --
n=0
for proc in "$R"/proc/[0-9]*; do
    name=
    { IFS= read -r name < "$proc/comm"; } 2>/dev/null
    case "$name" in kworker/*) ;; *) continue ;; esac
    [ -r "$proc/stack" ] || continue
    n=$((n+1)); [ "$n" -le 512 ] || break
    set -- "$@" "$proc/stack"
done
printf 'kernel_worker_stack_scan_limit=512\n'
if [ "$#" -gt 0 ]; then
    awk '
    function flush( i){if(matchffs){count++;for(i=1;i<=n;i++)print "ffs_copy_worker." count ".stack=" symbols[i]}}
    FNR==1 {flush();n=0;matchffs=0}
    {for(i=1;i<=NF;i++)if($i~/^[a-zA-Z_][a-zA-Z_0-9.]*\+0x[0-9a-f]+\/0x[0-9a-f]+$/){v=$i;sub(/\+.*/,"",v);if(n<64)symbols[++n]=v;if(v=="ffs_user_copy_worker")matchffs=1}}
    END {flush();print "ffs_copy_worker_matches=" count+0}' "$@" 2>/dev/null
else
    echo ffs_copy_worker_matches=unavailable
fi
diagnostics after
event_diagnostics after
queues after
touch_dmesg
stamp out_queue_end_uptime_seconds
echo out_queue_capture_complete=1

#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Boot-owned DSPs, independent of sensor registry, /data and HAL admission.
# Stock starts both DSPs at early-boot. No restart or processor stop here.
SYS=${A9R_SYS:-/sys}
PROC=${A9R_PROC:-/proc}
VND=${A9R_VENDOR:-/vendor}
KMSG=${A9R_KMSG:-/dev/kmsg}
M=$VND/lib/modules
log() { echo "a9-remote-masters: $*" >> "$KMSG"; }
state() { setprop "vendor.a9.$1.state" "$2"; log "$1 $2"; }


uptime_s() { read -r u rest < "$PROC/uptime"; echo "${u%%.*}"; }
failed() { setprop "vendor.a9.$1.ready" 0; state "$1" "fail:$2"; return 1; }

boot_one() {
    local role=$1 compatible=$2 node=$3 rp= p of count=0 st end
    setprop "vendor.a9.$role.ready" 0
    state "$role" starting
    # Each DSP has its own manifest and outcome; a missing CDSP input must not
    # prevent ADSP or its sensors from starting.
    [ -f "$VND/firmware/a9$role.SHA256SUMS" ] || { failed "$role" no-manifest; return 1; }
    (cd "$FWD" && sha256sum -c "$VND/firmware/a9$role.SHA256SUMS" >/dev/null 2>&1) || {
        failed "$role" firmware; return 1;
    }
    # PAS probes may defer beyond successful insmod. Wait for registration,
    # never start an arbitrary index, and keep ambiguity a hard failure.
    end=$(( $(uptime_s) + ${A9R_REGISTER_S:-60} ))
    state "$role" waiting-remoteproc
    while :; do
        count=0; rp=
        for p in "$SYS"/class/remoteproc/remoteproc*; do
            [ -e "$p/state" ] || continue
            of=$(readlink -f "$p/device/of_node") || continue
            tr '\000' '\n' < "$of/compatible" | grep -qx "$compatible" || continue
            count=$((count+1)); rp=$p
        done
        [ "$count" -le 1 ] || { failed "$role" remoteproc-count; return 1; }
        [ "$count" = 0 ] || break
        [ "$(uptime_s)" -lt "$end" ] || { failed "$role" remoteproc-register-timeout; return 1; }
        sleep 0.2
    done
    of=$(readlink -f "$rp/device/of_node") || { failed "$role" of-node; return 1; }
    [ "${of##*/}" = "$node" ] || { failed "$role" wrong-node; return 1; }
    { echo disabled > "$rp/recovery"; echo disabled > "$rp/coredump"; } 2>/dev/null
    [ "$(cat "$rp/recovery")" = disabled ] && [ "$(cat "$rp/coredump")" = disabled ] || {
        failed "$role" recovery-coredump; return 1;
    }
    st=$(cat "$rp/state")
    case "$st" in
        offline) (echo start > "$rp/state") 2>/dev/null & ;;
        running) ;; # CDSP may already have auto-booted during PAS probe.
        *) failed "$role" "state-$st"; return 1;;
    esac
    end=$(( $(uptime_s) + ${A9R_START_S:-60} ))
    until [ "$(cat "$rp/state")" = running ]; do
        [ "$(uptime_s)" -lt "$end" ] || { failed "$role" start-timeout; return 1; }
        [ "$(cat "$rp/state")" != crashed ] || { failed "$role" crashed; return 1; }
        sleep 0.2
    done
    setprop "vendor.a9.$role.ready" 1
    state "$role" running
}

main() {
    local role ko rc=0 adsp_pid cdsp_pid
    for role in adsp cdsp; do setprop "vendor.a9.$role.ready" 0; state "$role" modules; done
    [ -z "$(cat "$PROC/sys/kernel/modprobe" 2>/dev/null)" ] || return 1
    FWD=$(cat "$SYS/module/firmware_class/parameters/path") || return 1
    [ -n "$FWD" ] && [ -d "$FWD" ] || return 1
    . "$VND/bin/a9ml-module-load.sh" || return 1
    while read -r ko; do
        [ -n "$ko" ] || continue
        a9ml_module_load "$ko" "$SYS" "$M" || {
            for role in adsp cdsp; do failed "$role" "module-$ko"; done
            return 1
        }
    done < "$M/modules.sensors"
    [ "$(cat "$SYS/module/qcom_q6v5_pas/parameters/a9_adsp_manual_start" 2>/dev/null)" = Y ] || return 1
    [ "$(cat "$SYS/module/fastrpc/parameters/a9_sensor_fastrpc" 2>/dev/null)" = Y ] || return 1
    boot_one adsp qcom,sm6115-adsp-pas remoteproc@a400000 &
    adsp_pid=$!
    boot_one cdsp qcom,sm6115-cdsp-pas remoteproc@b300000 &
    cdsp_pid=$!
    wait "$adsp_pid" || rc=1
    wait "$cdsp_pid" || rc=1
    return "$rc"
}
if [ "${A9R_SOURCE_ONLY:-0}" != 1 ]; then
    main || {
        # Preserve an independently completed DSP's readiness on peer failure.
        for role in adsp cdsp; do
            if [ "$(getprop "vendor.a9.$role.ready")" != 1 ]; then
                case "$(getprop "vendor.a9.$role.state")" in
                    fail:*) ;; # Keep the precise per-DSP failure reason.
                    *) failed "$role" startup;;
                esac
            fi
        done
        exit 1
    }
fi

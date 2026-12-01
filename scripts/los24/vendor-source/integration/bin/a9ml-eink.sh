#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# a9ml-eink.sh -- phase-2 E Ink helper (init.a9ml-eink.rc). Root, phhsu_daemon.
#   setup   load /vendor/lib/modules (modules.load order), find the a9_eink card
#           BY PLATFORM PATH (/sys/devices/platform/eink-display/drm/card*), make
#           every other KMS card except vkms root-only (nobody may become DRM
#           master on the msm card: the a9_eink driver commits there), and set
#           vendor.hwc.drm.device for drm_hwcomposer. Gates stay closed.
#   open    E5c-style session. Refused unless: the waveform exists under
#           /data/local/tmp/a9fw (firmware_class.path); the kernel has the
#           required drive params. Sets fp9929a.max_on_ms 20000,
#           hv_session_max_ms 0 and hv_max_ms 0 (kernel recovery),
#           bin_min/bin_max, hv_hold_ms 3000
#           (stock-like idle hold; explicit vendor.a9ml.eink.hv_hold=0 opts out),
#           prefill_frames 12 (or vendor.a9ml.eink.prefill_frames, 2..32),
#           verified by readback, init_flash 1, then panel gate, FP9929A gate,
#           a9_eink.enable.
#   close   a9_eink.enable 0 first (emergency stop), then the two gates.
SYS=${A9ML_SYS:-/sys}; DEV=${A9ML_DEV:-/dev}; PROC=${A9ML_PROC:-/proc} # host test roots
# pbool <file>: a kernel bool parameter reads "Y"/"N" (also accept 1/0); prints
# 1, 0, or nothing when unreadable. Writes always use 1/0. (Eink run 3: the old
# `= 0` compare read "N" as "already 1" and refused the open.)
pbool() {
	case "$(cat "$1" 2>/dev/null)" in
		Y|y|1) echo 1 ;; N|n|0) echo 0 ;; *) echo "" ;;
	esac
}
log() { echo "a9ml-eink: $*" >> ${A9ML_KMSG:-/dev/kmsg}; }
# The start time protects this one-shot read-only diagnostic from PID reuse.
# /proc/stat's comm may contain spaces or ')'; fields after its LAST ') ' are
# stable. No process name, PID, address or register value is logged.
msm_insert() {
	log "MSM_INSMOD begin"
	insmod "$@" 2>/dev/null &
	msm_pid=$!
	# Never delay, kill, retry or unload the insertion. The sidecar sleeps once,
	# reads only this task, then exits; init also owns its service process group.
	# The independent boot deadline remains the reset cap for an unkillable task.
	if wait "$msm_pid"; then msm_rc=0; else msm_rc=$?; fi
	log "MSM_INSMOD end rc=$msm_rc"
	return "$msm_rc"
}
# Boot-only DRM diagnosis must end before any panel drive is admitted.
# Keep this quiet for the entire session; close must not restore the old mask.
quiet_drm_debug() {
	dbg=$SYS/module/drm/parameters/debug
	old=$(cat "$dbg" 2>/dev/null) || return 1
	echo 0 > "$dbg" || return 1
	[ "$(cat "$dbg" 2>/dev/null)" = 0 ] || return 1
	log "DRM debug $old -> 0 (read back)"
}
# card_kind <sysfs card dir>: a9_eink | vkms | msm | other:<driver>
card_kind() {
	r=$(readlink -f "$1" 2>/dev/null)
	case "$r" in
		*/devices/platform/eink-display/*) echo a9_eink; return ;;
		*/devices/faux/vkms/*) echo vkms; return ;;
	esac
	drv=$(readlink -f "$1/device/driver" 2>/dev/null); drv=${drv##*/}
	case "$drv" in
		vkms) echo vkms ;;
		a9-eink|a9_eink) echo a9_eink ;;
		msm*|msm_dpu|msm_mdss) echo msm ;;
		*) case "$r" in *display-controller*|*display-subsystem*) echo msm ;; *) echo "other:${drv:-none}" ;; esac ;;
	esac
}
# eink_status / sfield <key>: the a9_eink status attribute and one value from it
eink_status() { cat $SYS/class/drm/$(getprop vendor.a9ml.eink.card)-*/eink/status 2>/dev/null; }
sfield() { eink_status | tr ' \n' '\n\n' | awk -v k="$1" 'p==k {print; exit} {p=$0}'; }
# Kernel monotonic timestamps survive ring-buffer wrap; line offsets do not.
# Historical log floors affect diagnostics only, never gate permission.
recovery_field() {
	cat $SYS/class/drm/$(getprop vendor.a9ml.eink.card)-*/eink/stall_recovery 2>/dev/null |
	awk -v k="$1" '{for(i=1;i<NF;i++) if($i==k) {print $(i+1); exit}}'
}
# fault_now [session]: diagnostic only; print first observed fault, else return 1.
#  - a9_eink stall_fault != 0 (patch 0026), rail_fault != 0 (patch 0039:
#    FP9929A device/API/hard-off failure with the pipeline on; the kernel already latched it),
#    commit_fail / aborts != 0
#  - the literal fault strings at any level, this whole boot
#  - with a start line (session running): any err-or-worse message from
#    fp9929a / a9-eink after it (before the push of the template the driver
#    logs one benign "no valid control template (-2)", so that generic rule
#    only applies inside a session)
P=${A9ML_SYS:-/sys}/module
# Retaining images bake the user's private blobs like GPU/Wi-Fi firmware.
# Qualification images retain the harness-installed Data firmware path.
if [ "$(getprop ro.vendor.a9ml.retain)" = 1 ]; then
    FWD=${A9ML_VENDOR_FWDIR:-/vendor/firmware}
else
    FWD=${A9ML_FWDIR:-/data/local/tmp/a9fw}
fi
FW=$FWD/hisense/a9-waveform.bin
CT=$FWD/hisense/a9-ctrl-template.bin   # patch 0028: no template, no drive
# Numeric context only. Never copy arbitrary sysfs/property strings to kmsg.
# Capture an observed fault without changing permission gates. Full dmesg and
# FULL status, private files, at most three bundles per boot. Kernel snapshot preserves the original
# phase even after a neutral commit overwrites the live profile.
case "$1" in
recover)
	# Compatibility command: recovery always belongs to the driver. A failed
	# capability/sysfs read must never turn this into a gate cycle or latch.
	log "automatic recovery owned by kernel (pending $(recovery_field recovery_pending))"
	exit 0
	;;
setup)
	[ "$(getprop ro.boot.a9ml.eink)" = 1 ] || exit 0
	M=${A9ML_MODDIR:-/vendor/lib/modules}
	[ -f $M/modules.load ] || { log "no $M/modules.load: vendor without E Ink modules"; exit 0; }
	# modules.load order (snapshot-kernel.sh): dispcc-sm6115 first (msm-mdss
	# needs its clocks: eink run 4 had no dispcc, msm-mdss hit the deferred-probe
	# timeout and failed -110), msm, panel, tc358767; before a9_eink the msm
	# DRM card must exist (the a9_eink transport commits there), at most 30 s.
	while read -r ko; do
		[ -n "$ko" ] || continue
		if [ "$ko" = a9_eink.ko ]; then
			j=0
			while [ $j -lt ${A9ML_MSMWAIT:-300} ]; do
				for c in $SYS/class/drm/card[0-9]*; do [ "$(card_kind "$c")" = msm ] && break 2; done
				sleep 0.1; j=$((j+1))
			done
			msmc=""; for c in $SYS/class/drm/card[0-9]*; do [ "$(card_kind "$c")" = msm ] && msmc=${c##*/}; done
			[ -n "$msmc" ] && log "msm DRM card $msmc present after $((j/10)) s" \
				|| log "WARNING no msm DRM card after $((j/10)) s: a9_eink will have no transport (updates dropped, gates refuse)"
		fi
		# per-module insmod arguments (GPU vendor only: msm.ko separate_gpu_kms=1,
		# so a GPU bind failure can never hold up the msm KMS card; runs/gpu.md)
		o=""; [ -f $M/modules.options ] && o=$(sed -n "s/^$ko //p" $M/modules.options)
		if [ "$ko" = msm.ko ]; then
			msm_insert "$M/$ko" $o; rc=$?
		else
			insmod "$M/$ko" $o 2>/dev/null; rc=$?
		fi
		if [ "$rc" = 0 ]; then
			log "insmod $ko${o:+ $o}"
		else
			log "insmod $ko FAILED (or built in / loaded)"
		fi
	done < $M/modules.load
	i=0; C=""
	while [ $i -lt ${A9ML_WAIT:-100} ]; do
		for c in $SYS/class/drm/card[0-9]*; do
			[ "$(card_kind "$c")" = a9_eink ] && { C=$c; break; }
		done
		[ -n "$C" ] && [ -e $DEV/dri/${C##*/} ] && break
		C=""; sleep 0.1; i=$((i+1))
	done
	[ -n "$C" ] || { log "no a9_eink card after 10 s: hwcomposer stays on vkms"; exit 0; }
	card=${C##*/}
	# classify every KMS card by its sysfs device path / bound driver, never
	# by number: vkms (a faux device, no DRIVER= in uevent: boot eink-2 locked
	# it by mistake and minigbm died) and unknown cards stay as ueventd made
	# them; only the msm card (the a9_eink driver's transport: nobody else may
	# become DRM master there) is made root-only.
	for d in $SYS/class/drm/card[0-9]*; do
		n=${d##*/}; case "$n" in *-*) continue ;; esac
		k=$(card_kind "$d")
		case "$k" in
			msm) chown root root $DEV/dri/$n; chmod 0600 $DEV/dri/$n; log "/dev/dri/$n (msm) made root-only" ;;
			*) log "/dev/dri/$n ($k) left as is" ;;
		esac
	done
	for a in $SYS/class/drm/$card-*/eink/*; do
		# Diagnostic input and manual-clear events retain root ownership.
		case "${a##*/}" in test_pattern|manual_clear|recover_stall) continue ;; esac
		[ -e "$a" ] && chown system system "$a"
	done
	# timing (run 5: late 59, late_drive 11, max_gap_drive 25.5 ms with SF and
	# SwiftShader on the same cores): the TCON worker [a9_eink] and msm's
	# commit workers run SCHED_FIFO so frame pacing beats userspace load.
	# The render producer must remain SCHED_OTHER/nice -10: an equal-priority
	# FIFO producer on the same CPU would delay a waking commit consumer.
	for pid in $(ls "$PROC" | grep -E '^[0-9]+$'); do
		c=$(cat "$PROC/$pid/comm" 2>/dev/null) || continue
		case "$c" in
			a9_eink_r)
				if chrt -o -p 0 "$pid" >/dev/null 2>&1 && renice -n -10 -p "$pid" >/dev/null 2>&1; then
					log "SCHED_OTHER nice -10: $c ($pid)"
				else
					log "WARNING cannot set SCHED_OTHER nice -10: $c ($pid)"
				fi ;;
			a9_eink) chrt -f -p 50 "$pid" >/dev/null 2>&1 && log "SCHED_FIFO 50: $c ($pid)" ;;
			crtc_commit*|crtc_event*|msm_*commit*) chrt -f -p 49 $pid >/dev/null 2>&1 && log "SCHED_FIFO 49: $c ($pid)" ;;
		esac
	done
	setprop vendor.hwc.drm.device /dev/dri/$card
	setprop vendor.a9ml.eink.card "$card"
	setprop vendor.a9ml.eink.ready 1
	log "a9_eink = /dev/dri/$card ($C); drm_hwcomposer pointed at it; gates closed"
	;;
open)
	refuse() { setprop vendor.a9ml.eink.open_error "$(printf '%s' "$*" | cut -c1-80)"; log "open refused: $*"; setprop vendor.a9ml.eink.gate refused; exit 1; }
	# Repeated open requests keep an already open session running.
	if [ "$(getprop vendor.a9ml.eink.gate)" = open ] &&
	   [ "$(pbool $P/a9_eink/parameters/enable)$(pbool $P/fp9929a/parameters/allow_power_on)$(pbool $P/panel_hisense_hlte556n_eink/parameters/enable)" = 111 ]; then
		setprop vendor.a9ml.eink.watch 1
		exit 0
	fi
	# Fault history and transient/unreadable recovery telemetry are diagnostic
	# only. A fresh explicit open may retry without a userspace fault latch.
	[ -s "$FW" ] || refuse "no waveform at $FW"
	[ -s "$CT" ] || refuse "no control template at $CT"
	# The dry-run below verifies the waveform and template before driving.
	# Configure the optional prefill count, falling back to the normal default.
	K=$(getprop vendor.a9ml.eink.prefill_frames)
	[ -n "$K" ] || K=12
	case "$K" in
		[2-9]|[12][0-9]|3[0-2]) ;;
		*) log "invalid prefill_frames; using default 12"; K=12 ;;
	esac
	PF=$P/a9_eink/parameters/prefill_frames
	[ -e "$PF" ] || refuse "kernel lacks a9_eink/prefill_frames (patch 0038 missing)"
	echo "$K" > "$PF" || refuse "prefill_frames write failed"
	actual=$(cat "$PF" 2>/dev/null) || refuse "prefill_frames readback failed"
	[ "$actual" = "$K" ] || refuse "prefill_frames readback '$actual', expected $K"
	log "prefill_frames $K (read back)"
	quiet_drm_debug || log "WARNING cannot disable DRM debug before opening drive gates"
	# dry run: one forced update makes the worker (re)load the waveform and the
	# template (a9_load_waveform runs at every kicked update until both load)
	FC=$(ls $SYS/class/drm/$(getprop vendor.a9ml.eink.card)-*/eink/force_clear 2>/dev/null | head -n1)
	[ -n "$FC" ] || refuse "no force_clear attribute"
	echo 1 > "$FC" || refuse "force_clear write failed (no worker?)"
	i=0; while [ $i -lt 30 ] && { [ "$(sfield template)" != 1 ] || [ "$(sfield waveform)" != 1 ]; }; do sleep 0.5; i=$((i+1)); done
	[ "$(sfield waveform)" = 1 ] || refuse "waveform not loaded after a dry-run update"
	[ "$(sfield template)" = 1 ] || refuse "control template not loaded after a dry-run update"
	# Loaded status is authoritative. Its historical printk can have rotated
	# out of dmesg; absence of that old line cannot veto an explicit open.
	log "pre-open: waveform 1 template 1, counters: $(eink_status | head -n1)"
	# the session's kmsg window starts here, before the first gate opens
	setprop vendor.a9ml.eink.kmsg_start $(( $(dmesg -r 2>/dev/null | wc -l) + 1 ))
	setprop vendor.a9ml.eink.session_at "$(dmesg | sed -n 's/.*\[ *\([0-9]*\.[0-9]*\)\].*/\1/p' | tail -n1)"
	# fail closed unless the kernel carries the E Ink safety patches the
	# diskless sequencer relies on (0021-0026: gate interlock,
	# per-session max_on_ms, min_off_ms, frame-progress interlock + bins)
	for q in fp9929a/max_on_ms fp9929a/min_off_ms \
	         a9_eink/bin_min a9_eink/bin_max a9_eink/hv_max_ms a9_eink/hv_session_max_ms a9_eink/hv_hold_ms a9_eink/init_flash a9_eink/enable; do
		[ -e $P/${q%%/*}/parameters/${q#*/} ] || refuse "kernel lacks $q (safety patch missing)"
	done
	# The kernel owns shutdown/retry and the renewable PMIC watchdog. Never
	# restore legacy HV/session caps based on an unreadable capability flag.
	FP_TARGET=20000
	echo "$FP_TARGET" > $P/fp9929a/parameters/max_on_ms || refuse "cannot set fp9929a.max_on_ms"
	[ "$(cat $P/fp9929a/parameters/max_on_ms)" = "$FP_TARGET" ] || refuse "fp9929a.max_on_ms readback mismatch"
	echo 0 > $P/a9_eink/parameters/hv_max_ms || refuse "cannot set a9_eink.hv_max_ms"
	[ "$(cat $P/a9_eink/parameters/hv_max_ms)" = 0 ] || refuse "a9_eink.hv_max_ms not set"
	echo 0 > $P/a9_eink/parameters/hv_session_max_ms || refuse "cannot set a9_eink.hv_session_max_ms"
	[ "$(cat $P/a9_eink/parameters/hv_session_max_ms)" = 0 ] || refuse "a9_eink.hv_session_max_ms not set"
	# Keep an explicit valid bin range; otherwise use the stock full table.
	B=$(getprop vendor.a9ml.eink.bins); lo=${B%-*}; hi=${B#*-}
	case "$lo:$hi" in
		[0-9]:[0-9]|[0-9]:1[0-3]|1[0-3]:1[0-3]) ;;
		*) lo=0; hi=13 ;;
	esac
	if [ "$lo" -gt "$hi" ]; then lo=0; hi=13; fi
	echo "$lo" > $P/a9_eink/parameters/bin_min; echo "$hi" > $P/a9_eink/parameters/bin_max
	[ "$(cat $P/a9_eink/parameters/bin_min)-$(cat $P/a9_eink/parameters/bin_max)" = "$lo-$hi" ] || refuse "bins not set"
	# Stock keeps the pipeline open for roughly 2-3s after its queue empties.
	# mainline3 with hold=0 repeatedly cold-started the bridge; shared-bus NACKs
	# and arbitration loss then made FP9929A VCOM programming fail (-EAGAIN).
	# Reuse the existing kernel idle hold, measured from real transport output.
	# The 15s output-idle budget, selected watchdog and fault checks still apply.
	# Keep an explicit opt-out for short diagnostics; "default" also resets a
	# stale zero rather than assuming the kernel parameter is still at boot's value.
	case "$(getprop vendor.a9ml.eink.hv_hold)" in
		0) idle_hold=0 ;;
		*) idle_hold=3000 ;;
	esac
	echo "$idle_hold" > "$P/a9_eink/parameters/hv_hold_ms" || refuse "cannot set idle hold"
	[ "$(cat "$P/a9_eink/parameters/hv_hold_ms")" = "$idle_hold" ] || refuse "idle hold readback mismatch"
	echo 1 > $P/a9_eink/parameters/init_flash
	[ "$(pbool $P/a9_eink/parameters/init_flash)" = 1 ] || refuse "init_flash not set"
	echo 1 > $P/panel_hisense_hlte556n_eink/parameters/enable &&
	[ "$(pbool $P/panel_hisense_hlte556n_eink/parameters/enable)" = 1 ] &&
	{ echo 1 > $P/fp9929a/parameters/allow_power_on; } &&
	[ "$(pbool $P/fp9929a/parameters/allow_power_on)" = 1 ] &&
	{ echo 1 > $P/a9_eink/parameters/enable; } &&
	[ "$(pbool $P/a9_eink/parameters/enable)" = 1 ] &&
	{ log "gates OPEN (panel, fp9929a, a9_eink.enable), hv_hold_ms $(cat $P/a9_eink/parameters/hv_hold_ms)"; setprop vendor.a9ml.eink.gate open; exit 0; }
	log "open failed part-way; explicit open can retry (no fault latch)"; exit 1
	;;
close)
	echo 0 > $P/a9_eink/parameters/enable 2>/dev/null
	echo 0 > $P/fp9929a/parameters/allow_power_on 2>/dev/null
	echo 0 > $P/panel_hisense_hlte556n_eink/parameters/enable 2>/dev/null
	echo 0 > $P/a9_eink/parameters/bin_min 2>/dev/null; echo 13 > $P/a9_eink/parameters/bin_max 2>/dev/null
	st="$(pbool $P/a9_eink/parameters/enable)$(pbool $P/fp9929a/parameters/allow_power_on)$(pbool $P/panel_hisense_hlte556n_eink/parameters/enable)"
	[ "$st" = 000 ] && log "gates closed (read back), bins back to 0-13" || log "WARNING gates read back '$st' after close (want 000)"
	;;
esac

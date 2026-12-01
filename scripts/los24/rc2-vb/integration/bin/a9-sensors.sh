#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# R142: sensor listener/HAL admission; DSP lifetime belongs to boot.
SYS=${A9S_SYS:-/sys}; DEV=${A9S_DEV:-/dev}; VND=${A9S_VENDOR:-/vendor}; PROC=${A9S_PROC:-/proc}
MNT=${A9S_MNT:-/mnt/vendor/a9-sensors}; DATA=${A9S_DATA:-/data}
log() { echo "a9-sensors: $*" >> ${A9S_KMSG:-/dev/kmsg}; }
M=$VND/lib/modules
CFG=${A9S_CFG:-/mnt/vendor/a9-identity/sensors}
LOGD=$DATA/vendor/a9-sensors
ROOTD=$MNT/s1-listener-root
LPID=
setstate() { setprop vendor.a9.sensors.state "$1"; log "state $1"; }
fail() {
	setprop vendor.a9.sensors.ready 0
	if [ -n "$LPID" ]; then kill "$LPID" 2>/dev/null; fi
	setstate "fail:$1"
	exit 0
}


uptime_s() { read -r u rest < "$PROC/uptime"; echo "${u%%.*}"; }
mark() { read -r u rest < "$PROC/uptime"; log "timing $1 $u"; }

[ "$1" = start ] || exit 2
[ "$(getprop ro.vendor.a9ml.sensors)" = 1 ] || exit 0
if [ "$(getprop persist.a9.sensors)" != 1 ]; then setstate off; setprop vendor.a9.sensors.ready 0; exit 0; fi
setstate starting
umask 077

# Shared test-/data gate. Registry/listener payloads still use private tmpfs.
. "$VND/bin/a9ml-test-data.sh" || fail data-guard
a9ml_test_data "$PROC" "$SYS" "$DATA" || fail unsupported-data
mkdir -p "$LOGD" || fail log-dir

mark owner-wait
end=$(( $(uptime_s) + ${A9S_OWNER_S:-125} ))
until [ "$(getprop vendor.a9.sensors.inputs.ready)" = 1 ]; do
    [ "$(uptime_s)" -lt "$end" ] || fail owner-inputs-timeout
    sleep 0.2
done
[ -f "$CFG/ready" ] || fail owner-inputs
mark owner-ready
# 0. runtime payload integrity (one manifest over seed, registry manifest, soc0, firmware list)
[ -f "$CFG/SHA256SUMS" ] || fail no-manifest
(cd "$CFG" && sha256sum -c SHA256SUMS >/dev/null 2>&1) || fail manifest
TOKEN=$(sha256sum "$CFG/SHA256SUMS" | cut -d ' ' -f 1)

# 1. Registry stays in private tmpfs. The TEE's independent read-only physical
# persist mount (and its /persist alias) must not veto this setup: the broker
# translates DSP persist/sensors paths into ROOTD, never the physical mount.
# Do not inspect, bind over, relabel or change that other owner's filesystem.
while read -r dev point fs rest; do
	case "$point" in "$MNT"|"$MNT"/*) fail persist-already-mounted;; esac
done < "$PROC/mounts"
[ -d "$MNT" ] || mkdir -p "$MNT" || fail persist-dir
[ -z "$(ls -A "$MNT" 2>/dev/null)" ] || fail persist-dir-populated
mount -t tmpfs -o size=8m,mode=0700,nosuid,nodev,noexec tmpfs "$MNT" || fail persist-mount
n=0
while read -r dev point fs rest; do
	[ "$point" = "$MNT" ] || continue
	[ "$dev $fs" = "tmpfs tmpfs" ] || fail persist-not-tmpfs
	n=$((n+1))
done < "$PROC/mounts"
[ "$n" = 1 ] || fail persist-mount-count
timeout 10 tar -xf "$CFG/registry-seed.tar" -C "$MNT" || fail seed-extract
# registry.sha256 names absolute /mnt/vendor/persist/... paths; check them relative to / at $MNT
(cd "$MNT" && sha256sum -c "$CFG/registry.sha256" >/dev/null 2>&1) || fail seed-hash
find "$MNT" \( -type l -o -type b -o -type c -o -type p -o -type s \) > "$LOGD/specials" || fail seed-scan
[ ! -s "$LOGD/specials" ] || fail seed-special
mkdir "$ROOTD" && chmod 0700 "$ROOTD" || fail root-create
mkdir -p "$ROOTD/persist" "$ROOTD/vendor/etc" "$ROOTD/sys/devices" || fail root-dirs
timeout 10 cp -R "$MNT/sensors" "$ROOTD/persist/sensors" || fail copy-registry
timeout 10 cp -R "$VND/etc/sensors" "$ROOTD/vendor/etc/sensors" || fail copy-config
timeout 10 cp -R "$CFG/soc0" "$ROOTD/sys/devices/soc0" || fail copy-soc0
find "$ROOTD" -type l > "$LOGD/specials" || fail root-scan
[ ! -s "$LOGD/specials" ] || fail root-link
log "persist: tmpfs seed + listener root staged"
mark registry-staged

# 2. The boot owner loads firmware/modules and starts ADSP independently.
# Wait only for ADSP: a CDSP failure does not gate sensor admission.
end=$(( $(uptime_s) + ${A9S_START_S:-120} ))
until [ "$(getprop vendor.a9.adsp.ready)" = 1 ]; do
    [ "$(uptime_s)" -lt "$end" ] || fail boot-adsp-timeout
    sleep 0.2
done

# 4. the ADSP
RP= count=0
for p in "$SYS"/class/remoteproc/remoteproc*; do
	[ -e "$p/state" ] || continue
	# The integrated PAS module registers MPSS as well as ADSP. Count only
	# the ADSP-compatible node; leave the modem's state and recovery alone.
	of=$(readlink -f "$p/device/of_node") || continue
	tr '\000' '\n' < "$of/compatible" | grep -qx qcom,sm6115-adsp-pas || continue
	count=$((count+1)); RP=$p
done
[ "$count" = 1 ] || fail remoteproc-count
of=$(readlink -f "$RP/device/of_node") || fail of-node
[ "${of##*/}" = remoteproc@a400000 ] || fail wrong-node
tr '\000' '\n' < "$of/compatible" | grep -qx qcom,sm6115-adsp-pas || fail compatible
[ "$(cat "$RP/state")" = running ] || fail boot-adsp-state
log "ADSP running"
mark adsp-ready

# 5. FastRPC device, then the confined registry listener in service mode
end=$(( $(uptime_s) + ${A9S_DEV_S:-10} ))
# (the listener itself pins the char device, its rdev and root ownership)
until [ -e "$DEV/fastrpc-adsp" ]; do [ "$(uptime_s)" -lt "$end" ] || fail no-fastrpc-device; sleep 0.2; done
BOOT=$(cat "$PROC/sys/kernel/random/boot_id")
: > "$LOGD/listener.log"
setsid "$VND/bin/s1-listener" --service "$BOOT" "$TOKEN" < /dev/null > "$LOGD/listener.log" 2>&1 &
LPID=$!
mark listener-started
end=$(( $(uptime_s) + ${A9S_LISTENER_S:-10} ))
until grep -qx S1-LISTENER-READY "$LOGD/listener.log"; do
	kill -0 "$LPID" 2>/dev/null || fail listener-exited
	[ "$(uptime_s)" -lt "$end" ] || fail listener-not-ready
	sleep 0.2
done
log "listener ready (pid $LPID)"
mark listener-ready

# 6. SNS 400
mark sns400-wait
"$VND/bin/s2-sns-probe" --wait 400 "${A9S_SNS_MS:-30000}" > "$LOGD/sns.log" 2>&1 || { mark sns400-failed; fail no-sns; }
mark sns400-ready
setprop vendor.a9.sensors.ready 1
[ "$(getprop vendor.a9.sensors.ready)" = 1 ] || fail ready-prop
setstate up

# 7. supervise; never restart
while :; do
	sleep "${A9S_POLL:-5}"
	st=$(cat "$RP/state" 2>/dev/null)
	if [ "$st" != running ]; then
		setprop vendor.a9.sensors.ready 0
		setstate "down:adsp-$st"
		exit 0
	fi
	if ! kill -0 "$LPID" 2>/dev/null; then
		setprop vendor.a9.sensors.ready 0
		setstate down:listener-exited
		exit 0
	fi
done

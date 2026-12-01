#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# SPDX-License-Identifier: MIT
# Read-only owner inputs -> private boot RAM. No physical NV/persist writes.
# Logs contain only fixed role/step/state labels; even sh -x must not print IDs.
set +x
set -eu
umask 077
R=/mnt/vendor/a9-identity
V=/vendor
PROC=/proc
SYS=/sys
MOUNT_HELPER=$V/bin/a9-owner-mount
STEP=start
role=invalid
cleanup_enabled=0
note() {
    message="role=$role step=$STEP state=$1 code=${2:-0}"
    /system/bin/log -p i -t a9-owner-inputs "$message" 2>/dev/null || :
    printf 'a9-owner-inputs %s\n' "$message" > /dev/kmsg 2>/dev/null || :
}
step() { STEP=$1; note begin; }
fail() { code=$?; [ "$#" = 0 ] || STEP=$1; note failed "$code"; exit 1; }
run() { step "$1"; shift; "$@" >/dev/null 2>&1 || fail; }
cleanup() {
    rc=$?;trap - EXIT HUP INT TERM
    if [ "$rc" != 0 ]; then
        if [ "$role" = sensors ]; then setprop vendor.a9.sensors.inputs.ready 0 || :; fi
        note failed "$rc"
        if [ "$cleanup_enabled" = 1 ]; then
            STEP=cleanup-unpublished
            if release >/dev/null 2>&1; then note complete; else note failed; fi
        fi
    fi
    note exited "$rc"
    exit "$rc"
}
# Install before library sourcing and exec redirection: a special-builtin or
# set -u exit must leave a fixed-label terminal reason too.
trap cleanup EXIT
trap 'note interrupted 129; exit 129' HUP
trap 'note interrupted 130; exit 130' INT
trap 'note interrupted 143; exit 143' TERM
case "${1:-}" in wifi|sensors|bluetooth) role=$1;; *) fail;; esac
if [ "$role" = sensors ]; then setprop vendor.a9.sensors.inputs.ready 0 || fail; fi
run root-check test "$(id -u)" = 0
step library
. "$V/etc/a9-identity/identity-lib.sh" || fail
# The boot action creates this private RAM parent before any owner.
# Keep the shared-root lock outside R: mounting R must not hide it.
[ -d /mnt/a9-wifi ] && [ ! -L /mnt/a9-wifi ] &&
    [ "$(stat -c %u:%a /mnt/a9-wifi)" = 0:700 ] || fail ram-lock-parent
[ ! -L /mnt/a9-wifi/.identity-root.lock ] || fail ram-lock-link
exec 8>/mnt/a9-wifi/.identity-root.lock || fail
flock -x 8 8>&8 || fail
run ram-parent mkdir -p "$R"
[ ! -L "$R" ] || fail
if ! awk -v p="$R" '$2==p && $3=="tmpfs" {n++} END {exit !(n==1)}' "$PROC/mounts"; then
    [ -z "$(ls -A "$R")" ] || fail
    run ram-mount mount -t tmpfs -o size=24m,mode=0755,nosuid,nodev,noexec tmpfs "$R"
fi
flock -u 8 8>&8 || fail
exec 8>&-
# Serialize retries of this role. The shared-root lock is released;
# other roles have independent snapshots and can now proceed concurrently.
# Kernel releases this lock on exit; no stale mkdir lock.
step lock
exec 9>"$R/.$role.lock" || fail
# mksh marks exec-opened extra FDs close-on-exec; explicitly pass the FD.
flock -x 9 9>&9 || fail
D=$R/$role
[ ! -L "$D" ] || fail
if [ -f "$D/ready" ]; then
    if [ "$role" = bluetooth ]; then run bluetooth-inputs-ready setprop vendor.a9.bt.inputs.ready 1; fi
    if [ "$role" = sensors ]; then run sensors-inputs-ready setprop vendor.a9.sensors.inputs.ready 1; fi
    step ready; note reused; exit 0
fi
# Recover only our fixed unpublished RAM inputs and matching bind mounts. Never
# detach another owner's mount or traverse a remaining physical-persist mount.
release() {
    case "$role" in
        wifi)
            "$MOUNT_HELPER" unbind "$D/assets.sha256" "$V/etc/a9-wifi/assets.sha256" &&
            "$MOUNT_HELPER" unbind "$D/seeds" "$V/etc/a9-wifi/seeds" || return 1;;
        bluetooth) "$MOUNT_HELPER" unbind "$D/address" "$V/etc/bluetooth/local-bd-address" || return 1;;
    esac
    "$MOUNT_HELPER" release-persist "$D/persist"
}
step recover-unpublished
release || fail
if [ -e "$D" ]; then
    # Refuse unexpected descendants before recursing/relabeling. Partial files
    # are owned boot RAM; ready inputs used by consumers were handled above.
    awk -v p="$D" '$5==p || index($5,p"/")==1 {bad=1} END {exit bad}' "$PROC/self/mountinfo" || fail
    [ "$(stat -f -c %T "$D")" = tmpfs ] || fail
    run recover-label chcon -R u:object_r:a9_wifi_ram_file:s0 "$D"
    run recover-files rm -rf "$D"
fi
run role-directory mkdir -m 700 "$D" "$D/persist"
cleanup_enabled=1
step persist-mount
if mount -t ext4 -o ro,noload,nosuid,nodev,noexec /dev/block/by-name/persist "$D/persist" >/dev/null 2>&1; then
    note complete
else
    note unavailable
    [ "$role" = bluetooth ] || fail
fi
case "$role" in
wifi)
    run seed-directory mkdir "$D/seeds"
    for pair in modemst1:2097152 modemst2:2097152 fsg:2097152 fsc:131072; do
        part=${pair%:*}; size=${pair#*:}
        step "seed-$part"
        [ -b "/dev/block/by-name/$part" ] || fail
        [ "$(blockdev --getsize64 "/dev/block/by-name/$part")" = "$size" ] || fail
        a9_modem_copy "/dev/block/by-name/$part" "$D/seeds/$part.bin" "$size" || fail
        hash=$(sha256sum "$D/seeds/$part.bin"); hash=${hash%% *}
        printf '%s %s %s\n' "$part" "$size" "$hash" >> "$D/assets.sha256"
    done
    step seed-manifest
    cat "$V/etc/a9-wifi/assets.sha256" >> "$D/assets.sha256" || fail
    step factory-mac
    a9_factory_mac "$D/persist" > "$D/factory-mac" || fail
    run persist-release "$MOUNT_HELPER" release-persist "$D/persist"
    run persist-directory-remove rmdir "$D/persist"
    run seed-label chcon u:object_r:vendor_configs_file:s0 "$D/seeds" "$D/seeds/"* "$D/assets.sha256"
    run seed-publish "$MOUNT_HELPER" bind-ro "$D/seeds" "$V/etc/a9-wifi/seeds"
    run manifest-publish "$MOUNT_HELPER" bind-ro "$D/assets.sha256" "$V/etc/a9-wifi/assets.sha256"
    ;;
sensors)
    step registry-copy
    a9_registry "$D/persist" "$D" >/dev/null 2>&1 || fail "$A9_INPUT_REASON"
    step soc0-copy
    a9_soc0 "$SYS" "$D/soc0" >/dev/null 2>&1 || fail "$A9_INPUT_REASON"
    step "soc0-$A9_SOC0_SOURCE"; note complete
    run persist-release "$MOUNT_HELPER" release-persist "$D/persist"
    run persist-directory-remove rmdir "$D/persist"
    step registry-manifest
    (cd "$D"; tar -cf registry-seed.tar sensors || exit 1
        find sensors -type f > registry-files || exit 1
        sort registry-files > registry-files-sorted || exit 1
        while read -r n; do sha256sum "$n" || exit 1; done < registry-files-sorted > registry.sha256
        sha256sum registry-seed.tar registry.sha256 soc0/* > SHA256SUMS) || fail
    ;;
bluetooth)
    step bluetooth-source
    hex=$(a9_bt_nv "$D/persist/bluetooth/.bt_nv.bin") || hex=
    if [ -z "$hex" ]; then
        for prop in ro.vendor.bt.boot.macaddr persist.vendor.service.bdroid.bdaddr; do
            hex=$(getprop "$prop" | a9_mac_text) || hex=
            [ -z "$hex" ] || break
        done
    fi
    if [ -z "$hex" ]; then
        step bluetooth-generated
        hex=$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n') || fail
        first=${hex%??????????}; rest=${hex#??}
        first=$(printf '%02x' "$(( (0x$first | 2) & 254 ))")
        hex=$first$rest
    fi
    step bluetooth-address
    a9_mac_le "$hex" > "$D/address" || fail
    [ "$(stat -c %s "$D/address")" = 6 ] || fail
    unset hex
    run persist-release "$MOUNT_HELPER" release-persist "$D/persist"
    run persist-directory-remove rmdir "$D/persist"
    run bluetooth-mode chmod 0640 "$D/address"
    run bluetooth-owner chown root:bluetooth "$D/address"
    run bluetooth-label chcon u:object_r:vendor_configs_file:s0 "$D/address"
    run bluetooth-publish "$MOUNT_HELPER" bind-ro "$D/address" "$V/etc/bluetooth/local-bd-address"
    ;;
esac
step ready
# Publication uses per-bind MS_RDONLY only; R remains writable for other roles.
echo ready > "$D/ready" || fail
if [ "$role" = sensors ]; then run sensors-inputs-ready setprop vendor.a9.sensors.inputs.ready 1; fi
if [ "$role" = bluetooth ]; then run bluetooth-inputs-ready setprop vendor.a9.bt.inputs.ready 1; fi
step ready
note complete

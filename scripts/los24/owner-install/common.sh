#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Sourced only from recovery. Tests rewrite these fixed roots in a private copy.
set +x
set -eu
set -f
BY=/dev/block/by-name
MAP=/dev/block/mapper
MOUNTS=/proc/mounts
META=/metadata
CACHE=/cache
OWNER=/sdcard/A9-Owner
# Public ZIP flow: owner confirmation and the tools `finish` needs live here (no computer step).
PUBLIC=/sdcard/A9-Install
SUPER=$BY/super
LP=$TOOLS/a9-owner-lp
owned_map=
die() { echo "A9 owner installer: $*" >&2; exit 1; }
quiet() { "$@" >/dev/null 2>&1 || die "operation failed; remain in TWRP"; }
file_sha() { sha256sum < "$1" | cut -d' ' -f1; }
size() { blockdev --getsize64 "$1"; }
cleanup() { if [ -n "$owned_map" ]; then dmctl delete "$owned_map" >/dev/null 2>&1 || :; fi; }
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
recovery() {
    [ "$(id -u)" = 0 ] || die "root recovery required"
    [ -n "$(getprop ro.twrp.version)" ] || die "TWRP required"
    [ "$(getprop ro.product.device)" = HLTE556N ] || die "unsupported codename"
    case "$(getprop ro.product.model)" in A9|'Hisense A9'|HLTE556N) ;; *) die "unsupported model" ;; esac
    # ro.boot.flash.locked is empty on this phone; the ABL reports unlocked as verifiedbootstate=orange.
    case "$(getprop ro.boot.flash.locked):$(getprop ro.boot.verifiedbootstate)" in
        0:*|:orange) ;;
        *) die "unlocked bootloader required" ;;
    esac
    # TWRP's boot HAL is 1.1: only get-current-slot, is-slot-bootable and is-slot-marked-successful
    # (answers are EXIT CODES, 0 = yes, nothing on stdout) and the set-* verbs exist. There is no
    # get-active-boot-slot (needs the v1.2 HAL, rc 70).
    current=$(bootctl get-current-slot) || die "TWRP bootctl/HAL unavailable"
    case "$current" in 0|1) ;; *) die "TWRP bootctl/HAL unavailable" ;; esac
    case "$current:$(getprop ro.boot.slot_suffix)" in 0:_a) booted=a ;; 1:_b) booted=b ;; *) die "slot identity mismatch" ;; esac
    capacity=$(cat /sys/class/power_supply/battery/capacity) || die "battery unavailable"
    case "$capacity" in ''|*[!0-9]*) die "battery unavailable" ;; esac
    [ "$capacity" -ge 50 ] && [ "$capacity" -le 100 ] || die "charge to at least 50 percent"
    [ "$(size "$BY/recovery_a")" = 100663296 ] &&
        [ "$(size "$BY/recovery_b")" = 100663296 ] || die "unexpected recovery layout"
    [ -x "$LP" ] || die "release recovery LP helper missing"
}
# Not part of recovery(): `owner.sh finish` legitimately runs in the (blocked) source slot.
booted_bootable() {
    bootctl is-slot-bootable "$current" >/dev/null 2>&1 || die "booted slot is not marked bootable; reboot TWRP first"
}
# After `twrp format data` TWRP leaves /metadata (and may leave /cache) unmounted: mount them here
# the way the Mount page does (physical ext4, same options as TWRP's fstab), then verify as usual.
ensure_mounted() {
    point=$1; partition=$2
    if ! awk -v p="$point" '$2==p {n++} END {exit n>=1 ? 0 : 1}' "$MOUNTS"; then
        [ -d "$point" ] || quiet mkdir -p "$point"
        quiet mount -t ext4 -o noatime,nosuid,nodev "$BY/$partition" "$point"
    fi
}
physical_mount() {
    point=$1; partition=$2
    row=$(awk -v p="$point" '$2==p {n++; d=$1; t=$3} END {if(n==1 && t=="ext4") print d; else exit 1}' "$MOUNTS") ||
        die "mount physical cache and metadata in TWRP"
    [ "$(stat -Lc %t:%T "$row")" = "$(stat -Lc %t:%T "$BY/$partition")" ] || die "unexpected physical mount"
}
lock_owner() {
    # mksh closes extra exec FDs in children unless forwarded explicitly.
    # The recovery shell retains this open-file-description lock until exit.
    exec 9> "$CACHE/a9-owner-install.lock"
    flock -xn 9 9>&9 >/dev/null 2>&1 || die "another recovery installer owns the phone"
}
idle() {
    physical_mount "$META" metadata
    quiet "$LP" idle "$META"
}
slotnum() { case "$1" in a) echo 0 ;; b) echo 1 ;; *) die "invalid slot" ;; esac; }
record() { quiet "$LP" journal "$SESSION" "$1" "$2"; }
unbootable() {
    n=$(slotnum "$1")
    # is-slot-bootable prints nothing: exit 0 = bootable, 70 = not bootable. Unbootable is any
    # nonzero exit, but only after the slot number was validated and the query is known to work
    # (the other slot's query must not fail for a reason other than the HAL answering).
    if bootctl is-slot-bootable "$n" >/dev/null 2>&1; then die "slot isolation unproved"; fi
    bootctl get-current-slot >/dev/null 2>&1 || die "TWRP bootctl/HAL unavailable"
}
block() { quiet bootctl set-slot-as-unbootable "$(slotnum "$1")"; unbootable "$1"; }
select_slot() {
    # set-active-boot-slot alone leaves a stale successful=1 on a slot that booted before (measured
    # r231). Unbootable first clears it (and set-active then restores bootable, active, full retries).
    quiet bootctl set-slot-as-unbootable "$(slotnum "$1")"
    quiet bootctl set-active-boot-slot "$(slotnum "$1")"
    # Prove by the HAL's own answer: the selected slot is bootable. A slot still marked successful
    # only means the ABL will not count retries for it; the other slot is blocked anyway.
    bootctl is-slot-bootable "$(slotnum "$1")" >/dev/null 2>&1 || die "slot selection unproved"
    if bootctl is-slot-marked-successful "$(slotnum "$1")" >/dev/null 2>&1; then
        echo "A9 owner installer: note: slot still marked successful after selection" >&2
    fi
}
map_partition() {
    part=$1
    table=$("$LP" table "$SUPER" "$part") || die "LP table unavailable"
    # Refuse an existing name. Never remove another recovery client's mapping.
    if dmctl getpath a9_owner_io >/dev/null 2>&1; then die "installer mapping already exists"; fi
    set -- $table
    quiet dmctl create a9_owner_io "$@"
    owned_map=a9_owner_io
    mapped=$(dmctl getpath "$owned_map") || die "mapping path unavailable"
    [ -b "$mapped" ] || die "mapping block node unavailable"
}
unmap_partition() { quiet dmctl delete "$owned_map"; owned_map=; }
remove_target_maps() {
    for base in system vendor product system_ext; do
        part=${base}_$target
        if dmctl getpath "$part" >/dev/null 2>&1; then
            quiet dmctl delete "$part"
        fi
    done
}
commit_data() {
    options=$(awk '$2=="/data" && $3=="f2fs" {print $4}' "$MOUNTS")
    case ",$options," in *,checkpoint=disable,*|*,checkpoint=disable:*,*) quiet mount -o remount,checkpoint=enable /data ;; esac
    quiet sync
}
clear_bcb() {
    # Preserve the Virtual A/B header and all other misc bytes.
    quiet dd if=/dev/zero of="$BY/misc" bs=1 count=2048 conv=notrunc,fsync
}
check_backup() {
    [ -f "$OWNER/backup/READY" ] && [ -f "$OWNER/BACKUP-EXPORTED" ] || die "export the owner backup to a computer first"
    expected=$(cat "$OWNER/BACKUP-EXPORTED")
    [ "$expected" = "$(file_sha "$OWNER/backup/SHA256SUMS")" ] || die "backup export confirmation differs"
    (cd "$OWNER/backup" && sha256sum -c SHA256SUMS >/dev/null 2>&1) || die "owner backup differs"
    source=$(cat "$OWNER/backup/source-slot")
    case "$source" in a) target=b ;; b) target=a ;; *) die "invalid backup slot" ;; esac
}
# Public flow: explicit owner confirmation instead of a computer-verified backup hash.
public_id() { printf %s I-HAVE-A-BACKUP | sha256sum | cut -d' ' -f1; }
public_confirm() {
    [ -f "$PUBLIC/confirm" ] && [ "$(tr -d ' \r\n' < "$PUBLIC/confirm")" = I-HAVE-A-BACKUP ] ||
        die "back up what you need, then: mkdir -p /sdcard/A9-Install; echo I-HAVE-A-BACKUP > /sdcard/A9-Install/confirm  (this install ERASES all data)"
}
# vbmeta for the target slot = this phone's OWN current vbmeta (source slot) with only the header
# flags word (offset 120, big-endian) set to 3 = HASHTREE_DISABLED|VERIFICATION_DISABLED. Same transform
# as package.py disable_vbmeta; nothing from any other phone is shipped. Output: $1 (65536 bytes max).
build_vbmeta() {
    src=$BY/vbmeta_$source; out=$1
    have=$(size "$src"); n=65536; [ "$have" -ge "$n" ] || n=$have
    [ "$n" -ge 256 ] || die "vbmeta partition too small"
    quiet dd if="$src" of="$out" bs=$n count=1
    # AVB0 magic, required_libavb_version major 1 minor 0.
    [ "$(head -c 4 "$out")" = AVB0 ] || die "this phone's vbmeta is not an AVB image"
    [ "$(dd if="$out" bs=1 skip=4 count=8 2>/dev/null | od -An -tx1 | tr -d ' \n')" = 0000000100000000 ] || die "unsupported vbmeta version"
    printf '\000\000\000\003' | dd of="$out" bs=1 seek=120 conv=notrunc >/dev/null 2>&1 || die "vbmeta patch failed"
    [ "$(stat -c %s "$out")" = "$n" ] || die "vbmeta size changed"
    [ "$(dd if="$out" bs=1 skip=120 count=4 2>/dev/null | od -An -tx1 | tr -d ' \n')" = 00000003 ] || die "vbmeta flags not set"
    vbmeta_bytes=$n
}
flash_vbmeta() {
    dest=$BY/vbmeta_$target
    [ "$(size "$dest")" -ge "$vbmeta_bytes" ] || die "vbmeta partition too small"
    dd if="$1" of="$dest" bs=4096 conv=fsync >/dev/null 2>&1 || die "vbmeta write failed"
    quiet sync
    quiet blockdev --flushbufs "$dest"
    [ "$(head -c "$vbmeta_bytes" "$dest" | sha256sum | cut -d' ' -f1)" = "$(file_sha "$1")" ] || die "vbmeta readback differs; remain in TWRP"
}
flash_member() {
    member=$1; dest=$2
    line=$(cat "$TOOLS/images.tsv" "$TOOLS/extra.tsv" | awk -v n="$member" '$3==n {print; c++} END {if(c!=1) exit 1}') || die "image entry unavailable"
    set -- $line; want=$1; bytes=$2
    [ "$(size "$dest")" -ge "$bytes" ] || die "image does not fit"
    unzip -p "$ZIP" "images/$member" | dd of="$dest" bs=1048576 conv=fsync >/dev/null 2>&1 || die "image write failed"
    quiet sync
    quiet blockdev --flushbufs "$dest"
    got=$(head -c "$bytes" "$dest" | sha256sum | cut -d' ' -f1)
    [ "$got" = "$want" ] || die "image readback differs; remain in TWRP"
}
format_once() {
    # The caller has already durably consumed this operation and isolated slots.
    # /tmp/recovery.log holds benign earlier failures (Get_Password_Data, /external_sd): judge only
    # what this format wrote, by byte offset, plus twrp's exit code and positive state checks.
    before=$(stat -c %s /tmp/recovery.log 2>/dev/null || echo 0)
    quiet twrp format data
    if tail -c +$((before + 1)) /tmp/recovery.log 2>/dev/null | grep -Ei 'unable to (wipe|format)|wipe (data )?failed|format(ting)? (data )?failed|mke2fs.*error|make_f2fs.*(error|fail)|fscrypt.*(policy|invalid)' >/dev/null; then
        die "format recovery log needs inspection; no automatic retry"
    fi
    # TWRP must reset metadata itself. Never add a raw metadata replay or fallback formatter.
    format_postcheck
}
format_postcheck() {
    ensure_mounted "$META" metadata; ensure_mounted "$CACHE" cache
    physical_mount "$META" metadata; physical_mount "$CACHE" cache
    [ ! -e "$META/vold/metadata_encryption/key" ] &&
        [ ! -e "$META/a9-los24-initialize" ] || die "metadata reset unproved; reconcile without repeating format"
    awk '$2=="/data" && $3=="f2fs" {n++} END {exit n==1 ? 0 : 1}' "$MOUNTS" || die "Data is not mounted f2fs after format; no automatic retry"
    [ ! -e /data/system ] && [ ! -e /data/app ] || die "Data is not empty after format; no automatic retry"
}

# Version receipts contain public release facts and hashes, never owner keys.
compat_value() {
    awk -v k="$2" '$1==k && NF==2 {print $2; n++} END {if(n!=1) exit 1}' "$1"
}
check_version() {
    [ "$(cat "$TOOLS/operation")" = "$phase" ] || die "request/package operation differs"
    [ "$(compat_value "$TOOLS/compat.tsv" schema)" = 1 ] || die "version metadata absent"
    [ "$(compat_value "$TOOLS/compat.tsv" data_id)" = "$data_id" ] || die "version/Data identity differs"
    # The package producer binds this canonical steady tuple to measured facts.
    [ "$(sort "$TOOLS/images.tsv" | sha256sum | cut -d' ' -f1)" = \
      "$(sort "$TOOLS/steady-images.tsv" | sha256sum | cut -d' ' -f1)" ] || die "version image tuple differs"
    [ "$phase" != fresh ] || return 0
    installed=$CACHE/a9-owner-installed
    [ -f "$installed/compat.tsv" ] && [ -f "$installed/steady-images.tsv" ] || die "installed version receipt absent; no inferred legacy upgrade"
    [ "$(file_sha "$installed/compat.tsv")" = "$(file_sha "$TOOLS/source-compat.tsv")" ] &&
        [ "$(file_sha "$installed/steady-images.tsv")" = "$(file_sha "$TOOLS/source-images.tsv")" ] || die "source version/tuple is not the installed receipt"
    for key in sdk sdk_full security_patch vendor_security_patch platform_cert_sha256 data_id data_epoch; do
        [ "$(compat_value "$TOOLS/compat.tsv" "$key")" = "$(compat_value "$TOOLS/source-compat.tsv" "$key")" ] || die "Data version/signing/rollback floor differs: $key"
    done
    newer=$TOOLS/compat.tsv; older=$TOOLS/source-compat.tsv
    new_sequence=$(compat_value "$TOOLS/compat.tsv" sequence)
    old_sequence=$(compat_value "$TOOLS/source-compat.tsv" sequence)
    if [ "$phase" = update ]; then
        [ "$new_sequence" -gt "$old_sequence" ] || die "release sequence must increase"
    else
        [ "$new_sequence" -lt "$old_sequence" ] || die "rollback sequence must decrease"
        newer=$TOOLS/source-compat.tsv; older=$TOOLS/compat.tsv
    fi
    prior=$(compat_value "$older" release_id)
    case ",$(compat_value "$newer" rollback_qualified_from)," in
        *",$prior,"*) ;; *) die "exact predecessor rollback is not qualified" ;;
    esac
    # Check actual source bytes before ANY slot, LP or Data mutation. Stale cache
    # receipts or another installation cannot authorize this package.
    while read -r want bytes name; do
        case "$name" in
            system.img|vendor.img) map_partition "${name%.img}_$source"; input=$mapped ;;
            boot.img|dtbo.img) input=$BY/${name%.img}_$source ;;
            *) die "unexpected source tuple member" ;;
        esac
        [ "$(head -c "$bytes" "$input" | sha256sum | cut -d' ' -f1)" = "$want" ] || die "installed source tuple differs; remain in TWRP"
        [ -z "$owned_map" ] || unmap_partition
    done < "$TOOLS/source-images.tsv"
}
store_version() {
    installed=$CACHE/a9-owner-installed
    quiet mkdir -p "$installed"
    quiet cp "$SESSION/data-id" "$installed/data-id"
    quiet cp "$TOOLS/compat.tsv" "$installed/compat.tsv"
    quiet cp "$TOOLS/steady-images.tsv" "$installed/steady-images.tsv"
    printf '%s\n' "$target" > "$installed/slot"
    quiet sync
    [ "$(file_sha "$installed/compat.tsv")" = "$(file_sha "$TOOLS/compat.tsv")" ] &&
        [ "$(file_sha "$installed/steady-images.tsv")" = "$(file_sha "$TOOLS/steady-images.tsv")" ] || die "version receipt readback differs"
}

#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# COORDINATOR ONLY: explicitly authorized RC1-A r7 -> secure RC1, slot A.
# No Data format, B writes, firmware, boot-chain or recovery image writes.
set +x
set -eu
TOOLS=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
. "$TOOLS/common.sh"
trap cleanup EXIT
recovery
[ "$booted" = a ] || die 'RC1-K requires TWRP booted and selected on A'
physical_mount "$CACHE" cache
lock_owner
idle
quiet "$LP" self-test
target=a
for point in /system /system_root /vendor /product /system_ext; do
    if awk -v p="$point" '$2==p {found=1} END {exit !found}' /proc/mounts; then
        die 'unmount target logical filesystems in TWRP first; keep Data mounted'
    fi
done
[ "$(getprop twrp.all.users.decrypted)" = true ] && [ -d /data/system_de/0 ] || die 'existing Data must be decrypted'
[ -d /metadata/vold/metadata_encryption/key ] || die 'existing wrapped Data key missing'
SESSION=$CACHE/rc1-k-install-a
[ ! -e "$SESSION" ] || die 'prior RC1-K attempt exists; reconcile without replay'
for manifest in images.tsv original-images.tsv; do
    awk 'NF!=3 || $1!~/^[0-9a-f]+$/ || length($1)!=64 || $2!~/^[0-9]+$/ || $2==0 {bad=1}
    {if($3!~/^(boot|system|vendor|dtbo)\.img$/ || seen[$3]++)bad=1;n++}
    END {exit bad || n!=4}' "$TOOLS/$manifest" || die 'required image inventory differs or empty'
done
# New tuple and recovery hashes are verified before the first slot/LP write.
while read -r want bytes name; do
    [ "$(file_sha "$TOOLS/images/$name")" = "$want" ] || die 'new image differs'
    [ "$(stat -c %s "$TOOLS/images/$name")" = "$bytes" ] || die 'new image size differs'
    case "$name" in boot.img|dtbo.img)
        capacity=$(size "$BY/${name%.img}_a")
        awk -v c="$capacity" -v n="$bytes" 'BEGIN {exit c<n}' || die 'physical partition too small';;
    esac
done < "$TOOLS/images.tsv"
read -r recovery_sha recovery_bytes < "$TOOLS/recovery.tsv"
for part in recovery_a recovery_b; do
    [ "$(head -c "$recovery_bytes" "$BY/$part" | sha256sum | cut -d' ' -f1)" = "$recovery_sha" ] || die 'accepted recovery differs'
done
# Bind rollback files, previously exported and checked on the host, to the
# actual original A bytes. No rollback image is sent back to the phone.
while read -r want bytes name; do
    case "$name" in
        system.img|vendor.img)
            part=${name%.img}_a; map_partition "$part"
            got=$(head -c "$bytes" "$mapped" | sha256sum | cut -d' ' -f1); unmap_partition;;
        boot.img|dtbo.img) part=${name%.img}_a; got=$(head -c "$bytes" "$BY/$part" | sha256sum | cut -d' ' -f1);;
        *) die 'unknown rollback member';;
    esac
    [ "$got" = "$want" ] || die 'current A differs from verified rollback backup'
done < "$TOOLS/original-images.tsv"
quiet "$LP" claim "$SESSION"
record phase preflight
sysbytes=$(awk '$3=="system.img" {print $2}' "$TOOLS/images.tsv")
venbytes=$(awk '$3=="vendor.img" {print $2}' "$TOOLS/images.tsv")
quiet "$LP" plan "$SUPER" a "$sysbytes" "$venbytes" "$SESSION/before.lp" "$SESSION/after.lp"
record phase write-consumed
block a
remove_target_maps
quiet "$LP" apply "$SUPER" a "$SESSION/before.lp" "$SESSION/after.lp"
flash_file() {
    name=$1; dest=$2
    read -r want bytes member <<EOF
$(awk -v n="$name" '$3==n {print;c++} END {if(c!=1)exit 1}' "$TOOLS/images.tsv")
EOF
    dd if="$TOOLS/images/$name" of="$dest" bs=1048576 conv=fsync >/dev/null 2>&1 || die 'write failed; remain in TWRP'
    quiet sync; quiet blockdev --flushbufs "$dest"
    [ "$(head -c "$bytes" "$dest" | sha256sum | cut -d' ' -f1)" = "$want" ] || die 'image readback differs'
    echo "readback_${name%.img}=PASS"
}
map_partition system_a; flash_file system.img "$mapped"; unmap_partition
map_partition vendor_a; flash_file vendor.img "$mapped"; unmap_partition
flash_file dtbo.img "$BY/dtbo_a"
flash_file boot.img "$BY/boot_a"
record phase complete
commit_data
clear_bcb
select_slot a
echo 'slot_a_install=PASS'
echo 'reboot_requested=false'
echo 'next=authorize owner host key, then coordinator reboots System'

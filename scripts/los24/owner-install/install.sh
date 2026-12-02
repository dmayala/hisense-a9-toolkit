#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Arguments supplied by update-binary: ZIP, extracted tool directory.
ZIP=$1
TOOLS=$2
. "$TOOLS/common.sh"
recovery
booted_bootable
physical_mount "$CACHE" cache
lock_owner
idle
SESSION=$CACHE/a9-owner-install
if [ -f "$TOOLS/public" ]; then
    # Public ZIP: fresh install only. The confirm file is the explicit intent (so no request file).
    public=1; phase=fresh; BACKUP_ID=$(public_id)
else
    public=; phase=$(cat "$OWNER/request") || die "create the request described in the installation guide"
fi
case "$phase" in
    fresh|update|rollback)
        if [ -n "$public" ]; then
            public_confirm
            source=$booted
            case "$source" in a) target=b ;; b) target=a ;; *) die "invalid booted slot" ;; esac
        else
            check_backup
            BACKUP_ID=$(cat "$OWNER/BACKUP-EXPORTED")
            [ "$source" = "$booted" ] || die "backup is for another booted slot"
        fi
        data_id=$(cat "$TOOLS/data-id")
        [ "$phase" = fresh ] || {
            [ -f "$CACHE/a9-owner-installed/data-id" ] &&
                [ "$(cat "$CACHE/a9-owner-installed/data-id")" = "$data_id" ] || die "update data identity differs"
            [ "$(cat "$CACHE/a9-owner-installed/slot")" = "$source" ] || die "running slot has no compatible installation receipt"
            [ -d "$META/vold/metadata_encryption/key" ] || die "existing encryption key missing"
        }
        check_version
        # Preflight every image before ANY slot, LP, or Data mutation.
        while read -r want bytes name; do
            got=$(unzip -p "$ZIP" "images/$name" | sha256sum | cut -d' ' -f1)
            [ "$got" = "$want" ] || die "package image checksum differs"
        done < "$TOOLS/images.tsv"
        while read -r want bytes name; do
            got=$(unzip -p "$ZIP" "images/$name" | sha256sum | cut -d' ' -f1)
            [ "$got" = "$want" ] || die "package vbmeta checksum differs"
        done < "$TOOLS/extra.tsv"
        if [ -n "$public" ]; then
            # The target vbmeta is derived from this phone's own, and the finish tools are placed on
            # /sdcard now: both before any slot, LP or Data mutation.
            build_vbmeta "$TOOLS/vbmeta.new"
            quiet mkdir -p "$PUBLIC"
            for f in owner.sh common.sh a9-owner-lp; do quiet cp "$TOOLS/$f" "$PUBLIC/$f"; done
            quiet sync
        fi
        # A new session is exclusive and consumed even on a later failure.
        if [ -e "$SESSION" ]; then
            [ "$(cat "$SESSION/phase")" = complete ] || die "prior session exists; reconcile it in TWRP"
            # A fresh install formats the shared Data: never repeat it for the same backup.
            [ -n "$public" ] || [ "$phase" != fresh ] || [ "$(cat "$SESSION/backup-id")" != "$BACKUP_ID" ] ||
                die "fresh installation already done for this backup; use update, or return first"
            quiet mv "$SESSION" "$CACHE/a9-owner-install.previous.$$"
        fi
        quiet "$LP" claim "$SESSION"
        record source-slot "$source"
        record target-slot "$target"
        record data-id "$data_id"
        quiet cp "$TOOLS/compat.tsv" "$SESSION/compat.tsv"
        record phase "$phase"
        record tuple-id "$(file_sha "$TOOLS/images.tsv")"
        record backup-id "$BACKUP_ID"   # public flow: the constant public_id, which finish recognizes
        sysbytes=$(awk '$3=="system.img" {print $2}' "$TOOLS/images.tsv")
        venbytes=$(awk '$3=="vendor.img" {print $2}' "$TOOLS/images.tsv")
        "$LP" plan "$SUPER" "$target" "$sysbytes" "$venbytes" "$SESSION/before.lp" "$SESSION/after.lp" || die "shared super does not fit"
        for part in boot dtbo vbmeta; do
            if [ "$part" = vbmeta ] && [ -n "$public" ]; then
                [ "$(size "$BY/vbmeta_$target")" -ge "$vbmeta_bytes" ] || die "physical image too large"
                continue
            fi
            bytes=$(cat "$TOOLS/images.tsv" "$TOOLS/extra.tsv" | awk -v n="$part.img" '$3==n {print $2}')
            [ "$(size "$BY/${part}_$target")" -ge "$bytes" ] || die "physical image too large"
        done
        quiet sync
        # The old Android may not boot on the new shared Data, including fallback.
        block "$target"
        [ "$phase" != fresh ] || block "$source"
        remove_target_maps
        quiet "$LP" apply "$SUPER" "$target" "$SESSION/before.lp" "$SESSION/after.lp"
        map_partition "system_$target"; flash_member system.img "$mapped"; unmap_partition
        map_partition "vendor_$target"; flash_member vendor.img "$mapped"; unmap_partition
        flash_member dtbo.img "$BY/dtbo_$target"
        # Destination slot only (the source slot keeps its own verification state, so the
        # return path boots the original ROM untouched). The owner's vbmeta, flags=3.
        if [ -n "$public" ]; then flash_vbmeta "$TOOLS/vbmeta.new"; else flash_member vbmeta.img "$BY/vbmeta_$target"; fi
        flash_member boot.img "$BY/boot_$target"
        # One phase of Android-side init: the steady vendor initializes wrapped keys itself on its
        # first boot after the Data format (data_init=fresh, measured r209/r220). The format is NOT
        # run here: `twrp format data` talks to the recovery main thread, which is busy running this
        # ZIP (measured r226: pipe_read deadlock). It runs from the terminal in `owner.sh finish`.
        if [ "$phase" = fresh ]; then
            quiet cp "$TOOLS/steady-images.tsv" "$SESSION/steady-images.tsv"
            record phase awaiting-format
            if [ -n "$public" ]; then echo "Images verified. Do NOT reboot yet. In the terminal run: sh /sdcard/A9-Install/owner.sh finish"
            else echo "Images verified. Do NOT reboot yet. In the terminal run: sh /sdcard/A9-Tools/owner.sh finish"; fi
        else
            store_version
            commit_data
            record phase complete
            clear_bcb
            select_slot "$target"
            echo "Images verified. Reboot System from TWRP."
        fi
        ;;
    *) die "request must be fresh, update, or rollback" ;;
esac

#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Run from TWRP terminal: sh /sdcard/A9-Tools/owner.sh backup|return|restore
set +x
set -eu
# Format Data deletes this very file (it lives on /sdcard); sh reads scripts incrementally.
# Re-run from a private copy in /tmp before doing anything.
if [ -z "${A9_OWNER_REEXEC:-}" ]; then
    A9_OWNER_SRC=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd); export A9_OWNER_SRC
    self=/tmp/a9-owner-sh.$$; cp "$0" "$self" || exit 1
    A9_OWNER_REEXEC=1 exec /system/bin/sh "$self" "$@"
fi
SOURCE_TOOLS=$A9_OWNER_SRC
TOOLS=/tmp/a9-owner-tools.$$
umask 077
mkdir "$TOOLS" || exit 1
trap 'rm -rf "$TOOLS"' EXIT
cp "$SOURCE_TOOLS/common.sh" "$SOURCE_TOOLS/a9-owner-lp" "$TOOLS/" || exit 1
chmod 700 "$TOOLS/a9-owner-lp" || exit 1
. "$TOOLS/common.sh"
trap 'cleanup; rm -rf "$TOOLS"' EXIT
recovery
# After a format (or a crash after it) TWRP leaves these unmounted; finish's session lives on Cache.
if [ "${1:-}" = finish ]; then ensure_mounted "$META" metadata; ensure_mounted "$CACHE" cache; fi
physical_mount "$CACHE" cache
lock_owner
idle
case "${1:-}" in
    backup)
        booted_bootable
        [ ! -e "$OWNER/backup" ] || die "backup exists; choose a new owner directory by preserving the old one on the computer"
        quiet mkdir -p "$OWNER"
        # User makes a TWRP Data backup named pre-los24 using the UI first.
        # Do not print the original TWRP path (it can contain a device ID).
        # Globbing is locally enabled only for this fixed TWRP path.
        set +f
        set -- /sdcard/TWRP/BACKUPS/*/pre-los24
        set -f
        [ "$#" = 1 ] && [ -d "$1" ] || die "make exactly one pre-los24 Data backup on internal storage in TWRP first"
        databackup=$1
        [ -d /data/media/0 ] || die "decrypt Data and internal storage first"
        # Reserve enough for images plus all internal files; win backup already exists.
        used=$(du -sk /data/media/0 | awk '{print $1}')
        free=$(df -k "$OWNER/.." | tail -n 1 | awk '{print $4}')
        needkb=$((used + $(size "$SUPER") / 1024 + 2097152))
        [ "$free" -gt "$needkb" ] || die "insufficient internal space; export files to the computer before proceeding"
        quiet mkdir -p "$OWNER/backup/data" "$OWNER/backup/inputs"
        printf '%s\n' "$booted" > "$OWNER/backup/source-slot"
        # Copy only Data backup members, excluding the device-bearing directory name.
        set +f
        found=0
        for file in "$databackup"/data.*.win* "$databackup"/data.info; do
            [ -f "$file" ] || continue
            quiet cp "$file" "$OWNER/backup/data/"
            case "$file" in *.win|*.win[0-9][0-9][0-9]) found=1 ;; esac
        done
        set -f
        [ "$found" = 1 ] || die "Data archive unavailable"
        # Internal storage is excluded by TWRP Data backups. Exclude the current
        # backup and TWRP tree, avoiding recursion and duplicate archives.
        if find /data/media/0 ! -type f ! -type d -print | grep -q .; then
            die "internal storage has unsupported links or special files"
        fi
        quiet tar -cpf "$OWNER/backup/internal.tar" -C /data/media/0 --exclude=./A9-Owner --exclude=./TWRP .
        (cd /data/media/0 && find . -type d \( -path ./A9-Owner -o -path ./TWRP \) -prune -o -type f -exec sha256sum {} \; > "$OWNER/backup/internal.sha256") || die "internal file inventory failed"
        for base in boot dtbo vbmeta recovery; do
            quiet dd if="$BY/${base}_$booted" of="$OWNER/backup/$base.img" bs=1048576
        done
        quiet "$LP" capture "$SUPER" "$OWNER/backup/layout.lp"
        for base in system vendor product system_ext; do
            bytes=$("$LP" size "$SUPER" "${base}_$booted") || die "source LP size unavailable"  # absent partition prints 0
            if [ "$bytes" = 0 ]; then
                : > "$OWNER/backup/$base.img"
            else
                map_partition "${base}_$booted"
                quiet dd if="$mapped" of="$OWNER/backup/$base.img" bs=1048576
                unmap_partition
            fi
        done
        # Signed firmware only: NEVER export persist, userdata, modemst*, fsg,
        # fsc, EFS, soc0 or personal runtime identity as release build inputs.
        quiet dd if="$BY/modem_$booted" of="$OWNER/backup/inputs/modem.img" bs=1048576
        quiet dd if="$BY/keymaster_$booted" of="$OWNER/backup/inputs/keymaster_a.bin" bs=1048576
        # Fixed names also work when the original slot was B.
        quiet cp "$OWNER/backup/dtbo.img" "$OWNER/backup/inputs/dtbo.img"
        quiet cp "$OWNER/backup/vendor.img" "$OWNER/backup/inputs/vendor.img"
        (cd "$OWNER/backup" && find . -type f ! -name SHA256SUMS ! -name READY -exec sha256sum {} \; > SHA256SUMS) || die "backup hashing failed"
        commit_data
        printf '%s\n' owner-backup-v1 > "$OWNER/backup/READY"
        commit_data
        echo "Private backup complete. Copy the entire A9-Owner/backup directory to the computer and verify SHA256SUMS there."
        ;;
    return)
        check_backup
        SESSION=$CACHE/a9-owner-install
        [ "$(cat "$SESSION/source-slot")" = "$source" ] &&
            [ "$(cat "$SESSION/target-slot")" = "$target" ] &&
            [ "$(cat "$SESSION/backup-id")" = "$(cat "$OWNER/BACKUP-EXPORTED")" ] || die "backup does not match this installation"
        [ "$(cat "$SESSION/phase")" = complete ] || die "installation is incomplete; coordinator recovery required"
        # Source boot/DTBO/vbmeta and all LP contents must still match the backup.
        for base in boot dtbo vbmeta; do
            bytes=$(stat -c %s "$OWNER/backup/$base.img")
            [ "$(head -c "$bytes" "$BY/${base}_$source" | sha256sum | cut -d' ' -f1)" = "$(file_sha "$OWNER/backup/$base.img")" ] || die "source image differs"
        done
        for base in system vendor product system_ext; do
            if [ "$(stat -c %s "$OWNER/backup/$base.img")" = 0 ]; then
                [ "$("$LP" size "$SUPER" "${base}_$source")" = 0 ] || die "source empty partition differs"
                continue
            fi
            map_partition "${base}_$source"
            [ "$(file_sha "$mapped")" = "$(file_sha "$OWNER/backup/$base.img")" ] || die "source logical partition differs"
            unmap_partition
        done
        # Do not enable old Android while release Data is still present.
        # The release boot is deliberately retired before resetting shared Data.
        record phase return-consumed
        block "$target"; block "$source"
        quiet dd if=/dev/zero of="$BY/boot_$target" bs=4096 count=1 conv=notrunc,fsync
        page=$(head -c 4096 "$BY/boot_$target" | sha256sum | cut -d' ' -f1)
        zero=$(head -c 4096 /dev/zero | sha256sum | cut -d' ' -f1)
        [ "$page" = "$zero" ] || die "release boot retirement unproved"
        format_once
        record phase source-needs-first-boot
        clear_bcb; select_slot "$source"
        echo "Reboot the original ROM once, then return to its matching TWRP to restore Data and internal storage from the computer backup."
        ;;
    restore)
        check_backup
        SESSION=$CACHE/a9-owner-install
        [ "$(cat "$SESSION/phase")" = source-needs-first-boot ] &&
            [ "$(cat "$SESSION/source-slot")" = "$source" ] &&
            [ "$(cat "$SESSION/backup-id")" = "$(cat "$OWNER/BACKUP-EXPORTED")" ] || die "return session differs"
        [ "$booted" = "$source" ] && [ -d /data/user_de/0 ] &&
            [ -d "$META/vold/metadata_encryption/key" ] || die "boot the original ROM once and decrypt in its matching TWRP first"
        record phase restore-consumed
        block "$source"
        quiet twrp restore "$OWNER/backup/data" D
        quiet cp /tmp/recovery.log "$SESSION/restore-recovery.log"
        if grep -Ei 'failed|error|unable|fscrypt.*(policy|invalid)' "$SESSION/restore-recovery.log" >/dev/null; then
            die "restore log failed; remain in TWRP without repeating restore"
        fi
        quiet tar -xpf "$OWNER/backup/internal.tar" -C /data/media/0
        (cd /data/media/0 && sha256sum -c "$OWNER/backup/internal.sha256" >/dev/null 2>&1) || die "internal file readback differs"
        commit_data; clear_bcb
        record phase returned
        select_slot "$source"
        echo "Data and internal files restored and checked. Reboot System from TWRP; the disposable release slot remains retired."
        ;;
    finish)
        SESSION=$CACHE/a9-owner-install
        # Resumable: awaiting-format (first run) or reset-consumed (a crash/kill after the format began).
        phase=$(cat "$SESSION/phase" 2>/dev/null) || die "no installed-but-unformatted session for this backup"
        source=$(cat "$SESSION/source-slot" 2>/dev/null) || die "session slot record missing"
        target=$(cat "$SESSION/target-slot" 2>/dev/null) || die "session slot record missing"
        case "$source$target" in ab|ba) ;; *) die "session slots are inconsistent" ;; esac
        sid=$(cat "$SESSION/backup-id" 2>/dev/null) || die "session backup confirmation missing"
        # The LP journal only takes its fixed keys: a public session is recognized by its backup-id.
        public=; [ "$sid" != "$(public_id)" ] || public=1
        case "$phase" in
            awaiting-format)
                if [ -n "$public" ]; then
                    public_confirm
                    [ "$sid" = "$(public_id)" ] || die "no installed-but-unformatted session for this confirmation"
                else
                    check_backup
                    [ "$sid" = "$(cat "$OWNER/BACKUP-EXPORTED")" ] || die "no installed-but-unformatted session for this backup"
                fi ;;
            reset-consumed)
                # The format deleted /sdcard (backup, BACKUP-EXPORTED) by design: prove the same session
                # from what survives on Cache/metadata instead of the /sdcard copy.
                [ "${#sid}" = 64 ] && [ -z "$(printf %s "$sid" | tr -d 0-9a-f)" ] || die "session backup confirmation malformed"
                for f in compat.tsv steady-images.tsv data-id; do [ -s "$SESSION/$f" ] || die "session record missing: $f"; done
                while read -r want bytes member; do
                    p=$BY/${member%.img}_$target
                    [ -e "$p" ] || continue   # logical partitions are proved by the install readback; raw ones again here
                    [ "$(head -c "$bytes" "$p" | sha256sum | cut -d' ' -f1)" = "$want" ] || die "target image differs from the install session: $member"
                done < "$SESSION/steady-images.tsv" ;;
            *) die "no installed-but-unformatted session for this backup" ;;
        esac
        [ "$booted" = "$source" ] || die "run finish in the TWRP you installed from (original slot)"
        case "$phase" in
            awaiting-format) unbootable "$source" ;;
            # A resume may find the source bootable again (runner or owner `fastboot set_active` after a
            # failed finish). The session and target images are proved above: block it now, same as install.
            reset-consumed) block "$source" ;;
        esac
        case "$phase" in
            awaiting-format)
                # The format deletes the computer-verified backup copy on the phone: it was exported already.
                record phase reset-consumed
                format_once ;;
            reset-consumed)
                # Never format twice. Continue only if the format provably happened: metadata reset,
                # f2fs Data without the old system tree. Otherwise the state is unclear: stop.
                ( format_postcheck ) || die "format already consumed but its result is unproved; run twrp format data by hand, then finish again" ;;
            *) die "no installed-but-unformatted session for this backup" ;;
        esac
        cp "$SESSION/compat.tsv" "$TOOLS/compat.tsv" 2>/dev/null || die "session version receipt missing"
        cp "$SESSION/steady-images.tsv" "$TOOLS/steady-images.tsv" || die "session tuple missing"
        store_version
        commit_data
        clear_bcb
        select_slot "$target"
        record phase complete
        echo "Data formatted, receipts saved, slot selected. Reboot System from TWRP; first boot sets up encrypted storage (several minutes)."
        ;;
    *) die "action must be backup, return, restore, or finish" ;;
esac

# Restoring personal data onto mainline B

Updated 2026-10-27: **casefold OFF is now the build policy.** The next fresh Data
filesystem is intended to match the stock-kernel LOS/TWRP format. Wrapped FBE,
metadata encryption and dm-default-key settings remain unchanged. `CONFIG_UNICODE`
stays enabled in mainline; support in the kernel does not enable a disk feature.

This is a host-only implementation and procedure. No phone commands below have
been executed, and the personal backup's payloads remain unread and unchanged.
A phone round trip on throwaway data is required before the personal restore.
The earlier recommendation to use a stock-restore/export bridge applied to
casefold-enabled images through integ42; that remains a fallback if this trial
fails. **Installing the new vendor does not remove casefold from existing Data.**
A fresh format is required; do not clear feature bits on a populated filesystem.

## Commit recovery writes before every reboot

**2026-10-27 coordinator finding:** stock TWRP successfully decrypts the new
mainline Data, but mounts it with `checkpoint=disable:0`. Its restore and pushed
files can disappear on the next mainline boot: fsck reported checkpoint flags
`0x1040` (DISABLED | CRC_RECOVERY, no UMOUNT). The coordinator verified that
`mount -o remount,checkpoint=enable /data; sync` before reboot preserves writes.
A successful extraction log and readable files in the same recovery boot are
therefore insufficient proof of a restore.

The updated `twrp-backup.sh` and `twrp-restore.sh` commit and sync before success,
including `--stay`, and attempt the same on an error after Data is available.
`twrp.sh exit` does this before clearing BCB or rebooting. A failed remount,
still-disabled readback, or failed sync returns nonzero and prevents the helper
from rebooting/reporting success. This is a **remount**, preserving the fscrypt
superblock and keys; do not unmount Data.

For manual `twrp restore`, adb pushes or a bootloader handoff outside these
helpers, run the following **after the final write and before reboot**:

```bash
/home/user/A9/scripts/twrp.sh commit
```

That command reads `/proc/mounts`, enables a disabled f2fs Data checkpoint,
checks that it is no longer disabled, and syncs while retaining TWRP. The
underlying coordinator-verified command, if using an older checkout, is:

```bash
"$ADB" shell 'mount -o remount,checkpoint=enable /data && sync'
"$ADB" shell 'grep " /data f2fs " /proc/mounts'
# Stop if checkpoint=disable or checkpoint=disable:... remains, or either command failed.
```

The [boot-control findings and build fix](../scripts/mainline/boot-control/README.md)
restore stock QTI `IBootControl` so normal Android checkpoint commit can mark
its current slot successful. Missing boot control in the old mainline vendor
explains a missing success-marking path, but recovery A checks **A's** flag,
not B's. A pending metadata checkpoint is another possible trigger. Keep this
exit safeguard regardless of which Android build or recovery slot was used.
The HAL change requires a new build and phone qualification; it does not patch
the currently installed image or guarantee recovery A has no pending checkpoint.

## What the build changes

[build14.py](../scripts/mainline/reboot/build14.py) renders the inherited hardware
RC and vendor properties using [fbe-config.py](../scripts/mainline/reboot/fbe-config.py).
Both now select `external_storage.casefold.enabled=false`, including replacing
FIX11's early-init `true` assignment. The early-init assignment matters: just
changing build.prop would leave the later init command enabling casefold again.
The renderer also rejects an inherited `fscompress` fsmgr flag on **any** fstab
row, because vold derives `vold.has_compress` from all rows. Current fstab has
none; its encryption policy and quota flags are retained byte for byte, apart
from the already-existing `wait` addition.

The LOS 23.2 format path is:

- [vold fs/F2fs.cpp](https://github.com/LineageOS/android_system_vold/blob/lineage-23.2/fs/F2fs.cpp)
  calls `make_f2fs -f -d1 -g android`. It adds `-O casefold -C utf8` only when
  `external_storage.casefold.enabled` is true, and compression/extra_attr only
  when `vold.has_compress` is true.
- [fs_mgr_format.cpp](https://github.com/LineageOS/android_system_core/blob/lineage-23.2/fs_mgr/fs_mgr_format.cpp)
  uses the same casefold property for Data, keeps project quota/extra_attr, and
  derives compression from the entry's `fscompress` flag. Neither path selects
  casefold merely because the running kernel supports it.
- The old `ro.emulated_storage.casefold`/`projid` names were
  [renamed in AOSP](https://android.googlesource.com/platform/system/core/+/ea751d94dd10d1cd12cd7539a750b4ca61593ebe%5E%21/).
  They are not the switches used by LOS 23.2's formatters. Project IDs are now
  enabled by the Android mkfs preset/fs_mgr; disabling `ro.emulated_storage.*`
  indiscriminately would not be the casefold fix. FUSE/sdcardfs selection is
  unchanged.
- [Android mkfs preset](https://android.googlesource.com/platform/external/f2fs-tools/+/refs/heads/android16-release/mkfs/f2fs_format_main.c)
  supplies encryption, extra_attr, project_quota, quota_ino and verity. It does
  not implicitly add compression, inode_checksum or sb_checksum. The shipped
  LOS v8 `make_f2fs` 1.16.0 was also executed on regular host files below.

The hardware-wrapped flags remain
`fileencryption=aes-256-xts:aes-256-cts:v2+inlinecrypt_optimized+wrappedkey_v0`,
`metadata_encryption=aes-256-xts:wrappedkey_v0`,
`keydirectory=/metadata/vold/metadata_encryption`, and
`ro.crypto.dm_default_key.options_format.version=2`. No vold, Keymaster,
crypto-module or metadata-target binary is patched. Existing-key boots still
mount instead of formatting, as implemented by
[a9ml-wrapped-start.sh](../scripts/mainline/reboot/vendor/bin/a9ml-wrapped-start.sh).

## Feature comparison and evidence limits

[Integ39](../scripts/mainline/boot-deadline/INTEG39.txt) established successful
metadata decryption followed by stock recovery's rejection:

> Filesystem with casefold feature cannot be mounted without CONFIG_UNICODE

The retained stock kernel config has `CONFIG_UNICODE` and
`CONFIG_F2FS_FS_COMPRESSION` unset; quota and encryption support are present.
The recorded stock-recovery format command in
`/home/user/A9-build/mainline/b-try-20261023T024458Z-1256067/return-a-repair.log`
selects `make_f2fs -g android -O project_quota,extra_attr` (that particular attempt
ended with error 255; it records the requested options, not a successful format).
The TWRP source's `Wipe_F2FS()` uses the same preset and adds casefold/compression
only on request. The earlier successful stock-kernel format/restore is recorded
in [twrp-backup.md](twrp-backup.md).

Host replay with the **same shipped LOS v8 formatter** produced these feature
bits in both superblock copies. “Stock” means replay of the recorded stock/TWRP
command, not a newly read phone superblock:

| On-disk feature | Stock command replay | Old mainline | New mainline |
| --- | --- | --- | --- |
| encryption (`0x1`) | on | on | on |
| extra_attr (`0x8`) | on | on | on |
| project_quota (`0x10`) | on | on | on |
| inode_checksum (`0x20`) | off | off | off |
| flexible_inline_xattr (`0x40`) | off | off | off |
| quota_ino (`0x80`) | on | on | on |
| inode_crtime (`0x100`) | off | off | off |
| lost_found (`0x200`) | off | off | off |
| verity (`0x400`) | on | on | on |
| sb_checksum (`0x800`) | off | off | off |
| casefold (`0x1000`) | off | **on** | **off** |
| compression (`0x2000`) | off | off | off |
| blkzoned / other feature bits | off | off | off |
| **Complete mask** | **`0x499`** | **`0x1499`** | **`0x499`** |

No saved raw/decrypted userdata superblock bitmap was found in the inspected
backup metadata/log evidence. The TWRP archive records logical files, not a raw
Data superblock; metadata.img is the encryption-key filesystem, not that bitmap.
Thus physical feature parity is a **dry-run observation still to collect**, not
an invented historical measurement. Host evidence and public sources are in
`/home/user/A9-build/mainline/stock-f2fs-host-20261027/`. Formatter SHA-256:
`ea56ada17f606275cbb5bdb9ed8f225f073713a99a9055021dfdd40b920843bd`.
The three 512 MiB regular-file fixtures were removed after checking both copies;
there were no mounts, loop devices, root operations or phone access.

## Data-only tools

`/home/user/A9/scripts/twrp-backup.sh NAME --data-only` selects **DO** (Data,
compressed), omitting Boot and the raw metadata/misc snapshots. Internal storage
is still copied separately unless `--no-storage` is requested. The default
continues to select DBO for legacy backups.

`/home/user/A9/scripts/twrp-restore.sh NAME --write --data-only` selects **D**.
Add `--stay` to retain recovery for an explicit slot-B boot; Android comparisons
and internal-storage copying are deferred in that mode (`--stay --storage` is
rejected). Default restoration still selects **DB**: **never omit `--data-only`
for mainline**. Both tools inherit an existing coordinator USB lock.

A backup started in TWRP has no Android package/key/account reference. Capture
those separately before entering recovery, and compare them after boot; do not
mistake the helper's retained-recovery result for an Android verification pass.

## Future phone dry run — throwaway B only

The coordinator chooses/builds/flashes the exact no-casefold images. This
procedure does not ask another worker to build or run anything. Keep drain off.
Use a development image with working `adb root` for this first trial. Its boot
must use the retaining dogfood logger, or an existing coordinator-owned lease
must cover all manual steps and boot transitions; an unowned test/deadline boot
can reset to A midway through restoration. No normal
`b-try FORMAT=1` owner may surround it: that runner's return cleanup formats shared
Data. A and B share Data; the existing A is throwaway per the user's decision.

The following are **future** Bash commands in the exclusive phone owner's shell.
Keep evidence private; do not publish raw properties, paths, account names or
superblocks. First boot the new mainline B once, create disposable app state and
one disposable account through the UI, and unlock user 0. Include both ordinary
CE data and a direct-boot-aware app's DE state. Start without a PIN; test one
later. Initial formatting may be TWRP format followed by mainline boot, or the
existing fresh-key mainline vold format path; both must yield the mask above.

```bash
set -euo pipefail
export A9_HOME=/home/user/A9
export ADB="$(command -v adb)" FB="$(command -v fastboot)"
. /home/user/A9/scripts/a9-env.sh
a9_usb_lock_inherit
umask 077
TRIAL=/home/user/A9-build/mainline/twrp-nocasefold-trial-$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$TRIAL/before" "$TRIAL/after"
NAME=mainline-nocasefold-trial-$(date -u +%Y%m%dT%H%M%SZ)
"$ADB" root
a9_wait_stable device 120
test "$("$ADB" shell id -u | tr -d '\r\n')" = 0
test "$("$ADB" shell getprop ro.boot.slot_suffix | tr -d '\r\n')" = _b
test "$("$ADB" shell getprop external_storage.casefold.enabled | tr -d '\r\n')" = false
"$ADB" shell 'pm list packages --show-versioncode' > "$TRIAL/before/packages.txt"
"$ADB" shell 'pm list packages -U' > "$TRIAL/before/uids.txt"
"$ADB" shell 'dumpsys account' > "$TRIAL/before/accounts-private.txt"
"$ADB" shell 'cat /system/etc/selinux/plat_mac_permissions.xml' > "$TRIAL/platform.xml"
"$ADB" shell 'printf nocasefold-trial > /sdcard/Download/a9-restore-marker.txt'
```

Record numeric ownership and SELinux labels for the disposable apps. Require
live FBE evidence `crypto_state_read=1 wrapped_key_68=1 native_wrapped_xts=1`,
real f2fs Data and unlocked CE; do not accept a RAM fallback. Save that evidence
with the build identity. Where stock A is available before the initial wipe,
capture its feature mask too; the current on-phone baseline has not been read
by this host-only task.

Read only filesystem metadata from the **mounted decrypted Data device**, never
raw encrypted userdata, to compare the actual feature bits. The buffer stays in
private trial evidence; only the masks need reporting:

```bash
data_dev=$("$ADB" shell "awk '\$2==\"/data\" && \$3==\"f2fs\" {print \$1}' /proc/mounts" | tr -d '\r')
test -n "$data_dev"
"$ADB" exec-out "dd if=$data_dev bs=4096 count=2 2>/dev/null" > "$TRIAL/data-superblocks.bin"
python3 - "$TRIAL/data-superblocks.bin" <<'PYMASK'
from pathlib import Path
import struct,sys
b=Path(sys.argv[1]).read_bytes()
for start in (1024,5120):
    assert struct.unpack_from('<I',b,start)[0] == 0xf2f52010
    mask=struct.unpack_from('<I',b,start+2180)[0]
    print(f'f2fs feature mask: {mask:#x}')
    assert mask == 0x499
PYMASK
```

Use the already tested stock-fastbootd recovery transition; mainline's direct
reboot-recovery can be redirected to bootloader. Recovery A and B both use the
stock kernel; working temporarily in recovery A does **not** boot Android A.
These helpers preserve the intended Android slot explicitly:

```bash
to_twrp_a() {
    "$ADB" reboot bootloader
    a9_wait_fastboot no 180
    "$FB" set_active a
    "$FB" reboot fastboot
    a9_wait_fastboot yes 180
    "$FB" reboot recovery
    a9_wait_stable recovery 180
    test "$("$ADB" shell getprop ro.boot.slot_suffix | tr -d '\r\n')" = _a
    test -n "$("$ADB" shell getprop ro.twrp.version | tr -d '\r\n')"
}
boot_mainline_b() {
    # Commit all recovery writes, including manual pushes/restores, before reboot.
    /home/user/A9/scripts/twrp.sh commit
    /home/user/A9/scripts/twrp.sh bcb
    "$ADB" reboot bootloader
    a9_wait_fastboot no 180
    "$FB" set_active b
    "$FB" reboot
    a9_wait_boot 900
    test "$("$ADB" shell getprop ro.boot.slot_suffix | tr -d '\r\n')" = _b
    "$ADB" root
    a9_wait_stable device 120
}
to_twrp_a
"$ADB" shell 'grep " /data f2fs " /proc/mounts'
"$ADB" shell 'cat /data/media/0/Download/a9-restore-marker.txt'
/home/user/A9/scripts/twrp-backup.sh "$NAME" --data-only --stay
```

If Data is not mounted/decrypted or the CE marker is unreadable, **stop** and save
recovery/kernel diagnostics. Do not format in response to a failed compatibility
check. Require successful complete backup/digests and off-device internal files
before wiping. Inspect the saved recovery log for backup failures; a transport
or command return code alone does not prove completeness.

To test the stronger **full format/new keys** case, wipe the throwaway Data in
TWRP, check the format log, then boot mainline once **before** restoration. That
extra bootstrap creates fresh DE/CE keys; restoring old files into an unprepared
empty filesystem is not a substitute. TWRP maps its symbolic fscrypt policies
to these new keys. A simple `twrp wipe data` retaining existing keys can also be
tried, but does not qualify a restore across full format.

```bash
"$ADB" shell twrp format data > "$TRIAL/format.log" 2>&1
if grep -qiE 'Unable to wipe|In use' "$TRIAL/format.log"; then
    echo 'Format incomplete: retain recovery, use the existing bounded A-side format repair, then stop and inspect.' >&2
    exit 1
fi
boot_mainline_b
# Unlock user 0; verify real wrapped FBE and the 0x499 mask again.
# Do not add a new PIN or personal account on this bootstrap installation.
to_twrp_a
/home/user/A9/scripts/twrp-restore.sh "$NAME" --write --data-only --stay
"$ADB" pull /tmp/recovery.log "$TRIAL/restore-recovery-private.log"
# Inspect this log: fscrypt policy, extraction, mount or ownership errors fail the trial.
boot_mainline_b
```

Restore internal storage through Android FUSE after the Data-only restore. This
also works with names containing spaces; skip MediaProvider's generated caches:

```bash
BACKUP=$A9_DATA/Backups/twrp/$NAME
shopt -s nullglob dotglob
for entry in "$BACKUP"/internal/*; do
    case "${entry##*/}" in TWRP|.transforms|.picker_transcoded|.thumbnails) continue ;; esac
    "$ADB" push "$entry" /sdcard/
done
"$ADB" shell 'cat /sdcard/Download/a9-restore-marker.txt'
"$ADB" shell 'pm list packages --show-versioncode' > "$TRIAL/after/packages.txt"
"$ADB" shell 'pm list packages -U' > "$TRIAL/after/uids.txt"
"$ADB" shell 'dumpsys account' > "$TRIAL/after/accounts-private.txt"
diff -u "$TRIAL/before/packages.txt" "$TRIAL/after/packages.txt"
diff -u "$TRIAL/before/uids.txt" "$TRIAL/after/uids.txt"
```

Verify the actual app contents, account identity/sync (not raw timestamped
`dumpsys` equality), DE state, numeric ownership, SELinux types/categories and
CE file hashes. TWRP restores numeric ownership and saved labels; do not blanket
chown app data or run recovery's generic restorecon over apps. If a relabel is
needed, use Android's package-aware `restorecon -D -R -F` on the affected app
roots and verify the resulting categories. Investigate any policy-setting error;
TWRP's libtar can log a policy failure without aborting extraction.

Finally cold reboot B, unlock it, and repeat app/file/account/FBE checks. Set a
test PIN, reboot/unlock again, and test TWRP CE decryption with that credential
separately before relying on recovery for PIN-protected personal data. Boot
readback/identity must still be the same mainline B: no old Boot was restored.

## Personal restore, only after the trial passes

The original `$A9_DATA/Backups/twrp/pre-format-20261014` is file-based
Data in four compressed parts plus a separate 96 MiB Boot and `internal/` files.
Metadata records 254 packages, 22 user apps and one redacted account on LOS v7;
v8 retains the compatible platform signer. Verify integrity and the exact target
signer in a later authorized phone session. This task did not read archive
payloads or hash them. Do not concatenate the numbered parts, restore Boot,
write raw metadata/misc, or replay old vold/keystore/lock credentials.

On prepared, unlocked mainline B, the helper's **check-only** mode performs the
existing platform-key/manifest/digest checks. Its normal recovery-entry command
is not the mainline transition above. Therefore check in Android, enter recovery
explicitly, and request **D** directly for this original Android-referenced
backup (the helper requires Android for its reference key check):

```bash
/home/user/A9/scripts/twrp-restore.sh pre-format-20261014 --data-only
to_twrp_a
ORIGINAL=$A9_DATA/Backups/twrp/pre-format-20261014
BDIR=$(cat "$ORIGINAL/reference/twrp-path.txt")
"$ADB" shell "mkdir -p '$BDIR'"
"$ADB" push "$ORIGINAL/twrp/." "$BDIR/"
"$ADB" shell "twrp restore '$BDIR' D"
"$ADB" pull /tmp/recovery.log "$TRIAL/personal-restore-recovery-private.log"
/home/user/A9/scripts/twrp.sh commit
# Require successful extraction/policy restore before continuing.
boot_mainline_b
```

Then use the same space-safe internal copy loop with `BACKUP=$ORIGINAL`, compare
the saved package/app/account reference and actual app access, and reboot/unlock.
The platform signer set and old stock fallback details are in
[twrp-backup.md](twrp-backup.md). Some hardware-bound tokens may require sign-in.
Do not enable old Magisk/LSPosed modules wholesale; the separately prepared
mainline Magisk Boot supplies root. Make a new backup covering subsequent changes.
If this fails, keep the original backup and use stock rollback below, followed
by app-native/Google backup and the private app inventory for a logical migration.

## Returning to Android A

Removing casefold removes the **observed** stock-kernel mount blocker. With the
same 0x499 filesystem features and unchanged wrapped-FBE policy, A is expected
to mount it without formatting, but a successful stock TWRP mount alone does not
prove Android A user0 initialization. On throwaway data, test an explicit A boot
without proactive formatting, capture failures, then return to B if necessary.
The existing disposable-run `b-try` format repair is **not removed** until that
cross-kernel Android boot is verified. It must never own personal restored Data:
its current proactive cleanup would still erase it even on a compatible format.
Do not solve an A boot failure by automatically formatting personal Data.

## Rollback to the saved stock-kernel state

This is the proven destination for the old TWRP backup, and also the recovery
bridge above. Future coordinator actions only; first export any newer B changes.

1. Restore the current **2026-10-17 v8 golden**, not the older v7 dump mentioned
   in some historical notes:

   ```bash
   GOLDEN=$A9_DATA/Backups/edl_2026-10-17_102417 \
     /home/user/A9/scripts/restore-golden.sh --write --enter
   ```

   This restores the saved OS/Boot/recovery and cleaned BCB, **not userdata or
   metadata**. Stock Android can consequently fail to boot while mainline's
   incompatible casefold Data remains. Do not repeat the EDL write to fix that.

2. Have the owner enter the known TWRP on slot A. Mainline's reboot-recovery path
   can return to bootloader; use the tested return path (bootloader A → positively
   verified userspace fastbootd → recovery) if necessary, as recorded in
   [INTEG39](../scripts/mainline/boot-deadline/INTEG39.txt). Once **positively in
   TWRP**, format the disposable/incompatible shared Data, then boot stock A once
   to generate its fresh keys:

   ```bash
   format_log=/home/user/A9-build/mainline/stock-data-format-20261027.log
   timeout 300 "$ADB" shell twrp format data > "$format_log" 2>&1 || exit 1
   if grep -qiE 'Unable to wipe|In use' "$format_log"; then
       echo "Format incomplete; retain recovery and use the existing A-side repair retry." >&2
       exit 1
   fi
   /home/user/A9/scripts/twrp.sh exit
   /home/user/A9/scripts/a9-health.sh
   ```

   Require `boot_completed` and the compatible v8/crDroid system, not merely an
   adb transport. No raw metadata restore, `fastboot -w` or whole-misc erase.
   TWRP can print a wipe failure while returning zero. If the check stops here,
   the owner must use the existing bounded metadata-in-use repair from
   [b-try.sh](../scripts/mainline/boot-deadline/b-try.sh): clear its prescribed
   metadata header, reboot recovery, positively verify slot A and retry format
   once, checking the log again. This destroys the disposable encryption state
   as part of the intended wipe; it never replays the backup's raw metadata.
   Do not launch an entire B test to invoke that repair. Do not continue to the
   restore until stock A has booted successfully with fresh keys.

3. Restore the user's saved backup on this **stock-kernel** installation:

   ```bash
   /home/user/A9/scripts/twrp-restore.sh pre-format-20261014 --write --storage
   ```

   Here restoring its old Boot is intentional. Check the helper's package,
   app-data and redacted-account comparisons and its log, then check actual app
   access, internal files, account sync and reboot/unlock. The old restore was
   proven across a format in [twrp-backup.md](twrp-backup.md); a repeated future
   restore still needs verification. Reauthenticate any hardware-bound secrets
   that do not survive. Stock rollback is not complete just because golden
   flashed successfully.

   The current helper's internal-storage loop splits entry names on whitespace;
   repeat the space-safe `/sdcard` copy loop above for any missed entries and
   verify the actual files. Its final printed comparisons matter even if the
   script exits zero. Neither issue warrants modifying the original backup.

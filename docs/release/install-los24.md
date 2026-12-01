# Install LOS24 on your Hisense A9 — RC1 draft

This draft describes the recovery-first installer. It is not yet a tested public
release. The release maintainer must supply the matching vanilla RC images,
slot-neutral initializer, signed ZIP, recovery and source/NOTICE files, and
qualify backup, installation and return on hardware before publishing it.
The current RC uses public test keys and includes no Google apps.

You can do the recovery steps with the phone, its USB cable, a computer and the
release files. No EDL programmer or another person's backup is required. Use
TWRP's file transfer (MTP) and terminal; a rooted Android shell is not required.
Keep the computer backup until you have verified your restored apps and files.

## Before you start

* Confirm this is a Hisense A9, codename `HLTE556N`. Charge it above 50%.
* The bootloader must already be unlocked. If it is locked, first export your
  important files and app data using Android's own tools. Unlocking may erase
  the phone. Bootloader unlocking is separate from this installer; it refuses
  a locked device and does not relock it.
* Keep enough free computer space for a full Data backup, all internal files,
  the original slot images and extracted stock firmware. The phone also needs
  enough temporary internal space. The backup command checks a conservative
  bound; it stops if there is insufficient room. Export large media to the
  computer first if necessary. An SD card is optional, not required.
* Use the release's matching R50-or-later TWRP. It must decrypt your original
  ROM and the RC, contain `bootctl` with its working BootControl HAL, and retain
  the E Ink display and independent crypto support. An older recovery that
  merely displays the TWRP logo is not sufficient.
  It must also expose physical Cache using the supplied recovery fstab fragment.
  Do not wipe Cache during installation or return: it holds the consumed-step
  journal across Data resets.
* Both dedicated recovery partitions must hold this matching recovery. The
  public web installer installs and checks TWRP only; it does not install
  LOS24. On this phone recovery writes must use **bootloader fastboot**, never
  fastbootd. A recovery image needs a v2 header, 4096-byte pages and embedded
  recovery DTBO, and must fit the 96 MiB partitions. Use the release installer
  and its image manifest rather than assuming a successful write message is
  proof. Do not use a whole-disk flash or erase misc.
* The release must document its unlocked-device AVB policy. This ZIP does not
  change vbmeta. Do not change boot-chain firmware or lock the bootloader to
  work around a refusal.

The two Android slots share Data and metadata. Keeping your original slot's
images does **not** preserve a second independent installation with its own
apps. A first installation resets shared Data, including internal storage.
The installer blocks the original Android slot until you explicitly return to
it using the procedure below. Do not use a slot button to boot an older ROM
on LOS24's Data. All slot changes in this workflow happen in TWRP.

## Back up your own phone

1. Boot your original ROM and confirm it works. Reboot into the matching TWRP
   on the same slot. If you changed the selected slot in TWRP, reboot TWRP
   before continuing so the selected and booted slots agree.
2. Decrypt Data with your PIN. Check that your internal files have readable
   names and content. In **Backup**, select **Data**, use internal storage,
   and name the backup `pre-los24`. Let it finish and enable its normal digest
   generation. A TWRP Data backup excludes internal storage; the next command
   saves that separately.
3. Copy the published `A9-Tools` folder to the root of internal storage using
   MTP. Open **Advanced → Terminal** and run:

   ```sh
   sh /sdcard/A9-Tools/owner.sh backup
   ```

   This makes `A9-Owner/backup`. It includes a copy of the Data archive,
   `internal.tar` and its file hashes, the original booted slot's boot, DTBO,
   vbmeta, recovery and dynamic images, LP metadata, and selected firmware
   inputs. It reads signed modem/Keymaster firmware; it does not export or
   write modem stores, persist or provisioning partitions.
4. Copy the **entire** `A9-Owner/backup` folder to a private folder on your
   computer. Do not publish it. From that computer folder, verify:

   ```sh
   cd owner-backup
   sha256sum -c SHA256SUMS
   sha256sum SHA256SUMS
   ```

   Every check must pass. Save the final command's 64-character hash. On the
   phone, create `A9-Owner/BACKUP-EXPORTED` containing just that hash and a
   newline. This is your explicit confirmation that a verified computer copy
   exists. It is not a claim that the phone can inspect your computer's disk.
   The installer also verifies its local backup copy before any partition write.

The original, unused destination slot is disposable. The backup and return
target are the ROM that was booted when you made the backup. The installer
preserves that slot's images and extents, not the overwritten destination's
previous installation.

## Extract the owner-only build inputs

The public release must provide a complete pinned build/assembly recipe and
its matching device tree and extract-utils revision. Run these steps on the
computer using copies of your own backup. The host needs Python 3, e2fsprogs
(`debugfs`) and mtools (`mcopy`). Directory arguments below are local paths
you choose, not paths on the maintainer's computer.

```sh
python3 toolkit/scripts/los24/owner-install/unpack-owner.py \
  owner-backup owner-inputs \
  --device-tree device/hisense/hlte556n \
  --toolkit toolkit --extract-utils android/tools/extract-utils \
  --android-root owner-build
```

The command verifies the backup hashes, unpacks stock vendor and modem files,
and supplies the owner's signed Keymaster and stock DTBO to the RC1-D input
audit. The supported RC1-D inventory currently selects 585 source/generation
inputs, with zero missing on the audited supported firmware. A missing or
unsupported composer, camera tuning or signed firmware revision must stop;
do not substitute files from another owner. Public GSI/Cuttlefish compatibility
libraries come from the recipe's separately pinned public inputs.

An input audit does not create the finished vendor. Run the matching published
RC1-B recipe to perform its existing ELF/generation transforms and assemble
your owner-local vendor. For RC2 this is one command,
`scripts/los24/owner-install/assemble-owner-vendor.py` (see the installer
README): it extracts your owner files from your own dump, adds the release
kit's public producers and the release kernel modules, and builds the vendor
image that was qualified on hardware (the same bytes for the same firmware).
Then use `package.py` as described in the installer README to make the ZIP from
the exact boot, minimal DTBO, vanilla SYSTEM, your vbmeta and that vendor. A
published release kit is a release dependency; the old private donor-image
chain is not a substitute.

RC1-A reads your Wi-Fi/BT identity, sensor calibration, modem RAM snapshots
and panel calibration on your phone at boot. Those personal runtime inputs do
not belong in your build directory or ZIP. Your backed-up **stock** DTBO is
used for extraction; the mainline installation uses the release's **minimal**
DTBO from its validated tuple.

## Install the first time

1. Copy your matching, verified owner-local RC ZIP to internal storage. Keep
   the original signed/reproducible release files on your computer.
2. In TWRP's Mount page, leave destination system/vendor/product/system_ext
   unmounted. Mount the physical Cache and Metadata partitions. Keep Data
   decrypted. Do not unmount/remount decrypted Data to troubleshoot it; reboot
   recovery and decrypt again if needed.
3. In the terminal, request a fresh installation:

   ```sh
   echo fresh > /sdcard/A9-Owner/request
   ```

4. In **Install**, select the RC ZIP. It checks the model, battery, booted and
   selected slot, backup confirmation, image hashes, snapshot state and shared
   super space. It targets the slot opposite your original ROM, removes only
   that destination's product/system_ext allocations, and allocates its
   system/vendor within the existing group limits. It refuses insufficient
   space without shrinking or moving your original slot.
5. The package writes and reads back boot, minimal DTBO, your vbmeta (with
   verification disabled, destination slot only), SYSTEM and the vendor, records
   a consumed step on physical Cache and blocks the original slot. It does NOT
   format Data and does not reboot (TWRP's format command cannot run inside a
   ZIP). Do not reboot yet.
6. In the TWRP terminal run:

   ```sh
   sh /sdcard/A9-Tools/owner.sh finish
   ```

   It calls TWRP's Data format exactly once (never repeated), saves the version
   receipt, clears the boot command and selects the installed slot through
   bootctl. A second fresh install for the same backup is refused. Then choose
   **Reboot → System**.
7. The first boot creates your new encrypted storage by itself (several
   minutes). There is no initializer and no second ZIP. Do not re-enable the
   original slot.

If `finish` stops after the format started, run `sh /sdcard/A9-Tools/owner.sh finish`
again in the same TWRP: it never formats twice, proves the session from what
survives on Cache, blocks the original slot again and selects the installed one.
If `finish` died after blocking the original slot and you would rather go back
to it, boot the bootloader and run `fastboot set_active <old slot>` (a or b):
that makes the old slot bootable again (measured on this phone in r231).

If any step fails, stay in TWRP and retain the physical Cache journal and
recovery log for the same maintainer's recovery work. Do not delete the journal
or run fresh again to bypass a consumed reset. A power cut during LP metadata
updates can require manual reconciliation; this draft does not promise
automatic fallback from every interruption.

## Manual updates

Use [the manual update and rollback procedure](update-los24.md). Each new public
base is assembled owner-locally into a full private steady-vendor ZIP. The
version-aware installer requires exact installed receipts and source hashes,
unchanged signing/Data identity and a qualified rollback-compatible SDK/patch
profile. It installs to the inactive slot in TWRP and never formats Data for an
update. A fresh-install ZIP is not an update ZIP. In-Android Updater is omitted.

## Return to your original ROM

This is a Data transition, not a quick slot toggle. It discards LOS24's current
Data. Export anything created since the original backup before you continue.

1. Boot the matching TWRP while the LOS24 slot is selected. Copy `A9-Tools`
   and the entire verified original `A9-Owner/backup` back to internal storage
   from your computer. Recreate `A9-Owner/BACKUP-EXPORTED` with the original
   manifest hash. Keep the computer copy: the next format deletes this local copy.
2. Mount physical Cache and Metadata. Run:

   ```sh
   sh /sdcard/A9-Tools/owner.sh return
   ```

   The command checks that your original slot still matches its saved tuple.
   It consumes the return, blocks both Android slots, invalidates/readbacks
   only the disposable LOS24 boot header, and resets shared Data once through
   TWRP. Then it selects your original slot. Neither recovery is rewritten.
3. Reboot your original ROM once so it establishes compatible fresh encrypted
   storage. Then reboot into its matching TWRP, decrypt Data and copy the
   verified backup, tools and export-confirmation file back from the computer.
4. Run:

   ```sh
   sh /sdcard/A9-Tools/owner.sh restore
   ```

   This uses TWRP's Data restore, checks that exact recovery session's log,
   restores internal files from the separate archive, verifies their hashes,
   commits the Data checkpoint, and selects the original slot only after
   success. A failed restore remains consumed in recovery for reconciliation.
5. Reboot System and check your PIN, apps, accounts and files. Retain your
   computer backup until you have checked them. Reinstall LOS24 with a complete
   fresh procedure if desired; the retired destination boot is not a usable
   fallback.

No procedure here writes modem stores, persist, EFS, GPT or boot-chain firmware,
relocks the device, erases misc, or restores raw encryption metadata.

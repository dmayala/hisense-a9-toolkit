# LOS24 RC1 installation and manual updates — draft

2026-11-13. **Not an installable release yet.** Replace this draft in the final
package only after its image tuple, policy, source closure and recovery path
pass the recorded checks. No package has been qualified by this document.

RC1 is a vanilla `user` build with authenticated, nonroot Android ADB. It
retains the existing public test signing identities by user decision. It does
not include Magisk or GApps. Optional GApps must be obtained and installed by
the owner; compatibility and fresh setup require separate acceptance. Keep
the bootloader unlocked and the existing disabled-AVB configuration. Never
relock or flash stock bootloader firmware.

Before installation, retain a matching recovery and a tested backup of Data,
internal storage, metadata/crypto material and the working slot's exact image
tuple. Store the backup off the phone. Follow the recovery's encrypted-backup
procedure; an image-only backup cannot restore app data or encryption state.
Use each owner's own firmware/calibration inputs where the source inventory
requires extraction. Never copy another phone's modem stores or persist.

The final directory must contain `SHA256SUMS`, `INSTALL.md`, the vanilla full
recovery OTA, `system.img`, `vendor.img`, `boot.img`, the selected minimal
`dtbo.img`, and source/NOTICE/input inventories. Verify the checksums before
starting. Install the exact tuple together. A default stock DTBO is incompatible
with this mainline DT; use only the package's selected minimal DTBO.

1. Enter the matching TWRP through the supported bootloader/recovery path.
   Slot selection belongs to recovery/bootloader. Confirm the recovery's
   **actually booted** slot in both `ro.boot.slot_suffix` and BootControl; a UI
   selection without a recovery reboot does not establish this.
2. For a direct full A/B OTA, the target is the opposite of the recovery's
   actually booted slot. The currently qualified development route is recovery
   booted from **B**, updating **A**. The final RC must retain that restriction
   until its slot-neutral data/boot-success paths are checked. Do not invoke the
   payload from running Android or assume an OTA name pins its target.
3. Confirm no pending snapshot/merge and enough simultaneous super space for
   the new SYSTEM/vendor plus every preserved other-slot allocation. Do not
   reclaim the other slot or write a raw super image. The package may contain
   boot/dtbo/system/vendor only; recovery, vbmeta, bootloader, radio stores,
   persist, userdata and metadata are outside the update payload.
4. Use TWRP's normal full-package installation/sideload path with the existing
   matching OTA trust certificate. This package uses full manual updates,
   without delta/snapshot/VABC/postinstall or addon preservation. Keep the
   package log and verify the target partition readbacks and unchanged source
   slot before leaving recovery. Do not bypass a compatibility/trust failure.
5. For a first install from an incompatible platform identity or Android
   crypto version, complete the explicit backup/data-transition procedure
   before booting. Any selected format is done in **TWRP**, never with
   `fastboot -w` or fastboot's userdata formatter. Keeping RC1's test keys does
   not establish compatibility with LOS23's different platform key. Do not
   restore a backup signed under a different platform identity onto RC1.
6. Select the intended Android slot in recovery/bootloader. Preserve the
   existing recovery-supported fallback isolation for shared Data; never let
   an older incompatible Android boot over it. Exit recovery through its
   supported BCB-clearing path, then boot. Complete setup through the UI and
   verify PIN/CE unlock, E Ink, Wi-Fi and normal authenticated ADB. Android must
   reject `adb root`. Let normal vold/BootControl mark a successful boot.

Manual updates repeat the recovery procedure using the next compatible full
tuple. In-Android Updater is absent. The source build supports an optional
GApps flag, default off; RC1 does not build or distribute that variant. Update
compatibility and any separate GApps preservation are owner-managed and must
be tested with that exact configuration.

For rollback, enter retained TWRP without booting an incompatible older ROM.
Restore only the intended target slot's previously verified complete tuple,
using the supported logical-partition installer and hash readbacks. Preserve
all other-slot images/extents. If shared Data was migrated, restore its
matching backup/metadata under the original platform identity and crypto
version using the tested recovery procedure. Restore supported slot flags
through BootControl/bootloader; never hand-edit GPT or erase misc. Keep the
recovery and backups until cold unlock, boot success and a second boot pass.

Final acceptance must record unassisted vanilla setup, cold PIN unlock,
encrypted recovery backup/restore, full manual update and verified rollback.
Those results are pending; the build recipe alone does not supply them.

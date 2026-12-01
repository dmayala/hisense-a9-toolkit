# TWRP on the mainline kernel

2026-10-27. **Host-only assessment and future implementation plan; no image was
built, flashed or booted.** Personal-data restoration with the existing
casefold-off build has priority; see [the restore procedure](../mainline-data-restore.md).
This plan does not change that build's format policy or authorize a phone trial.

The smallest useful port is **headless TWRP with adb, followed by storage and
wrapped-FBE qualification**. Keep display drivers inactive initially. For the GUI,
use minuitwrp's DRM backend against mainline's `a9_eink` RGB interface. Reusing the
stock EPD library would require a different, raw transport integration and would
duplicate the waveform and power machinery already implemented in mainline.
Mainline already has the kernel pieces for casefold and wrapped encryption;
compatibility of TWRP's Android-12 userspace with that combination remains untested.

## Baseline and evidence

The reference is `device_hisense_HLTE556N` **ink-theme `89c77f9`**, recovery fork
**`b9a4c18b`**, build **38670003107**. The current source checkouts are newer;
claims about the installed build use those built revisions and the image itself.
[Ink-theme findings](../twrp-ink-theme.md) record the build and earlier phone proof.
The local source checkouts are `/home/user/A9/device_hisense_HLTE556N` and
`/home/user/src/android_bootable_recovery`.

Read-only inspection of `$A9_DATA/recovery/twrp-HLTE556N-38670003107.img`
confirmed:

| Item | Measured value |
|---|---|
| Image | 100,663,296 bytes, SHA256 `d42fd0952c31a67deb8b3fd46653aed050c2cf208940d7f5287ee296b7fca0e9` |
| Header | Android boot v2, page size 4096 |
| Kernel / ramdisk | 15,047,394 / 26,269,119 bytes |
| Embedded recovery_dtbo / DTB | 88,722 / 327,956 bytes |
| Ramdisk `/system/lib64/libhmct_epd.so` | SHA256 `2b187fca7e8ddfa470b2dbe04749216105edda7612f4b494cbd43f1683cd9e9c` |

That library is byte-identical to the saved stock `librecovery_ui.so` analyzed
with the [reverse-engineer-anything skill](/home/user/.agents/skills/reverse-engineer-anything/SKILL.md),
using REA/Ghidra 12.1.4. Evidence is retained locally, outside git, under
`/home/user/A9-build/mainline/twrp-mainline-plan-host-20261027/`:

- `recovery-identity.json`: header, component and selected ramdisk hashes;
- `librecovery-ui-rea.json`: exported analysis ledger, 21 records;
- `abl-slot-rea.json`: exported ABL analysis ledger, 9 records.

No personal backup payload was opened or changed. Firmware and decompilation
exports are not included in this commit. Addresses below are REA virtual
addresses; this shared ELF was mapped 0x100000 above the addresses in older notes.
Static call paths establish dependencies, not a successful mainline recovery boot.

## What the stock EPD path actually uses

`minuitwrp/graphics_hmct_epd.cpp` loads `/system/lib64/libhmct_epd.so` and resolves
`gr_init`, `InitEpd`, `EpdUnblank`, `EpdBlank`, `drawImage` and related exports.
TWRP renders **824×1648 RGBA**. The library's software TCON makes **448×829
waveform transport frames**, which its DRM backend presents on stock SDE/DSI.
This explains why merely replacing the kernel under the current ramdisk is not
a display port.

| Traced function | Active requirement / behavior |
|---|---|
| `gr_init`, `0x13fdbc` | Tries ADF, then DRM/fbdev backends; creates UI surfaces separately from the drive buffers. |
| `MinuiBackendDrm::Init`, `0x144b00` | Opens `/dev/dri/card%d`; enumerates connectors, CRTCs and planes; requests DRM client capabilities and inspects stock SDE mode/topology properties, including `mode_properties`. |
| `GRSurfaceDrm::Create`, `0x144280` | `DRM_IOCTL_MODE_CREATE_DUMB` (`0xc02064b2`), AddFB2, `DRM_IOCTL_MODE_MAP_DUMB` (`0xc01064b3`), `mmap`; normal DRM FB/GEM teardown. |
| `AtomicPopulatePlane`, `0x143100`; `SetupPipeline`, `0x143f54` | Standard `FB_ID`, `CRTC_ID`, `SRC_*`, `CRTC_*`, `MODE_ID`, `ACTIVE` atomic properties. |
| `UpdatePlaneFB`, `0x1449b0`; `Flip`, `0x1459b8` | `drmModeAtomicCommit` with `0x400` (`DRM_MODE_ATOMIC_ALLOW_MODESET`), not an identified private EPD ioctl. |
| `InitEpd`, `0x13aa78`; `EinkSwTconInit`, `0x13a168` | Initializes queues, locks and embedded TCON; allocates a zeroed `0x70080` waveform-input buffer. No call to `ReadEpdFlash` here. |
| `EpdUnblank`, `0x13b2d8` | Starts waveform producer and update consumer threads. `EpdBlank` signals their state/conditions. |
| `EpdUpdateThreadHandler`, `0x13adb4` | Gets the DRM drive buffer, transforms/copies `0x5aac0` words from the queue, then calls `gr_flip`. |
| `WaitForNextImage`, `0x13b974` | Sets both temperatures to 18 and calls `ModeDecision_MirrorMode` with mode 3; initialization separately supplies temperature 28. |

The binary also contains these old accessors. They have **no direct callers in
the analyzed call graph** and are absent from the traced TWRP initialization and
worker paths; their strings alone are not requirements:

| Accessor | Node |
|---|---|
| `ReadEpdFlash`, `0x139bd4` | `/dev/epd_flash` |
| `GetBottomTemp`, `0x139c40` | `/sys/devices/platform/soc/7af6000.i2c/i2c-6/6-0068/thermal` |
| `GetTopTemp`, `0x139da4` | Old PMI632 SPMI/VADC path ending `vadc@3100/smb_therm` |
| `SetEpdVcom`, `0x139f18` | Old `6-0068/vcom` I2C sysfs path |
| `SaveEpdInfo`, `0x13a01c` | `/sys/devices/virtual/graphics/fb0/epd_info` |

Indirect or external use cannot be excluded by direct xrefs alone; the known
TWRP dlsym list and traced calls support this narrower conclusion. `/dev/fb0`,
`/dev/graphics/fb0` and `/dev/adf*` belong to fallback backends. Other classes and
sync helpers in the library do not establish active dependencies either. Do not
add these obsolete nodes or probe the PMIC thermal path to satisfy strings:
[existing EPD research](../epd-waveform-source.md) already covers the hardware
and the side effects. No waveform extraction or hardware re-investigation is
needed for the proposed native-mainline route.

## Stock dependencies versus delivered mainline

The mainline comparison uses the actual integ42 kernel configuration at
`/home/user/A9-build/mainline/integ-20261027-42/kernel.config`, current integrated
DT/source, and the existing Android bring-up scripts. Mainline Android operation
is evidence for those drivers, not proof that recovery loads them correctly.

| Area | Current stock-kernel TWRP dependency | Mainline coverage and remaining work |
|---|---|---|
| Boot / DT | Dedicated 96 MiB recovery partitions; header v2, embedded recovery_dtbo and stock DTB. | Mainline Android has an ABL-compatible DTB/overlay arrangement. Repack the recovery ramdisk with the proven mainline kernel/DT and matching modules; retain a valid embedded recovery_dtbo. Do not apply the old stock 4.19 overlay to mainline. Validate the merged DT, boot arguments and recovery imports. |
| Display | Stock SW TCON plus SDE DRM transport described above, vendor panel/power stack. | Mainline `a9_eink` provides RGB DRM scanout and owns waveform generation over MSM DSI0 → TC358767 transport. Kernel/display ABI differs. Native minui integration and recovery-time assets/startup are missing. |
| Touch | Linux evdev and stock maXTouch initialization. | `CONFIG_TOUCHSCREEN_ATMEL_MXT=y`, `INPUT_EVDEV=y`; mXT336U at I2C2 `4a88000`, address `0x4b`, reset GPIO71, IRQ80 and supplies described in DT. Use the final integrated DT/GPI configuration, not an old base-DTS comment. Retain controller configuration; do not flash touch firmware. Recovery event permissions, coordinate mapping and GUI handling need testing. |
| Keys | evdev power, volume and E Ink key. | GPIO/PMIC keys exist: E Ink GPIO84, scan code `0x2fe`; volume GPIO/PMIC and PON power. Check recovery mappings and debounce; headless needs no input driver change. |
| USB / adb | Configfs gadget and FunctionFS, recovery adbd; stock controller/mode paths in init. | DWC3 dual-role, configfs, `USB_F_FS` and `USB_CONFIGFS_F_FS` enabled; mainline Android adb works with QSCRATCH fixes. Port UDC discovery/role/init and unbind behavior. `CONFIG_USB_FUNCTIONFS` being unset is the separate standalone gadget choice, not missing FunctionFS support. |
| MTP | Current ramdisk mounts `ffs.mtp`, with readiness distinct from `ffs.adb`; recovery's own MTP server. | FunctionFS foundation exists; recovery MTP/reconnect not qualified. Add after adb/storage; no Android gadget HAL is necessary. Do not assume legacy `/dev/mtp_usb` is its path. |
| Vendor / dynamic partitions | TWRP maps logical partitions, mounts vendor and sets `fstab.additional=1`; starts vendor crypto services. | Recovery must resolve the selected slot's vendor and mainline block-device paths, mount metadata, find firmware and preserve service order without relying on decrypted Data. Avoid mounting slot A's vendor accidentally. |
| QSEE / Keymaster | `/dev/qseecom`, `/dev/ion`, QTI qseecomd, Keymaster 4.1, Gatekeeper, linker/HIDL dependencies; listener registration and named fscrypt keyring. | `CONFIG_QCOM_QSEECOM_ANDROID=y` and the project's compatibility driver supply QSEECom plus minimal ION interfaces. Mainline Android wrapped FBE works with curated vendor services/preloads. Recovery must carry the same proven compatibility choices and paths. This is not a claim that upstream Linux has stock QSEE/ION or that every stock ioctl is implemented. |
| Filesystem / crypto | f2fs, fscrypt v2, wrapped keys, inline encryption, metadata dm-default-key; recovery userspace tooling. | `F2FS_FS`, `FS_ENCRYPTION`, inline crypt, UFS crypto, `DM_DEFAULT_KEY`, `KEYS` and `UNICODE` enabled in the patched build. Recovery userspace and tools must support the disk feature bits and wrapped-key ABI. Compression remains off. |
| Persist / secure stores | Stock service paths may expect persist and RPMB. | Reuse mainline's read-only physical persist and existing QSEE/RPMB guards. Do not revive writable persist binds, stock NV seeding, or new RPMB writes to make recovery start. |

The boot packaging reference is the existing
[mainline null overlay](../mainline/hlte556n-null-overlay.dts) and
[ABL checker](../../scripts/abl-check.sh). Preserve the complete curated kernel,
including [dm-default-key/fscrypt bypass handling](../../scripts/mainline/kernel/patches/0067-fscrypt-preserve-dm-default-key-bypass.patch),
not just a vanilla kernel with Unicode enabled.

## Minimum headless implementation

1. **Make recovery genuinely headless.** At built recovery revision `b9a4c18b`,
   `twrp.cpp` calls `gui_init()` before partition/decrypt processing;
   `gui_init()` enters `gr_init`, brightness/splash and input setup, and the main
   loop serves GUI/CLI/ORS actions. Omitting the hmct library is insufficient:
   fallback DRM probing could still touch the display or startup could fail.
   Introduce an explicit headless backend using a RAM-only 824×1648 surface, or
   a headless action loop preserving the CLI/ORS dispatcher. Disable hmct,
   automatic DRM selection, stock brightness writes and EPD startup together.
   `TW_NO_SCREEN_BLANK` is not a headless implementation. Keep logs in RAM and
   adb available before decryption. First boot should not format, restore or
   automatically start crypto services.
2. **Package the proven mainline boot dependencies.** Keep header v2/page4096,
   required recovery_dtbo, final mainline DTB, necessary built-ins/modules and
   boot arguments. Adapt `/dev/block/bootdevice`/by-name discovery and recovery
   fstab to actual mainline paths. Keep metadata encryption and wrapped-key
   options identical to the working Android build, including
   `ro.crypto.dm_default_key.options_format.version=2`; do not silently fall
   back to software keys. Do not import Android test leases, test-awake policy
   or an unattended daemon with no recovery cleanup owner.
3. **Bring up adb alone.** Reuse the established DWC3/QSCRATCH setup and
   [UDC discovery](../../scripts/mainline/android/vendor/bin/a9ml-usb.sh), porting
   it into recovery init rather than running Android HALs. Current TWRP writes
   literal `none` to unbind UDC; upstream requires an **empty string**. Recovery
   init also writes stock controller mode/android_usb paths; replace the
   paths with the mainline peripheral-role/configfs sequence. FunctionFS
   `no_disconnect=1` is supported by the mainline source; it is not the
   incompatibility. Initially set `TW_EXCLUDE_MTP := true` and
   `TW_NO_USB_STORAGE := true`. Preserve adb authorization behavior and test
   disconnect/reconnect without Data mounted. See the
   [USB findings](../../scripts/mainline/usb/README.md) and
   [QSCRATCH fix](../../scripts/mainline/usb/dwc3-sm6115-restore-qscratch.md).
4. **Integrate the existing crypto stack before testing real keys.** TWRP's
   `fstab.additional` startup of qseecomd/Keymaster/Gatekeeper and its early
   `fscryptring` helper are essential. Keymaster waits for the real
   `vendor.sys.listeners.registered` property before registering with
   hwservicemanager; do not synthesize it. The current mainline vendor's
   `init.a9-wrapped-keymaster.rc` supplies qseecomd's
   `/vendor/lib64/a9-wrapped-stock/liba9-attest-fs.so` preload and Keymaster's
   `liba9-fbe-trace.so`, with the wrapped-stock library search path. Audit which
   pieces are required compatibility versus optional diagnostics and package
   matching dependencies, firmware paths, patch-level inputs and service
   permissions. A node chmod for `/dev/smcinvoke` in old init is not proof of
   an implemented or required mainline device. Start from the existing
   [QSEE compatibility driver](../../scripts/mainline/qseecom/driver/a9-qseecom.c)
   and [read-only persist policy](../mainline-persist-readonly.md). Do not drop
   Android-16 vold into Android-12 TWRP without its ABI/dependency analysis.
5. **Qualify Data operations, then casefold.** Test metadata mapping, actual
   DE/CE reads and new writes, wrapped-key evidence, PIN and no-PIN unlock,
   backup, full format and Data-only restore on throwaway data. A listener
   property, an apparently mounted filesystem or adb success is insufficient.
   Keys are per-superblock: per CLAUDE rule5, reboot recovery instead of
   unmounting/remounting Data. Verify the shipped recovery make_f2fs/fsck and
   fstab options on host images, then prove mounting an Android-created
   casefold filesystem. Existing casefold-off policy stays until this works;
   enabling casefold later is a separate format-policy change. Unicode in
   the kernel permits mounting casefold Data even while the Android format
   property remains false. Other feature bits must stay compatible too.

Headless CLI acceptance must include commands dispatched through the real TWRP
process, completion/error status and a log readable over adb. A shell containing
`tar` and `mkfs` alone would not establish TWRP backup/restore compatibility.

## Display after storage works

Use the existing [mainline E Ink setup](../../scripts/mainline/android/vendor/bin/a9ml-eink.sh)
and [driver findings](../../scripts/mainline/eink/README.md) as the reference.
Normal Android directs its generic DRM composer to
`/sys/devices/platform/eink-display/drm/card*`, the `a9_eink` frontend; the driver
then uses the underlying MSM transport privately. **Do not send the stock SW
TCON's waveform frames to that RGB frontend: it would encode them again.**

The smallest GUI route is to adapt minuitwrp's normal DRM backend to identify
`a9_eink` explicitly, create its 824×1648 RGB buffers and present there. Do not
select `card0` or the first connected connector: root recovery can open MSM or
VKMS regardless of normal Android's permissions. Exclude raw MSM ownership from
this path. Bundle matching MSM/bridge/panel/FP9929A/a9_eink modules, waveform and
control assets in recovery RAM or read-only storage. Android's usual
`/data/local/tmp/a9fw` location cannot be a pre-decrypt dependency.

Carry over the proven temperature admission, rail/fault stops, update completion
and idle shutdown. Port the ink theme's full-refresh/page-key intent to the
mainline interface; the stock `ForceClearGhosting` and `Que` exports do not
become available automatically. Touch/key tests follow correct rendering.

Two larger alternatives remain possible: expose the exact raw stock transport
ABI to libhmct, or run a composer adapter. The first duplicates TCON/power
integration and requires review of that changed behavior; the second imports
Android allocator, Binder/HAL and linker dependencies into recovery. Neither is
the smallest path. Reuse the mainline driver's interface without importing the
whole Android composer service stack.

## How ABL chooses the recovery slot

Static REA of the extracted stock ABL LinuxLoader EFI (SHA256
`1dd55dcbb57612f949a93e94c926b3a69924f5941037e0a350ce022e25bc4dab`):

- The image/auth path at `0x4e24` (identified by its
  `LoadImageAndAuthVB2` log text) calls `FindBootableSlot`, `0x235d8`, when
  multislot is enabled. Its result is `_a` or `_b`.
- With the recovery flag set, the base name is `recovery`; helper `0x13290`
  returns true for this branch and the Unicode append helper at `0x23e0`
  appends the selected suffix. Thus it loads `recovery_a` or `recovery_b`
  using the bootable **boot-slot selection**, not an independent recovery
  slot preference.
- `FindBootableSlot` evaluates bootable/success/retry metadata and can choose
  the other suffix when the requested slot is not bootable. Do not treat
  `set_active b` alone as unconditional proof of recovery B selection.

For a healthy selected A, expect recovery A; healthy selected B, recovery B.
Flashing B while leaving A selected normally runs the old A recovery. Establish
candidate identity with the selected suffix, boot properties, unique recovery
build marker, **running kernel**, and partition readback. The persistent E Ink
image on the glass is not a boot identity check.

This trace establishes partition-name construction, not every reboot-reason or
retry branch. CLAUDE records that recovery failures do not spend the OS retry
budget; that does **not** establish automatic fallback from a broken recovery B
to recovery A. The spare image is a manual bootloader rescue option.

## Future test plan and the rule 4 exception

CLAUDE rule4 says: **“Flash custom recovery to BOTH `recovery_a` and
`recovery_b`, and leave the active slot alone.”** A trial that writes only B
while keeping current TWRP on A **deviates from this instruction**. Selecting B
when another slot is active also deviates. This planning request grants neither
live exception nor permission to flash. A future coordinator must obtain an
explicit narrow exception for the one-slot trial and its required selection,
and arrange the applicable changed-scope boot/credential/power review before
implementation reaches the phone. No approval is needed to finish this document.

The existing [flash-recovery.sh](../../scripts/flash-recovery.sh) writes **both**
slots and must not be used unmodified for that trial. If no exception is granted,
keep both known-good recoveries while continuing host work; do not overwrite
both with an unqualified candidate merely to conform to the two-slot wording.
Do not modify CLAUDE to manufacture an exception.

After that future authorization, the phone owner can execute these stages:

1. **Prepare and bound the trial.** Yield to any personal restore work. Record
   current slot/mode, known-good recovery hashes for both slots and matching
   backups; keep golden recovery/OS/QCN rescue assets available. Both OS slots
   must be known bootable with the current Data policy before any ordinary OS
   reboot. Data is shared, so a recovery slot is not a separate data sandbox.
   Have one cleanup owner, a bounded first-boot wait and bootloader escape.
2. **Host image checks first.** Check the candidate fits 96 MiB, header v2,
   ramdisk content/CLI dependencies, final kernel/DT/module identity and
   embedded recovery_dtbo. Run `scripts/abl-check.sh <absolute-image> recovery`
   and inspect its DT/overlay outcome before any write. ABL-check success
   validates bootloader packaging, not recovery startup or decrypt. Rehearse
   UDC binding and headless CLI dispatch with host fixtures; test mkfs/fsck
   feature bits on disposable regular-file images.
3. **Write only the approved test recovery from bootloader fastboot.** Verify
   `is-userspace=no`; fastbootd reports success without writing recovery on
   this phone. There is no `fastboot boot` RAM trial. Under the explicit
   exception, write/read back candidate B, prove A's bytes unchanged, and
   select the intended bootable slot before entering recovery. Do not mark
   slots unbootable or hand-edit GPT to steer selection.
4. **Qualify entry and return with no Data changes first.** First candidate
   boot must expose adb, the expected kernel/build/suffix and block map, with
   no EPD startup, automatic format/restore or MTP. Exercise reconnect and
   return to bootloader, then restore B's old recovery and prove its hash.
   Existing mainline `adb reboot recovery` behavior is not a reliable entry
   contract: its PON beacon can redirect to bootloader, and ABL recovery verbs
   have been unreliable. The current stock-fastbootd-to-recovery route is a
   reference, not proof that the new B route works. Establish the bounded B
   route explicitly; never mistake stock recovery A for a candidate pass.
5. **Only then test storage on throwaway data.** Use the current
   [restore dry-run procedure](../mainline-data-restore.md) with a fresh backup
   appropriate to the user's latest changes. Create identifiable apps/files,
   take a Data-only backup, format, boot mainline B once to establish fresh
   keys, restore **Data only, not Boot**, and verify apps/accounts, file
   contents, ownership/SELinux labels and cold-boot/PIN unlock. Capture actual
   native-wrapped CE/DE and metadata evidence. Repeat with disposable
   casefold Data after the non-casefold round trip passes. No personal-data
   restore through the new recovery before these checks.
6. **Add MTP, then display.** Prove MTP transfers and adb reconnect separately.
   Enable only the native `a9_eink` GUI route after its scoped review; verify
   touch, keys, real glass updates, completion, idle power-off and fault
   behavior. A framebuffer screenshot alone is insufficient. Retain the
   separate known-good recovery until entry, storage and return are proven.
7. **Rollback through bootloader, not by formatting user Data.** Restore the
   test recovery B from its saved known-good image, verify it and A, and
   restore the original active slot before any ordinary Android boot, subject
   to Data compatibility. Clear a stuck BCB only via the established first
   **2048-byte** procedure, never whole `misc`. No GPT, NV, persist or boot-chain
   writes are part of this plan. Old recovery A remains an adb rescue image
   but cannot mount future casefold Data without Unicode; do not format the
   user's Data to make that old kernel mount it. Likewise, stock-kernel
   Android A must not be booted against casefold Data. Restore a compatible
   Data state through the qualified recovery before returning to that OS.

## Evidence anchors and remaining uncertainties

REA ledger identifiers allow the exact analysis records to be located without
committing firmware or enormous decompilation output:

| Evidence | Record |
|---|---|
| `gr_init` | `ev_0b138f492ea237e484474ea5b9aaea7b4d6ef12ac94e3838a8ed3dc7ee6aef86` |
| `InitEpd` | `ev_e3d9d7623a576c92623fb55ee439ff3c8c18e97e811a5249690046520a9878c8` |
| DRM surface creation | `ev_6e883e3e23551a645a33ba8c9677280ec75a6cbef33240e701fd8c55f3c4bce2` |
| Update consumer | `ev_948d7c01d419d3a0a6ed16bb137efed0f94a28650b9d1f87c24ce4c274fa9620` |
| Fixed-temperature producer | `ev_f1b3fbfbad8a2ae1e1f53027966150404eebc8700e84af30da2e4bcbb80e6c2f` |
| ABL image/auth function | `ev_2b1987ffd79b4dc00aceb18e7be162d4ceea3c2207966700a0aecc9832413078` |
| ABL `FindBootableSlot` | `ev_4da84c328a9cc827caf0a617afff32a5a076595f69ff8eed12c27069884c0d3a` |
| ABL Unicode suffix append | `ev_018b49411b3ee472747a08bfeff446ddb1e2d7621b04d9f43e3f796a39d7377a` |

The large ABL analysis completed despite a response-size transport error; its
retained record/export was used instead of rerunning the producer. One bounded
projection contains only the beginning of that function; the complete exported
record and the separately analyzed suffix helpers support the selection finding.

Unresolved implementation questions are TWRP's wrapped-key userspace behavior
under the curated mainline ABI, metadata/service ordering with the selected
vendor, recovery tool feature support, reliable entry/return into recovery B,
and minui integration with `a9_eink`. Neither successful mainline Android nor
stock-kernel TWRP alone answers those. The headless sequence isolates the first
three before introducing display power behavior. Casefold remains a later,
separately qualified format choice, and today's personal restore need not wait
for this recovery port.

# QTI boot success, private R ABI and TWRP Data checkpoints

2026-10-27, host-only implementation. No phone or GPT writes were performed.
The coordinator measured TWRP Data mounted with `checkpoint=disable:0`; after
reboot mainline fsck saw `0x1040` (DISABLED | CRC_RECOVERY, no UMOUNT) and recovery
writes disappeared. Remounting with `checkpoint=enable` and syncing preserved a
marker. This change keeps that recovery safeguard and restores Android's normal
boot-success mechanism for future builds.

## Dev10: secure startup and optional lookup

Dev9's service-private environment does not survive first exec: phone boot191
records init -> hal_bootctl_default `noatsecure` denied. Bionic sets AT_SECURE
and discards LD_LIBRARY_PATH, leaving the two private HIDL interfaces unavailable.
The earlier RTLD_NOW probe checked plugin loading without that startup condition.

The dev10 [runtime overlay](runtime.py) pins every input, gives the service
`$ORIGIN/../../lib64/a9-boot`, the plugin `$ORIGIN/../a9-boot`, and all six
private DSOs `$ORIGIN` as DT_RUNPATH. The service explicitly needs the matching
libbase/libcutils first, preserving their SONAME selection before other vendor
libraries load. Its init environment override is removed. The new gate also
finds the same secure-exec defect in the existing early-adbd override; its
executable and existing private DSOs receive corresponding RUNPATHs, with all
labels, ownership and other metadata preserved. Boot images and USB behavior
remain the existing dogfood configuration.

Phone boot191 identifies vold as the repeated IBootControl waiter. Exact SYSTEM
libboot_control_client.so's WaitForService calls blocking HIDL getService or
AIDL waitForService. A pinned vendor copy changes those imported names to
tryGetService/checkService and selects checkService’s existing LIBBINDER_NDK
version requirement instead of waitForService’s LIBBINDER_NDK31. Executable PT_LOAD bytes and DT_NEEDED are unchanged;
the existing available and nullptr handling stays intact. Early init binds this
system_lib_file-labelled copy read-only over the SYSTEM library before starting
vold. The sole new permission lets init mount on system_lib_file. SYSTEM image
bytes, checkpoint metadata and normal MarkBootSuccessful handling remain intact.
An unavailable HAL follows vold's existing null-client path, as with dev8.

Use [build-dogfood-runtime.py](../release/build-dogfood-runtime.py) for dev10.
The dev8 -> dev9 bundle route below is historical and insufficient by itself.
[prepare-linkerconfig.py](prepare-linkerconfig.py) runs the exact shipped Android
generator from image properties, linker protobufs and active image APEX metadata.
Its host fixture substitutes the property area and corrects QEMU access/realpath
translation; it uses init's non-strict invocation. It does not read phone state.
The [symbol gate](../android/check-vendor-symbols.py) additionally checks executable
DT_NEEDED using generated directory selectors, namespace paths/isolation/links,
RUNPATH and actual selected-policy init noatsecure decisions. Script-dispatched
Wi-Fi/camera helpers inherit their installed launcher configuration. A disposable
host parser copy masks only unsupported FunctionFS policycap12; shipped policy
retains it. [check-secure-start.py](check-secure-start.py) independently relocates
the exact executables with AT_SECURE=1 in the real Android linker using --list;
constructors, HAL factories and GPT APIs are never called. The old executables
are negative controls. [check-optional-client.py](check-optional-client.py) runs
real client code with controlled absent-HAL queries for both HIDL and AIDL.

## A16 compatibility correction

The initial `bc8fe58` package passed a DT_NEEDED filename check but failed on
the phone in dev5–7. Trial7 boot188 could not load QTI's plugin because
`libboot_control_qti.so` imports the R `android::base::Basename(std::string
const&)` ABI, absent from the newer default vendor libbase. That prevented HAL
registration. Filename closure alone never established ABI compatibility.

The corrected package preserves the pinned stock QTI service, plugin and GPT
backend. It places the backend, its recovery updater, both HIDL interfaces and
the matching pinned VNDK30 **libbase and libcutils** in
`/vendor/lib64/a9-boot`. Only `vendor.boot-hal-1-1` receives that directory at
the front of `LD_LIBRARY_PATH`. Both libraries are required: replacing libbase
alone makes the newer default libcutils fail on `android::base::Tokenize`.
Other HALs keep their existing library environment. The plugin still lives at
its standard `lib64/hw` path and inherits the boot service's environment.

The actual Android linker under QEMU reproduces dev7's Basename error, then
the incomplete fix's Tokenize error, and successfully loads the complete
private bundle with `RTLD_NOW`. The factory symbol is present; the test never
calls the factory or a GPT API. Evidence:
`/home/user/A9-build/mainline/dogfood-boot-success-host-20261027/link-exact/`.
That run reads platform libraries from the exact paired dogfood system image.
The earlier `link/` run used the cached platform tree and is supporting evidence.
These checks establish loadability, not phone registration or boot success.

## Why recovery chose a checkpoint

TWRP's metadata-decrypt path uses its vold/fs_mgr dependencies. In
[TeamWin Android-12.1 Checkpoint.cpp](https://github.com/TeamWin/android_system_vold/blob/android-12.1/Checkpoint.cpp),
`cp_needsCheckpoint()` asks HIDL `IBootControl` about the **currently booted
slot**. A false success flag requests checkpointing; a nonzero
`/metadata/vold/checkpoint` file can also request it. This is cached for that
vold process. The [fs_mgr CheckpointManager](https://github.com/TeamWin/android_system_core/blob/android-12.1/fs_mgr/fs_mgr.cpp)
then adds `checkpoint=disable` for an f2fs `checkpoint=fs` fstab entry. The
recovery UI's “Unhandled flag: checkpoint=fs” log does not mean vold ignores it.

The current restore procedure enters recovery **A**, so that query concerns A,
not Android B. Selecting/reflashing slots can re-arm an unsuccessful state;
fixing B's success flag alone cannot prove recovery A will mount normally.
Retain the remount safeguard on every helper handoff and do not erase checkpoint
metadata files to bypass Android's state machine.

## Normal Android behavior and the missing HAL

The shipped LOS v8 `services.jar` was already decompiled in
`/home/user/A9-build/v8/verify/services-v8/`: [ActivityManagerService's boot finish
path](https://github.com/LineageOS/android_frameworks_base/blob/lineage-23.2/services/core/java/com/android/server/am/ActivityManagerService.java) logs `About to commit checkpoint` and calls
`IStorageManager.commitChanges`; StorageManagerService forwards to vold. The
stock vendor supplies `android.hardware.boot@1.1-service`, the QTI 1.1 passthrough
implementation and its VINTF fragment. The integ43 mainline vendor had none of
that service/fragment. The coordinator's `Error getting bootctrl v1.0 module`
log is consistent with this missing path; this worker did not query slot flags
on the phone.

[update_verifier](https://android.googlesource.com/platform/bootable/recovery/+/refs/heads/main/update_verifier/update_verifier.cpp)
verifies a new slot and defers success marking when vold supports checkpoints.
[vold's checkpoint commit](https://android.googlesource.com/platform/system/vold/+/refs/heads/android16-release/Checkpoint.cpp)
calls `MarkBootSuccessful`, enables filesystem checkpoints and records
`vold.checkpoint_committed=1`. Thus the fix supplies the HAL before Data mounting;
it does not force success at early init, change checkpoint support, delete the
retry file, or add a boot_completed shell call that bypasses framework commit.
The exact shipped framework call was checked locally; upstream references
explain the standard protocol rather than claiming every current AOSP revision
matches the older vendor binary.

## Why the QTI implementation is necessary

REA/Ghidra of the saved stock vendor binaries found:

- QTI HIDL `BootControl::markBootSuccessful` calls `mark_boot_successful`.
- That function takes `get_current_slot()` (derived from `ro.boot.slot_suffix`)
  and calls `update_slot_attribute(suffix, 1)`.
- The update walks the built-in paired-partition list, sets the success bit in
  both GPT entry copies and recomputes/commits their CRCs using
  `librecovery_updater.so`.
- The generic `android::bootable::BootControl::MarkBootSuccessful` also present
  in the library edits the misc bootloader-control record. It is **not** the
  call made by this QTI HIDL method. Substituting that generic implementation
  would not establish the ABL's GPT success state.

Read-only local artifacts and retained REA projections/ledgers:
`/home/user/A9-build/mainline/checkpoint-boot-success-host-20261027/`.
`boot-hal-rea.json` includes
`ev_4167f33af576bf8f72aaa7c392d425253a242c1e8802a7d81bfd79919e1678e6`;
`mark-projections.json` preserves the selected pseudocode for
`ev_e6b116730d63f9297948ed8880b798bcc436629ab1f71292e528e131ffe88de9` and
`ev_819fd02b2ed3e3b11e5d779cf22b07eac2729fc2e19d1d293f43a8ddeca72619`.
REA sessions were closed. No proprietary binary or GPT bytes enter git.

## Installation and limits

[config.py](config.py) pins the six stock source files in [assets.json](assets.json),
including init/VINTF. The two HIDL interfaces and two R compatibility libraries
come from the matching hash-pinned GSI VNDK30 APEX
([interfaces.json](interfaces.json)). All six boot-only DSOs are installed into
`vendor/lib64/a9-boot`; the global vendor library ABI is preserved. This vendor
is VNDK-less, so merely allowing VNDK30 resolution in a host check would not
establish runtime visibility.
The configuration is consumed by
[the existing vendor preparation](../credentials/prepare-vendor.py) in the
integrated build. It starts the service immediately after the existing UFS
bootdevice alias is created, before the manual vold mount can ask boot control.
It adds the `/misc emmc` fstab locator for the stock Virtual A/B initialization
helper; that is not a mounted filesystem or a BCB erase. Data/FBE/metadata flags
remain unchanged. The integration preserves the service executable label and
adds the HIDL hwservice context; existing policy supplies the HAL's registration
and client Binder permissions.

[boot-control.cil](boot-control.cil) grants the unchanged HAL raw access to the
five internal UFS whole-LUN nodes (`sda`–`sde`) under a distinct type, plus stat
access to partition nodes. This is needed for QTI GPT updates. **Whole-disk
access inherently covers sectors belonging to other partitions**; SELinux does
not restrict these writes to GPT sectors. No other domain gains write access,
no partition-content writer or handwritten GPT patch is added, and the existing
root diagnostic domain retains its previous read-only whole-disk access.
UFS boot-LUN switching through SG/BSG is not enabled or qualified here;
`setActiveBootSlot`/OTA installation are outside this boot-success fix.

Use a clean dev8 base for the later dogfood update: dev8 removes the obsolete
global boot libraries and broken service. The existing vendor refresh installer
creates/labels the private directory. Full credential preparation also creates
it before installing files. When refreshing dev5–7 directly, remove the obsolete
global `libboot_control_qti.so`, `librecovery_updater.so`, and
`android.hardware.boot@1.0.so`/`@1.1.so` copies as part of image assembly; they
are superseded by the private copies. Do not enable the service without the
complete bundle and the existing boot-control configuration/policy.

[prepare-bundle.py](prepare-bundle.py) prepares a small vendor overlay from that
clean base, including the existing boot-control policy compiled against the
exact paired SYSTEM. It checks init syntax, matching policy selector IDs and
zero permissive domains. It reads input images and never modifies or assembles
one. Hand its `vendor-overlay/`, `SHA256SUMS` and `bundle.json` to the image owner
for the normal vendor refresh path. The prepared local bundle is under
`/home/user/A9-build/mainline/dogfood-boot-success-host-20261027/bundle/`.

Run the focused host checks (all commands are host-only):

```sh
python3 -B /home/user/A9/scripts/mainline/boot-control/check-host.py \
  --out /home/user/A9-build/mainline/boot-control-check-NEW
python3 -B /home/user/A9/tests/test-twrp-checkpoint.py -v

python3 -B scripts/mainline/boot-control/check-link.py \
  --vendor /path/to/base/vendor.img --stock /path/to/stock/vendor_a.img \
  --system-image /path/to/paired/system.img --out /fresh/private/boot-link-check

python3 -B scripts/mainline/boot-control/prepare-bundle.py \
  --base-vendor /path/to/dev8/vendor.img --stock /path/to/stock/vendor_a.img \
  --system /path/to/paired/system.img --out /fresh/private/boot-bundle
```

`--regression-controls` requires the unfixed dev7 base and additionally
reproduces the two observed ABI errors. `check-host.py` covers payload pins,
init syntax, policy compilation and NEEDED closure; it explicitly does not
claim symbol coverage. `check-link.py` covers the real plugin's relocations
under QEMU. The separate all-vendor symbol gate belongs to the dogfood image
build; it must bind the boot plugin to `vendor.boot-hal-1-1`'s actual context.
This replaces the old filename-only acceptance for boot HAL loadability.

Before considering the fix phone-qualified, the coordinator's next owned build
must show the QTI service registered, the correct current slot, vold's successful
commit and boot-success readback for that slot. Re-enter recovery without
switching away from that slot to distinguish its flag from A's; record the
mount options and keep the helper commit guard either way. A marker must survive
recovery write → commit → reboot into mainline. Scope the applicable runtime
boot-control review to this stock HAL installation/raw-LUN permission change.
Host ELF/policy/init checks do not prove that the QTI GPT operations work under
the new kernel, nor qualify slot activation or automatic rollback.

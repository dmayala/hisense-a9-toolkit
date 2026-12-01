# Mainline dogfood — 2026-10-27, retaining dev 6

The priority overnight-restore image is the **retaining development variant**:
`/home/user/A9-build/mainline/dogfood-20261027-6-dev` (vendor-only update over
dev 5: patched Mesa Android imports with Vulkan enabled; inherited E Ink,
boot-success HAL and USB wake repair).
The strict release target is `/home/user/A9-build/mainline/dogfood-20261027-2`;
it is now assembled with the authentication repair and passed the host checks below.
Both derive from the frozen [INTEG43 delivery](../scripts/mainline/reboot/INTEG43.md),
including the `2a8e0f2` stock-compatible Data formatting change. Host evidence:
`/home/user/A9-build/mainline/dogfood-host-20261027-2`.
These are host-built candidates; no phone commands, sudo or push were used.
Actual boot, TWRP restoration and root-module behavior require the phone owner.

## Retaining dev 6: patched Mesa, Vulkan enabled

Output: `/home/user/A9-build/mainline/dogfood-20261027-6-dev/vendor.img`.
SHA256: `a4424dd40e13e4393484d9381d3d23e897e05ef324a2e3663c175854bcc8cf71`.
Size: **847,532,032 bytes**, exactly dev 5's vendor size.
Frozen builder: `ea3100f9b5b5cfff215a631671e03d641b711685`, including Mesa
source integration `87d342e`. The complete rebuilt Mesa stage is
`/home/user/A9-build/mainline/dogfood-vulkan-mesa-20261027/out/mesa`.
The immutable dev-5 vendor is the base; all other images stay as installed.

**agent install:** verify `SHA256SUMS`, then in TWRP replace
`/dev/block/mapper/vendor_b` with this `vendor.img` and reboot B; retain the
existing boot, SYSTEM, DTBO and Data.

The Turnip patch interprets Android imports with explicit plane layouts and
an INVALID modifier as LINEAR, matching the existing GLES interpretation.
Legacy/deferred ANB and AHB share that corrected path; internally allocated
optimal images and explicitly compressed imports retain their layouts.
The [source report](../runs/dogfood-vulkan-20261027.md) records the root cause
and production-object regression, including the original negative control.

The new `--mesa` builder input installs the complete SHA256SUMS-verified
EGL/GLES, Gallium and Turnip bundle before calling the shared Vulkan selector.
Its read callback sees the staged GL bytes. All five installed library hashes
match that one stage, including the byte-identical EGL/GLES wrappers.
`ro.hardware.vulkan=adreno` and existing feature XMLs remain selected; the CF
Vulkan APEX remains absent. The documented
[emergency Vulkan-hide switch](../scripts/mainline/android/gpu/VULKAN.md#android-import-layout-correction-dogfood-20261027)
is **off by default** and was not applied to this image.

Turnip SHA256:
`606c5a56517ce40a4515947270828c23ebd70a24845c6cc6144beb3a135010d6`.
BUILDINFO pins the Android source diff:
`c7d606827c285050c717a413546f32a56d909bbfce6ef7a4e1c1e1583b7e61f5`.
The image's `vendor-build.json` records BUILDINFO, manifest and every installed
Mesa library hash. `host-verification.json` records final checks; evidence is
`/home/user/A9-build/mainline/dogfood-mesa-host-20261027-6`.

Three builder tests pass, including real patched-stage selection and refusing
corrupt companion/missing Gallium files. Full file comparison finds four byte
changes: Turnip, Gallium, build.prop selector ordering with identical values,
and one extra final newline in source policy. All 1,937 other entries are
identical to dev 5. Labels and replacement metadata pass; E Ink firmware and
auto-open, boot-success HAL, USB module/helper, Wi-Fi session and compiled
policy are unchanged. All init RCs, HAL dependency closure (505 roots,
642 objects, zero missing), fsck and checksums pass; zero permissive domains.
The Mesa owner's layout/loader tests also passed as documented in the source
report. These host results do not establish physical Flutter presentation;
agent owns Sorayomi/screencap qualification. No phone access, push or sudo.

Rebuild from the frozen source with a fresh output path:

```sh
python3 -B scripts/mainline/release/build-dogfood-vendor.py \
  --base-vendor /home/user/A9-build/mainline/dogfood-20261027-5-dev/vendor.img \
  --firmware /home/user/A9-build/mainline/firmware/hisense \
  --usb-build /home/user/A9-build/mainline/dogfood-usb-time-host-20261027/usb-module2 \
  --mesa /home/user/A9-build/mainline/dogfood-vulkan-mesa-20261027/out/mesa \
  --out /home/user/A9-build/mainline/dogfood-20261027-6-dev
```

## Previous dev 5: automatic E Ink on every boot

Output: `/home/user/A9-build/mainline/dogfood-20261027-5-dev/vendor.img`.
Frozen build source: `babc74072cace74b779e1983d202dbab3d10fe9c`
(auto-open `81aeae6`, USB packaging `3bb4b5e`, HAL dependencies `babc740`).
Vendor size: **847,532,032 bytes**, exactly the dev-4 vendor size.
SHA256: `9a181744cf383ea6268df8e83a699730cfa6701c85db94b86921143e3f21b581`.
Sidecars: `vendor.img.sha256`, `SHA256SUMS`, `vendor-build.json` and
`host-verification.json`. Evidence:
`/home/user/A9-build/mainline/dogfood-eink-host-20261027-5`.

**agent install:** verify `SHA256SUMS`, then in TWRP replace
`/dev/block/mapper/vendor_b` with this `vendor.img` and reboot B; keep the
existing dev-4 boot, SYSTEM, DTBO and Data.

The daily phone retained the Hisense splash for six hours while Android ran:
no local process installed the E Ink firmware or requested gates open. The
host qualification runner had supplied both, and the TWRP format removed its
Data firmware directory. Shell UID 2000 cannot set the E Ink properties under
SELinux; the daily image also lacks the runner's loopback root channel.

The private vendor now carries the user's two blobs under
`/vendor/firmware/hisense`, root:root 0644, like other vendor firmware.
No blob bytes enter git. The existing Wi-Fi firmware bridge selects that
immutable directory for retaining builds before display modules load. The
E Ink helper checks those vendor files directly, so Data formatting and reboot
cannot lose them. Integ images retain the harness's Data directory and manual
opening behavior.

Vendor init waits for `vendor.a9ml.eink.ready=1`, with
`ro.vendor.a9ml.retain=1` and `ro.boot.a9ml.eink=1`, then sets bins `0-13`,
`hv_hold=default`, and requests `gate=open`. This uses the existing open checks
and fault watcher. A close/fault does not trigger another bootstrap; faults
still close the gates. No kernel E Ink limits or fault policy changed.

The image includes agent's `bc8fe58` stock QTI boot-success HAL,
init/VINTF declaration and policy. Its two HIDL interface dependencies are
copied from the existing hash-pinned VNDK30 APEX into vendor/lib64, matching
this vendor's VNDK-less namespace. Android/vold owns normal success marking;
there is no early force-success command. It also includes agent's merged
USB wake repair: the current compatibility module (20 matching import CRCs
and matching kernel/vermagic) and retaining USB helper. The separate ATS clock
payload remains outside this vendor update.

Host checks pass: existing gate suite plus five new auto-open/bridge scenarios,
the five new scenarios under actual Android mksh/QEMU, seven retaining groups,
five source-discovery groups, the stock HAL checks, complete image file delta,
replacement metadata and private firmware ownership/labels, all vendor init
RCs, actual HAL dependency closure, filesystem and checksums. Exactly 21 files
are added/changed, one firmware directory is added, and 1,919 other entries
are identical to dev 4. Build properties, the daily Wi-Fi session and all other
kernel modules are unchanged. Compiled policy has zero permissive domains.
These are host results; boot-time glass updates, boot-success readback and
physical USB suspend/resume await agent's installation. No phone access,
sudo or push occurred.

Rebuild from the frozen source with a fresh output path:

```sh
python3 -B scripts/mainline/release/build-dogfood-vendor.py \
  --base-vendor /home/user/A9-build/mainline/dogfood-20261027-4-dev/vendor.img \
  --firmware /home/user/A9-build/mainline/firmware/hisense \
  --usb-build /home/user/A9-build/mainline/dogfood-usb-time-host-20261027/usb-module2 \
  --out /home/user/A9-build/mainline/dogfood-20261027-5-dev
```

## Previous dev 4: autonomous daily Wi-Fi

Output: `/home/user/A9-build/mainline/dogfood-20261027-4-dev`.
Frozen source: `b3189ce64d9b58f6f30d1131680870eda55b28d1`
(initial lifecycle change `4164a1c`, recovery identity checks `b3189ce`).
Evidence: `/home/user/A9-build/mainline/dogfood-wifi-host-20261027-4`.
Vendor SHA256:
`af14322e0051572668883717451b6fa7379f444f188f3503fd4f2efc57ebe88e`.
`SHA256SUMS` verifies all five bundled images. **This is a vendor-only change
from dev 3:** boot, Magisk boot, SYSTEM and DTBO are byte-identical. An existing
dev-3 installation needs only the new vendor; no Data operation is needed.
This artifact is a Wi-Fi-only delta. The separately merged USB wake/ATS clock
source changes described later are not bundled into these immutable inputs.

The phone owner confirmed dev 3 failed with restored Data intact: firmware and
the coordinator ran, but Android admission remained zero and MPSS never started.
The private evidence identifies the actual stop as
`cumulative start/observation/cleanup budget exhausted`. Dev 3 still computed
`activation_end = guard_start + 300 - 181 - 5`, then required another ten seconds
before that cutoff. The guard was armed at about uptime 129; the second
confinement check ran from about 136.55 to242.20. That exhausted the old
114-second activation allowance. The `PREPARED ... Review evidence` sentence
was informational, with no interactive approval prompt. Extending the HAL wait
in dev 3 could not fix this controller failure. The earlier Data-guard diagnosis
was also excluded by reading the delivered no-op compatibility helper.
No factory identifiers, network contents or raw private evidence are in Git.

The daily build now uses a persistent owner with this automatic lifecycle:

- Prepare the firmware/modules and confined RAM-only companions, audit their
  confinement, then start MPSS directly. There is no attended review, preliminary
  trial evidence/acknowledgement gate, reserved 180-second trial observation,
  cumulative 300-second activation budget or elapsed serving lifetime.
- Check the image-pinned hardware identity and country automatically, bring
  WLAN up, and open Android admission. The HAL registers after these checks;
  an early lazy request waits without a 300-second expiry. Admission restarts
  the HAL to give WifiService a clean handoff. Supplicant remains on demand
  through its existing AIDL interface, using Android's restored saved networks.
- On failure, stop MPSS and join the old controllers, workers, tracers and
  tracees. Retry with fresh private RAM after a ten-second backoff, with no
  attempt cap or once-per-boot latch. The init service also restarts after an
  unexpected manager exit. Per-generation exclusive start markers still prevent
  concurrent sysfs writers; they do not impose a single-trial policy.
- Before recycling RAM, require MPSS offline, a returned start writer, complete
  teardown and process birth-identity checks. Missing/unreadable identity or a
  surviving writer/companion retains that generation's RAM; recovery keeps
  rechecking cleanup instead of starting a competing MPSS instance.

The actual firmware-start syscall, readiness waits and ordered-stop I/O retain
operation-specific bounds. These do not impose an elapsed session/prepare/trial
lifetime. Every retry filters kernel identity/fault evidence to its own start
epoch, preventing previous attempts' QMI records from poisoning a new attempt.
Current radio faults still stop the active generation. A waiting HAL process
no longer causes the false `Android-stop-incomplete` outcome; supplicant and
hostapd must still stop. The shutdown path no longer executes the trial command
that wrote Android's persistent Wi-Fi preference to disabled.

The native sandbox and companion binaries, syscall filters, descriptor checks,
firmware gate, MPSS-only RMTFS admission/revocation protocol and factory MAC
handling are unchanged. Modem stores remain private RAM copies from the
immutable vendor seeds: **no EFS writes or restore path**. The daily executable
also removes the unused real-store snapshot and trial scan/review entrypoints.
Android alone owns `/data/misc/apexdata/com.android.wifi`; this fix neither reads
its contents on the host nor injects, clears, converts or copies credentials.
The framework retains the user's Wi-Fi enabled/disabled preference.

Host validation passed:

- Seven retaining regressions and five daily lifecycle tests. The complete
  lifecycle runs in both the host shell and actual ARM64 Android mksh under
  QEMU: two failures recover, a third attempt starts MPSS, validates country,
  raises WLAN and opens admission after more than 300 simulated seconds of
  expensive proofs, at uptime above 90000. The recorded dev-3 deadline case
  fails under the old arithmetic and passes under the daily path.
- Recovery refuses RAM recycling for an uncertain start writer, live worker,
  unreadable controller identity or monitor lacking its birth record. The HAL
  admission fixture passes after 401 polls; supplicant still fails closed before
  admission. The built kernel-epoch filter excludes old identity/fault records
  and rejects a current fault, executed under Android mksh.
- Full vendor tree comparison: exactly eight changed files (daily manager,
  Android wrapper, controller, Android/session RCs, configuration and two pin
  manifests); all 1,922 other entries are identical to dev 3. Every native ELF,
  policy, module, fstab, casefold setting and hardware init is unchanged.
- Metadata/readback, vendor `e2fsck -fn`, all vendor init RCs, HAL dependency
  closure, manifest/tool pins and all five image checksums pass. Base policy
  retains zero permissive domains. The identical boots reuse their existing
  ABL/Magisk validation. More than 18 GiB remains free; no new archive was needed.

These are host results. Phone boot, restored-network association, Wi-Fi off/on
and recovery on real hardware remain for the phone owner; no phone access,
flashing, sudo or push occurred in this task.

Rebuild from the frozen source commit, using a fresh output directory:

```sh
python3 -B scripts/mainline/release/build-retaining.py \
  --boot /home/user/A9-build/mainline/integ-20261027-43/boot.img \
  --vendor /home/user/A9-build/mainline/integ-20261027-43/vendor.img \
  --system $A9_DATA/roms/a16/a9-los23.2-dozeoff-gapps-20260603-hwcguard-v8.img \
  --dtbo /home/user/A9-build/mainline/integ-20261027-43/recovery_dtbo.img \
  --out /home/user/A9-build/mainline/dogfood-20261027-4-dev
```

`verify.py` in the evidence directory records the unchanged dev-3 Magisk boot
copy, full image/file comparisons and final checksum assembly. Detailed receipts
are `host-verification.json` beside the images and `file-delta.json`,
`tests-daily.log`, `tests-daily-android.log`, `tests-retaining.log`,
`kernel-generation-check.json`, `init-verifier.log` and `hal-needed/` in evidence.

## Superseded dev 3: normal-boot Wi-Fi attempt

**Phone qualification failed. Use dev 4 above.** The following records the
previous host-only candidate and its then-unresolved startup hypothesis.

Output: `/home/user/A9-build/mainline/dogfood-20261027-3-dev`.
Build scripts: `ec7bce6d3263e62e4bdd10f80674cb6bf74d0930`.
Evidence: `/home/user/A9-build/mainline/dogfood-wifi-host-20261027-3`.
`SHA256SUMS` covers all five images. The new vendor SHA256 is
`d4e9cf42aa3685a9e9ac54a11f8a661c7f5b092131bb93cbe5dcd42ed0a62684`.
Both boots, SYSTEM and DTBO are byte-identical to dev 2, with the hashes in
its table below. Only this corrected vendor needs replacing on an existing
dev-2 installation; rebuilding or replacing boot/SYSTEM is unnecessary.

The delivered HAL wrapper exits 1 before executing the native HAL unless
`vendor.a9ml.wifi.android.ready=1` and the WLAN PHY exists. That explains its
short-lived init restart loop without coordinator admission. `seconds=0` is
accepted in both retaining session-length gates. The delivered real-data
`a9ml-test-data.sh` is already a compatibility no-op; the source tree's stricter
TEST helper is not the installed helper and is not the cause. A stopped
firmware service alone is normal for a successful `oneshot` service. The saved
excerpts contain no coordinator failure reason, so they do not establish which
startup check or event first failed. Their firmware-load errors name the E Ink
control template, not WLAN firmware. No SSIDs, MACs or saved-network contents
were printed or copied into this report.

The retaining renderer now gives normal boot its own ordered startup path:

- At `boot`, after `vendor.a9.data.ready=1`, recreate the private RAM firmware
  directories, prepare firmware synchronously and start the existing one-shot
  root coordinator. This needs neither the S2 harness request nor credentials.
  The earlier firmware preparation remains available to display and Bluetooth.
- An early framework request waits up to 300 one-second intervals for coordinator
  admission instead of immediately exiting 1. Timeout emits only a fixed reason
  and the validated role. The HAL never sets its own admission property.
- Admission starts the Wi-Fi HAL. Android starts supplicant through its existing
  AIDL interface when needed; coordinator readiness no longer requires a running
  supplicant. Wi-Fi disabled at boot is therefore valid. Closing admission still
  stops HAL, supplicant and hostapd.

The original slot-B/build/tool, firmware, factory identity, regulatory, native
RAM-only confinement, one-attempt and fault/ordered-stop checks remain. Test
image sources and their eager supplicant behavior remain unchanged. Android's
WifiService continues to own the saved networks under
`/data/misc/apexdata/com.android.wifi`; the patch neither injects credentials nor
clears, converts, copies or recreates that store, and does not force Wi-Fi on.
The retaining controller remains an internal radio owner with no elapsed test
lifetime; it is not a harness session the user must launch.

Host validation passed seven focused tests, actual ARM64 Android mksh startup
and fail-closed timeout fixtures under QEMU, full vendor file comparison,
metadata/readback, `e2fsck -fn`, all vendor init RC verification, HAL dependency
closure, manifest/tool pins and all image checksums. Exactly six vendor files
changed (two RCs, HAL wrapper, private controller and its two pin manifests);
all 1,924 other tree entries, including every native executable/library,
policy, fstab, casefold settings and hardware init, are identical to dev 2.
The unchanged boots reuse dev 2's ABL/Magisk verification. This is a host-checked
startup correction, not a claim of successful hardware association: normal boot,
Wi-Fi off/on and reconnection to the restored saved network need the phone
owner's qualification. No phone access, sudo or push occurred.

Rebuild from the frozen source commit (fresh output required):

```sh
python3 -B scripts/mainline/release/build-retaining.py \
  --boot /home/user/A9-build/mainline/integ-20261027-43/boot.img \
  --vendor /home/user/A9-build/mainline/integ-20261027-43/vendor.img \
  --system $A9_DATA/roms/a16/a9-los23.2-dozeoff-gapps-20260603-hwcguard-v8.img \
  --dtbo /home/user/A9-build/mainline/integ-20261027-43/recovery_dtbo.img \
  --out /home/user/A9-build/mainline/dogfood-20261027-3-dev
```

The identical dev-2 Magisk boot and its reports are copied after this command;
`verify.py` in the evidence directory records the exact copy, checksum and
complete vendor comparison procedure. Its expected source commit is pinned.
The 15 GiB reserve was maintained: integ42 was copied to
`$A9_DATA/mainline-archive/dogfood3-space-20261027/integ-20261027-42`, with every
file hash, symlink and path set compared and the source rechecked before local
replacement by an archive link. Receipt: `archive-integ42.json`. Final free
space exceeds 18 GiB.

## Previous dev 2 and strict release 2

The dev bundle passed five focused host test groups, full vendor readback/fsck,
Magisk ramdisk/component checks, both boot-target ABL checks with the matching
DTBO, and the actual ARM64 policy-patching test.

| Previous retaining dev 2 artifact | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `cd3ee5d713516d210dac22d39b8c8f4d1f8d9c84bbd31585b8d50ccfaadeab46` |
| `vendor.img` | 847532032 | `bbdbb96e783b63d5dcc7ed8a5f18e21021bc64bfb1406ef5c9cd84caba9a9a0d` |
| `system.img` | 3569860608 | `14525f4852a3c56f816a6de15fd45b93bdf390503b5c8e01b47b2ff6331ef793` |
| `dtbo.img` | 391 | `cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0` |
| `boot-magisk.img` | 14340096 | `efa074ac45c94f46b15334d2adeb2a1a2bae31702cdb2f4561e301192ad5fed5` |

The strict bundle passed ten release host test groups, the original-versus-patched
AArch64 authentication-instruction check, full SYSTEM/vendor readback/fsck,
all fifteen APEX container/payload signature checks, headphone-overlay signature
and unchanged-resource checks, both offline ABL checks with the packaged DTBO,
Magisk ramdisk checks and actual ARM64 policy patching. `SHA256SUMS` verifies
all five images. Both casefold-off settings and the original wrapped fstab were
read back from the finalized vendor. The strict authentication handoff is
host-verified and still needs a device check.

| Strict release artifact | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `3ed72bcbbdeec5b1d1120616015b8984ca3fa1d4b46098354d6f68bf26489755` |
| `vendor.img` | 847532032 | `d181ed9b348bf422b068a9b566a1e42a31b06d3014efa0c3a5fdcb439b7561d8` |
| `system.img` | 3569860608 | `1ab515550f1a41a4f5c3887135d66419a62d7bebb33f6bb1af14d78deb3092bf` |
| `dtbo.img` | 391 | `cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0` |
| `boot-magisk.img` | 14340096 | `9bc30925a2ca84128b7a8e83e0ea61119d95f1a0b63bbec15f2b50dc30e646c8` |

## Which variant to use

| Setting | Retaining development (`-4-dev`, priority) | Strict release (`-2`) |
|---|---|---|
| `ro.debuggable` | 1 | 0 |
| `ro.secure` / `ro.adb.secure` | 0 / 0 | 1 / 1 |
| adb root | Development daemon/root path retained | Disabled; authorized shell can request Magisk `su` |
| USB image default | `persist.sys.usb.config=adb` | `persist.sys.usb.config=none` |
| Baked host public adb key | Retained, with its boot copy action | Removed; normal Android authorization |
| Android timed test deadman | Removed | Removed |
| Kernel test boot deadline/PON route | `a9_deadline=0`, `qcom_pon.beacon=0`; never armed | Frozen INTEG43 test-boot behavior retained |
| Temporary awake/charge settings | Removed | Removed |
| Wi-Fi lifetime | No elapsed trial lifetime or whole-phone fallback reset | Frozen session behavior |
| Package signing | Original development input signatures | Private APEX/container/payload signing; audited headphone overlay re-signed |
| Selected compiled SELinux policy | Enforcing, zero permissive domains | Enforcing, zero permissive domains |

Use **`-4-dev/boot-magisk.img`** for the user's unattended restore and root apps.
The unrooted `boot.img` remains available. `dtbo.img` is the matching mainline
external overlay and must also be installed to **dtbo_b**. Do not mix boots,
vendors or DTBOs between versions. The strict image preserves the previously
requested release recipe; it is not the retaining overnight-restore image.

The SYSTEM input for both is the exact audited LOS v8:
`$A9_DATA/roms/a16/a9-los23.2-dozeoff-gapps-20260603-hwcguard-v8.img`,
SHA256 `14525f4852a3c56f816a6de15fd45b93bdf390503b5c8e01b47b2ff6331ef793`.
Its `.sha256` is checked. The development bundle's `system.img` is an absolute
link to this immutable NAS input; keep it available or dereference the link when
copying the bundle elsewhere. Its bytes already contain the requested development
properties. The strict finalizer creates its own rewritten/signed SYSTEM copy.
Neither uses INTEG43's diagnostic services.jar SYSTEM as its daily base.

The platform signer remains
`a82af580b4247139a966a8eb8b79ceecd148952d981a59cda9086a834d2f020b`.
Upstream APK signing and original private release keys are preserved. The earlier
verified private0700 key-store backup remains in the keys parent; no key material
is included in images, public evidence or Git. The strict release reads that same
store and its already provisioned VNDK payload keys.

## Retaining boot and services

The retaining boot changes the frozen boot's command line only. The compressed
kernel, PID1 logger wrapper, `/init.android`, logger, first-stage fstab, DT and
recovery-DTBO bytes remain unchanged. The actual compiled kernel source is
[a9_boot_deadline-wdt.c](../scripts/mainline/boot-deadline/a9_boot_deadline-wdt.c):
with `a9_deadline=0`, its early init returns before enabling the test watchdog,
mapping its APSS registers, starting the deadline keeper/timer or arming its PON
bootloader destination. `qcom_pon.beacon=0` clears the old test destination at
probe; the vendor's beacon2 reassertion is removed. Fatal init uses the normal
reboot destination. Normal hardware watchdog and kernel fault handling remain.

The PID1 logger already runs indefinitely with bounded retention. It starts
before Android init, keeps kernel/logcat/crash evidence on existing kdebuginfo,
and has no boot lease or slot-return operation. This is the **retaining dogfood
logger** required by [the restore procedure](mainline-data-restore.md).

Vendor init removes the Android deadman service/script, root-console services,
ACM/NCM test fallback, boot-deadline completion hook, `a9ml_test_awake` acquisition
and restoration, and stay-awake-on-charge settings. It retains the baked public
adb key/copy, development props/PHH debug setup, normal adb startup, real wrapped
metadata/Data mount services, Keymaster/QSEE and functional diagnostic domains.
No host key bytes are printed or committed. The ordinary gadget HAL handoff
replaces the development console/fallback loop.

The development Wi-Fi controller also loses its four-hour test lifetime, outer
serving timeout, elapsed-time guardian stop/reset and whole-phone fallback
reboot. Its `seconds=0` means no lifetime timer, rather than a larger finite
budget. Admission, factory-MAC/identity/country checks, native RAM-only companion
capabilities and fault monitoring remain. Startup and fault-stop I/O retain
bounded operation timeouts. Continuous diagnostics use append mode and rotate
at1MiB per file after checking fault records, retaining bounded RAM usage. The
complete startup audit remains; rotated logs do not claim a complete retrospective
post-run trace audit. Ordinary test image/controller sources are unchanged.

**Nothing in this retaining image switches slots by itself.** There is no timed
return to A/fastboot, Android deadman, kernel test deadline, host lease or
background return job. Wi-Fi failure closes its Android gate rather than
requesting a whole-phone test reset. Device faults, explicit user actions or
root modules are separate from a scheduled test return.

## Casefold and restoring Data

Both vendor outputs carry **`external_storage.casefold.enabled=false`** in
build.prop and **`setprop external_storage.casefold.enabled false`** in the
early hardware init action. Their real wrapped FBE/dm-default-key fstab remains
unchanged and requests no compression. This controls formatting of a **fresh**
filesystem; it does not remove casefold from an existing Data filesystem.

Follow [mainline-data-restore.md](mainline-data-restore.md), including its
throwaway backup → format → first boot → Data-only restore → reboot/PIN trial.
INTEG43 addresses the observed casefold mount blocker. Recovery CE-policy and
real-user restoration still need that device trial. Use the Data-only/retained
recovery options now documented there; a legacy `DB` restore would replace the
mainline boot with the stock-kernel boot from the backup. Do not restore raw
metadata/misc/key snapshots or use `b-try` around personal data.

## Will strict release adb work after the user's restore?

**Yes if the restored persistent USB configuration includes `adb` and this
host's restored key remains authorized. Keys plus an `adb_enabled=1` Settings
value alone are not a guarantee.** The release's `persist.sys.usb.config=none`
is an image default, not a repeated command clearing the restored property.
The installed GSI `init.usb.rc` copies `${persist.sys.usb.config}` to
`sys.usb.config` at boot; the release USB helper does not force `none` each loop.
Persistent properties loaded from real Data can override that default. The
vendor's zygote-start action restarts adbd after the real-Data handoff, so it
reads `/data/misc/adb/adb_keys` from the restored filesystem.

The actual v8 daemon needs an additional strict-release correction: offline
native analysis found an unconditional `auth_required=false` store, with no
`ro.adb.secure` lookup. Dogfood1's properties-only authentication claim was
incorrect. This matches the requested dev behavior. The strict finalizer now
pins the original daemon SHA256 and replaces only that unconditional store with
an AArch64 NOP, preserving the initialized authentication-required byte. It
patches the early vendor daemon, then synchronously bind-mounts it onto the late
APEX executable path before the existing zygote-start restart. The selected
zero-permissive policy grants vendor init only the additional executable
`mounton` permission needed by this action. The PHH alternate `adbd_system`
service/action is removed so it cannot start an unpatched copy. Original signed
APEX bytes remain unchanged. Normal provisioned Android uses the restored host-key
file; the original limited trade-in branch is preserved. Actual phone behavior
still needs qualification. Setting `ro.adb.secure=1` alone did not enforce
authentication in this supplied binary. Android's
[key manager](https://github.com/aosp-mirror/platform_frameworks_base/blob/android16-release/services/core/java/com/android/server/adb/AdbDebuggingManager.java)
can also prune expired keys. No backup key contents or persistent-property
payloads were opened to assert their actual restored state in this host task.

[Android16 AdbService.systemReady](https://github.com/aosp-mirror/platform_frameworks_base/blob/android16-release/services/core/java/com/android/server/adb/AdbService.java)
initializes USB adb from `persist.sys.usb.config` and updates `ADB_ENABLED` to
match. Thus, if no persisted USB property containing `adb` returns, strict release
uses `none` and the restored Settings value alone does not enable it. For a fresh
strict install, enable Developer options/USB debugging and approve the host key
through Android UI. Restored user USB choices can override either image default.
The retaining dev build keeps default USB adb, insecure development adbd and the
baked public host key specifically for the requested unattended verification.

## Magisk, Zygisk/Vector and root apps

Both `boot-magisk.img` files use the supplied official Magisk30.7 APK, SHA256
`e0d32d2123532860f97123d927b1bb86c4e08e6fd8a48bfc6b5bee0afae9ebd5`, with
John Wu signer `b4cb83b4dad99f997dbe872f013aa16c14eec41d167021f371f7e1330f273ee6`.
The [host patcher](../scripts/mainline/release/magisk-boot.py) uses the APK's own
boot_patch flow, static x86_64 magiskboot and ARM64 magiskinit/magisk/init-ld,
with KEEPVERITY/KEEPFORCEENCRYPT=true and PREINITDEVICE=metadata. No target PID1
or daemon is executed on the host. The **development** early vendor adbd is
byte-identical to the v8 APEX daemon (`a1d34007…`); strict differs by the
authentication instruction above. Native analysis confirms its main function
keeps UID0 with `ro.secure=0` unless explicitly forced unroot; its existing init
service supplies `--root_seclabel=u:r:su:s0`. An `adb root` request already at
UID0 returns success without the separate LOS adbroot setting gate. Runtime
root/SELinux handoff still needs the owner's boot check.

An empty `/apex` directory selects Magisk's two-stage init detection, since our
small logger wrapper lacks the normal `selinux_setup` marker. With no `/sdcard`
in this ramdisk, its switch-root interception restores and executes the original
logger wrapper → `/init.android` → second-stage Magisk hook → `/system/bin/init`.
The original backup, file bytes/modes/owners and unchanged boot components are
checked; Magisk normally normalizes CPIO times and omits the standalone dot
record. This is static/host evidence, not an observed rooted phone boot.
See the [Magisk init detector](https://github.com/topjohnwu/Magisk/blob/v30.7/native/src/init/getinfo.rs)
and [init restore](https://github.com/topjohnwu/Magisk/blob/v30.7/native/src/init/init.rs).

Actual ARM64 magiskpolicy under host qemu patches the selected enforcing binary
policy successfully. Base permissive count0 becomes1 for Magisk's standard
`magisk` domain. A diagnostic `enforce magisk` returns it to0; that diagnostic
policy is not installed. Global enforcing mode remains requested, while the
rooted runtime has Magisk's standard permissive-domain exception, as its
[built-in rules specify](https://github.com/topjohnwu/Magisk/blob/v30.7/native/src/sepolicy/rules.rs).
Restored module rules can add more; they are not qualified by this host test.

Use Magisk30.7/Zygisk with Vector2.2 build3080 and patched Xposed Edge Pro8.0.1
versionCode82 from [the user's app restore](app-restore-2026-10-12.md). Vector
framework scope is `system/0`, plus `com.jozein.xedgepro/0`. Verify a bare rooted
boot first, then enable those hooks. Do not let Magisk “Additional Setup” or
Direct Install overwrite the checked boot unexpectedly ([root notes](root-magisk.md)).

Restoring `/data/adb` also restores old stock-kernel modules. Before first
mainline startup, disable `a9-bootlog` (duplicate/stock logger assumptions),
`a9_popup_warmth` (stock display paths, already superseded by v8), and other
kernel/charging/thermal/display/init replacement modules. A `disable` file in
a module directory disables it; do this through the owner's compatible recovery
or working root path. Initially disabling all modules permits a bare Magisk
check before selectively enabling Vector. Edge's old long-Volume-Down refresh
writes the stock DSI `epd_force_clear` path; rebind it to a verified mainline
interface rather than replaying it blindly. Rooted module behavior is untested.

## Exact retained-B installation

Future phone-owner commands only; none were executed by this host worker.
Start in Android A or stock TWRP A, with B inactive. From an existing mainline B
boot, use the explicit recovery-entry route in the data-restore guide first.
The existing mainline helper now has an explicit **`--retain`** mode:

```bash
/home/user/A9/scripts/mainline/android/android-boot.sh --retain \
  --boot /home/user/A9-build/mainline/dogfood-20261027-4-dev/boot-magisk.img \
  --vendor /home/user/A9-build/mainline/dogfood-20261027-4-dev/vendor.img \
  --system /home/user/A9-build/mainline/dogfood-20261027-4-dev/system.img \
  --dtbo /home/user/A9-build/mainline/dogfood-20261027-4-dev/dtbo.img
# After checking that exact offline image plan, the phone owner installs:
/home/user/A9/scripts/mainline/android/android-boot.sh --retain \
  --boot /home/user/A9-build/mainline/dogfood-20261027-4-dev/boot-magisk.img \
  --vendor /home/user/A9-build/mainline/dogfood-20261027-4-dev/vendor.img \
  --system /home/user/A9-build/mainline/dogfood-20261027-4-dev/system.img \
  --dtbo /home/user/A9-build/mainline/dogfood-20261027-4-dev/dtbo.img --write
```

Check-only is host-only. `--write` uses the existing USB ownership lock, requires
stock recovery A, RAM-pushes system/vendor one at a time, writes only
`/dev/block/mapper/system_b` and `vendor_b`, and hashes their exact image lengths
back. The helper resolves bundle symlinks before sizing/transferring images,
keeps checksum sidecars at the supplied bundle paths, and reports the failed
operation and exit code on error. It clears BCB through the existing TWRP helper, enters bootloader fastboot,
flashes `dtbo_b` and `boot_b`, selects B and reboots. It does **not** format Data,
write A images, run a sweep, start a return timer or switch to A on exit/error.
A failed write leaves recovery/bootloader available for the owner to inspect.
Data formatting/restoration is a separate step in the linked restore procedure.
The legacy `android-boot.sh` test modes still have their old return behavior;
`--no-restore` alone is not a retained-B daily installer. Do not use `b-try`.

After boot, the owner verifies Android B, adb root, real wrapped f2fs Data,
Magisk30700, enforcing mode, logger evidence and cold reboot/PIN unlock:

```bash
/home/user/A9/scripts/a9-health.sh --json
```

## Known issues and fallback

The restored-data dogfood2 phone exposed the following additional issues.
These repairs are in source for the next build; the frozen `-2-dev` and
Wi-Fi-corrected `-3-dev` bundles and their hashes above are unchanged. They need
a subsequent vendor rebuild/finalization. Wi-Fi recovery is tracked separately
by its owner and takes priority.

* **USB drops with the screen asleep while attached.** Stock DWC3 holds an
  activity wakeup source until bus suspend/disconnect. The compatibility module
  and both USB state helpers now carry that vote, including resume and release
  on unplug; no test wakelock/stay-awake setting returns. The cumulative builder
  recompiles the module instead of inheriting the old binary. Host state/shell,
  ABI and vendor readback/fsck checks pass. Physical screen-off connection and
  bus-resume behavior remain to be checked in the next image. Details:
  [USB stock comparison and repair](../scripts/mainline/usb/README.md#restored-data-dogfood-usb-suspend-fix--2026-10-27).
* **An 82 MB adb push hung on both `/sdcard` and `/data/local/tmp`; 4 MB chunks
  worked.** The single DWC3 ep0out cancellation warning does not identify a
  bulk-transfer size limit. ADB's FunctionFS `no_disconnect` behavior already
  matches stock. This has no independently proven fix yet; repeat a full-size
  transfer after the active-USB wake repair before attributing it to FUSE or
  changing endpoint settings. No large-transfer pass is claimed by host tests.
* **Clock showed 2026-10-17.** The frozen vendor lacked stock's ATS/RTC wall-time
  restoration. A small service now restores the compatible Data ATS user/TOD
  offset during post-fs-data, before zygote, and persists later Android clock
  corrections. It reads the PM6125 counter and keeps RTC and physical persist
  read-only; no fixed per-phone offset is baked. Native stub tests, ARM64 build,
  enforcing policy, init and full vendor readback pass. Cold-boot time without
  network and correction retention still need phone qualification. Details:
  [ATS handling](../scripts/mainline/time/README.md).

* Intermittent startup `com.android.phone` ANR remains, including INTEG42.
  [The server-inclusive capture](mainline-integ42-phone-anr.md) samples Phone
  past application initialization, creating a NullCipherNotifier worker;
  system_server main is idle. It does not establish the earlier blocker, so
  no causal boot-ANR fix is claimed. The daily SYSTEM is the specified v8 base.
* Integ27 had a boot-logo E Ink freeze. Packaging does not establish a fix, and
  stale panel pixels do not prove the current CPU boot state.
* No SIM/call/mobile-data testing; no usable SIM in the test setup.
* Drain and deep SoC power savings are unqualified. Removing the test wake lock
  permits normal suspend attempts but is not a battery-life claim.
* Casefold-off changes fresh formatting only. TWRP encrypted restore, root
  modules and personal-data operation need the documented phone-owner trial.

Export any newer daily data before rollback. Use the compatible v8 golden, then
format/first-boot the incompatible shared Data only as the explicit owner-controlled
fallback in [mainline-data-restore.md](mainline-data-restore.md) requires:

```bash
GOLDEN=$A9_DATA/Backups/edl_2026-10-17_102417 \
  /home/user/A9/scripts/restore-golden.sh --write --enter
# After the documented TWRP format/stock first boot and adb authorization:
/home/user/A9/scripts/twrp-restore.sh pre-format-20261014 --write --storage
```

That fallback intentionally restores the backup's stock-kernel Boot. The golden
restore alone does not restore user Data. Do not replay raw metadata/misc keys.
The previous `dogfood-20261027-1` remains as historical artifacts with its original
manifest; its SYSTEM/vendor paths now point to verified archived copies.

## Dev7 diagnostic candidate — 2026-10-27

Dev6's physical splash/no-USB cause remains open. Exact SYSTEM hash selection,
on-device secilc replay, and exact-kernel/Magisk VM replay pass for dev5/dev6.
A confirmed early-logger race can hide every later message at policy activation.
Dev7 fixes that race in boot, corrects the precompiled recipe's omitted genfs
inputs, and adds the exact host selection/compile check. It is not a proven
phone boot repair.

Artifacts `/home/user/A9-build/mainline/dogfood-20261027-7-dev/`; use its
`SHA256SUMS` and `INSTALL.txt`. The diagnostic fix requires both the new
`boot-magisk.img` and `vendor.img` for a coordinator-owned B trial; dev4
SYSTEM/DTBO/Data stay. No phone operation was performed.

Detailed findings, limits and validation:
[runs/dogfood-dev7-policy-20261027.md](../runs/dogfood-dev7-policy-20261027.md).

For the bounded A/B comparison, use `dogfood-20261027-7-dev/trial/`: A is
`boot-magisk.img`, B is plain `boot.img`, both with a 240s existing kernel deadline
and the same dev7 vendor. A trial ramdisk watcher requests cancellation from
`sys.boot_completed=1`; the kernel also requires USB configured. Exact dev6
Magisk policy patches pass offline. See the trial `INSTALL.txt` and
[trial report](../runs/dogfood-dev7-trial-20261027.md). Neither trial was flashed.

## Dev8: remove incompatible boot HAL — 2026-10-27

Phone trial188 identified the stock R boot HAL's missing A16 libbase Basename
symbol. Dev8 removes the complete old HAL and restores dev4 boot-control config,
retaining E Ink auto-open, Vulkan, logger and USB. Normal and 240s trial Magisk
boots are included. All-vendor strong dynamic-symbol audit passes; dev7 fails
exactly the missing Basename import. See [dev8 delivery](../runs/dogfood-dev8-20261027.md).
The later private compatible boot HAL is reserved for dev9.

## Dev9: private compatible boot HAL and netmgr preparation — 2026-10-27

Delivered after dev8 without the HAL. Dev9 adds the service-private six-DSO
boot bundle with matching R libbase/libcutils and the restored netmgr metadata
relabel fix 0e47465. The full symbol gate passes, including the boot plugin's
actual private library path. Normal and 240s trial Magisk boots are included.
Dev8 remains unchanged. See [dev9 delivery](../runs/dogfood-dev9-20261027.md).
Physical boot, HAL registration and checkpoint/GPT success remain unqualified.

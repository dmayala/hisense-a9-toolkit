# Batch(ii): BootControl, hostapd, ICU producer preparation

This directory is source preparation only. No native build, container, device
operation, output-tree read, or APEX/image extraction was performed by this
worker. The coordinator owns execution, output intake, catalogue integration,
and the aggregate NOTICE. `integration-plan.json` is the four-output contract;
`source-pins.json` records exact public Git revisions, whole project trees,
defining blobs and copied license text hashes, all from the accepted r5 source
manifest (`e7aa9ca1…`). No working-file or ambient cache source is selected.

## Native integration

Stage this **whole directory**, including notices, in the coordinator's temporary
DeviceSwap snapshot as `device/hisense/hlte556n/rc1m-batch2/platform-extra`.
Append the plan's `make_append` to the staged device.mk. Preserve the original
device snapshot and existing batch1 source plans. No public project patch is
required: QTI's namespace and native service already exist.

Build exactly the four qualified file targets in `native_targets` (two payloads
and their two `meta_lic` files). Module aliases, for diagnostics only:
`android.hardware.boot-service.qti` and `rc1m_hostapd`. No recovery, 32-bit, SDK,
host, stub, or alternative driver variant may substitute. The qualified target
paths are predicted from these pinned Soong declarations and conventional
arm64 variant naming; a real regenerated graph still must confirm them.

BootControl uses public `hardware/qcom-caf/bootctrl` revision
`25092672e644459db328b43fd1c7c57cbff65c91`. Its own `aidl/Android.bp` defines
`android.hardware.boot-service.qti`, the existing QTI defaults, and static
`libgptutils.qti`. Expose that namespace through staged PRODUCT_SOONG_NAMESPACES.
Do not redefine the module, replace GPT logic, enable another backend, or change
runtime init/configuration. The worker copied the defining BSD NOTICE and
Apache license text; final static dependency licensing still requires the real
metadata trace, including bootloader_message and hardware/interfaces.

`rc1m_hostapd` reproduces the public CF `hostapd_cf` declaration from
`device/google/cuttlefish` revision `283645aacf6cdb56cc31a9362f54d412dbc132a1`:
`hostapd_defaults` plus `lib_driver_cmd_simulated_cf_bp`. Changes are module name,
`stem: "hostapd"`, explicit `compile_multilib: "64"`, and a local license
reference to the exact published BSD-3-Clause text. No source, cflag, driver
config, or new init/VINTF input is added. Defaults, filegroups, AIDL library,
headers and static library remain public source dependencies, with no explicit
visibility restriction or ancestor namespace; global lookup is sufficient.
The defaults define vendor placement and `hw` relative install path.
The separate non-CF `hostapd` producer is disabled under the generic product and
uses different defaults; it is deliberately not selected. Do not set
wpa_build_hostapd or change QCA/config selectors to make that other producer run.

The historical r7 Android WiFi staging source in this toolkit is
`scripts/mainline/wifi/android/stage-android.py` plus `prebuilts.lock.json`:
it selected Android 16 build **15581820**, hostapd hash
`51883d4dad31bb37a13e7c33d7bc3a265bac0d5d66515d0862205a177a11d159`,
from `apex/com.google.cf.wpa_supplicant/root/bin/hw/hostapd`.
It contains no historical daemon source revision/compiler flag manifest.
Therefore the CF defaults family is preserved, but exact source/flag diff
against that historical binary cannot be established offline. This is an
explicit source-version change to accepted r5 Android 17 public sources,
not a claim of r7 byte identity or proven ABI compatibility.
`scripts/mainline/wifi/build-userspace.py` builds the static radio helpers;
it does not define hostapd.

## ICU finite binding plan (coordinator only)

No ICU build is needed if these exact accepted container members pass intake.
The accepted r5 target_files path, whole-archive hash/size, receipt hash, APEX ZIP
member and observed central-directory size/CRC are recorded in the plan.
The outer central directory contains exactly
`SYSTEM/apex/com.android.i18n.apex` (42,549,248 bytes, CRC32 2810873143).
That proves the named container exists, not the identity of an inner ELF.

1. Verify the immutable receipt, source manifest and entire target_files hash
   and size. Reject substitutions, duplicate ZIP members, links and oversized
   payloads. Extract only that exact APEX into a fresh coordinator-owned root.
2. Extract the APEX's single `apex_payload.img`; record APEX/payload hashes and
   sizes. With the coordinator's pinned debugfs, dump only
   `/lib64/libicui18n.so` and `/lib64/libicuuc.so` to fresh regular files.
   Do not follow an ambient `/apex`, platform-installed symlink or cache output.
3. Record member hashes/size and extraction provenance, then call
   `inspect_elf.inspect(bytes, exact_basename)` for each. Require ELF64 LE
   AArch64 and SONAME exactly matching the destination basename. Record NEEDED.
   The cached graph names the actual APEX arm64 producers in each plan row's
   `cached_native_producer`; those are evidence, not allowed live-tree inputs.
4. Compare undefined dynamic symbols plus symbol versions for relocated
   consumers/providers against this exact extracted pair and the selected
   process-local dependency closure. Reject unresolved requirements. SONAME and
   architecture alone do not prove ABI compatibility. In particular r7 used an
   Android 16 CF payload while this is Android 17 ICU; no arbitrary ICU major or
   host library substitution is permitted. Keep ICU's data/init dependencies
   and the existing launcher/library layout unchanged.
5. Bind only the two exact destination rows after those checks. Associate the
   accepted r5 manifest and copied `external_icu_icu4c_license` definition/text
   (`LICENSE` plus `license.html`) with both outputs. `icu4c/LICENSE` is a pinned
   symlink to `../LICENSE`, so its text is published as the root LICENSE copy.
   Capture the actual metadata/dependency license trace in the coordinator's
   final closure. No unavailable `meta_lic` file has been fabricated here.

`libicuuc` is APEX-only in pinned source; `libicui18n` also has a platform
variant, but this plan consistently chooses both members from the same accepted
APEX. No build fallback is authorized by this preparation.

## Validation and remaining status

`python3 -B -m unittest discover -s scripts/los24/vendor-source/platform-extra -p 'test_*.py' -v`
passes three focused synthetic groups: ELF identity, wrong ABI/SONAME, malformed
headers/string table. Source-copy hash consistency and exact four-row mapping
were checked offline. Actual native compilation, ICU extraction/ELF/consumer
symbol proof, metadata closure, runtime qualification and final NOTICE are
pending. The source/license pins are ready for coordinator integration; they do
not falsely promote those pending steps to PASS.

# RC1-G: clean release kernel source and build

The [systematic data audit](R7-DATA-AUDIT.md) additionally restores CAMSS CSID1
resource names and the shipped touch recovery patches. This replacement source
supersedes release r7 and adds native relocation-target/touch-data gates.

Release r7 fixes the r6 hardware encoder regression: the built-in VCODEC0
GDSC lost HW_CTRL_TRIGGER. [R7-VIDEO-POWER.md](R7-VIDEO-POWER.md) documents the
actual R7/r6 binary/default/loader comparison and one-line source correction.
Both new builds must prove the provider flag in vmlinux AND Image, alongside
all existing alias, tuple, deadline-zero and reproducibility checks. Hardware
encoding on the corrected tuple remains coordinator qualification work.

R6 restores the six missing source families found after r5's swap refused
SM6115 Venus aliases. Read [R7-SOURCE-AUDIT.md](R7-SOURCE-AUDIT.md) for the
original 17-file correction (now 18 with the GCC provider fix), all-module/Image comparisons, source lineage,
config differences and remaining limits of historical provenance. The check
is strict: source aliases are compared for all103 modules before compilation,
and both new native passes must match R7 loader/parameter metadata and Image
driver coverage. R5's two matching builds remain valid compilation evidence;
they do not prove functional parity and must not be shipped as the release.

This recipe replaces the retained-object R93 Image and separately built modules.
R5 fixes a host validator error found in r4 build 1. All 103 modules had valid
fresh-kernel CRCs and the same correct vermagic; the 90 failures were dependency
spellings such as v4l2-async versus modinfo name v4l2_async. Both are now
canonicalized with the kernel's hyphen/underscore equivalence. Missing modules,
empty native names, and canonical-name collisions still fail. Replaying the
completed r4 module metadata through the corrected check leaves zero failures.
The compiled deadline 0 and C/assembly prefix-map policies are unchanged; r5
still requires two fresh complete matching native artifact inventories.

The release r4 policy, retained by r5, supersedes the old requirement to match
R7's ABI. Completed r3/r4 attempts retain their frozen exports, controllers,
pins and diagnostics; do not edit or restart them.
R4 compiles the trial APSS deadline default to **zero**. It needs neither USB
configuration nor a completion beacon and leaves the ordinary QCOM watchdog
and its measured `qcom_wdt.a9_guard` arguments intact. Explicit cmdline disarm
is not used. The release boot strips all `a9_deadline=` and selftest overrides,
including `=0` and the stale `androidboot.a9_deadline=r42` marker, using the same
predicate as validation. It refuses arming bootconfig or a ramdisk completion
beacon and removes the exact R7 vendor init trial-completion action. The unused
SELinux beacon path label remains; it performs no write. `qcom_wdt.a9_guard=0`
stays: it disables the A9 suspend test mode, while the ordinary watchdog remains
built in and registered with its normal start/stop and suspend/resume behavior.

**Coordinator r5 completed two clean matching builds:** reproducible=true,
gnu_build_id_equal=true, tuple_compatible=true, release_policy_pass=true and
103 modules. Its initial swap failed on the stale Android trial marker.
The packaging-only retry reuses that completed build/result.json and both
packages without changing or rebuilding them; it runs the corrected swap.py
with a fresh --out, then the offline ABL check. Record the original native
source revision and the updated packaging source revision separately. Publish
the updated host packaging sources alongside the unchanged corresponding-source
archive from the builds. Hardware qualification belongs to the coordinator.

## Inputs

- The actual `scripts/release/export.sh kernel` folder export containing this
  directory. A source checkout is deliberately rejected by build.py. The
  coordinator pins the origin commit and runs the existing public export gate.
- Linux stable commit `7b20d05fd38de8e0be168956f6fd241d750c7d69` (v7.2.10), from
  `https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git`. A local Git
  repository is a read-only object cache; no working-tree source or objects are
  copied from it. Git archive of that commit supplies the upstream source.
- The immutable nixpkgs revision and unpacked source hash in toolchain.nix. No
  channel/registry lookup or scan of arbitrary compiler paths is used. It selects
  cross GCC14/binutils and host tools. Actual compiler/linker versions, executable
  digests and the Nix closure are recorded before compilation. Coordinator r2
  resolved GCC 14.3.0 and binutils 2.46, then stopped at the config-delta gate.
- Committed `../rc1/r93.config` plus `release.config`, installed as
  a9_rc1g_defconfig. The release fragment explicitly disables ARM64_LSUI to
  retain R7 functional parity with the pinned binutils 2.46 assembler; the
  AS_HAS_LSUI/AS_VERSION/LD_VERSION probes remain reported toolchain changes.
  It also sets CONFIG_A9_BOOT_DEADLINE_DEFAULT_SECONDS=0. prepare.py adds that
  integer Kconfig option and applies release_policy.py's exact initializer
  transform to the fresh effective source. The historical recovered input is
  preserved. The effective source and transform are published in the source
  archive, so a direct rebuild has the same compiled disarmed default.
  Old effective configuration values are compared with the new Kconfig result. Toolchain
  capability/version changes are reported with their reason. Unexplained
  functional changes stop before compilation and need a source/config fix.
- Published baseline/native/module source recovery inputs in `../rc1/`, current
  R131 battery and USB sources, fingerprint sources and AF/torch camera sources.
  `prepare.py` records each consumed input digest. It supplies normal Kbuild
  wiring for the APSS deadline, Android QSEECom and formerly separate modules.
  No generated headers, old Module.symvers, .o or .ko are borrowed as build inputs.

## Build

Use a fresh output on the build filesystem, never an asset/backup share. In this
project, the coordinator uses an isolated directory under `/share/build` and
keeps the shared Android source/build lock untouched. Allow at least 40GiB.

Set EXPORT to the folder export, UPSTREAM to the Git object cache and WORK to a
new build directory, then:

```sh
export EXPORT UPSTREAM WORK
nix-shell --pure --keep EXPORT --keep UPSTREAM --keep WORK \
  "$EXPORT/scripts/mainline/kernel/rc1g/toolchain.nix" --run \
  'python3 "$EXPORT/scripts/mainline/kernel/rc1g/build.py" \
    --export-root "$EXPORT" --upstream "$UPSTREAM" --work-dir "$WORK" --jobs 12'
```

Each pass starts with a new source and O= tree. Native Image and configured
modules are built together with ordinary `make Image.gz modules`, followed by
the selected board DTB target and the published minimal board overlay. The old
config enables 785 module options; additional configured Kbuild outputs are not
shipped. Packaging selects exactly the same 103 filenames as RC1-A R7.

Fixed build user/host/version/time, source timestamps and compiler prefix maps
remove known path/time variation. Two independent passes compare the raw Image,
Image.gz, all 103 stripped modules, config, fresh Module.symvers, board DTB,
minimal recovery-DTBO and complete source archive. Differences remain explicit
in result.json; a successful build is not relabeled reproducible on failure.

Coordinator r3 finished with109/111 artifacts identical, including all103
modules, DTB and Module.symvers. Image/Image.gz differed: exactly40 raw Image
bytes in two20-byte GNU build-id descriptors. A read-only native ELF/Image
audit confirmed this; it is not full reproducibility. R4 retains the deadline0
policy and now applies both -ffile-prefix-map and -fdebug-prefix-map in BOTH
KCFLAGS and KAFLAGS. Each enclosing run attempt maps to '.', and its source
and object roots map to stable /usr/src/linux and /usr/src/linux-build names.
The latter maps take precedence. This also covers assembler DWARF comp_dir and
generated assembly paths that the old C-only maps missed.

Actual per-run flags are recorded outside the compared package; the source
archive contains the identical canonical mapping policy. The GNU build-id is
retained. Every run reads its native ELF note and all GNU notes in raw Image,
including embedded ELF notes whose IDs may differ from the main kernel's ID.
build-id.json records the complete vector and offsets. result.json requires
gnu_build_id_equal=true for the main kernel and the full Image note vector,
as well as identical full artifact hashes. No note masking, ID replacement or
build-id disabling is used. Native r4 verification remains coordinator work.

After each native Kbuild, build.py independently reproduces its objcopy Image
and checks that hash against the built Image. It resolves the unique initialized
uint32 symbol a9_release_trial_deadline in the native vmlinux symbol table,
requires allocated PROGBITS (not implicit BSS), and reads the corresponding raw
Image word at its address relative to _text. Either a nonzero value or a mismatch
fails packaging. release-policy.json binds the observed zero, offset, and native
Image/vmlinux hashes. The package consumer checks the word and proves Image.gz
expands to that same Image. Source/config assertions alone cannot pass this gate.

The source archive contains `linux/` (the complete effective source with normal
Kbuild rules), `public-export/` (all original published inputs and these build/
install scripts), and `build-inputs/` (resolved config, source digest manifests
and toolchain record). GNU tar relocation preserves relative symlink targets.
An archive recipient can build linux/ directly with the supplied resolved config
and toolchain.nix, without obtaining the historical private build tree.

## DT provenance and comparison

sm6115-a9-rc1g.dts is a source recovery of the already identity-free R7 DT, with
numeric phandles. Original upstream DT sources and notices remain in the complete
Linux source under arch/arm64/boot/dts/qcom; retain them in the source archive.
No MAC/BT/serial or calibrated VCOM property is in this recovered tree. The
worker's actual dtc1.7.2 compile preserves all **3,143 property byte strings and
all reservation entries**, including the R131 extcon link. Numeric-phandle and
inherited structural warnings are retained in logs, not treated as semantic
changes. The original binary DTB is not a build input. dt-reference.json pins
the property-byte comparison and source digest.

The existing docs/mainline/hlte556n-null-overlay.dts and mkdtbo.py regenerate the
exact selected 391-byte recovery-DTBO table, SHA256
cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0.
This has already passed an actual worker dtc/table build and is repeated as an
artifact of the clean recipe.

`rc1a-r7-module-imports.json` records all 103 original module hashes and 6,413
import CRCs. The clean modules must have the same103 names, match their new kernel's vermagic, and resolve their
own imports and dependencies against fresh outputs. R7 CRC/vermagic differences
remain reported per symbol/module and R7_ABI_compatible may be false. Release
acceptance requires the new kernel/module tuple's internal CRC/dependency and
vermagic checks, all103 selected modules, compiled-zero policy, and two matching
artifact inventories. R7 modules must never accompany the new Image. No old symbol
table is injected into the build to manufacture equality. New outputs, config
normalization and compiler differences still need inspection and phone testing.

## Offline variant step

swap.py consumes only the successful two-pass/new-tuple/release-policy result and the pinned R7 base
tuple. It never flashes, mounts a filesystem or accesses a device. It:

1. Repackages boot with the clean Image and compiled property-equivalent DTB;
   updates only the boot guard JSON's descriptive kernel hash. Other ramdisk
   payloads/record fields, non-trial arguments, second stage and selected DTBO
   persist. All trial deadline/selftest cmdline overrides are removed; remaining
   bootconfig/trial-beacon inputs fail. There is no explicit =0 disarm argument.
   Header sizes, recovery-DTBO offset and SHA1 image ID are recalculated.
2. Replaces all 103 vendor modules and the two kernel digest markers, preserving
   existing mode/ownership/SELinux labels/timestamps with the established
   refresh-integrated-vendor metadata helper. It verifies module loader
   dependency/alias/softdep metadata before retaining the flat loader tables.
3. Reads back every replacement and its metadata, runs fsck, zeroes free blocks
   so old module contents are not retained in unused allocation, and runs fsck
   again. Base input images are rehashed unchanged.

The outer coordinator script additionally runs the existing offline ABL check
with the selected minimal DTBO. This is host validation; it supplies no runtime
or hardware acceptance. Keep source archives and licence texts with the final
new binary tuple. Third-party NOTICE completeness remains RC1-E/R15 work.

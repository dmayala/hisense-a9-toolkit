# LOS24 RC1 corresponding source

This source recovery is **not yet a complete, verified corresponding-source
release for the retained R93/R131 binaries**. Keep binary distribution held until
the gaps below are resolved or replace those binaries with a clean-source build
and qualify that new tuple. Publishing the generic bring-up patch series alone
is insufficient.

The selected boot kernel is R93 `Image.gz`, SHA256
`c68cebc480916c8869ebd921d24688bd97ed6169db7a239c5a08d7323526010e`.
R90 replaced FP9929A in a 2,884-object native kernel; R93 replaced GENI in
that result. R131 retains the Image and changes a battery module and DT extcon
link. Kernel release `7.2.10-a9+` alone does not identify any of these builds.

## Recovered source inputs

`src` below denotes this repository root. The kernel export keeps the toolkit
layout so module build helpers retain their relative imports.

1. Start with upstream Linux **v7.2.10**, at the peeled commit recorded in
   `scripts/mainline/kernel/rc1/source-lineage.json`.
2. Apply `rc1/0001-v7.2.10-tracked-baseline.patch` with `git apply -p1`.
   This is the cumulative tracked baseline, not a request to apply every patch
   in patches/, patches-gpu/, patches-pending/ and candidates/ as well.
3. Overlay `rc1/native-overlay/` at the kernel root. These are the final
   recovered sparse native compilation inputs from the retained-object chain.
   Each file is hash-pinned in source-lineage.json. R93's GENI source and R90's
   FP9929A source are included. Unmodified upstream files come from step 1/2.
4. Use `rc1/r93.config`, GCC **14.3.0**, GNU binutils **2.44**, arm64,
   `CROSS_COMPILE=aarch64-unknown-linux-gnu-`, `LOCALVERSION=+`, no Nix
   compiler hardening. R93 retained the exact R90 configuration. The original
   Nix shell was channel-based rather than a fully pinned public lock; the
   compiler versions are recovered, a portable exact toolchain closure is not.
5. Display module source inputs: `rc1/module-inputs/a9_eink` and `msm` are
   the R90 build inputs; `bridge` has historical R93 panel/TC358767 source.
   **RC1-A ships the later R99 pair**, recovered in `bridge-r99` with exact
   source and installed-output digests; use those inputs for its two modules.
   `rc1/0074-*.patch` and `start-failure-r93.patch` document the R93 delta;
   do not reapply them to the already-patched snapshots.
6. External USB compatibility source/build helper is `scripts/mainline/usb/`.
   Battery source/build helper is `scripts/mainline/pmic/battery/` at R131;
   it includes the stock-derived generated `profile.h`, extraction script,
   Makefile, policy headers, and the extcon DT transform. The source delta from
   R130 is the independently authored R131 implementation, copied unchanged.
   Camera, frontlight, fingerprint, audio and other source modules are also
   included by the expanded kernel export.

`rc1/vendor-modules.json` enumerates **all 103** regular `.ko` files from the
R131 vendor manifest with installed digest and source location. Mainline module
paths refer to their upstream Kbuild directory/object; compound modules require
all files selected by that directory's Makefile. Firmware is separate and is not
GPL module source. `rc1/r93.Module.symvers` is an ABI reference, not a substitute
for source or a generated fresh build result.

## Unclosed proof and build requirements

The original native build used archive-member replacement and manual linking.
Some baseline symlinks now point into removed source roots. Source recovery
above preserves available modified inputs; it does not authenticate all 2,883
retained R93 members against a new source build. Wiring for the manually added
objects (QSEE, deadline and others), generated headers and the complete original
link/build contract must be recovered or replaced with normal Kbuild rules.
A pristine full Image/modules build with its source manifest must then pass;
module CRC equality alone does not prove that source rebuild.

The generic `scripts/mainline/kernel/build.sh` is the older bring-up recipe,
not that finished recipe. Its patch-directory glob must not be presented as the
exact RC patch order. The recovered overlays do not include provisioned DTS
inputs. RC-A must supply identity-free DTS inputs, including R131 extcon,
and RC-B must assemble/qualify the resulting new boot/vendor tuple.

## Distribution of source

When a GPL binary is distributed, provide its complete corresponding source,
configuration and build/install scripts alongside the release at the same
versioned location, retaining upstream COPYING/notices. Include the complete
upstream source or a durable accompanying source archive, rather than relying
only on a moving branch or this patch reference. Include source for every
shipped external GPL module. Do not describe this document as a completed
written offer or assert compliance while the build gaps above remain.

The existing TWRP export also carries a stock Hisense kernel binary. The owner's
accepted stock-blob redistribution exception does not establish that kernel's
GPL source availability. Obtain and publish the OEM corresponding source, or
resolve that distribution separately before a new binary release. R50's tree
export is source/configuration publication, not proof of OEM source closure.

## RC1-E measured supplement

See `scripts/mainline/kernel/rc1/RC1-E.md`, `rc1a-boot-metadata.json`,
`rc1a-modules-metadata.json` and `r93-original-members.json`. The latter records
all 2,884 original input member hashes, with one GENI replacement; it is a
recovery index, not corresponding source. Only three shipped modules carry
srcversion. All 103 vermagic strings agree, which establishes a shared release
marker and does not authenticate their source. R99 bridge/panel sources were
missing from the earlier export and are now retained.

The export now also keeps the upstream `LICENSES/` directory under rc1, compared
file-for-file against the recorded v7.2.10 Git commit, including SPDX exceptions.
Preserve original per-file copyright and licence choices. Do not label the final
module collection Apache-2.0 based on the inherited Cuttlefish NOTICE.

## RC1-G clean replacement path

`scripts/mainline/kernel/rc1g/README.md` documents a normal Kbuild replacement
for the retained-object R93 tuple, using the actual public folder export and
pinned upstream/toolchain inputs. It includes source materialization, committed
config seed, lossless identity-free DT source, all selected module inputs, two
clean builds, R7 import-CRC comparison, complete source archive and an offline
boot/vendor swap step. No original generated headers or native objects are
borrowed. The coordinator compiler run is pending; R14 remains unproved until
the actual source/build/ABI/repeatability results are recorded. A successful
new tuple replaces the historical binaries; it does not retroactively prove
those historical retained objects were rebuilt from the recovered source.

## R6 functional source audit

RC1-G r5 compiled reproducibly but failed its strict swap metadata check.
The complete recovery correction and all-module/Image coverage audit are in
`scripts/mainline/kernel/rc1g/R7-SOURCE-AUDIT.md`. Six missing families cover
17 files, including the full Venus encoder path, USB QSCRATCH, ADSP manual
start, DRM fence teardown, fscrypt zeroout and the later audio pair. R6 adds
a source-level alias preflight before both clean builds and mandatory native
loader/parameter and Image driver coverage in each pass. Historical source
candidates and exceptional retained-source records remain labeled; only a
successful new source build establishes the replacement tuple's provenance.

Release r7 additionally restores the shipped VCODEC0 HW_CTRL_TRIGGER flag
after r6 hardware encoding timed out. See rc1g/R7-VIDEO-POWER.md for measured
old/new native flag words, matching Venus defaults/code paths, and the required
new vmlinux/Image check. Static driver/alias coverage did not establish runtime
parity; hardware qualification remains required after the corrected rebuild.

The systematic RC1-G initialized-data audit additionally recovers two Atmel
touch recovery patches and eight CAMSS resource-name pointers. See
rc1g/R7-DATA-AUDIT.md for exhaustive comparison scope, classifications and
mandatory replacement native data checks. Release r7 must be superseded.

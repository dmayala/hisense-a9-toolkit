# RC1-E: measured GPL inventory and remaining export additions

This is a source-recovery audit, not a claim of a reproducible binary release.
The RC1-A selection is boot SHA256
56c0bd8466dbc2ab93d70347c4e1d7b7120216b327a1aa26df990e4c9cc9783f,
vendor SHA256
527e4acac53e8ecc3a8127efb1bb159205db93d4d913398274195775423e9930.
Newer RC-A images require their own comparison; identical module names alone
do not establish identical installed bytes.

## Every GPL binary

`rc1a-boot-metadata.json` identifies the R93 Image.gz and raw Image. Its boot
ramdisk has 31 members and no .ko; the second stage is empty.
`rc1a-modules-metadata.json` lists all 103 vendor .ko files with installed SHA256,
size, measured name/licence/vermagic/version/srcversion/dependencies and source
recovery candidate. All hashes equal the earlier R131 inventory. Each entry is
explicitly a gap until exact build closure is established. No firmware binary
has been classified as a GPL module merely because it is shipped beside one.

All vermagic values are `7.2.10-a9+ SMP preempt mod_unload modversions aarch64`.
Only bluetooth (26D6B3AE5DB05CEF93DC291), hci_uart
(C2E5F4156982F8250246EFA), and pmi632-battery (89D7DF2C73D5E474716F942)
have srcversion. The coordinator fresh-image audit measured Build IDs for all 103 modules and
verified every installed digest and modinfo field. Recorded IDs are retained
in rc1a-modules-metadata.json without treating matching IDs,
release markers or modversion CRCs as source proofs.

R99 final bridge/panel sources are in `module-inputs/bridge-r99`. Their original
source was an uncommitted addendum; `source-build.json` binds recovered source
hashes to the historical successful-build output hashes that equal RC1-A.
Do not use older `module-inputs/bridge` for the shipped pair. The original
panel staging rewrites one FP9929A include; compiled-inputs/ preserves both
actual C files, Makefile and the published header. The original recipe then
strips modules with --strip-debug; source-build.json records that step and both
unstripped/installed digest sets.
All recorded R131 battery source hashes match the recovered toolkit sources;
the per-module entry includes that original source commit and digest map.
The battery helper still borrows generated kernel inputs and searches unpinned
Nix store toolchain paths; its historical success is not a public clean build.

## Exact additions still required

1. **Native kernel build contract:** supply the effective source, headers and
   compiler commands for the 2,883 retained native members plus the replacement
   GENI member. `r93-original-members.json` enumerates every original input
   by historical root alias/object suffix and digest. R93 replaced
   drivers/i2c/busses/i2c-qcom-geni.o; do not present an old member digest as
   the replacement result. Existing sparse overlay/source-lineage.json and
   r93.config are recovery inputs, not proof all selected members came from them.
2. **Kbuild wiring:** publish the complete Kconfig/Makefile and link ordering for
   native additions, including QSEE/SCM, boot deadline, fscrypt/dm-default-key
   and A9 driver additions. Replace the archive-member/manual-link build with
   normal Kbuild, or publish its complete executable link/build scripts.
3. **Generated inputs:** give recipes for include/generated,
   arch/arm64/include/generated, compiler configuration, scripts/mod/modpost,
   scripts/module-common.lds, export symbol inputs and generated version/header
   data actually used. r93.Module.symvers is an ABI reference; supply fresh
   generation and verification, not that file in place of the source contract.
4. **External modules:** for every entry in rc1a-modules-metadata.json, pin all
   selected translation units, headers, Kbuild files and original build settings,
   including the historically separate camera/audio/USB/frontlight/fingerprint
   and R90 E Ink/MSM builds. Candidate directories in that file are not verified
   source-to-binary assignments. R99 source recovery closes two missing inputs
   but still needs its generated-header/kernel/toolchain closure. R131 battery
   retains exact recorded source inputs; it has the same generated-input gap.
5. **Compiler closure and deterministic settings:** publish immutable source/
   package references and hashes for GCC14.3.0, binutils2.44 and build tools,
   including patches, cross target, hardening flags and compiler wrappers. Pin
   build timestamp/user/host, source/build path treatment, LOCALVERSION and
   generated version settings. A channel-based shell or version banner is not
   an exact toolchain. No private build-user identity is needed in public docs.
6. **Identity-free DT:** publish DTS/DTSI and generation scripts for the actual
   RC-A DT and minimal DTBO, retaining the R131 extcon link and supported owner
   calibration/provisioning interface. Do not export a provisioned binary DT.
7. **Source artifact:** accompany the release with complete pinned upstream
   source plus all modifications, configuration, build/install scripts, module
   sources and these licence texts. Verify a fresh Image/modules/DT build and
   record exact output digests; if outputs change, RC-B/RC-A must package and
   qualify the resulting new tuple. Do not silently relabel it the old R93 build.

`LICENSES/` contains all 23 upstream v7.2.10 licence/exception texts, each
checked against the upstream Git object; `license-texts.json` pins them. These
texts supplement existing COPYING and per-file notices. They grant no rights
to OEM firmware, waveform/calibration data or unrelated userspace assets.

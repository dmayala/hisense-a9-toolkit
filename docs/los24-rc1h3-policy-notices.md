# RC1-H3 policy and H/H2 review corrections

Historical H3 acceptance report. The subsequent coordinator public-linux-firmware decision supersedes the three non-stock owner rows: see `docs/los24-rc1k-public-linux-firmware.md`. Current selection is 659 owner inputs, with 74 H3 stock delta rows and three public firmware rows.

Toshiro worker handoff, 2026-11-13. H2 bbae5a544736cd2ae29c2be01e79475b0e50d21a stays frozen. New isolated toolkit/device worktrees: `/home/user/A9/local/rc1/toshiro/h3/{A9,device}`, branches `rc1-integ-h3`. No r4 checkout/controller changes, device access, native image/compiler/container runs, escalation or pushes. Coordinator owns r4, RC1-G r2, native exports and cleanup. Kenpachi eccfbb21 is an ancestor of the toolkit head; the scoped bridge author-email fix is retained.

## Distribution policy for the 618 original H2 gaps

Machine policy: `scripts/los24/release/notices/distribution-policy.json`, input identity pinned to `rc1h2-host-final-preview/public-gaps.json`. Exactly one bucket for every row:

| Bucket | Rows | Action/status |
| --- | ---: | --- |
| GPL via RC1-G | 121 | 112 vendor module/module-list objects + 9 boot objects; `covered-pending-RC1-G` |
| LOS24 compliance | 259 | Bind producing module and native licence graph; `covered-pending-LOS24-compliance` |
| Owner-supplied | 77 | Extend D/F extraction; exclude paths and installed/source hashes from public payload |
| Project Apache-2.0 | 140 | Inline SPDX where syntax permits, installed SPDX manifest/NOTICE for every covered project file |
| Unclassified standalone upstream | 21 | Explicit coordinator policy/source decision required; listed below |

The full Linux COPYING text plus GPL/LGPL/BSD/Apache and syscall/other exception texts are preserved in the supplement (111 full licence texts total). The RC1-G dependency does not relicense Apache init, e2fsck, public test keys or other ramdisk terms. RC1-G must supply the clean published-source rebuild and final tuple validation before the pending status can be promoted. Its running `/share/build/los24-rc1g-kenpachi-r2` tree was read only.

Existing exact Cuttlefish/source receipts remain valid; broad filename rules do not invalidate those receipts. The own-helper/compat source map retains 26 source mappings (8 with verified source/build records, 16 recipe mappings with exact build revision pending, 2 upstream prebuilt mappings pending native compliance). Project licence authority comes from the H3 assignment; this does not invent clean-build receipts. SPDX sidecar: `/vendor/etc/NOTICE.project-spdx.json`; prior upstream texts and attribution remain intact. Inline changes are comments only; Wi-Fi checksums/session manifest are recomputed together. strace is removed; iw, the native EXITKILL lifetime owner and functional hardware/error handling remain.

## LOS24 producing-module compliance

`collect_compliance.py` reads generated Soong `Android-lineage_a9_gsi.mk` module/output/metadata associations and the actual text-protobuf `meta_lic` files. It preserves native licence kinds, conditions, text paths and dependencies; native `textnotice` and `listshare` remain authoritative for graph propagation. It never infers provenance from a matching filename alone.

Read-only daily preview: `/home/user/A9-build/los24-rc1/toshiro/rc1h3-compliance-preview-r5/`. 1,038 metadata records, 227/259 module bindings, 5 exact producer-byte matches, 254 pending module-build/materialization paths, zero preview errors. `materialization-plan.json` records every selected module, output and metadata path. Retained CF/older binaries that differ from LOS outputs are not falsely called LOS-built. Replacing them requires the corresponding module outputs/packaging transforms and ABI/linker/runtime revalidation. Native r4 `system-build.json` was absent at the last check; its build was not interrupted.

Final collection requires completed r4 user output, an extracted final vendor candidate and native textnotice/listshare. Missing producer bytes, metadata, tools, native output or changed hashes fail closed. The final receipt importer refuses PREVIEW, mismatched policy, pending rows, errors or changed native outputs. A successful import changes source/recipe identity: commit and stage a fresh recipe, then rerender/revalidate.

COORDINATOR-RUN: python3 /home/user/A9-build/los24-rc1/toshiro/rc1h3/collect_compliance.py --mode preview --native --build-out /share/build/los24/out --out /home/user/A9-build/los24-rc1/toshiro/rc1h3-daily-native-compliance

COORDINATOR-RUN: python3 /home/user/A9-build/los24-rc1/toshiro/rc1h3/collect_compliance.py --mode final --native --build-out /share/build/los24/out-rc1-user --system-build /share/build/los24-rc1/toshiro/system-build.json --shipping-vendor /share/build/los24-rc1/toshiro/rc1h3/validation/vendor-tree --out /home/user/A9-build/los24-rc1/toshiro/rc1h3-r4-compliance

Run the latter after selecting/building the planned module outputs in the candidate; it deliberately fails while retained bytes differ. Build missing textnotice/listshare with the existing coordinator-owned build environment/lock after r4, not concurrently in its out directory. These commands neither build nor mutate the AOSP output.

## Owner-only delta for Kenpachi RC1-D / Byakuya RC1-F

`notices/owner-delta-h3.json` and device `proprietary/rc1h3-owner-inputs.json` contain the exact 77 paths, hashes, former categories and explicit source candidates. D `proprietary-files.txt` now selects 662 inputs (660 installed paths); the new rows are EXTRACT_ONLY. The delta is 71 remaining sensor configuration/protocol files, OEM gpfspath and imsrtp policy, three firmware paths and the OEM camera device library. Stock data is not assigned a public licence.

D's extractor now uses these source candidates. F's offline unpacker makes its already-captured stock SYSTEM/product/system_ext available through `--extra-source`; phone backup/partition behavior is unchanged. Availability is not installed-transform proof: 76/77 delta paths have stock/golden source candidates and 74 match installed bytes exactly. The two a630 SQE aliases (`vendor/firmware/a9gpu/qcom/a630_sqe.fw`, `vendor/firmware/qcom/a630_sqe.fw`) need the matching source version/transform. `vendor/firmware/ath10k/WCN3990/hw1.0/hisense/hlte556n/firmware-5.bin` still requires owner-side generation or a declared source; it is not present in the audited stock/golden sources. These three are explicit extraction follow-ups for D/F, not public bytes to retain.

Empty-file policy: SHA256(empty) never creates a content-hash owner match. An unrelated zero-length file has no payload to redistribute and needs no NOTICE. A designated owner path is still excluded even if empty; aliases of nonempty raw/transformed/generated owner inputs still fail by hash. Regression tests cover both empty cases.

## Explicit exceptions (all 21)

These standalone upstream components fit none of the four instructed buckets without an additional policy/source decision. They remain unresolved and block notices=PASS; no guessed attribution or stock classification was introduced.

- `/vendor/bin/diag-router`
- `/vendor/bin/qrtr-lookup`
- `/vendor/bin/rmtfs`
- `/vendor/bin/tqftpserv`
- `/vendor/etc/a9-wifi/session/tools/iw`
- `/vendor/firmware/regulatory.db`
- `/vendor/firmware/regulatory.db.p7s`
- `/vendor/lib64/a9-camera/libcamera.so`
- `/vendor/lib64/egl/libEGL_mesa.so`
- `/vendor/lib64/egl/libGLESv1_CM_mesa.so`
- `/vendor/lib64/egl/libGLESv2_mesa.so`
- `/vendor/lib64/hw/camera.default.so`
- `/vendor/lib64/hw/vulkan.adreno.so`
- `/vendor/lib64/libcamera/ipa/ipa_soft_simple.so`
- `/vendor/lib64/libgallium_dri.so`
- `/vendor/libexec/libcamera/soft_ipa_proxy`
- `/vendor/share/libcamera/ipa/simple/hi556.yaml`
- `/vendor/share/libcamera/ipa/simple/hi846.yaml`
- `/vendor/share/libcamera/ipa/simple/imx576_a6l.yaml`
- `/vendor/share/libcamera/ipa/simple/s5k3t1.yaml`
- `/vendor/share/libcamera/ipa/simple/uncalibrated.yaml`


IW source collection has not been run by this worker; no source archive was present at the last check. The pinned iw/libnl/musl/toolchain collection recipe and strict import path from H2 remain available. Exact requested command:

COORDINATOR-RUN: python3 /home/user/A9/local/rc1/toshiro/h2/A9/scripts/los24/release/collect_iw_notices.py --out /home/user/A9-build/los24-rc1/toshiro/rc1h2-iw-notices

After collection, import with the H3 `import_iw_notices.py`, commit/stage a fresh source, then rerender. This command collects source/licence material; it does not replace the proven runtime iw binary.

## Seven independent review findings

Full review: `/home/user/A9/local/rc1/byakuya/A9-rc1i/runs/los24/rc1-review-byakuya.md`. Review fixtures: `/home/user/A9-build/los24-rc1/byakuya/rc1-review/`. All regression identifiers/owner bytes are synthetic.

| Finding | Correction and positive control |
| --- | --- |
| 1. Private ext4 slack / ZIP trailing bytes | Public vendor is constructed by `public_filesystem.py` into a new zeroed ext4 from allowed logical files; mke2fs data population reads no private image blocks. Only whitelisted inode metadata/SELinux labels are restored; fresh extraction inventory and metadata must match. No copied journal, inode table, file-tail slack or source padding. ZIP/APK signing/ZIP64 layouts are fully accounted; trailing data, unknown gaps, encrypted or unsupported encodings fail. TAR trailing data fails. Reviewer raw owner marker fails; clean ZIP passes; same ZIP with appended marker refuses. Real 16 MiB allocated-tail-slack marker test runs the actual fresh builder in `native_review_controls.py`; pending coordinator execution. |
| 2. Nested/final-distribution identifiers | Selected REL2 literal/raw-MAC forms and silent positive controls apply to raw and decoded boot/CPIO/gzip/xz/bzip2/ZIP/APK/APEX/ext4/EROFS/TAR objects, filenames/link targets and container metadata, then the exact final public ZIP after metadata generation. Nonempty deny selection is mandatory. Matching values/filenames are withheld from reports. The review's compressed synthetic identifier fails, as do name/link and final generated-metadata ZIP controls. Final full-tuple privacy retains its raw scan and adds decoded scanning; owner-only hashes are enabled only for the public boundary. |
| 3. Wrong secure-property sources | `artifact_security.py` follows the selected init's property loading order: relocated ramdisk resource, mandatory SYSTEM, canonical system_ext, optional dlkm, vendor defaults/build, ODM, canonical product after vendor, debug ramdisk. Implements legacy SDK fallback thresholds, imports/filters and runtime expansion; missing required sources, unsupported expansion and new-version missing canonical paths fail. Symlinks resolve within the image namespace. Selected init source semantics are hash-pinned. The review's insecure canonical product overrides fail; valid canonical input passes; filtered imports, legacy/new fallback and missing required source controls are covered. No absent source is silently treated as secure. |
| 4. Vendor-only baked-key check | Final SYSTEM-as-root/vendor/ramdisk/decoded APEX inspection rejects supported baked adb_keys/temporary key locations, links, and init/helper key-store references/copy/bind destinations, including renamed sources targeting a trusted path. Review SYSTEM-root placeholder fails; symlink, ramdisk and init-copy controls also fail. |
| 5. DT trial/enforcing overrides | One shared argument validator inspects primary/extra header, DT chosen bootargs and supported ramdisk bootconfig; unknown v2 bootconfig trailers fail. Both final_check and debug inventory reject conflicts, nonzero trial/deadman/beacon, permissive settings and slot pins across all sources. Required primary zero neutralizers and enforcing=1 remain mandatory in final_check. The review's secure-header/insecure-DT FDT fails both paths; the all-neutral control passes. |
| 6. Private acquisition paths in public JSON | `owner-restore.json` uses a portable whitelist schema and omits input_paths/assembly_input_paths entirely; restore never needed them. Public NOTICE/provenance JSON replaces host acquisition locations with opaque content references, without rewriting copyright/licence texts. Private assembly receipts stay outside the public directory. The review's synthetic path is absent from the public schema; final metadata/archive identifier tests close the remaining selected-form boundary. |
| 7. Vacuous required inventories | Require the exact nonempty 15-member Wi-Fi session/4-member tool checksum sets; missing/extra/duplicate/hash differences fail. Require nonempty installed APEX sets for SYSTEM/vendor, match SYSTEM roles/hashes to native target-files, then require every installed container's decoded/signed payload and NOTICE count. Empty extracted filesystem/public directory/ZIP/TAR inventory fails. The review's empty Wi-Fi files/SHA list, empty APEX helper, empty scan and omitted decoded set all refuse. |

The init replay conservatively rejects unsafe resulting definitions and unresolved active imports/expansions; it does not claim to emulate all later init service behavior. Final native signature, strict neverallow policy compilation, zero-permissive-domain analysis, ABL and linker checks remain required. No insecure native tuple is accepted because a preview or source test passes.

## Evidence and coordinator continuation

Host release tests: 42 passed (synthetic controls, source metadata/selection policies and existing release checks). Preview evidence: `/home/user/A9-build/los24-rc1/toshiro/rc1h3-host-review-final-preview/`. The current host preview inspects only the retained r7 snapshot plus pure transforms, not final images: debug PASS, 65 services, 88 actions, 19 helper-loop files, 111 licence texts; 21 unresolved exceptions and 380 pending dependencies (121 G + 259 LOS). All image/native/publication results remain pending.

COORDINATOR-RUN: python3 /home/user/A9-build/los24-rc1/toshiro/rc1h3/native_review_controls.py --out /home/user/A9-build/los24-rc1/toshiro/rc1h3-native-review-controls

COORDINATOR-RUN: python3 /home/user/A9-build/los24-rc1/toshiro/rc1h3/coordinator-exports.py --out /home/user/A9-build/public-release/dry-rc1h3

The original `/home/user/A9-build/los24-rc1/toshiro/rc1h/coordinator-exports.out` is retained and was read: toolkit/kernel FAIL email=6; device/TWRP/patcher PASS. That old log predates eccfbb21. The H3 source includes its exact scoped fix; do not claim the new native exports PASS before the command above completes. No worker native job/lock/mount remains.

Frozen bundle `rc1h3/integration-inputs.json` and `SCRIPT-SHA256SUMS` pin the committed toolkit/device source and all staged files. Its coordinator-release.py uses completed r4 SYSTEM/target-files/otatools with the accepted R7 boot/vendor recipe in fresh output `/share/build/los24-rc1/toshiro/rc1h3`; no root adbd, baked key, Magisk/deadman/beacon, permissive domains or GApps; test keys retained. `all` stops at public base preparation and cannot bypass pending notices. Complete owner-local OTA/installer needs explicit owner-local mode. Actual remaining-super evidence is supplied by coordinator for the check phase. Resolve dependencies/exceptions, commit/restage a fresh recipe, rerender and perform final native qualification before public packaging.

TOSHIRO DONE

# NOTICE: contents of the A9 owner kit

This kit contains **no Hisense- or Qualcomm-authored stock file**. Eight small configuration files (four media/audio XML, two Wi-Fi permission XML, one volume table, one audio route XML) happen to equal files of the stock vendor image; each is an AOSP file recorded in the producer receipts with its upstream origin. The only Qualcomm-authored files are the public linux-firmware blobs listed below, shipped with their `LICENSE.qcom`. Stock-derived
bytes are produced only on your computer, from your own phone and your own stock package, and the
result (vendor.img, the ZIP) must not be redistributed. `make-kit.py` refuses to publish a kit in which
any non-empty file has the sha256 of a pinned owner (stock-derived) reference or stock package member
(`stock-pins.json`, the 661 owner references in `producer-catalog.json`); that check passed for this kit.
`KIT-CONTENTS.tsv` lists every shipped file with its sha256.

Reviewed 2026-12-01 against the producer receipts (`receipts/`). The licence column names the basis; full
texts are in the corresponding source trees listed under "Source".

| Part | Files | What it is | Licence basis |
|---|---|---|---|
| `bundles/los-inputs-*` | 400 | Vendor-partition binaries built from the pinned LineageOS/AOSP tree (HAL services, AIDL/NDK stubs, libbase/libcutils, libxml2, tinyalsa, aconfig, audio/health/boot HALs, hostapd, VNDK 33 stubs) | Apache-2.0; per-module BSD, MIT, ISC as recorded in the AOSP `NOTICE` (bundle `final-notice`) |
| `bundles/foss`, `foss-inputs-0` | 22 | libcamera (+ soft IPA), Mesa EGL/GLES/Vulkan/gallium, iw, wireless-regdb, rmtfs, tqftpserv, qrtr-lookup, diag-router | libcamera LGPL-2.1+ (dynamic library, source offered), Mesa MIT, iw ISC, regdb ISC, rmtfs/tqftpserv/qrtr/diag-router BSD-3-Clause |
| `bundles/project-inputs-*` | 33 | This project's own native helpers (audio route, E Ink compat, time, Wi-Fi sandbox/lifetime, GNSS, sensors, HAL shims, two RROs) | Apache-2.0 (MIT for `a9-owner-inputs.sh`) |
| `bundles/integration`, `qualified-source-copies`, `final-notice` | 163 | Vendor init scripts, SELinux policy, property files, AOSP XML configs, the AOSP vendor NOTICE | Apache-2.0 / AOSP licences |
| `bundles/kernel`, `kernel/` | 115 + 103 .ko | Release kernel modules (`*.ko`), `Image.gz` (digest input only), module metadata | **GPL-2.0-only**. Corresponding source: the `hisense-a9-kernel` repository at the commit recorded in `kernel/build-result.json` |
| `bundles/firmware` | 3 | linux-firmware 20250917: `a630_sqe.fw` (Qualcomm GPU), ath10k WCN3990 `firmware-5.bin` | Redistributable under the Qualcomm licence `LICENSE.qcom` of linux-firmware 20250917 (sha256 `be904cd2...`, shipped next to the firmware in `bundles/firmware/vendor/firmware/qcom/` and `a9gpu/qcom/`; `a630_sqe.fw` sha256 `1c21b527...` verified against the upstream 20250917 release); this is public linux-firmware content, not the stock Hisense copy |
| `wifi-bin/` | 2 | tqftpserv and the Wi-Fi sandbox, rebuilt from source with this project's patches | BSD-3-Clause / Apache-2.0 |
| `toolkit/`, `device/` | see KIT-CONTENTS.tsv | The scripts this pipeline runs, and the device tree's extractor and two inventories (file names and hashes of the stock vendor, no content) | Apache-2.0 |
| `stock-pins.json` | 1 | Names and sha256 of stock package members. Hashes only | n/a |

## Source
- Build manifests and receipts pin every input; source for the LineageOS/AOSP parts is the public
  LineageOS/AOSP trees at the revisions in the release's `source-manifest.xml`.
- Kernel and modules: `hisense-a9-kernel` (GPL-2.0).
- Everything else: `hisense-a9-toolkit` (Apache-2.0).

## Known gaps in this review (stated, not hidden)
- The retained-userspace attribution (`notice_policy.py` rule R15) is still reported INCOMPLETE in the
  RC1 notice work; this kit ships the AOSP vendor NOTICE and the per-bundle receipts, not a new legal
  opinion. A maintainer must sign off before publication.
- One pinned file (a SELinux CIL comment, two copies) mentions a build-machine worktree directory name (see
  `KNOWN-ISSUES.txt`). It cannot change without changing the vendor image; it holds no user name or credential.
- The kernel `Image.gz` is shipped as a digest input only; it is the same kernel that is inside `boot.img`.

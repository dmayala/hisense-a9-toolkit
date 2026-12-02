# RC2 packaging: owner kit, descriptor, signing, compression, assets

**Status: 2026-12-01, host-only (r227). Nothing pushed or published.** M = measured here, D = decision recorded here.

## 1. What is published (GitHub Release on `dmayala/hisense-a9-toolkit`, decision D2 of 2026-11-29)

| Asset | What | Notes |
|---|---|---|
| `recovery.img` | public TWRP, CI run 46292004361 | see section 6 for the helper caveat |
| `boot.img` | RC2 public boot (vb4) | plain cmdline, Magisk-patchable |
| `dtbo.img` | 512-byte minimal DTBO | zero padded recovery DTBO (abl-check PASS with this boot) |
| `system.img.xz` | RC2 user system, `xz -9` | see section 5 |
| `a9-owner-lp` | static AArch64 helper | used by TWRP-side scripts and the ZIP |
| `release.json` | release descriptor | section 3 |
| `a9-owner-kit-RC2.tar.xz` | relocatable owner kit | section 2 |
| `SHA256SUMS` | hashes of all of the above | section 4 |

`vendor.img` and the install ZIP are never published: they contain firmware derived from the owner's phone.

## 2. Owner kit (blocker 2 of r225)

`scripts/los24/owner-install/make-kit.py` (maintainer tool) turns the qualified base plan into a relocatable kit; `scripts/los24/owner-install/kit/` holds the kit's own files. An owner runs one script on Linux:

```sh
./a9-owner-build.sh --backup A9-Owner/backup --stock-package stock/ --release rc2-assets/ --out out/
```

Backup directory in; `vendor.img` and `rc2-owner.zip` (plus `A9-Tools/`) out. It checks kit integrity (`KIT-FILES.sha256`), the release assets against `SHA256SUMS` and `release.json`, the backup against its own `SHA256SUMS`, runs `assemble-owner-vendor.py --kit` (golden_owner, rebind, rc2-vb prepare, ext4 assembly), compares the vendor hash with `release.json`, then `package.py`.

Relocation (M):
- Every bundle root and receipt in the base plan was an absolute maintainer path (25 bundles under `/share/build`, `~/A9-build`, `~/A9-wt`). The kit copies only the files each receipt lists (288 MB, hash-checked on copy) into `bundles/<name>/`, writes the receipts to `receipts/`, and the manifest uses a `@KIT@/...` token resolved at run time (`resolve_kit`).
- Receipts embedded maintainer paths in provenance strings. They are rewritten with the prefixes redacted; the new receipt hashes are written into the manifest (bindings and every producer row), so `assemble.bundle_records` still verifies every producer against its receipt. Vendor bytes do not depend on receipt hashes (an owner receipt always differs; measured identical vendor, r225).
- `prepare.py` no longer has absolute paths: the two Wi-Fi binaries come from `--wifi-bin-dir` (kit `wifi-bin/`, hash-pinned); the kernel modules and `Image.gz` from the kit; `assemble.py`'s default scratch is `~/.cache/a9-owner-work`; `runtime.py` takes `patchelf` from `PATH` (golden_owner overrides it); two default paths in `a9ct-extract.py` and in the device extractor copy are neutralized.
- The toolkit subset is not guessed: the file set is what `strace -f -e openat` saw during a complete run (r227), 41 files plus `rc2-vb/integration/`.
- Dependencies are declared in `kit/DEPENDENCIES.md`, `requirements.txt` (`pyelftools==0.32`, `unicorn==2.1.4`) and `tools.lock.json`: e2fsprogs **1.47.4** and patchelf **0.15.2** (both built from pinned, hash-checked sources by `build-tools.sh`), mtools 4.0.48, android-tools (`lpunpack`, `lpmake`), Python 3.14.8 measured, any `cc`. `E2FSPROGS_FAKE_TIME=1796107560` is pinned in code; `SOURCE_DATE_EPOCH` is removed (r225: e2fsprogs stamped the clock, 5 blocks differed).
- The stock package members `NON-HLOS.bin`, `NON-HLOS_001360E1.bin`, `BTFM.bin`, `super_2.img` are not in the kit (`stock-pins.json` holds their hashes and member hashes). They came from `kenpachi/boot8-r5-rro` (the unmerged RC1-M branch, a separate clone under `local/rc1/kenpachi/A9`), merged into this branch as `3c2756a1` (golden_owner with `--package-inputs`, `owner_package.py`, `modern_cas.py`). The merge conflicted in two files only (sepolicy `property_contexts`: both sides kept; `scoped-allowlist.json`: three-way union).

### License / NOTICE review (kit/NOTICE.md)
The kit contains no stock firmware. Automated: `make-kit.py` fails when any non-empty shipped file has the sha256 of an owner (stock) reference or stock package member; it passed (849 files). Reviewed by bundle: LOS/AOSP-built vendor binaries (Apache-2.0 and per-module BSD/MIT/ISC), libcamera (LGPL-2.1+), Mesa (MIT), iw/regdb (ISC), rmtfs/tqftpserv/qrtr/diag-router (BSD-3), kernel modules (GPL-2.0-only; source `hisense-a9-kernel`), linux-firmware 20250917 (`a630_sqe.fw`, ath10k WCN3990; public linux-firmware, Qualcomm licence retained) and this project's own helpers (Apache-2.0).
Open items for a human: (a) the retained-userspace attribution (`notice_policy.py` R15) is still reported INCOMPLETE; (b) vb5 (2026-12-01) rebuilt `a9-eink-compat` and `liba9audioroute.so` without the build path (code and data sections identical, only debug path strings differ); the one remaining mention is a worktree directory name inside a SELinux CIL comment (`KNOWN-ISSUES.txt`, no user name, pinned by the policy hash); (c) the licence column is a maintainer review, not legal advice.

End-to-end test (M, r227): `a9-owner-build.sh` run from the unpacked kit on a synthetic `owner.sh` backup layout made from our own golden dump, the real stock package files, and the staged release assets (xz decompressed by the script): vendor.img equals `release.json` (r227 measured vb4 `c791c643…`; since vb5 the value is `67828a70…`, see r228), `owner missing=0`, ZIP built (3,232,890,716 B, 16 members, `data_id` and `release_id` `RC2` from `release.json`). `strace -f -e openat,execve` of the whole run shows no read outside the kit, the backup, the stock package, the release folder and scratch (only the user's `git` configuration through `nix-shell`). One failure was found and kept as a feature: with patchelf 0.19.2 on `PATH`, 8 owner files did not match their pins and the run stopped (`owner reconstruction incomplete`), so the patchelf pin is enforced. Host tests: `test_owner_install.py` 6 pass, `test_update_policy.py` 8 pass, `test_golden_owner.py`/`test_modern_cas.py` 3+3 pass. The ZIP was built with `--skip-selftest` (no qemu on the host); the helper's self-test ran at its build (r225).

## 3. Release descriptor and `data_id` (blocker 4 of r225)

`scripts/los24/release/rc2_descriptor.py describe` measures, with `debugfs` read-only on the final images, SDK 37, `sdk_full` 37.0, security patch 2026-10-01, vendor security patch 2022-04-05 and the platform signer (the `seinfo=platform` signer in `plat_mac_permissions.xml`, `c8a2e9bc…`, the same value the dry run used), hashes the four images, and computes `data_id` as the sha256 of a canonical JSON of: platform signer, all `plat_mac_permissions` signers (6), every APEX `apex_pubkey` (38 unique), the Keymaster patch level (vendor patch) and the wrapped-FBE protocol string `a9-hw-wrapped-v1`, plus `data_epoch` `los24-v1`. It validates through `update_policy.validate` (so `package.py` accepts it unchanged). A fresh install never compares it; the update policy refuses an update when it differs. `release_id` `RC2`, sequence 2, `rollback_qualified_from` empty (fresh install only). The descriptor pins `vendor.img` too: since the vendor is bit-identical for every owner with the same stock package and tools, `a9-owner-build.sh` refuses a different hash unless `--allow-vendor-mismatch`, which rewrites the descriptor locally.

## 4. Signing decision (blocker 4 of r225, D2)

Decision D: **test keys stay; integrity comes from hashes plus a signature over the hash file**, minimal sound option. Measured what the ZIP flow verifies: TWRP's signature verification is off for the owner-built ZIP; `install.sh` checks each image's sha256 against `images.tsv`/`steady-images.tsv` inside the same ZIP (corruption, not authenticity) and reads each partition back after writing. The ZIP is built on the owner's own computer from the owner's own files, so it needs no publisher signature. What can be forged is the **download**, so:
1. `SHA256SUMS` lists every published asset and is repeated in the release notes (two channels).
2. `release.json` pins sha256 and size of all four images including `vendor.img`; the kit refuses assets that disagree with it and a vendor that disagrees with it.
3. Optional `SHA256SUMS.sig`, a detached `ssh-keygen -Y sign -n a9-release` signature with a maintainer SSH key, public key in the README; `kit/verify-release.sh RELEASE_DIR ALLOWED_SIGNERS` checks both (tested with a throwaway key: good signature passes, a modified `SHA256SUMS` fails). **The key is a user decision**: no signature is made until one is named (the `a9-release` password-manager item is unused by the 2026-11-13 decision). Until then the README says the second copy in the notes is the only cross-check.

## 5. Compression of the system image (item 5)

`system.img` is 2,369,118,208 B (raw ext4 with AVB footer); GitHub allows 2 GiB per asset. `xz -9 -T8`: **855,371,412 B** (0.361 of the used part; 5 min 10 s wall, 7.9 GB RSS on the maintainer's 8 threads, sha256 of the decompressed stream equals the image, `4bcac1e8…`). Decompression: `xz -dc -T1` **29 s, 68 MB RAM** (default threaded decompression on this build used 3 GB, 14 s). Chosen over zstd because xz is on every Linux install and `xz -d` needs 65 MB; the owner decompresses on the computer (TWRP never sees a compressed image, because the install ZIP is stored uncompressed, 3.2 GB, built locally).

## 6. Helper and TWRP (item 4)

`recovery.img` is the public CI TWRP from run 46682032114 (device repo commit `c780683`), SHA-256 `16001f47…` (`16001f4787dee152c15db5429647638e330f3c9f8ccd88a61c4eecad484dd6be`). It contains the fixed `a9-owner-lp` (accepts 3 metadata slots, `table` fixed, absent product/system_ext = size 0), was flashed to both recovery slots and booted in r231, and is the recovery used for both passing installs. The standalone `a9-owner-lp` asset (cross-built static helper, `e384d057…`) is kept as the helper copied into `A9-Tools` and the ZIP.

## 6b. Staged files (`/share/build/los24-rc2-release/assets/`, scratch in `work/`)
Final assets (2026-12-01, r228 addendum), `SHA256SUMS` passes and `verify-release.sh` passes (no signature yet):

| File | Bytes | SHA-256 |
|---|---:|---|
| `a9-owner-kit-RC2.tar.xz` | 96,622,432 | `e954cc0dac4f9ad96163d8eb965d18f3c8e4390f351b6c954253e3c51103cc9a` (rebuilt 2026-12-01 with `LICENSE.qcom`; the earlier kit was `23ef9465…`) |
| `a9-owner-lp` | 2,187,040 | `e384d0575b3d609ad61c89dcb8d6951f6bb725cb61575204cdfe0844c3b2e702` |
| `boot.img` | 13,959,168 | `924ab82cc45566f0ba8bdf14f5e05da6a44873fac2c5cbb34f7e18e19838cfb0` |
| `dtbo.img` | 512 | `14c8c5a9946ad29131c26f54334e0ad9383742e5f8325ecb3c8c6d782f7577b9` |
| `recovery.img` | 100,663,296 | `16001f4787dee152c15db5429647638e330f3c9f8ccd88a61c4eecad484dd6be` |
| `release.json` | 1,014 | `726b117760400efba83dedfbd11c60a4bffb685cbcc909b4fb83eb3914b4a27e` |
| `system.img.xz` | 855,371,412 | `c84f93b17671f021fd0bbcd08462b6023dcc9fbd502681d667fb6a88937ff072` |

Reproducing the kit and `SHA256SUMS`: `scripts/release/build-rc2-assets.sh` (arguments are environment variables: `BASE_PLAN` the vb5 base plan manifest, `KERNEL_RELEASE`, `WIFI_BIN`, `DEVICE_TREE`, `PACKAGE_INPUTS`, `ASSETS`, `WORK`; it runs `make-kit.py` with the stock firmware pin and packs the kit with a fixed tar order, owner and mtime). The kit built from branch HEAD (installer 0ef0ba71) reproduces vendor `67828a70` in the owner build, and the installer files inside `rc2-owner.zip` and `A9-Tools` are byte-identical to `scripts/los24/owner-install/`.

## 7. Remaining blockers (see the r227 report)
1. T1 (ZIP install on a phone) has not completed; r226 stopped before any write on three `common.sh` bugs (empty `ro.boot.flash.locked`, `bootctl get-active-boot-slot` unavailable, `bootctl is-slot-bootable` exit-code-only). The kit packages the installer as it is in this tree.
2. The vbmeta flags=3 policy on a stock slot is untested.
3. No signing key; no `hisense-a9-device` repo; GitHub pushes unapproved.
4. Where the owner gets the stock package and the Hisense fastboot/EDL programmer.

## Signing at publish time (decided 2026-12-01: SSH signature on SHA256SUMS)

Do not sign before the final `SHA256SUMS` exists. At publish, on the maintainer's machine, in the release directory:

```sh
ssh-keygen -Y sign -f ~/.ssh/<github-key> -n a9-release SHA256SUMS      # writes SHA256SUMS.sig
curl -fsSL https://github.com/dmayala.keys | sed 's/^/a9-release /' > /tmp/allowed_signers
a9-owner-kit/verify-release.sh . /tmp/allowed_signers                   # must print "signature OK"
ssh-keygen -lf ~/.ssh/<github-key>.pub                                   # fingerprint for the release notes
```

`<github-key>` is the private key whose public half is listed on github.com/dmayala.keys (ed25519 or RSA; `-n a9-release` is mandatory because the verifier checks that namespace). Upload `SHA256SUMS.sig` with the other assets; it is not itself listed in `SHA256SUMS`.

## Update 2026-12-01 (r234): kernel source published, msm.ko rebuilt
The shipped kernel's exact source is `scripts/mainline/kernel/rc2/` (overlay of 75 files + kernel.config + build.py) in `hisense-a9-kernel` at tag `los24-rc2` (commit 38be39e1). A clean rebuild from the public export gives the shipped `Image.gz` (3626294f) and 102 of 103 modules byte for byte; `msm.ko` is rebuilt with upstream's author line (shipped one had the maintainer handle). The kit therefore carries the new `msm.ko`, and the owner vendor image changed: vendor.img `67828a70` -> `662a4f1a3f388fdfb847bf60f94473a8eca1c9278f68dd1c19bf392bcf88cc01` (same size 847,532,032; 1432 differing 4 KiB blocks, the msm.ko extent). boot.img, system.img and recovery.img are unchanged. Kit tarball `23ef9465...` (96,620,012 B), `release.json` `726b1177...`.

# Recovery-first owner installer (RC1-F draft)

This is source for an owner-local ZIP, not a qualified release download. It
consumes the vanilla, test-key RC tuple from RC1-B plus RC1-D's owner inputs.
No firmware, calibration, identity, keys, GApps, or host authorization is stored
in this directory. The user workflow is [install-los24.md](../../../docs/release/install-los24.md).

## Layout and build

`package.py` creates this ZIP without recording host paths:

```text
META-INF/com/google/android/{update-binary,updater-script}
release.json
installer/{common.sh,install.sh,owner.sh,a9-owner-lp,images.tsv,data-id}
installer/{compat.tsv,steady-images.tsv,extra.tsv,operation}
installer/{source-compat.tsv,source-images.tsv} # update/rollback only
images/{boot.img,dtbo.img,system.img,vendor.img}
images/vbmeta.img                               # owner vbmeta, flags=3, destination slot only
```

The separate `A9-Tools` directory contains `owner.sh`, `common.sh`, the static
helper, and `unpack-owner.py`. Scripts are interpreted from storage; the helper
is copied to executable private `/tmp` storage before running.

Add this directory to the matching AOSP/LOS24 source checkout as a normal
module, then build `a9-owner-lp` with the supplied Android.bp. It is a static
AArch64 recovery executable. Build dependencies are AOSP liblp, base/log,
crypto/crypto_utils, sparse/ext4_utils/z/cutils and static libc++. Run its
`self-test` under `qemu-aarch64` or on an AArch64 host. The package command runs
this self-test again; it never runs a phone operation. Integrate the same
helper with the public TWRP package. TWRP must also contain the working
BootControl HAL, `bootctl`, `dmctl`, Toybox `flock`, and its existing R50-or-later independent
crypto stack. Shipping bootctl remains a recovery requirement; nothing in this
package adds Android or fastboot slot operations.
Include `recovery.fstab.fragment` when physical Cache is not already exposed.
The retained R50 source fstab does not expose Cache; using it unchanged does
not satisfy this installer. Verify that Format Data preserves this partition
and journal. Never replace it with a Data-backed `/cache` directory.

```sh
python3 toolkit/scripts/los24/owner-install/package.py \
  --images frozen-owner-tuple --helper recovery-build/a9-owner-lp \
  --output owner-rc1.zip --tools-output A9-Tools \
  --data-id DATA_COMPATIBILITY_SHA256 --owner-vbmeta owner-backup/vbmeta.img \
  --release-info owner-version.json --operation fresh
```

Use the release test OTA signer/trust input to sign the resulting ZIP through
the existing OTA-signing workflow. Hash the final signed file for distribution.
The script creates an unsigned intermediate; its SHA256 sidecar is not an
authenticity claim. Public artifacts and their NOTICE/source references remain
the release assembler's responsibility. A vendor assembled from an owner's
restricted OEM inputs stays local unless a distribution basis is established.

## Producer contract (must be closed by RC1-B/R11 before a phone test)

* `boot.img` is the plain slot-neutral boot for this exact vendor and SYSTEM,
  without a packaged suffix pin or trial flags. Preserve the ordinary watchdog.
  Run existing ABL validation against this tuple's **minimal** `dtbo.img`.
  The owner's stock DTBO is an extraction input, not the mainline flash target.
* Both vendor images use the same owner-derived firmware and source components.
  SYSTEM contains vanilla setup and public test signing. RC1-A runtime owner
  acquisition remains intact; no backed-up modem stores or persist are baked in.
* No initializer vendor (RC2, one phase): the steady vendor initializes wrapped keys itself on
  its first boot after the Data format (`data_init=fresh`, measured r209/r220), slot-neutral.
  TWRP's Format Data must reset `/metadata` (public TWRP bef0817f does; r213/r217).
* `vbmeta.img` is the owner's own vbmeta with the header flags set to 3 (`package.py
  disable_vbmeta`, the same state as `fastboot --disable-verity --disable-verification`), flashed
  to the destination slot only; the source slot keeps its verification state.
* `data-id` is an assembler-produced SHA256 over canonical platform/shared-UID
  and APK/APEX trust identities, Keymaster version/patch requirements and the
  wrapped-FBE protocol. It is not the OTA envelope hash or `release-keys` text.
  Only a matching installed receipt allows an update without resetting Data.
* Cache and metadata must be mounted from their physical ext4 partitions.
  Data-format behavior, both recovery slot paths, current PIN decryption and
  original-ROM first-boot/restore behavior require coordinator qualification.
* No AVB bypass is implemented. The matching unlocked-device vbmeta policy
  must already accept the test-key tuple; RCB must document/qualify it. The
  installer does not write vbmeta or any boot-chain/GPT/provisioning partition.

## Mutation and failure behavior

`fresh` and `update` install into the slot opposite the backup's booted slot.
Both TWRP BootControl current/active and the boot property must agree first.
They never select an arbitrary command-line partition. Fresh consumes a durable
cache journal and blocks both slots before changing shared Data. Update retains
source fallback only for the same proven data identity. Activation is the last
operation and occurs through TWRP's bootctl; there is no automatic reboot.

The liblp adapter reads both metadata slots, requires matching supported
single-super layouts and no updated/COW attributes, and validates nonoverlapping
physical extents. Planning releases only destination product/system_ext and
reallocates destination system/vendor in memory. liblp enforces physical space,
alignment and existing group limits. Every non-destination partition record,
extent and group/geometry is compared before writing. Both metadata slots are
updated and read back; no whole-super, GPT, firmware-chain, NV or persist write
is used. Existing destination mapper users cause refusal. Images are written
through a fresh exact linear mapping, flushed and SHA256 read back.

Metadata writes across two slots are not power-cut atomic. An interruption can
leave different LP slots; the adapter then refuses. Cache retains the original
metadata and proposed metadata for the same coordinator's manual reconciliation.
The package does not replay an old whole-super table automatically. Slot/data
isolation, dedicated recoveries and the hardware bootloader entry remain the
recovery route; automatic firmware fallback on every power-loss boundary is
not claimed. Failed/consumed formats are never automatically repeated.

Return checks the unchanged original tuple, durably consumes the return,
blocks both slots, invalidates **only the disposable release boot's first
4096 bytes**, verifies that retirement, resets shared Data once through TWRP,
then selects the original slot. Original ROM first boot and its matching
recovery Data restore/internal copy follow. The overwritten destination slot
is not reconstructed to its pre-install contents; the original booted slot
and private Data backup are the return target.

## Author checks

```sh
python3 -B scripts/los24/owner-install/test_owner_install.py
```

Five groups execute the real recovery scripts against temporary fake
BootControl, liblp, mappings, partition files and TWRP. Test-only root rewrites
exist in the harness, never in the shipped scripts. `A9_OWNER_TEST_SHELL` can
select retained Android mksh for the same tests. `check-host.py --help` builds
the actual C++ adapter against already-built AOSP host liblp; its self-test
checks both slot directions, insufficient group space, metadata serialization
and journal ordering/duplicate claim. Host liblp and fake scripts do not prove
real partition writes, HAL availability, wrapped keys, or power-loss behavior.


## RC1-O version-aware updates

See [update-los24.md](../../../docs/release/update-los24.md). Package creation
requires a measured owner-local descriptor (`update_policy.py describe` from a
new final-image PASS); update/rollback also require the exact `--against` source
and a passing host policy. The installer checks those source metadata/image
hashes against its Cache receipt and actual source tuple before mutations.
SDK/full SDK, both patch dates, platform signer, Data ID and schema epoch must
match for shared-Data rollback. A published, hardware-qualified predecessor is
mandatory. Update and explicit rollback ZIPs contain no initializer and never
format Data. After installation, new version/tuple receipts are saved before
selecting the destination. Missing legacy receipts refuse rather than infer.
The helper ABI and C++ implementation are unchanged. Changes to recovery scripts
need independent review and Android-shell rehearsal before a phone run.


## RC2 owner assembly and helper checks

* `assemble-owner-vendor.py`: owner dump (`--inputs` from `owner.sh`, or `--edl-backup`) to
  `vendor.img`: golden_owner (661 owner files, each pinned to its reference hash) → rebind the
  owner bundle into the kit's base plan → `rc2-vb/prepare.py` → `assemble.build`. e2fsprogs'
  clock is pinned (`E2FSPROGS_FAKE_TIME=1796107560`, `SOURCE_DATE_EPOCH` unset) so the image is
  byte-reproducible; vb5 vendor `67828a70` (vb4 `c791c643` differs only in the two path-normalized helper binaries).
* `host-build/build.sh`: builds `a9-owner-lp` from `owner-lp.cpp` against the Android 12.1 liblp
  (host or static AArch64 via nix cross) with `sha256_shim.c`; `host-build/mkfixture.cpp` builds
  synthetic supers. `test_owner_lp_real.py` runs the real helper on the factory 3-slot Virtual A/B
  super geometry (`A9_OWNER_LP_HOST`, `A9_STOCK_SUPER_HEAD`).

## Public ZIP (RC2, no computer build step)

`package.py --public` builds `los24-rc2-hisense-a9.zip`: boot, dtbo, system and the public vendor
(identical for every phone on stock `L2037.6.04.06.00`; release.json pins it) plus this installer. It is
fresh-install only (new Data) and deflate-compressed (a stored ZIP is 3.2 GB, over GitHub's 2 GiB asset limit).

* **No vbmeta is shipped.** `common.sh build_vbmeta` reads the phone's own current vbmeta (booted slot),
  checks AVB0 / version 1.0, sets the header flags word (offset 120) to 3 and writes it to the target slot with
  read-back. Same transform as `package.py disable_vbmeta`.
* **Gate:** `mkdir -p /sdcard/A9-Install; echo I-HAVE-A-BACKUP > /sdcard/A9-Install/confirm` before installing.
  This replaces the computer-verified `BACKUP-EXPORTED` hash. The confirm file is the explicit intent, so no
  `request` file is needed; the format erases `/sdcard`, so the confirmation is consumed and a repeat needs a new one.
* **Tools:** the ZIP copies `owner.sh`, `common.sh` and `a9-owner-lp` to `/sdcard/A9-Install/` (before any
  slot change). Then: `sh /sdcard/A9-Install/owner.sh finish` (single format, receipts, slot select; resumable).
* Everything else (model, battery, bootloader, slot isolation, write+read-back, two-step finish) is the owner flow.

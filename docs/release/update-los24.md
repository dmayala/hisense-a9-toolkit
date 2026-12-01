# Update LineageOS 24 on the Hisense A9

RC updates are manual, full-package installations in TWRP. An owner builds a
private install ZIP from the new public base and that owner's own firmware
inputs. The ZIP installs to the inactive slot. Android does not download or
install updates, choose slots, create snapshots, or merge Virtual A/B updates.

This policy covers vanilla, unlocked-bootloader releases using the currently
chosen public test keys. GApps are not bundled. Keeping test keys is the user's
current signing decision; it does not make a package authentic against someone
who also has those public development keys. Verify release checksums through the
maintainer's trusted publication channel. A checksum beside an untrusted download
is not independent authentication. Secure, nonroot ADB remains unchanged.

## What is published for each release

Publish a complete public base, its SHA256 manifest, the exact source/build
manifest and corresponding kernel/module source, full applicable notices, the
owner extraction selection, the assembly recipe, the matching recovery installer
and recovery trust instructions. The base contains only the allowed public
inventory. Restricted OEM bytes, runtime identity and owner-local output are
excluded and checked by the decoded-content gates. A public base is an assembly
input; do not flash its incomplete vendor image directly.

Publish release policy facts with the release notes: a unique release ID, a
strictly increasing numeric sequence, measured SDK/full SDK and system/vendor
security patch dates, the framework platform certificate SHA256, the Data schema
epoch, supported owner firmware revisions and the exact qualified rollback
predecessors. Publish whether the release requires a Data migration. Record the
coordinator's actual update/rollback, PIN unlock and recovery results before
listing a predecessor as qualified. Release names such as RC9 and RC10 do not
determine numeric order. A higher number alone does not establish compatibility.

There is no public owner-specific OTA, `payload.bin`, incremental OTA, or
Virtual A/B delta. A compressed full public base is sufficient. We do not reuse
R60's development full-OTA result as proof for this different owner-local tuple.
An incremental public transport format can be considered later only with exact
source hashes, full reconstruction verification and separate qualification.

The owner-local full ZIP, reconstructed OEM vendor bytes, original stock backup,
Data backup, internal-storage backup and owner-version descriptor remain private.
They are not uploaded as release assets. Public firmware such as the pinned
linux-firmware files still comes from the release's verified public recipe.

## Compatibility and rollback rules

`update_policy.py` fails closed on missing or malformed metadata. It uses facts
from the final-image validator, including init's effective property sources and
the verified framework-res APK certificate. It does not infer identity from
`test-keys`, the OTA envelope signer, a filename, TWRP's own Android version, or
an old build.prop path. Android's full SDK property (`37` or `37.1`, for example)
is converted to its numeric major/minor representation before comparison.

A normal update requires all of the following:

- The candidate sequence increases, with a different release ID.
- The actual platform signer is unchanged. The assembler's Data compatibility
  digest is also unchanged; this covers shared-UID/APK/APEX trust, Keymaster
  version/patch identity and the hardware-wrapped FBE protocol. Reusing an OTA
  certificate is insufficient. The Data schema epoch must match.
- SDK, full SDK and both system/vendor security patch dates never go backward.
- For this first supported rollback policy, those version/patch values must
  also remain equal. An increase may migrate shared Data or raise a Keymaster
  floor, so equal signing keys alone cannot keep the old slot usable.
- The newer release explicitly lists this exact older release as a qualified
  rollback predecessor. Matching SDK/patch/keys are necessary but do not prove
  application database compatibility. A failed or missing qualification refuses.
- The expected source version and steady image manifest match the installed
  receipt, and the actual source boot, DTBO, system and vendor match those hashes.

A qualified rollback permits a decreasing release sequence, but it still refuses
any platform/Data/schema change or SDK/patch downgrade. The newer release must
list the old release as qualified. There is no `--force` or downgrade override.

Consequently, an RC2 that changes a patch date, SDK, key or Data epoch is a
**migration release**, not a normal in-place RC1 update under this policy. Back
up first and use the separately qualified fresh-install/once-only initialization
and return procedure. The old Android slot must be isolated while its Data is
incompatible. Never advertise that old slot as a working fallback merely because
its bytes were preserved. Format Data does not erase hardware rollback counters;
a downgrade/restore across a raised hardware floor remains unsupported without
specific evidence. This restriction can be broadened only after a separately
qualified migration/restore design, rather than by weakening the checks.

## Prepare the owner-local RC2 package

Start from a qualified RC1 installed with version-aware installer receipts. A
legacy development install or RC1-K fixed-slot qualification install without
those receipts is not automatically eligible. Missing receipts refuse; do not
create a receipt from recovery properties or edit Cache to bypass the check.
The coordinator must qualify a bootstrap from the exact known installed tuple
before supporting such a device, or use the backed-up fresh transition.

1. While RC1 still works, verify PIN unlock and return to the matching TWRP on
   that same slot. Current slot, active slot and the boot property must agree.
   Decrypt Data and keep the current wrapped-key directories intact. Do not
   change slots from Android or fastboot.
2. Make a new TWRP Data backup and a separate internal-storage backup using
   [the owner backup procedure](install-los24.md). Copy the complete backup to
   a private computer directory, verify its SHA256SUMS, and confirm export as
   that procedure requires. Preserve previous backups separately. The new
   backup's source slot must be the currently booted RC1 slot. Rename/archive
   an earlier A9-Owner directory before making a new one; do not overwrite it.
3. Obtain RC2's complete public release and matching toolkit/device/extract-utils
   sources. Verify publication hashes and supported firmware revisions. Re-run
   the matching owner extractor against your original stock backup. Existing
   extracted inputs may be reused only if RC2's exact input hashes and selection
   verify; do not substitute the scrubbed public vendor or blindly use the
   currently running RC vendor as stock. Supply new owner inputs if the selection
   changes. Never supply another owner's firmware, persist, EFS or identity.
4. Re-run RC2's owner-local assembly recipe with those inputs and the new public
   base. The existing `public_package.py restore` route takes `--public`,
   `--owner-vendor`, `--tools` and a fresh `--out`; the owner-vendor input must be
   reconstructed with the release's actual extraction/generation/ELF transforms.
   It verifies the selected installed hashes and complete expected inventory.
   It does not establish that arbitrary stock revisions are supported. Re-run
   the complete final tuple checks afterward, including source/NOTICE, effective
   secure properties, signing/APEX identities, enforcing policy, boot/DTBO/ABI,
   baked-key absence and shared-super fit. Use steady mount-only vendor for an
   update; omit the initializer. No GApps/addon.d preservation is performed.
5. Create the private RC2 version descriptor from the new final validation and
   actual image files. Copy the release ID, sequence, Data epoch and qualified
   predecessor list from RC2's published policy; do not invent a predecessor to
   force a PASS. DATA_ID is the assembler's full Data compatibility digest.

   ```sh
   python3 toolkit/scripts/los24/release/update_policy.py describe \
     --validation rc2-final-check --images rc2-owner-tuple \
     --release-id RC2 --sequence 2 --data-epoch PUBLISHED_DATA_EPOCH \
     --data-id DATA_ID --rollback-qualified-from RC1 \
     --out rc2-owner-version.json
   python3 toolkit/scripts/los24/release/update_policy.py check \
     --source rc1-owner-version.json --target rc2-owner-version.json
   ```

   `describe` requires a fresh PASS with measured update facts and verifies all
   four image hashes. Old validation reports without those facts refuse. Treat
   PASS as a package preflight, not a new hardware qualification result. Retain
   both owner-version JSON files privately with their respective image tuples.
6. Build the full owner-local update ZIP. Its embedded source compatibility and
   image manifests bind the exact current owner installation, so it is not a
   generic OTA. The package builder independently enforces the policy and checks
   the candidate image hashes against the descriptor.

   ```sh
   python3 toolkit/scripts/los24/owner-install/package.py \
     --images rc2-owner-tuple --helper recovery-build/a9-owner-lp \
     --output owner-rc2-update.zip --tools-output RC2-Tools \
     --data-id DATA_ID --release-info rc2-owner-version.json \
     --against rc1-owner-version.json --operation update
   ```

   The matching static recovery helper must pass its self-test. Sign this local
   intermediate using the published test OTA signing workflow and matching TWRP
   trust input, and record the final signed ZIP hash. A public base signed as a
   release asset is not automatically a signed owner-local ZIP. Keep the old
   owner tuple, descriptors, source and recovery tools for rollback.

## Install RC2 in TWRP

Keep the verified backup on the computer. Charge to at least 50 percent, copy
only the private ZIP/tools needed for installation to the phone, and use the
qualified recovery. Physical Cache and Metadata must be mounted; Data must be
decrypted. Unmount target logical filesystems. There must be no active snapshot
or merge, conflicting mapping/installer, or unresolved prior journal.

On the TWRP terminal, request the update:

```sh
echo update > /sdcard/A9-Owner/request
```

Use TWRP **Install** to install the signed owner-rc2-update ZIP. The installer
requires the backup source to equal the booted slot and targets its opposite:
RC1 on A means RC2 goes to B; RC1 on B means RC2 goes to A. It checks the installed
version receipt and actual source hashes before changing slot state or LP
metadata. It checks every new image hash and capacity before writes. No Data
format or initializer is allowed for this operation.

It blocks only the destination during the write, preserves the source's LP
records/extents and physical images, installs the complete steady tuple, flushes
and reads back every image, and saves the new compatibility/steady-tuple receipt
on physical Cache. It commits Data checkpoints and selects the destination in
TWRP only after success. The original source stays bootable for this qualified
Data-compatible transition. The installer does not reboot automatically.

Reboot System from TWRP. Verify the displayed release, PIN/CE unlock, ordinary
reader/AOD operation, Wi-Fi, Bluetooth, sensors, audio idle and crashes using the
release qualification procedure. Confirm subsequent cold boots before discarding
any recovery material. A successful write/slot selection is not a successful
Android boot, and the receipt does not make that claim. No success flag or
mark-slot-successful command is issued by this host policy.

A power loss or write/readback failure means stay in TWRP and reconcile the
retained journal. Two super metadata copies cannot be written atomically; do not
promise automatic fallback at every interruption boundary, replay old whole-super
metadata, or retry a consumed operation blindly. Dedicated recovery slots remain
the recovery path. This workflow never writes modem/NV/persist, firmware boot
chain, vbmeta, recovery, or manual GPT sectors, and never relocks the bootloader.

## Roll back from RC2 to RC1

Use a newly built, signed **rollback** ZIP with the retained RC1 steady tuple
and version descriptor, with RC2 as its exact `--against` source:

```sh
python3 toolkit/scripts/los24/release/update_policy.py check \
  --source rc2-owner-version.json --target rc1-owner-version.json --operation rollback
python3 toolkit/scripts/los24/owner-install/package.py \
  --images rc1-owner-tuple --helper recovery-build/a9-owner-lp \
  --output owner-rc1-rollback.zip --tools-output RC1-Rollback-Tools \
  --data-id DATA_ID --release-info rc1-owner-version.json \
  --against rc2-owner-version.json --operation rollback
```

Sign and hash it as above. Preserve new files made since the pre-update backup.
From TWRP on RC2's slot, make/export the current backup, then request
`echo rollback > /sdcard/A9-Owner/request` and install the signed rollback ZIP.
It uses the same full-image readback and inactive-slot path, preserves RC2 as
source, refuses a changed shared-Data floor, and records RC1 as the new installed
version. It does not format or restore Data. Reboot RC1 and recheck PIN and apps.
This procedure also works when RC2's Android boot fails but its written tuple
still matches the receipt and TWRP can decrypt Data.

The old fresh-install ZIP alone is not an update/rollback ZIP; its operation and
source binding differ. Do not request `fresh`, format Data, or blindly toggle
slots to bypass a refusal. A direct slot toggle can leave the selected slot and
version receipt inconsistent. Unsupported Data/signing/patch migrations require
the separately qualified recovery restore/return procedure with the matching
pre-migration backup. Both slots share Data; they are not independent installs.

## Android Updater behavior and qualification status

Release user builds set A9_RELEASE before Lineage product inheritance. The
Lineage common.mk release patch omits both the Updater app and
init.lineage-updater.rc. No owner-specific endpoint is configured, and no
in-Android update or slot UI is supported. Final-image checks reject an Updater
APK/directory or that init hook in any extracted partition. Do not install an
unofficial Updater APK or point it at official Lineage OTA feeds.

RC1-O implements the policy, package/source binding, recovery preflight, explicit
rollback mode and host regressions. Host fake-TWRP tests exercise the actual
scripts; they are not a real update, PIN migration or power-cut test. Before
publishing RC2 as rollback-compatible with RC1, the coordinator must independently
review the recovery changes, run the changed scripts under the selected Android
shell, and qualify RC1-to-RC2 and RC2-to-RC1 on the exact release images with
retained source hashes, shared-super fit, PIN/CE unlock and cold boots. Until
then R13's hardware acceptance remains pending; do not list an unqualified
predecessor in public release metadata.

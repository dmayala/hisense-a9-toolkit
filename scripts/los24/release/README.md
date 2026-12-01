# RC1-H release continuation: debug path and notices

The coordinator's r4 vanilla `user` build is already running from frozen clones
`/home/user/A9/local/rc1/toshiro/{A9,device}` at toolkit `db564561` and device
`4f65b45`. **Do not edit those trees or restart r4.** Its output remains
`/share/build/los24-rc1/toshiro/system-build.json`, written only after all four
artifacts are copied and verified. The controller and its adjacent helpers stay
unchanged. Keep current test APK/APEX/OTA identities; no GApps.

Accepted A/D integration is separate, on branch `rc1-integ` in both repositories:

```
/home/user/A9/local/rc1/toshiro/integ/A9
/home/user/A9/local/rc1/toshiro/integ/device
```

A toolkit `fb2cb8c7` and device `492b96f` are merged. D toolkit `4eb21eb3`
was already an ancestor; D device `46c0564` is merged. All merges were clean.
Relative to r4's device snapshot, integration changes only `RC1_RUNTIME_INPUTS.md`,
`extract-files.py`, `proprietary-files.txt` and `proprietary/` documentation and
inventory. No SYSTEM build input changed. Runtime corrections are vendor/boot
transforms, applied after r4 without changing its SYSTEM or signed packages.
RC1-H also merges committed RC1-E licence/source metadata and device notice
inventories. Device additions for future builds make Parts' existing Apache
licence text explicit and refuse disabled NOTICE generation; they do not alter
the running r4 snapshot.

## Coordinator commands

The isolated bundle is `/home/user/A9-build/los24-rc1/toshiro/rc1h/`.
`integration-inputs.json` pins both integration heads and `SCRIPT-SHA256SUMS`
pins the bundle. `coordinator-release.py` refuses changed source or recipe,
incomplete r4 output, changed copied r4 artifacts and any RC1-A input except the
accepted r7 tuple from `assembly-fb2cb8c78ef9/result.json` (boot `56c0bd84`, vendor
`f1ed101d`). It never calls the user-build controller.

Run each command after r4 completes. Logs, tools and products use the new
`/share/build/los24-rc1/toshiro/rc1h/` directory. No consumed r4 paths
are overwritten. Set `AVAILABLE_SUPER_BYTES` to the coordinator's actual
remaining target-group budget, preserving all other extents and metadata.
It has no default and is never inferred from a phone by these scripts.

```sh
python3 /home/user/A9-build/los24-rc1/toshiro/rc1h/coordinator-release.py assemble
python3 /home/user/A9-build/los24-rc1/toshiro/rc1h/coordinator-release.py prepare
python3 /home/user/A9-build/los24-rc1/toshiro/rc1h/coordinator-release.py check --available-super-bytes "$AVAILABLE_SUPER_BYTES"
python3 /home/user/A9-build/los24-rc1/toshiro/rc1h/coordinator-release.py ota
```

`all --available-super-bytes ...` executes the same four phases. The wrapper
verifies and extracts r4's copied otatools ZIP with its native executable modes;
it selects the copied `sepolicy-analyze` and r4 target-files ZIP automatically.
It emits a `COORDINATOR-RUN:` line before every native phase. Underlying
`coordinator-assemble.py`, `coordinator-check.py` and `coordinator-package.py`
remain available with their explicit input/hash arguments. `--help` is inert.

1. Assemble rebuilds plain boot and secure vendor from r7 using merged helpers.
   It restores Android init, removes Magisk/bootstrap/debug ramdisk, disables
   retained trial mechanisms with primary `a9_deadline=0 qcom_pon.beacon=0`,
   removes slot pins, and keeps the R131 Image, selected minimal DTBO and normal
   watchdog. Explicit zeroes disable the kernel's compiled trial defaults.
   Vendor gets user/test-key secure properties, no baked host key, early root
   adbd/private libraries, forced ADB start or USB fallback. Crypto, wrapped
   metadata mounts, QSEECom and Keymaster services remain.
2. A9Parts' observed `a9ml_prop` denials are fixed by exact labels for
   `ro.vendor.a9ml.eink.dyn_refresh` and `ro.vendor.a9ml.eink.dyn_fast` using
   `a9ml_eink_capability_prop` (`vendor_public_property_type`). `platform_app`
   gets only file read/open/getattr/map; vendor init can set boot defaults.
   Existing vendor readers retain access. The broad internal namespace and app
   write permissions are unchanged. The source contexts/CIL and selected vendor
   renderer carry the same change, so r4 does not need rebuilding.
3. Assembly compiles final changed vendor CIL with r4's exact split SYSTEM
   inputs and neverallow evaluation enabled. No permissive declaration is
   stripped. Nonzero binary permissive count fails. Matching cache/selectors
   are installed, newly freed blocks scrubbed, files read back, fsck and ABL run.
4. Prepare grafts this exact tuple on r4 target-files, retaining signed SYSTEM
   members and cert metadata. Only boot/dtbo/system/vendor enter the full direct
   A/B transport; no snapshots, VABC, postinstall, recovery, vbmeta or Data/NV.
   The selected 391-byte DTBO gets zero padding to 4096 in the payload only.
5. Check verifies effective secure user properties, absent root/debug/Updater/
   backup/GApps/key/seed payloads, required empty RAM mount points, manifests,
   boot flags/DT, fresh exact policy/cache equality plus native zero-permissive
   query, all installed container/APEX payload signatures and retained identities,
   SYSTEM test AVB/hashtree, selected-form PII, fsck, ABL, VINTF, static HAL NEEDED
   closure and both the 4GiB target group and actual remaining-super budget.
6. OTA requires PASS for the exact tuple/target-files, uses the existing shared
   build lock/container and current testkey for transport only, verifies whole-
   package/payload signatures and reconstructed partition hashes. It does not
   install. Outputs include the full vanilla OTA ZIP and SHA256SUMS.

Incomplete changed native output should be retained and retried with a fresh
`--out`; matching completed results are reused by hash. This bundle does not
install tools, generate keys, touch the phone, push, publish or modify r4.

## Host checks and dry exports

```sh
python3 -m unittest discover -s /home/user/A9/local/rc1/toshiro/integ/A9/scripts/los24/release -p 'test_*.py' -v
python3 -m unittest discover -s /home/user/A9/local/rc1/toshiro/integ/A9/scripts/los24/runtime-identity -p 'test_identity.py' -v
python3 /home/user/A9-build/los24-rc1/toshiro/rc1h/coordinator-exports.py
```

The two suites use fixtures/mocked native boundaries; they do not claim an actual
user policy compile, crypto result or hardware test. The source-patch test reads
Lineage's pristine Git HEAD, preserving r4's live temporary source patch.
Exports use the merged Copybara rules, frozen integration sources and the
existing exact reviewed exceptions. All five are dry runs only; their logs,
source pins and gate results go under
`/home/user/A9-build/public-release/dry-rc1h/`. No extra allowlist is added.

Manual installation/rollback remains the draft in `docs/los24-rc1-install.md`:
actually B-booted TWRP updates Android A. Header unpinning does not qualify
Android B with the retained shared Data/firmware/boot-success paths. RC1-A's
accepted userdebug hardware test is evidence for its runtime recipe; final
secure/user artifacts still need native checks and coordinator acceptance.
RC1-D owner extraction is accepted; RC1-E corresponding kernel source/NOTICE
qualification is a separate lane. Final publication remains coordinator-owned.


## RC1-H debug and NOTICE policy

Use this new bundle/output directory; earlier accepted integration outputs stay
intact. Assembly/validation record the release-script/catalog/coverage fingerprint
and reject reuse after those inputs change. Do not reuse an incomplete output
after filling notice gaps: use a fresh `--out`.

`debug_policy.py` inventories every installed init service/action in boot/vendor/
SYSTEM, including disabled definitions, and shell helper loop/hook sites. It
rejects diagnostic services/executables/helpers outside its explicit reasoned
allowlist, unconditional launches of opt-in profilers, tracing boot flags and
custom diagnostic init actions. It verifies stock console remains disabled and
shell-UID only. Known stock crash collection/idle on-request tracing and required
functional radio/sensor/USB/time/graphics owners remain. This is static startup
policy evidence; it does not measure CPU/drain or simulate all properties.

The renderer removes RPMB/audit diagnostic services and binaries, audio tracing
scripts, boot DRM tracing/timer, E Ink diagnostic watcher/snapshots/MSM sidecar,
startup trace properties/kmsg spam and drain-test triggers. Normal logd and its
stopped-only vendor fallback, kernel crash ring/watchdog, graphics admission,
crypto/fault logic and confined radio lifetime owners remain. Full decisions:
`docs/los24-rc1-debug-notices.md`. The 75s GPU qualification failure cap is kept
with its existing bounded per-boot admission/fallback; no new policy bypass.

`notice_policy.py` adds 47 real licence texts to vendor's effective NOTICE and
`etc/NOTICE.rc1.tar.gz`, preserving all original licence bytes in the archive.
The invalid inherited XML presentation's five form-feeds and five in the full
GPL text are represented as line breaks in the display XML only; original
compressed vendor NOTICE is also retained separately. The obsolete Apache-only
module-parent record is removed. No GPL module is relabelled Apache.

**R15 remains INCOMPLETE.** `notices/coverage.json` accepts only exact artifact
hash, full-text selection, source and copyright evidence. Current owner-input
terms, retained userspace binary/dependency attribution and boot source mapping
are unresolved; text availability and inherited path matches are insufficient.
The generated worklist explicitly says so. Fill those rows from actual pinned
source/build/licence evidence, never a blanket Apache assignment. The upstream
catalog's unresolved-component entries must be resolved from evidence too.

Final check requires valid generated NOTICE.xml.gz in SYSTEM/system_ext/product,
byte equality with native target-files, both exact installed font OFL texts,
every installed APEX/CAPEX payload notice (r4 deapexer supports ext4/EROFS), and
complete hash-bound boot/vendor coverage. It saves `debug-inventory.json` and
`notices.json`. OTA additionally requires explicit debug_policy=PASS and
notices=PASS on that exact tuple; an older generic PASS cannot authorize it.
Native checks run before the notice refusal so their actual results are retained.

Pure preview (no native image/compiler/container operation):

```sh
python3 /home/user/A9-build/los24-rc1/toshiro/rc1h/audit-debug-notices.py --out /home/user/A9-build/los24-rc1/toshiro/rc1h-preview
```

The finished user SYSTEM is still a dependency. Its live r4 Ninja graph has all
three NOTICE generation targets, and the default AOSP condition enables them.
No worker edit/restart of r4 is needed or authorized. Missing/invalid final XML,
missing APEX notices or unresolved source terms must fail packaging, not be
silently replaced with an invented attribution. The earlier daily build's XML
also contains form-feeds; that is a lead, not an r4 result. Any required final
SYSTEM repair must use the actual completed artifact and retain signing roles.

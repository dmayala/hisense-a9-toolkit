# A-only RAM-data milestone 1

LOS24 tests A; B is the daily slot. This worker operates offline only. Existing
round-4 artifacts remain PREPARATORY. The builder still leaves readiness false
until final policy, VINTF and generated namespace/symbol validation is completed.

Build owner, after finishing system.img, runs explicit module targets in the
same lunch/output tree (not concurrently with another build):

```sh
m android.hardware.security.keymint-service.nonsecure com.android.hardware.gatekeeper.nonsecure
# If not already produced by that product build:
m vendor_sepolicy.cil vendor_file_contexts llndk.libraries.txt
```

Explicit named targets depend on installed files, init RCs and VINTF fragments.
This GSI's BoardConfig includes MainlineCommon, sets TARGET_COPY_OUT_VENDOR to
vendor, and Soong's generated variables confirm VendorPath=vendor. Thus these
vendor-specific targets install below product-out/vendor, even if absent from
PRODUCT_PACKAGES. No vendorimage rebuild is needed just to collect installed
files. Recheck this if the product's VendorPath changes.

```sh
scripts/los24/make-a-ram.sh /path/product-out/system.img \
    --providers /path/product-out \
    --out /share/build/los24-out/aram/r5-providers
```

Output must be fresh. Inputs are the immutable pinned dev14 renewable boot/vendor.
Only the effective boot slot pin changes. Images stay outside Git. MANIFEST and
CHANGES.md list hashes, text line diffs, binary hashes and pending validation.

`--providers` requires the installed KeyMint binary and RC, three generated
KeyMint/sharedsecret/secureclock fragments, built vendor CIL/file_contexts,
and the same build's system/etc/llndk.libraries.txt. It injects required vendor
DSOs recursively, preferring the same-build vendor dependency over an older
retained copy. This may replace shared vendor libraries; generated namespace
and symbol compatibility with retained HALs remains a final validation step.
ELF64 AArch64 DT_NEEDED names must resolve to the injected/retained vendor or
APEX library closure, or the generated LLNDK list. This checks names, not symbol
versions or actual runtime namespace visibility.

The Gatekeeper APEX is copied unchanged. A temporary read-only debugfs extraction
checks its embedded exec label, RC, VINTF and library closure. Its own RC/VINTF
stay inside the APEX; no duplicate loose Gatekeeper declaration is added. The
round-4 KeyMint placeholder is replaced with installed generated fragments.
Exec types are checked against both built and retained vendor policies; exact
provider labels are added to the retained vendor_file_contexts and applied as
image xattrs. Existing device-specific policy is retained, not replaced with a
generic GSI vendor policy. Actual final-system policy compilation still runs
when system.img is supplied.

`--no-gatekeeper` with `--providers` permits an experimental first-glass bundle
without Gatekeeper. No credentials, lock screen enrollment, or authenticated
keystore operations are supported. gatekeeperd can log missing hardware and
fail operations; successful Android boot without it has not been established.
The omission is recorded as pending. Include Gatekeeper for normal testing.

```sh
# Entirely host only; does not load a9-env or invoke phone tools:
scripts/los24/install-a-ram.sh --bundle /share/build/los24-out/aram
python3 -B scripts/los24/test_aram.py -v
python3 -B scripts/los24/test_resize_fake.py -v
```

Only the coordinator runs `--write` on a finalized ready bundle, already in
TWRP B with daily B selected and Data/metadata unmounted. The default requires sufficient existing A
allocations. Prefer fitting the GSI first: this GSI reserves 64 MiB via
BOARD_SYSTEMIMAGE_PARTITION_RESERVED_SIZE; reducing that build setting and
removing optional prebuilt apps may avoid LP edits. Rebuild/measure with the
build owner. Never truncate an ext4/AVB image to make it fit.

Optional coordinator `--write --grow-system-a`:

1. Captures every advertised LP metadata slot. All must parse and agree.
2. Temporarily mounts physical metadata read-only with `ro,noload`, runs
   `snapshotctl dump`, then unmounts. Requires exact Update state: none,
   no snapshot entries, no updated LP attributes and no COW partitions. Missing
   snapshotctl, metadata lock/state access or unknown output refuses growth;
   absence of a readable state is never an idle proof. No snapshot cancellation
   or merge is attempted. An EXIT cleanup tries to unmount its owned RO mount.
   The state file must exist and be readable; dump stderr is retained and its
   read/parse fallback diagnostics refuse growth even if it prints `none`.
3. Only if raw system size exceeds current system_a: checks simultaneous pool
   and A-group capacity for system rounded up to 1 MiB, retaining vendor_a and
   every B allocation; enters fastbootd and requires snapshot-update-status=none.
4. Deletes product_a, deletes system_ext_a, then resizes system_a to that size.
   A spare already absent in fresh metadata is skipped. After each edit it
   returns to recovery and recaptures all slots. Every B partition's group,
   attributes, size and exact logical/physical extents must match before any
   next edit. Other partitions and group limits must also remain unchanged.
   Every dump must advertise the same slot count, preserved across edits.
   On discrepancy it stops without attempting a metadata restore.
5. Recaptures fresh live A mapper tables and fit evidence, then continues the
   existing A-only data writes and hash readbacks.

Do not rely on fastbootd to reject snapshot activity: the inspected A17 LP
handlers lack the flash/erase merge guard, and resize clears UPDATED. Actual
TWRP/fastbootd versions and tools must be checked by the coordinator. Metadata
commands inherently update super LP metadata; no raw whole-super writer exists.

Only system_a/vendor_a mapper data writes and boot_a/dtbo_a physical flashes
are allowed. Boot/dtbo flashes require bootloader and recovery hash readback.
The sole misc exception remains BCB-prefix clear through scripts/twrp.sh.
No B image, vbmeta, recovery, physical Data or metadata data write is included.
No automatic return timer. `--back` selects B and checks boot health.

Tests use miniature manifests, a local golden LP fixture, fake executable
tripwires, a synthetic ext4 APEX, and a temporary repo with fake a9-env/phone
commands. Growth orchestration is exercised through the post-growth fit boundary,
including pending-snapshot and B-movement stops. The existing image-write path
and actual selected Android shell have not been fully rehearsed. Independent
partition/boot review and those checks remain necessary before phone use.
Shared dev14 kdebuginfo logging is retained; RAM Data is not zero shared writes.

The builder also assigns vendor listener `a9ml_compat` to the public system_ext
attribute exported by los24-device commit `8680465`:
`(typeattributeset a9_eink_compat_domain (a9ml_compat))`. This connects Parts to
the actual compat socket and the relabeled existing frontlight properties.
The final system image must contain that public export/mapping; a vanilla GSI
without it will fail combined-policy compilation. The vendor does not redeclare
the attribute or phhsu_daemon. Regenerate a fresh bundle to pick up this change;
existing round-4 images are unchanged.

Review fixes from los24-aram-review `911f8076` are merged: daily B must remain
selected throughout staging, growth transitions, physical flashes and recovery
readbacks, until final A selection. Recovery A is refused. `--back` clears BCB
when starting in recovery, or enters unchanged recovery B to clear it when
starting in bootloader. The twrp.sh helper propagates BCB-clear failure. Physical
flash point checks require is-userspace exactly `no`; unknown output refuses.
The original review covers its baseline; the later growth/provider changes and
merged result still require their own scoped review before phone use.

Audio and hardware video startup are retained from the daily vendor. ADSP stays
owned by the sensor starter. Its ready property starts the audio module loader
in the existing `a9ml_audio` domain; the primary HAL waits for the actual card.
The daily FAST policy, HAL and ALSA routing shim remain a matched set. The
vendor service definition precedes the audio APEX's non-override example, so
the latter does not replace the primary service; its effect service is retained.
Boot scripts load modules and inspect the card; they contain no playback test.

Venus firmware/module startup and the hardware Codec2 HIDL 1.2 service are
retained. `media.c2.hal.selection=hidl` is set in build.prop before clients can
cache service names. A17 supports that selector and software HIDL Codec2 for
this target-level-8 vendor. The inherited encoders remain explicitly selectable
at rank 4096; this change does not promote them above software automatically.
Neither component listing nor a FAST/FastMixer dump proves playback/encoding.
Use only the muted inspection commands in `runs/los24/audio-codec-r9.md` for
this task; audible output remains an attended, separately authorized check.

The Wi-Fi HAL, supplicant and hostapd launch through the system shell. Their
private library paths are assigned only on the final vendor `exec`, after all
system `getprop` calls and readiness polling. Init must not pass those paths
to the shell: A17 toolbox needs a libc++ symbol missing from the daily vendor
copy. Early adbd already has a private ELF runpath, with matching runpaths on
its private DSOs. Its redundant init library path is removed so shell children
do not inherit it. Audio, camera, minigbm and video init entries execute native
vendor ELFs directly; their private paths and preloads remain on those ELFs.
This distinction concerns the launcher, not a guarantee about environments
of arbitrary native subprocesses or their linker namespaces.

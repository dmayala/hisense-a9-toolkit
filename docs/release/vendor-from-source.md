# Build vendor from source producers (RC1-M)

RC1-M replaces the private vendor-image bootstrap with an explicit producer
manifest and a new ext4 filesystem. The real producer entry point is
`scripts/los24/vendor-source/real_materialize.py`; `coordinator_run.py` remains
the lower-level interface for prebound producer bundles. Neither copies blocks or
payload files from a reference image. Its reference inventory is comparison
metadata, not a producer root.

**Coordinator preflight r3 passed: 1,987 accounted inode rows, zero unexplained,
and the synthetic native ext4 roundtrip. A real fresh vendor image and full
native validation have not yet passed.** Source accounting,
producer materialization, filesystem construction, and hardware qualification
are separate results. Do not close R3 from the catalog or synthetic tests.

## One real materialization command

Freeze a private profile using `real-inputs.example.json`, pinning the actual
producer identities, tools, source recipes, and accepted reference inventory.
Then run this single coordinator-owned command with a fresh output name:

```sh
python3 toolkit/scripts/los24/vendor-source/real_materialize.py \
  --profile /private/rc1m-real-inputs.json \
  --out /share/build/rc1m-vendor-real-r1
```

Default behavior is a one-shot clean refusal (exit 75) while required inputs are
missing. `--wait-seconds N` optionally polls completion records, at most once per
30 seconds, for up to a day. It does not read a running build's output directory,
start a producer build, take the Android build lock, or edit shared sources.
The same output name remains usable after a refusal that reports
`output_consumed: false`. Once native work starts, preserve that attempt and
choose a new output name for any retry.

The profile for this run selects these producers:

- **LOS r4 user:** only `/share/build/los24-rc1/toshiro/system-build.json` is
  inspected until completion. This is the completion marker written by
  `coordinator-user-build-r4.py`, after its build and four artifact copies/hash
  checks succeed. Its exact input identity and `build_output_directory` must
  match the frozen profile. Only then may the runner read `out-rc1-user`.
- **RC1-G r5:** require its successful top-level `result.json`, then verify the
  named `build/result.json` digest and both clean native package inventories.
  Both must prove a compiled trial deadline default of zero and compatibility
  of the new Image with its own103 modules, identical GNU build-id note vectors,
  and complete native artifact equality. R7 ABI differences are diagnostics;
  R7 modules are never mixed into this tuple. A partial run or failed log is
  insufficient. R4's false dependency-name failures are fixed by normalizing
  hyphens and underscores on both sides; genuinely missing or ambiguous module
  names still fail. Earlier failed attempts remain diagnostic evidence.
- **Owner inputs:** perform a new read-only golden-backup extraction into local
  scratch, using the accepted RC1-D2 partition pattern: vendor_a from super,
  modem FAT files, and Keymaster. Published generators and recorded ELF/privacy
  transforms must reproduce all 661 installed paths, including the four aliases.
  An unavailable or different owner byte is a refusal; no older extraction,
  installed donor, stock cache, or reference payload is a fallback.
- **Public linux-firmware:** consume the completed toshiro r2 collection,
  verifying its pinned upstream archive, all three files, the full license and
  NOTICE text, and both WHENCE stanzas. No fresh network request or cache search
  occurs in this materializer.
- **RC1-J:** `--foss-bundle /path/to/native/binding.json` or profile `foss_bundle`
  supplies the actual native 21-file FOSS bundle. The argument is optional, but
  its absence explicitly refuses full materialization. Source/NOTICE collections
  and object/archive relink fixtures are not native vendor outputs.

LOS mapping uses the completed build's generated Soong product bridge and its
actual license metadata, with an ARM64/common producer and confined real output.
Missing generated product files may instead come from exact installed `VENDOR/`
members of the pinned completed target-files artifact. That packaging producer
is recorded explicitly. There is no basename/hash search or old CF alias import.
Ambiguous metadata, private license conditions, and missing native paths refuse
before an attempt is created. The same rules apply to the 31 project helpers,
Java helper, and overlays. If r4 does not produce these, supply an actual native
31-file project binding with `--project-bundle` or profile `project_bundle`;
the runner reports every missing path rather than reusing prebuilt helpers.

All producer receipts bind exact bytes and their actual source/build records.
Each changed native file gets a complete reference/candidate object and a named
producer/receipt explanation. This does not authorize permission, capability,
or label changes. Source/H3 omissions and generated properties retain their
separate concrete explanations. The strict final comparison refuses every
unexplained or stale exception. Kernel loader differences retain the explicit
103-module graph and Image.gz-derived admission hashes.

The pipeline then creates the new local populate/readback tree, constructs
ext4, and runs the mandatory full label, init, VINTF, and static NEEDED checks.
Platform roots come only from the completed, hash-verified target-files artifact.
The native RC1-G packaged config and its Kbuild kernel.release drive VINTF.
The private profile can pin a glibc loader for the Android Linux host tools on
NixOS; this executes those completed native tools without patching their files.
Libselinux and all other host tools are pinned separately.

Successful outputs are `vendor-src.img`, `full-diff.json`, `file_contexts`,
`validation/validation.json`, the complete `plan/manifest.json`, individual
producer receipts, and fresh-image metadata/content readback. The final
`result.json` is written only after native checks, unchanged source/completion
records, and the published image-copy hash all pass. Partial attempts retain
private logs and local ownership records for diagnosis. Hardware, paired split
policy, signing, final NOTICE/privacy/tuple validation remain separate gates.

## Reference and complete path accounting

The comparison image is RC1-A r7 `vendor-rc1a.img`, SHA256
`f1ed101dabb9438e1303c20d32893e1c3efc741cd426010b55d5d18dbb3f8be1`.
The producer catalog accounts for all **1,419 regular files** in its existing
RC1-A readback tree, with zero unexplained paths. Coordinator inventory r2 and reference accounting now confirm 1,987 inode
rows with zero unexplained rows. The native filesystem retry is separate.
Directory and symlink declarations are included in that capture, not silently
omitted. The original R131 inventory's 1,428 regular files is a different state.

| Producer decision | Reference regular files |
| --- | ---: |
| LOS native producing modules | 436 |
| Our native helpers, Java helper, and two resource overlays | 31 |
| Explicit committed textual integration sources | 115 |
| RC1-G modules and generated module metadata | 115 |
| Owner extraction outputs, including four additional aliases | 661 |
| Public linux-firmware | 3 |
| RC1-J FOSS outputs | 21 |
| Generated build.prop and six explicit empty files | 7 |
| H3 omissions: private early-adbd/key files and retired diagnostics | 30 |
| **Total** | **1,419** |

The four additional owner aliases are `/vendor/lib64/libdiag.so`,
`libdrmfs.so`, `libkeymasterutils.so`, and `libqtikeymaster4.so`. Their bytes
match already selected owner outputs under the wrapped-stock/stock-radio
paths. They remain owner inputs, with exact installed hashes. This does not
reclassify the three accepted public linux-firmware files back into owner inputs.
The two source-only owner battery inputs are not extra installed paths.

`producer-catalog.json` names each path, expected reference digest, producer
kind, and available source/recipe/module or alias evidence. Classification does
not supply an absent native output. No producer is allowed to fall back to the
private R131/R7 image, a retained GSI/CF artifact, or another developer's cache.
The 177 previously covered CF rows now require native LOS source outputs too.

## Publish the integration sources

The 115 files in `integration/` are now explicit public text source/configuration
inputs, with exact hashes and origins in `integration-source.json`. The initial
project-owned integration text was recovered from the measured r7 integration;
the existing public H3 pure renderer applied its release transforms and retained
attribution. No owner payload, ELF, APK, filesystem block, or opaque native
prebuilt was copied into this source bundle. Building reads these committed
files, never the old extracted tree. The origin record preserves that distinction.

Two further source corrections are explicit:

- The iw lock's private build/store path is replaced by a public RC1-J producer
  reference. Runtime tool hashes stay bound; affected tool/session manifests
  were regenerated.
- The hostapd source template has no default SSID/password/PSK. WPA2 remains
  selected, and the owner/framework must supply network configuration. The
  template alone cannot start a configured AP. No radio/device test is claimed.

`vendor-properties.json` is the property source. The assembler generates
build.prop from that file with H3 user/security settings, preserving vendor
SDK/ABI/patch fields and normalizing identical duplicates. It never obtains
build.prop from an old image. The source epoch, UUID, geometry, and per-inode
metadata appear explicitly in the resulting private producer manifest.

## Coordinator host steps

All image/native operations below are host-only coordinator work. Use new
output directories under `/share/build`; preserve old attempts. Never use
`$A9_DATA`, mount a filesystem, invoke a device tool, or push a repository.
The scripts operate on ordinary files and never acquire the shared Android
build lock implicitly.

First capture the reference. Use the selected host debugfs tool; its digest is
recorded. The r1 capture failed on the Toybox `bin/[` symlink and is retained as evidence.
Only that exact name is now accepted; the general path regex is unchanged.
The coordinator has already completed r2 and preflight r3; reuse them. The
following commands document the procedure for a new independent capture, not
permission to repeat these consumed attempts:

```sh
python3 toolkit/scripts/los24/vendor-source/inventory.py \
  --reference /path/to/selected/vendor-rc1a.img \
  --debugfs /pinned/host/debugfs \
  --out /share/build/rc1m-vendor-reference-r2
```

The image hash is mandatory and fixed. The result is `inventory.json`, with
regular-file hashes, symlink targets, inode types, modes, numeric owners/groups,
raw SELinux/capability xattrs, and hardlink groups. Unknown inode types or xattrs,
incomplete metadata, and extraction errors fail. Extracted files remain in a
private `comparison-only-tree`; that directory is never a build producer.

Then produce the **first deliverable**, the complete metadata-backed path diff:

```sh
python3 toolkit/scripts/los24/vendor-source/reference_diff.py \
  --reference-inventory /share/build/rc1m-vendor-reference-r2/inventory.json \
  --out /share/build/rc1m-vendor-reference-diff-r2
```

Require `reference-diff.json` to have zero `unexplained_rows`. A missing path or
stale reference content hash fails. A PASS here means every reference inode is
accounted for; it does not mean every native producer has been materialized.

Before assembling a real vendor, run the small native filesystem rehearsal:

```sh
python3 toolkit/scripts/los24/vendor-source/native_smoke.py \
  --debugfs /pinned/host/debugfs --mke2fs /pinned/host/mke2fs \
  --e2fsck /pinned/host/e2fsck --out /share/build/rc1m-vendor-smoke-r1
```

It creates a 16 MiB synthetic image and checks actual readback of hardlinks,
a symlink, distinct numeric ownership, labels, and a raw capability. It uses
no real owner/native payload. Keep its result separate from full vendor proof.

`coordinator_preflight.py` combines the completed reference diff and this small
native rehearsal in one new output directory. It refuses to run before the
selected r2 reference capture finishes and never repeats that capture.
It explicitly refuses the failed r1 reference path.

## Qualified producer bundles

Each native/owner producer supplies an immutable root and receipt. The receipt
binds every installed vendor path to one actual file below that root:

```json
{
  "schema": 1,
  "kind": "los",
  "status": "PASS",
  "provenance": {
    "source_lock_sha256": "actual full source-lock digest",
    "recipe_sha256": "actual recipe digest",
    "native_build_receipt_sha256": "actual successful native-build receipt digest"
  },
  "files": {
    "vendor/lib64/libexample.so": {
      "source": "vendor/lib64/libexample.so",
      "sha256": "actual output digest",
      "module": "actual-producing-module"
    }
  }
}
```

Kinds are `los`, `kernel`, `owner`, `firmware`, `foss`, `project`, and `repo`.
Owner bundles use `owner_extraction_receipt_sha256` instead of a native-build
receipt. Public firmware uses the verified fresh upstream fetch receipt. Kernel
receipts retain the RC1-G config/module/CRC/two-build evidence. LOS/native
bundles retain their producing-module/compliance and source/toolchain receipts.
The 31 project native/Java/overlay rows have named source recipes in the catalog;
execute their source compile/resource phase with fresh public toolchains, not a
legacy CLI's private-image staging defaults. Resource overlays use public release
test certificates; any certificate/byte changes need explicit comparison entries
and the existing signing/idmap checks. No private overlay signing key is an input.

`bind_outputs.py` adapts a finite `{installed_path: {source, module}}` map and an
actual successful producer receipt into this format. It hashes real outputs;
it does not create native build evidence. For example:

```sh
python3 toolkit/scripts/los24/vendor-source/bind_outputs.py \
  --kind los --root /fresh/los/output \
  --mapping /private/los-output-map.json \
  --source-lock /public/source-lock.json --recipe /public/native-recipe.py \
  --evidence /private/actual-native-result.json \
  --out /share/build/rc1m-los-binding-r1
```

The adapter requires an honest `status: PASS` evidence adapter if a producer
uses another result schema; preserve the original evidence digest and scope.
Do not manufacture a successful receipt for a missing build. Output maps may
use only finite, explicitly named files; there is no recursive cache import.
`repo_bundle.py` binds the 115 exact committed sources automatically.

`owner_bundle.py` binds the 657 installed owner outputs plus the four declared
aliases from an owner-installed tree and the accepted extraction proof. It
reads only finite selected paths, verifies every exact installed digest, and
performs no new extraction or stock-cache search. Do not repeat consumed D2
attempts merely to populate this adapter.

`kernel_bundle.py` replaces the vendor-image portion of RC1-G swap:

```sh
python3 toolkit/scripts/los24/vendor-source/kernel_bundle.py \
  --build-result /fresh/rc1g/build/result.json \
  --source-lock /public/rc1g-source-lock.json --modinfo /pinned/host/modinfo \
  --reference-inventory /share/build/rc1m-vendor-reference-r2/inventory.json \
  --out /share/build/rc1m-kernel-bundle-r1
```

It verifies both attested packages, the exact 103 modules and their native names,
and the published dependency graph. It stages the ten explicit loader source
configurations, derives both admission hashes from the actual Image.gz, and
writes a qualified kernel binding without reading an old boot/vendor image.
The historical modules.dep lists only 100 modules: a9-sunwave, dw9714p-a9, and
pmi632-a9-torch are missing. The adapter generates a complete 103-row table from
native modinfo, validates all original dependencies, and refuses unresolved
native dependencies or new unrepresented soft dependencies. Its differences.json
records exact before/after objects for changed kernel outputs and this table.
Merge those exact entries into the private run inputs; do not use a wildcard
kernel exception or a failed/incomplete RC1-G receipt.

A receipt is evidence supplied by its producer, not self-authenticating proof
of its own history. Actual source acquisition, complete input traces, native
build/tests, NOTICE/compliance, and RC1-L boundary checks remain mandatory.
Hashing an existing output does not transform a retained cache into a fresh build.

## Assemble and compare

Create a private inputs JSON with the completed reference inventory and digest,
the complete source-component digest (`coordinator_run.py --identity`), typed
bundle bindings, pinned host tools, and the matching fresh platform
partition roots. `inputs.example.json` documents the complete shape. Placeholder
strings in that file are not valid pins or permission to use caches.

```sh
python3 toolkit/scripts/los24/vendor-source/coordinator_run.py \
  --inputs /private/rc1m-inputs.json \
  --out /share/build/rc1m-vendor-source-r1
```

The driver checks the frozen source component and host-tool hashes, builds the finite producer plan, and emits
`plan/diff.json` and `plan/manifest.json`. Missing or ambiguous producers stop
before `mke2fs`. Every input must stay below its declared producer root;
reference extraction roots are rejected. An input symlink cannot escape its
root. Every target ancestor must be an explicit directory, never a symlink.

The plan compares each reference object with its proposed content and metadata.
Only exact committed integration-source changes, generated properties, and
explicit H3 removals get automatic explanations. Every other change needs an
exact `before` object, exact `after` object, and concrete `reason` in the inputs'
`differences` map. Wildcard exceptions and unused/stale exceptions fail. New
native bytes are not accepted just because their category says "source built."
No metadata/label/capability difference is inferred from a content change.

A passing plan allocates a new local populate/readback workspace, by default
`~/A9-build/los24-rc1/kenpachi/rc1m-local-staging/vendor-*`. Override its local
parent with `A9_VENDOR_LOCAL_WORK_ROOT` if necessary. Mount metadata must identify
a supported local filesystem (or tmpfs); NFS is rejected. Disk staging retains
the host free-space floor and budgets both populate and readback trees.

Before population, every staged inode is checked without following symlinks.
Undeclared xattrs, including NFSv4/POSIX ACLs, fail before image creation; present
declared attributes must have the declared bytes. Nothing is silently stripped.
Producer inputs can be read from NFS, but their bytes are streamed into local
files and their host xattrs are not copied. The actual image readback still
refuses unsupported inode attributes independently.

The image and result reports remain under the requested `/share/build` output.
Local working trees, metadata payloads, native logs, and extraction stay local.
`local-workspace.json` identifies the retained workspace, and `assembly.json`
binds its source tree for later validation. Do not move this tree back onto NFS
or delete it before validation; the coordinator owns cleanup, including failed
runs. Complete input tracing must register this exact fresh generated workspace,
not admit a broad private build/cache root.

The assembler creates a new zero-backed ext4 image, populates it from that local
tree, and installs declared numeric uid/gid, complete modes, SELinux labels,
and raw capabilities. No old geometry blocks, journal, inode table, slack, or
free-space bytes are copied. Inode timestamps are normalized to the declared
source epoch; UUID, journal policy, allocation, and inode numbers differ from
the reference by construction. Contents and required inode metadata are read
back from the new image and compared exactly, including hardlink topology.
Filesystem checking must pass. This is logical byte/metadata equivalence with
explicit differences, not a claim that the two whole-image hashes are equal.

## Offline boot-relevant validation

The driver requires `validate.py` before writing a successful final result:

- Real libselinux lookup checks the full raw context for every declared inode,
  using its mode/type and combined plain-text source file_contexts. A new lookup
  filename avoids silently preferring a neighboring compiled cache.
- The Android `host_init_verifier` parses the fresh vendor and corresponding
  platform partition roots, including their passwd/property-context inputs.
- The platform `checkvintf` checks vendor/platform compatibility with the actual
  RC1-G kernel release/config and explicit offline properties. It performs no
  phone property lookup. Supply system_ext/product/odm roots where applicable.
- The existing `scripts/mainline/android/check-hal-needed.py` checks the fresh
  staged vendor against the matching platform, with an explicit pinned readelf.
  This is a static NEEDED check, not dlopen, symbol-version, TA, or runtime proof.

`result.json` exists only after the complete producer plan, image readback,
filesystem check, labels, init, VINTF, and static linker checks pass, with the
source component still unchanged. Its
`full_RC1_tuple_proved` and `hardware_tested` remain false. The coordinator must
still perform paired split-policy compilation/neverallow, signing, manifests,
NOTICE/compliance, privacy/raw/decoded scans, final tuple validation, and device
qualification with the normal release tooling. This entry point grants no
permission for a phone operation.

## Current checks and outstanding execution

Five focused offline test groups pass: native metadata framing, missing/changed
producer refusal and exact materialization, symlink/path/metadata injection,
capability/byte exception binding, and the real complete catalog/source hashes.
The published source scan passes after the documented path/credential fixes.
No native compiler, filesystem builder, image tool, or device tool ran in the
worker. The coordinator completed reference accounting and the synthetic
native rehearsal; full real assembly/validation remains coordinator-owned.
Actual results must be folded into the RC1-M report before
claiming the vendor bootstrap is closed.

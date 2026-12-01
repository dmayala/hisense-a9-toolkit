# Build LineageOS 24 for the Hisense A9 from public inputs

**Status: the full RC1 rebuild is not proved. REL2 R3 and R17 remain open.**
The current release controllers still require private R131/R7 images, retained
native outputs, and a boot ramdisk without a complete public construction recipe.
An export privacy PASS does not establish source closure. Do not use this guide
to claim that an outsider has rebuilt or qualified the full RC1 tuple.

The single source preparation and audit entry point is:

```sh
python3 toolkit/scripts/los24/rebuild/rebuild.py --help
```

This entry point provides a pinned manifest, an actual checked source patch
order, source preparation, and input-boundary checks. It intentionally has no
fake successful `all` command while boot/vendor producers are missing. The
remaining work and exact fixes are recorded in `violations.json` beside it.
A completed source preparation is not a successful Android/kernel/image build.

## Inputs and layout

Use a new workspace. Keep the five public exports as folder trees, not private
Git clones or Copybara caches:

```text
exports/
  toolkit/tree/
  device/tree/
  kernel/tree/
  patcher/tree/
  twrp/tree/
work/                    # new, initially absent
owner/                   # only this builder's stock firmware or backup
```

Only `tree/` is an export input. Sibling Copybara work directories, Git caches,
private controller bundles, and the developer's existing build outputs are not
public inputs. `reference-exports.json` records the source commits and complete
file/symlink tree digests of the five audited H3 trees. The current source changes
need new exports before release; preserve the original H3 dry runs as evidence.
Do not relabel an arbitrary replacement tree with an expected digest.

Owner input availability was measured separately. The corrected selection is
659 entries, including two battery source outputs, and 657 installed paths.
The H3 addition is 74 exact stock-derived paths. The two SQE0x207 aliases and
60-byte ath10k descriptor are public linux-firmware, not owner inputs. Keep
runtime identity, modem/NV stores, calibration, and private RAM acquisition
separate from the build inputs; retain the existing runtime acquisition checks.

## Pinned sources and patch order

The top-level manifest is `scripts/los24/rebuild/manifest.json`. Its companion
`lineage-24-pinned.xml` pins all 1,239 Android projects to full Git object IDs.
It is derived from the successful r5 source manifest (SHA256
`e7aa9ca161e18aeee63413fd0c77789fbca4bca739ad366807b5fdbd73c3376c`).
Normalization removes the private device snapshot (published separately), replaces
eight local project pins with reachable public bases, normalizes GitHub to HTTPS,
and removes the private SSH remote. All 1,239 resulting project attributes match
the earlier public manifest; its canonical bytes and public reachability scope
are unchanged. `r5-source-reference.json` records this comparison. The repo tool and Lineage manifest
repository also have fixed commits. No moving `lineage-24.0` branch is the
release source identity.

The canonical source patch order is `patch-order.json`:

1. Complete `frameworks/av` delta from its public base to the recorded r5 source.
2. Complete `frameworks/base` delta from public base `0b34e53c` to
   `d26fc8d4b80e7fbfa2a854687796928e7795d280`, including the A9Parts getter
   and the later reader/AOD changes.
3. Complete Settings delta from its public base to the recorded r5 source.
4. HealthFitness resource visibility delta from public AOSP commit
   `a292a16a8ac82667b65d763c00fa935cc44e9925` to the recorded local tree.
5. Complete Permission module delta from its public base to the recorded r5 source.
6. Complete `frameworks/native` delta from public base `46018f54` to
   `e0e0ee190cd5e22f3005abdb2935c8cf5192044d`, including the coupled R108/R110
   lifecycle changes. This replaces the older standalone reader guard patch.
7. The exported vanilla user package patch in `vendor/lineage`.

All seven patches passed actual isolated Git index/object checks against those
bases. The shared Android source, index, objects, and build lock were not modified.
The earlier failed attempt to append every old companion patch is retained in
the audit evidence. Those companion patches are hashed in
`companion-patches.json` as reference/history, not applied again after the full
complete deltas. Two of them conflict with the advanced source. Applying only a filename
prefix or silently skipping a conflict is not a valid patch order.

Replay all seven deltas without changing any source checkout, Git index, or
object store (temporary overlays are removed on exit):

```sh
python3 toolkit/scripts/los24/rebuild/verify_deltas.py \
  --android /path/to/public-android-bases --toolkit /path/to/toolkit \
  --device /path/to/device --out /path/to/new-delta-proof.json
```

The original outsider fetch exposed a seventh local head: HealthFitness
`e793a539cb2e62dc5131b9364a3702a65d9442c2`. It is our five-line resource visibility
commit, not the public Android tag. The public tag peels to `a292a16...` above.
The new canonical patch reproduces its exact recorded tree
`7c6a41cd8664655270c6e16842d69040fc9da2f6`. Its hunk matches the HealthFitness
section of the device's consumer-resource-visibility.patch; the Permission
section is already carried by Permission's complete delta. Do not apply that
two-repository companion as an additional patch.

`pin-audit-local.json` records the complete 1,239-project local audit. All declared
remotes match the outsider checkout; 1,238 pinned commits exist in its completed
public-fetch object stores. HealthFitness was the only missing object and local
commit candidate. These are local source/fetch observations, not a new public
reachability PASS. The coordinator runner below checks every corrected public
pin against its declared remote, including seven additional Git dependencies.

The framework/native deltas reproduce the actual r5 coupled source trees.
The clock font is copied separately and the complete OFL notice adds one
intentional published-source file. Other complete local deltas retain their
actual r5 pins. The public recipe deliberately keeps the accepted plain-look
Launcher/overlay policy and public device source layer; it is not a byte-identical
rebuild claim for the private r5 composition. `apply-sources` now checks complete
prepared project trees and A9Parts calls against the prepared IWindowManager
AIDL. Compile A9Parts before starting a full Android build; source checks do
not replace the compiler or the remaining producer/closure evidence. `build/make` is pinned
to its public revision; there is no undocumented build-tree patch in this plan.

`copy-inputs.json` binds the SystemUI clock font to the identical public device
Atkinson Hyperlegible font and its complete OFL text. Its exact file hash was
compared with the recorded framework input. The font is copied as a licensed
source input instead of hidden in a binary patch. Its license is placed outside
Android resource directories.

The plain product uses upstream Launcher3 and the upstream Lineage boot animation.
It does not require the local custom Launcher glyph/wallpaper series, the old
custom boot animation, or a visual asset cache with unproved licensing. Hardware
E Ink resources and Parts remain selected. Licensed OFL fonts remain available;
optional appearance overlays require their complete public assets and terms.
The legacy `a9_eink_server` prebuilt and service remain omitted.

## Audit the currently published trees

Run this read-only command first:

```sh
python3 toolkit/scripts/los24/rebuild/rebuild.py audit \
  --exports /path/to/exports --out /path/to/new-closure-audit.json
```

The audited H3 recipes currently return exit status 1. The report walks their
local Python imports and explicit repository load targets, records their source
hashes, inventories host path literals and unresolved read/process sites, checks
export tree identities and symlink escapes, and reports missing producers.
It covers the release controller, native user build controller, RC1-A assembly,
RC1-G build/swap, and RC1-F packaging/unpacking and their discovered local inputs.

This is a conservative source audit. A literal can be an output default rather
than an input; its classification is a portability hazard, not a claim that the
file was read. Dynamic Python, shell expansion, tools, loaders, and archive
members require full runtime access evidence. Static analysis alone cannot
prove every actual read. Missing traces, unresolved paths, and incomplete
producer graphs must not be converted into PASS.

## Prepare fresh public sources

Create a new source plan:

```sh
python3 toolkit/scripts/los24/rebuild/rebuild.py source-plan \
  --work /path/to/new-work
```

The command writes `fetch-sources.sh` and a manifest-bound workspace marker.
The generated script uses a pinned repo tool (including repo's own bootstrap
revision), the pinned project manifest, no clone-bundle/private object alternates,
and no ccache input.
Run it on the build host as a coordinator step after reserving the required
source/build storage. Do not point it at the shared live Android source tree.
The host toolchain itself must be supplied from a pinned public environment;
the old mutable container tag and package repositories are not a reproducibility
receipt.

Preserve the accepted RC1-L outsider fetch r2 and its workspace unchanged.
Its reachability result applies to the unchanged public Git pins, not this new
recipe identity or a completed rebuild. Use a fresh workspace for a new source
preparation; never relabel the old fetch receipt as a new apply/compile PASS.
This task performed no network sync and did not rerun that consumed attempt.

The same script runs all 1,246 public Git pin checks: 1,239 Android projects,
the Lineage manifest, repo tool, the four upstreams, and nixpkgs. It uses
`git ls-remote` against the declared public HTTPS remote, then an isolated fetch
by SHA when that commit is not advertised. The audit never uses shared/private
object caches. `public-pin-audit/result.json` lists all rows, non-public/invalid
pins, and incomplete checks. DNS, timeout, or transport failures are incomplete,
not evidence that a commit is private. Completed public receipts can be reused
on a retry. `fetch-result.json` must be PASS for this exact manifest before
`apply-sources` proceeds. Full tuple proof remains separate.

After the fresh upstream checkout is present:

```sh
python3 toolkit/scripts/los24/rebuild/rebuild.py apply-sources \
  --work /path/to/new-work --exports /path/to/exports
```

The command requires the committed device source updates in a new export and
refuses the stale H3 product/inventory. It requires the selected clean public
project bases, copies the device
source as a real directory, and stages the exported `owner-lp.cpp` and `Android.bp`
as a native recovery module. It checks every patch hash and refuses conflicts.
It never obtains a helper binary from an old build directory.

Build the vanilla `lineage_a9_gsi-cp2a-user` product, with GApps disabled and the
published upstream test keys. Build `systemimage`, `target-files-package`,
`otatools-package`, `sepolicy-analyze`, and `a9-owner-lp`. The recovery helper
must pass the existing static ELF and native self-tests before RC1-F packaging.
These are native host steps; no native build was run by the source audit worker.

## Kernel, firmware, graphics, and helpers

The manifest pins Linux commit `7b20d05fd38de8e0be168956f6fd241d750c7d69`.
Use the updated public RC1-G recipe and pinned toolchain for two fresh builds:
normal Kbuild Image/modules, exactly the 103 selected module names, the resolved
config, symbol CRC checks, identity-free DTB, and the minimal DTBO. Do not borrow
old objects, generated headers, or Module.symvers. Keep the release LSUI fragment
and all measured config deltas. A successful kernel build does not close the
boot/vendor bootstrap gap described below.

The public firmware build entry point is
`scripts/los24/public-linux-firmware/fetch.py`. It pins linux-firmware tag
20250917, the official tarball SHA256, and both raw firmware hashes. It always
fetches upstream, without a local/private cache fallback. It stages both full
Qualcomm license/notice files and both complete WHENCE sections with the three
public installed paths. The accepted public fetch already passed independently.
H3 already imports the completed public bundle and full notices. Preserve the
single H3 collector, strict render hook, and all other owner exclusions; kenpachi's independent collector remains cross-check
evidence.

Graphics pins are Mesa commit `ddaf85e353442d9d7f192fdcf1823e652e3f2ee3` and
libdrm commit `a8e5e10a873f67f557dc70e5407af4553f35edd9`. The camera pin is
libcamera commit `191e202178f02430b5942397c70d215cdd2056fa`. The published camera
dependency archive hashes and graphics patches remain required inputs. Rebuild
their dependencies, sysroots, provider transport, HALs, and install metadata;
a retained `BUILDINFO`, matching basename, or cached output is not that proof.
`hal-helpers.json` preserves all 26 existing source mappings and their limits.
Do not treat a source mapping with a pending build revision as a clean build.

## Remaining full-tuple blockers and fixes

| Current dependency | Required replacement |
| --- | --- |
| RC1-A private R131 vendor and H3 private R7 vendor | Construct a new vendor filesystem from the selected owner inputs, proved transforms, public firmware, and complete named source/native producers. Do not copy donor blocks, inodes, journal, or slack. |
| Private boot header and ramdisk inherited by RC1-A/RC1-G swap | Publish the full ramdisk member list, init/fstab/file contexts, v2/page4096 header options and mkbootimg recipe; combine them with the clean kernel/DT outputs and run the existing ABL checks. |
| Retained GSI/Cuttlefish compatibility libraries and APEX files | Fetch exact public artifacts with hashes and terms, or build compatible source modules and revalidate ABI. They are public compatibility inputs, not arbitrary owner stock. |
| Incomplete LOS24 producer/metadata materialization | Build every required producing module, apply exact packaging transforms, and compare installed bytes or explicitly qualify the replacement. Retain native NOTICE/compliance graphs. |
| Fixed NDK/Nix-store/QEMU paths and mutable container packages | Materialize a pinned public toolchain closure or immutable container/package snapshot; record every loader/tool input. A whole host `/usr` or `/nix/store` is not an approved source root. |
| Private reports, donor result JSON, and clone Git metadata | Replace them with public source/producer receipts and explicit workspace paths. Bare export trees do not provide the private clones' Git history. |
| One developer's identifier selection | Supply the builder's owner-local selection and retain the same final privacy checks; never ship its values in reports. |

The current H3 compliance preview binds 227 of 259 producing-module rows; only
five retained outputs were exact producer-byte matches in that preview. Remaining
module materialization, API/linker/runtime checks, independent notice exceptions,
and final image validation still block release. None is waived by this source
manifest or by selecting plain visuals.

## Check actual file reads and declare proof

For each manifest stage, collect a complete private host trace with
`collect_reads.py --stage ... --cwd ... --strace /pinned/tool/strace --out NEW -- COMMAND`.
It traces filesystem/process calls, reconstructs fork/working-directory state,
uses resolved FD paths where available, and refuses unsupported, truncated, or
unfinished records. Keep its raw trace and normalized events private. Never
commit trace contents or print identifier values.

Collect stages in an isolated build with immutable export/upstream roots,
owner-local inputs, a new output workspace, and network disabled after verified
upstream acquisition. The collector is a recorder, not a filesystem/network
sandbox or an upstream authentication mechanism. Its command must be host-only;
this guide grants no device or partition operation.

Merge all stage event arrays into an access inventory with the exact stage IDs
from `manifest.json`; `collector_complete` must be true only when every collector
completed without an unresolved event or a failed stage. `check-reads` rejects
an empty or partial stage set. Bind exports to the frozen tree digests, and each
upstream tree to its manifest source commit/archive pin and materialized tree
digest. Owner input ownership is the builder's declaration; it is not inferred
from a directory name. Broad host roots, overlapping outputs, symlink escapes,
unknown paths, and changed source pins fail.

```sh
python3 toolkit/scripts/los24/rebuild/rebuild.py check-reads \
  --events /private/all-stage-accesses.json \
  --bindings /private/input-bindings.json --out /private/new-read-boundary.json
```

Even a read-boundary PASS is explicitly **not** a full rebuild PASS. To close R3
and R17, also provide verified upstream acquisition receipts, every producer and
transform receipt, source/device API compatibility, two clean build comparisons,
and the existing combined policy, linker/ABI, NOTICE, identity, signing, image,
ABL, and final tuple checks. Package RC1-F from these newly built artifacts and
the newly built helper. Keep owner-completed images and installer files local.
Do not publish a manifest-only, source-only, cached-image, or incomplete-trace
result as an outsider rebuild.

The bindings file has this shape; replace tree digests with the verified
materialization digests, and include all five frozen exports:

```json
{
  "exports": {
    "toolkit": {
      "path": "/inputs/exports/toolkit/tree",
      "expected_tree_sha256": "from-reference-exports.json"
    }
  },
  "upstream": {
    "linux": {
      "path": "/inputs/upstream/linux",
      "source_pin": "7b20d05fd38de8e0be168956f6fd241d750c7d69",
      "expected_tree_sha256": "from-verified-upstream-materialization"
    }
  },
  "owner": "/inputs/owner",
  "fresh_work": "/outputs/new-work"
}
```

The example strings are placeholders, not valid hash exceptions. Export pins
must match the frozen public manifest; an upstream component name and source
pin must occur in the top-level manifest. Its materialized tree digest alone
is not proof that it came from that upstream source: preserve the acquisition
receipt as well. Input and output roots must not overlap. The original H3
reference lock must be replaced through a reviewed release-source/export freeze
when the new source layers are integrated, never by accepting arbitrary host
cache trees.

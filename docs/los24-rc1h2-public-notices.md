# RC1-H2 public distribution and owner inputs

H2 does not claim a complete release NOTICE PASS yet. The retained-r7 preview
has 595 owner-supplied file rows (including aliases), 184 covered public rows,
609 unresolved vendor rows and nine unresolved boot objects. The public kit,
complete OTA and final publication remain blocked by the unresolved public rows.
This is independent of the running r4 user build and RC1-G clean kernel build.

`notices/owner-inputs.json` records all 585 RC1-D selections: 583 installed
outputs plus two battery source inputs. It retains stock source hashes,
installed transformed/generated hashes and acquisition provenance. These are
owner-supplied inputs acquired locally with RC1-F, not files we redistribute.
No licence or NOTICE claim is made on the owner's firmware. D's requested
worker report path was absent; the complete coordinator copy at
`runs/los24/rc1d-owner-extract.md` was used. RC1-F's `e59c26ce` branch is merged.

The private assembled vendor's NOTICE report classifies those files separately.
A matching hash at another filename also becomes owner-supplied. Four actual
nonempty stock aliases were found outside D's designated paths: `libdiag.so`,
`libdrmfs.so`, `libkeymasterutils.so` and `libqtikeymaster4.so` under `lib64/`.
Public preparation removes them too. Hashes written as provenance text do not
constitute firmware payload bytes.

`public_package.py prepare` requires the exact existing complete-tuple validation
(including notices=PASS). It creates a **vendor base**, removes owner files and
hash aliases, preserves restoration metadata, regenerates public-only coverage,
scrubs freed blocks and runs fsck. It copies the unchanged selected SYSTEM,
plain secure boot and minimal DTBO. It includes corresponding public source
bundles, the owner provenance and an explicit completion recipe. It does not
copy the private full vendor, target-files, OTA or RC1-F installer ZIP into the
public kit. The incomplete vendor base must not be flashed.

`owner_scope.py` hashes actual output files and recursively opens ZIP/APK/APEX,
CAPEX's nested APEX, gzip, tar, boot blobs/ramdisk cpio and ext4/EROFS filesystems.
Filesystem decoding requires the coordinator's tools. Opaque OTA operation
streams, sparse images and malformed ZIPs are refused. Public preparation scans
both staging and the final public ZIP; any owner source/output hash is FAIL.
An ext4 first zero block must not be mistaken for an empty tar; this is covered
by the negative control. Deletion is supplemented by free-block scrubbing.

The rule currently includes SHA256(empty), because D includes eight empty owner
entries. No zero-length exception has been authorized or implemented. This also
rejects unrelated empty files in SYSTEM/source archives. The coordinator must
settle this literal-rule conflict before a public artifact can pass. Designated
owner paths remain excluded under either interpretation.

`public_package.py restore` takes the public base and an owner's **installed-form**
vendor tree, refuses different hashes, restores the exact recorded inode
metadata, checks the full regular-file inventory and regenerates the combined
public/owner coverage. D's ELF transforms and generated outputs must already
have run; RC1-F `unpack-owner.py` by itself proves source forms. Owners keep the
resulting vendor and installer private. Final full-tuple native checks and
RC1-F/RC1-B installer qualification remain required. Existing F image admission
also needs to accept the release's explicit zero trial flags and use padded
transport DTBO; H2 has not changed its recovery or partition code.

`coordinator-release.py all` now ends at public-kit preparation. The complete
OTA path is an explicit `ota` phase with `--owner-local` passed to `package.py`.
The current test identities, vanilla SYSTEM and secure/plain-boot policy remain.
The original frozen r4 clones/controller are untouched.

## Real attribution established

Eight installed binaries have exact source/output build evidence: BT identity,
owner mount helper, Wi-Fi lifetime and sandbox, USB state observer, attestation
filesystem observer, audio-route shim and camera capture tool. Coverage retains
their verbatim source headers/full text and the full pinned NDK27 runtime and
toolchain notices. `owned-source-map.json` maps 26 helper/compat/public-HAL
origins and clearly marks the remaining evidence gaps. A matching current source
file was not used to approve the camera import shim: its old transport receipt
has a different installed binary hash.

The public Cuttlefish 15581820 target-files ZIP was fully SHA256 checked against
`c39a1a06f16648623f97171c297fce00b9ff1e8539b3aefd83ceb6634b1d43cb`.
177 retained public file rows match exact ZIP member bytes and their upstream
generated NOTICE records (one is the original NOTICE itself, excluded from the
rendered coverage inventory). Renamed copies are matched by hash. This is actual
public prebuilt/source-distribution attribution, not a filename-only inference.
The full original NOTICE bytes remain archived; form feeds are only presented
as newlines in XML/text presentation. There are 109 complete verified texts,
2,573,779 bytes, including these upstream records.

`strace` is removed from the release tuple. Its unused prepare argument/pin,
tool lock, SHA256SUMS and session manifest are updated together. This patches
only the pinned accepted r7 daily controller. The historical trial controller
in source still uses tracing and is not substituted into the release. Native
`a9-wifi-lifetime`, mutable admission and regulatory `iw` operations remain.

IW is functional. Its exact retained binary and immutable Nix derivations for
iw6.17/libnl3.11/musl1.2.5/GCC14.3 were recovered. Source archives are not cached.
The collector realises only fixed source inputs, retains full texts, complete
corresponding source archives, musl patches and build configuration. The importer
requires all dependency texts and pins before adding coverage. It adds source
archives to the public package manifest; collection alone is not notices=PASS.

## Coordinator host steps

No device access or push occurs. The H export failed email=6; device/TWRP/patcher
passed. Kenpachi's `eccfbb21` fix is merged into `rc1-integ` at `20718037` with
the exact upstream scopes and H's Mesa text exception both retained. Its fresh
rerun bundle is separate from the original failed evidence:

```sh
COORDINATOR-RUN: python3 /home/user/A9-build/los24-rc1/toshiro/rc1h-exports-r2/coordinator-exports.py --out /home/user/A9-build/public-release/dry-rc1h-r2
COORDINATOR-RUN: python3 /home/user/A9/local/rc1/toshiro/h2/A9/scripts/los24/release/collect_iw_notices.py --out /home/user/A9-build/los24-rc1/toshiro/rc1h2-iw-notices
```

After collection, the worker can read and import the verified bundle with
`import_iw_notices.py`. Import changes recipe metadata: commit, restage and rerun
export/assembly against fresh pins. Never modify an active frozen recipe.
The staged H2 bundle is for review and continued work; its native assembly still
produces INCOMPLETE coverage until the remaining public attribution is resolved.
The active r4 output is consumed only after its completed system-build.json;
no restart or mutation of r4 is part of this procedure.

Host validation: all 32 release tests PASS, including five focused H2 groups.
R7 preview R9 PASS (65 services, 88 actions, 19 helper-loop files). All 109 texts
also reload by hash from the generated supplement without external source-cache
reads, supporting owner-local regeneration. Native image/policy/APEX checks,
public archive exclusion and final SYSTEM notices await coordinator execution.

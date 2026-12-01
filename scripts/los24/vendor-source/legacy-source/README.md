# Legacy vendor source producers

This prepares **12 finite destinations from 9 public source producers**, with no
source acquisition gap. Native compilation and ABI acceptance have not run.
`integration-plan.json` names the exact rows and outstanding acceptance work.
This is not an old-binary rename, VNDK generation preference, or r7 byte match.

`source-stage-map.json` pins 886 regular Git source blobs, public
project revisions/URLs, and nine explicit staging recipes. `stage.py` verifies
every source hash/size and every recipe before writing one fresh explicit output
directory. It runs no compiler, network operation, lock, device tool or source
mutation. A previously staged export is portable: `--verified-export` verifies
the same source hashes without requiring historical Git objects.

```
python3 stage.py --source-root /explicit/public/android --out /private/fresh-stage
python3 stage.py --source-root /private/fresh-stage --verified-export
python3 -m unittest discover -s . -p test_legacy.py -v
```

The source-root projects may be immutable Git object stores; checkout contents
and HEAD are irrelevant. Old objects must be available by exact revision. A
partial/shallow current snapshot alone cannot supply the historical objects.
`public-history-proof.json` records both old revisions as ancestors of the
public r5 manifest heads, with local configured public remotes and tree IDs.
This is local provenance evidence, not a fresh remote reachability claim.

## Build integration owned by the coordinator

Copy the staged `Android.bp`, `libexif`, `libnl`, `libion`, `wifi-iface` directories to one fresh isolated Soong namespace selected by the
coordinator. The staged `evidence/.find-ignore` marker prevents Soong and Kati
from discovering the pinned evidence build files. Keep that marker with the
evidence directory, or keep evidence entirely outside the source tree. Keep
`hardware-interfaces` outside the isolated namespace.
The HIDL overlay must instead go to the original
`hardware/interfaces/configstore` path because `android.hardware` has an
existing HIDL package root. Apply `configstore-current.patch` under the exact
pinned `hardware/interfaces` project; it restores five genuine historical API
hash entries without replacing other frozen hashes. The coordinator owns its
source lock, source restoration and any actual build.

The 9 module targets and expected SONAMEs appear in the source-stage map.
Request their **arm64 vendor** variants and genuine license metadata, not host,
platform, arbitrary prebuilts or a second moving output tree. Use the actual
Soong resolved output/metadata paths to extend the common native runner and
NOTICE graph. No production resolver or adapter is changed here.

* libion explicitly compiles public `ion_legacy.c` with `include_legacy` and
  its pinned kernel UAPI. It supports historical handle APIs; `legacy_impl`
  product defaults are not consulted. Three destinations share this candidate
  only after every destination's consumer namespace passes ABI checking.
* libnl and libexif preserve their upstream compiler settings, source lists,
  headers, sanitizers and full licenses, with isolated module identities and
  explicit original SONAME stems. Two libnl copies remain finite aliases.
* libwifi-system-iface compiles the pinned public `interface_tool.cpp` and
  public interface header, preserving upstream flags and libbase dependency.
* Configstore restores public HIDL 1.0/1.1 and utils from
  `3ca78bd10da8778d5db8434176274ebe8e028c0e`, the parent of its public removal.
  Original HIDL module names, frozen hashes and source are retained.
* The two `_ndk_platform` candidates whole-archive the exact public frozen V1
  generated static AIDL modules into fresh expected-SONAME shared libraries.
  graphics V1's genuine frozen import is common V2. Staging checks that frozen
  common V1/V2 NativeHandle package and field definitions match exactly after
  comments/whitespace are removed. Public frozen snapshots and generator
  Blueprints are pinned as evidence. This verifies the parcel data contract;
  native generated C++ headers/layout and consumer imports still need checking.

## Native acceptance remains explicit

`abi_check.py --contexts contexts.json --readelf /explicit/llvm-readelf` inspects
only explicit regular new ELF files. `contexts.json` maps each independent
linker namespace name to its complete receipt-bound native file paths,
including consumers and system runtime providers. It refuses absent
DT_NEEDED providers, duplicate SONAMEs, non-AArch64 ELF, missing strong imports
and wrong symbol versions. Undefined weak imports are optional. A default
export `foo@@V1` satisfies `foo` and `foo@V1`; `foo@V2` does not satisfy V1.
Every alias destination must be checked with its own consumer context.

This link check is necessary but cannot prove C++ object layout or runtime
behavior. In particular the AIDL wrappers and C++ interface consumers
must also be tied to their public generated-header/source ABI contract. The
integration plan leaves all aliases unaccepted until these checks and actual
native build/receipt/NOTICE binding complete. No positive native pass or
compatibility claim is manufactured from source availability.

## Licenses and changes

Source blobs are read verbatim from regular Git files; symlink sources are not
silently treated as license text. Upstream libnl COPYING, libexif COPYING and
NOTICE, and all source copyright notices
are included in the stage. libion, Wi-Fi and HIDL use Android Apache 2.0; the
full public build/soong Apache license text is included under
`evidence/licenses/Apache-2.0`. Configstore inherits the pinned parent project's
`hardware_interfaces_license`. Generated AIDL wrappers declare
`Android-Apache-2.0`. The common NOTICE producer must bind actual native
meta_lic records to these source/license inputs.

All recipe changes are reviewable under `recipes/`; the immutable original
BluePrints remain available from the source revisions recorded in the map.
The full payload is a fresh source build input, not a private binary cache.

All authored legacy libraries are vendor-only, 64-bit producers. Their temporary
install directory is `vendor/lib64/a9-legacy`, avoiding collisions with platform
modules; finite materialization retains the original 12 destinations and SONAMEs.
The two restored HIDL interfaces disable Java and select64-bit builds. Their
upstream generator forces additional core/product/recovery/host variants; those
exact counterparts are documented build artifacts, never selected release inputs.

ClearKey CAS is rebuilt from the pinned current LOS source and uses the vendor-available platform protobuf 6.33.5 full/lite modules. The legacy 4.25.8 source and recipes are no longer staged. Libion and configstore sources and ABI settings are retained for their closed consumers. Platform protobuf and ClearKey retain their genuine native license metadata and full NOTICE closure.

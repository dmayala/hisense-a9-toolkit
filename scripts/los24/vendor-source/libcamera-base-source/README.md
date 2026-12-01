# libcamera-base finite producer extension

This closes one source-producer selection gap for
`vendor/lib64/a9-camera/libcamera-base.so`. The library is a sibling of the
already accepted RC1-J `libcamera.so`, built by the same native Meson graph
from public libcamera v0.7.2 commit
`191e202178f02430b5942397c70d215cdd2056fa` and the same ten-patch stack.
This worker has neither read/copied the binary nor run a compiler.

`producer-plan.json` names the complete accepted source-archive, native-evidence,
recipe and license closure for the libcamera component. The native SHA manifest
records base `cd51edff7cbb09cf9444e51a34c2d5dbeba10c80eb1b41396eef8ed1a3290028`
and accepted sibling `44133b241dfaa1af8be00e73bebaa2bdf11537b36e9720a5cb4a59445276d26d`.
The accepted native Ninja graph defines `src/libcamera/base/libcamera-base.so`
with SONAME `libcamera-base.so` and links the accepted libcamera library against
it. Its compiler is NDK 27.0.12077973 / AArch64 Android API 30 with static libc++.
The recorded patch digest and concatenated published patches both equal
`248cfd79d7196105ce786f03bf40e2b8ff99695a6358435dae918c701c2e7c86`.
This proves a finite existing native-producer component selection. It does not
by itself prove the output's actual dynamic ABI or runtime interoperability.

## Coordinator produce phase

First run:

```
python3 produce.py --binding-root ACCEPTED_RC1J_BINDING
```

This reads only the accepted receipt, source archives, evidence and notices;
it does not read any payload. The root can transport that accepted collection
to any directory. Every declared input is checked by SHA-256. No original
private cache location is a required source input.

Then the coordinator obtains the retained native candidate through its owned
producer collection, and runs:

```
python3 produce.py --binding-root ACCEPTED_RC1J_BINDING \
  --artifact EXPLICIT_NATIVE_CANDIDATE --out FRESH_OUTPUT_FILE
```

That operation refuses any candidate except the exact native-manifest SHA and
an ELF64 little-endian AArch64 shared object. It creates a fresh file only.
Root must inspect actual SONAME/DT_NEEDED/ABI against the accepted sibling,
create a NEW qualified FOSS binding for this target, and integrate final NOTICE
coverage and unified runner. Do not mutate the accepted RC1-J receipt or label
this retained selection as a fresh rebuild. No owner-cache input policy expands.

## Outsider public rebuild

The complete portable public source recipe is published under
`public-recipe/libcamera/build.sh`, with fetch.py, public dependency URLs and
hashes, all ten patches, retained-version.cpp and patch-origin metadata. The
original native recipe identity is toolkit commit
`5fe80a5a6743be5cc50648303e42701ea704ad43` (exact SHA in the plan).
`build-portable.sh` expresses its workspace and NDK location as explicit `A9_CAMERA_ANDROID_OUT` and `ANDROID_NDK_HOME` variables.
It preserves original Meson options, Android HAL/CPU ISP configuration, NDK
flags and patch order. It is supplied for public reproduction, not executed or
claimed to produce byte-identical output by this task.

An outsider supplies NDK 27.0.12077973 from the public Android NDK release,
Meson, Ninja, CMake, pkg-config, Python with pyyaml/jinja2/ply, Make and the
usual autotools host utilities. With a fresh workspace, run the published
fetch.py `--out WORKSPACE` to fetch pinned public sources, then set those two
explicit variables and invoke build-portable.sh. Network fetch and compilation
are coordinator/user work; this source-only worker ran neither. The library
is produced at `WORKSPACE/build/src/libcamera/base/libcamera-base.so` and
installed under the original vendor layout. The full original Android recipe
is retained because changing to non-HAL Meson options would create a different
native configuration; no such configuration is presented as the accepted ABI.

Public source: https://git.libcamera.org/libcamera/libcamera.git

## Licensing and checks

libcamera core/base uses LGPL-2.1-or-later. Preserve the complete component
license/copyright/source archive closure listed in the plan, including the
upstream and modified source archives and public recipe archive. All copied
notice/copyright text is verbatim from the accepted source component, checked
by its accepted hash. No license symlink bytes are substituted for full text.
The broader component notice set is retained conservatively; root owns the
final NOTICE ledger. Source declarations retain upstream SPDX headers.

Validation: exact accepted closure/patch/native graph selection verified;
source-only fixtures pass. Fresh native build, payload selection, actual ELF
inspection, new binding creation and device/runtime qualification are pending
coordinator work. No LOS lock or shared source mutation occurs here.

Raw native build.ninja and host-specific original recipe bytes remain exclusively
in the accepted private binding collection. Public producer_evidence/native_recipes
replace original_path with its exact UTF-8 SHA-256. Both intake and producer
verification normalize only that field, preserving every other field and the
full raw-file SHA. The private original recipe is also transformed mechanically
to the public portable script during verification, so no compiler flag or patch
change is hidden by origin-path normalization.

Machine build/install logs are verified by their exact accepted private evidence
hashes. Public source verification does not require duplicate local `.log` files;
all source recipes, patches and notices remain published and hash checked.

# Native audio and vendor flag batch

Apply the two patches in numbered order at the pinned LOS root with
`patch --batch --fuzz=0 -p1 -i PATCH`. `source-input-map.json` records exact
upstream revisions, source hashes, before/after hashes and patch hashes.
Reverse in reverse order, verifying the original hashes, before restoring the
platform source selection. The published changes replace the old binary audio
transforms with source changes.

Build `com.android.hardware.audio` and the vendor arm64 `libtinyalsav2`
variant through the existing LOS native graph. Extract only
`bin/hw/android.hardware.audio.service-aidl.example` from the newly built APEX
payload into the loose `android.hardware.audio.service-aidl.a9` destination.
The patched APEX is an intermediate; retain the separately qualified unpatched
APEX as the shipped container. The loose tinyalsa library comes from
`external/tinyalsa_new`, with its actual `meta_lic` recorded.

`batch1_native.py` is a coordinator-only site runner. Its hash-pinned plan
supplies all host locations, source/controller/tool pins, exact targets and
output paths. Default and `--check` validate inputs without acquiring the lock,
selecting sources, launching a container or creating outputs. `--execute`
requires a fresh output and local CID file. It acquires the existing LOS lock
without waiting or breaking it, selects the reviewed source plan, verifies and
applies only the two patches, and runs one native build in the pinned existing
container with network disabled. Only its owned container may be stopped.
Container termination precedes source restoration. Failed or uncertain cleanup
retains the owner marker for the coordinator.

The same build exports four native vendor aconfig stores and their exact cache,
summary, generator and source trace. See `../generated-file-recipes.json`.
These are native r5-context products; final relocated-module cache coverage and
complete license closure remain prerequisites for the final vendor. The runner
explicitly refuses to manufacture a final NOTICE. It produces six payloads,
source notice snapshots, metadata, a typed native receipt and binding only.
No compiler, runtime, ABI or hardware success follows from preparing the runner.

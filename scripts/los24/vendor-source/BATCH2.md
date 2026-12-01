# Vendor source closure: second batch

This batch prepares thirteen native products: six A9 platform HALs, Qualcomm
BootControl, hostapd, two ICU libraries, the preferences DEX JAR and two resource
overlays. Runtime sources and resource values retain their published behavior.
`platform-hals`, `platform-extra` and `project-resources` contain finite source,
interface, module, notice and staging maps. Historical binary-only references
remain comparison evidence; this batch makes no byte, ABI or hardware claim.

`batch2_native.py` is coordinator-only. Its default/`--check` path verifies pinned
sources, tools and controls without taking a lock, switching sources, starting a
container or creating the native output. The site plan pins a fresh output,
local CID, the completed predecessor receipt, the existing container image and
all source inputs. `--execute` takes the existing LOS lock without waiting or
breaking it and stages sources into a temporary copy of the pinned device tree.
Namespace additions go into `gsi/lineage_a9_gsi.mk`, which the selected GSI
product actually inherits. Other product files and shared repositories retain
the reviewed selection/restoration procedure.

One cached build uses two Make invocations: `m nothing` generates the staged
Soong graph; a strict provider selection then supplies the eleven native modules,
their actual license metadata and host apksigner to the compilation invocation.
Each provider must match its planned module, installation path and module-local
arm64/common metadata prefix. RRO installation has only two explicit permitted
layouts. No filename/cache search supplies substitutes.

The overlays use the already selected public test certificate. The runner checks
the default certificate path and verifies both actual APK signatures with the
freshly built host apksigner. Copied output hashes and signer identities must
match those verified files. The preferences output must contain the expected DEX
entry point. ELF checks require arm64; ICU members additionally require their
exact SONAMEs. ICU is extracted only by the coordinator from the hash-verified
completed r5 target_files archive, through its exact i18n APEX and payload members.
No old vendor or other donor image supplies new products.

The owned container must terminate before restoring the staged device and
Lineage sources. Uncertain cleanup retains the owner marker. The finite intake
accepts only the thirteen typed, plan-bound products after source restoration.
Missing completion remains pending; changed source, metadata, tool, native or
signature provenance fails.

`notice_graph.py` captures static metadata dependencies and complete pinned
source license texts under the coordinator's lock. It preserves every license
condition, records skipped dynamic edges, and refuses unknown syntax, annotation,
path/hash changes or forbidden conditions. Missing graph/text inputs are explicit
pending rows. Git license aliases resolve through recorded immutable blobs rather
than copying link text. In particular the WPA LICENSE alias carries the full
README license and COPYING, and ICU carries its full root LICENSE.

A captured static graph is preparation for final NOTICE, not license approval.
Final coverage still needs every selected destination, including unresolved
producers, source copies, owner dispositions, kernel and external FOSS records.
The runner keeps final NOTICE refused and generates no empty vendor notice from
the GSI database. Consumer ABI, combined-work license compatibility, final cache
coverage, assembled image checks and hardware qualification remain pending.

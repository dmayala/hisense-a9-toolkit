# Six A9 platform HAL source producers

This directory prepares GNSS, radio, sensors, thermal, USB gadget and vibrator
for one later coordinator-owned cached LOS build. No target was compiled or run
by this worker. The runtime sources are staged byte-for-byte from toolkit commit
`a146bad0e93f9d31cdfd8515ddc38658c63c1f96`; no source patch, runtime default,
init service, VINTF fragment or device operation is introduced.

`source-stage-map.json` describes every compiled source, local/transitive header,
historical recipe and license/provenance input, including size and SHA256.
The historical recipes are provenance only and **must not be executed**: several
fetch unpinned branches, use private cache/image defaults or stage unrelated
kernel/runtime artifacts. Radio's complete 38 compilation units and 44 headers
are included, rather than treating its catalog's single service.cpp as complete.
Sensors includes its original three GPL-2.0-only SNS protocol C units and headers.

`Android.bp.in` supplies six uniquely named vendor arm64 modules in a dedicated
Soong namespace. Copy it as `Android.bp` using `stage.py`. Local include paths are
relative to that destination; no absolute host include path is emitted. The
coordinator's selected temporary product must export the stage namespace in
`PRODUCT_SOONG_NAMESPACES`. The planned namespace is
`device/hisense/hlte556n/rc1m-batch2/platform-hals`.

| Module | Installed stem | Frozen generated code |
| --- | --- | --- |
| a9_rc1m_gnss_service | android.hardware.gnss-service.a9 | Existing manual wire implementation; Binder NDK only |
| a9_rc1m_radio_service | android.hardware.radio-service.a9 | radio + config/data/messaging/modem/network/sim/voice V4 NDK |
| a9_rc1m_sensors_service | android.hardware.sensors-service.a9 | sensors V3, common V2, common.fmq V1 NDK |
| a9_rc1m_thermal_service | android.hardware.thermal-service.a9 | thermal V3 NDK |
| a9_rc1m_usb_gadget_service | android.hardware.usb.gadget-service.a9 | usb.gadget V1 NDK |
| a9_rc1m_vibrator_service | android.hardware.vibrator-service.a9 | vibrator V3 NDK, PersistableBundle platform header |

All destinations are `vendor/bin/hw/<stem>`. Generated interface code is linked
statically, as in the original recipes. The radio service keeps platform shared
libc++ and libbase; the other five keep static libc++. All use r5 libbinder_ndk;
five also use liblog. Soong supplies the selected public Bionic/libc++ compiler
sysroot and the original C++17/C++20 language settings. No `--allow-shlib-undefined`
escape is added. Compiler/platform differences can affect bytes and must undergo
the normal ELF/ABI and device qualification; source identity alone proves none
of those properties.

`platform-dependencies.json` pins the corrected r5 manifest, project revisions,
359 source/declaration/header/generator files, and all 14 frozen interface
hashes. `include-trace.json` maps 585 includes to staged project headers, frozen
AIDL definitions, pinned Binder/log/base headers, or the selected standard
sysroot. There are no unresolved project/generated-interface headers. Standard
headers' full transitive closure still comes from the real native compiler
depfiles and license graph, which the coordinator must retain.

Exact frozen module names matter: USB V2, vibrator V4 or radio V5 would change
the implementation contract. At pinned system/tools/aidl revision
`9a94664f74536bf28010207fd1804b04c6435e2c`, frozen modules use their own source
`.hash`. `always_use_unfrozen` affects the previous-API fallback only when
`g.hashFile == nil`, so it does not upgrade these explicitly frozen module
versions. Generator source is included in the dependency pins.

The immutable H3 owner-source map and distribution policy at commit
`b50e4c4ab1d0520643293706db0868d8bae2cc39` record the project Apache grant for
all six original executables. The two `*-hal-extract.json` files retain the six
selected rows plus the whole source-file hashes; staging also retains the exact
whole provenance files. This grant covers project-owned wrappers without
inventing inline copyright attributions. The sensors source's GPL-2.0-only
notices and complete license text remain additive and visible in Soong metadata.
This preparation does not resolve combined-work license compatibility or create
a complete final vendor NOTICE. Transitive platform notices and actual native
`meta_lic` remain required before distribution qualification.

## Coordinator API

Import `stage.py`, then call:

```python
stage.stage({"toolkit": toolkit_git_or_export,
             "h3-toolkit": h3_git_or_export}, fresh_explicit_stage_directory)
```

`load_payload(repositories)` verifies without writing. `verify_platform(root)`
checks only immutable Git blobs at the pinned r5 revisions, never native output.
The API reads regular Git blobs at the full revisions, or regular contained
export files with matching hashes. It validates all sources/recipes and the
blueprint before creating the fresh destination. Source/export roots are
explicit; there is no private cache fallback. It neither acquires nor modifies
locks, product files, platform sources, output caches or existing stage roots.

The coordinator stages under its own existing exclusive LOS lock after the
current batch1 build terminates, adds the namespace to its temporary product,
and builds these six module names alongside the other selected batch2 targets
in one invocation. Resolve outputs from that fresh native graph/module-info,
requiring one actual vendor arm64 provider, exact module/stem, and native
`meta_lic`; map the six stems to the exact destinations above. Paths in the
map are hints for r5's `generic_arm64` product, not permission to consume old
installed files or guess another variant. Preserve actual commands, source
selection, compiler depfiles, generated-source hashes, ELF linkage and license
metadata. The coordinator owns terminal build cleanup and source restoration.

Focused fixtures: `python3 -B test_stage.py` (four groups; pure Python, no compiler).

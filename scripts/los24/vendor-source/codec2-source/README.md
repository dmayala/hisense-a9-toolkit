# HIDL1.2 Codec2 native source producer

This producer stages the three A9 Codec2 outputs from public source for the
coordinator's single cached LOS build. It does not run a compiler, acquire a build
lock, extract any image, copy a donor library or execute target code.

The public base is `external/v4l2_codec2` commit
`ab5dc8dd3e29a932d65c3eda1aefc5a29e0660b3`. Exported Git/Gitiles file contents
match the preexisting source lock tree SHA256
`62eea438d8a7a2999b7d944dd7ef8bbbe1bfae9af289a2599becca1dce346086`.
The commit can be acquired from the immutable public Gitiles URL in
[source-pins.json](source-pins.json); a matching content-checked archive is
accepted, so a private Git database is not required. Gzip headers and archive
metadata are intentionally outside the content-tree digest, matching the
original source recipe. Archive aliases/special files are refused.

All fourteen original patches are published in `patches/`, with exact hashes.
There is no transport rewrite and no functional patch reduction. This preserves
Venus node discovery; conditional device-backed codec registration; SPS crop;
header-dependent CAPTURE setup; bounded MMAP/CSD input; explicit HIDL pooled
ByteBuffer buffers and retry counters; stride-aware allocation; RGB Surface
presentation; AVC/HEVC encoding; stall diagnostics; negotiated input sizeimage;
and CPU-readable encoder input. Runtime limitations and prior qualification
scope still apply; source replay proves none of these features on new binaries.

The newer public LOS `external/v4l2_codec2` HEAD `6685af1c...` uses AIDL
`AServiceManager_addService`, so renaming its modules would not implement this
contract. The selected older service uses `codec2/hidl/1.2/ComponentStore.h` and
`registerAsService`. Staging explicitly checks this transport.

## Staging

Supply an empty private destination and the coordinator-qualified source root:

```sh
python3 scripts/los24/vendor-source/codec2-source/stage.py \
  --archive /absolute/public-v4l2-codec2-export.tar \
  --platform-root /absolute/qualified-platform-source-root \
  --dest /absolute/private-staging/codec2-source
```

`platform-dependencies.json` pins exact source interface, native Blueprint and
license bytes from the selected public platform projects. Every listed file is
checked before staging; absent or changed dependencies fail without selecting
an arbitrary alternate API. A root containing only the listed source proofs is
sufficient for a staging rehearsal, but is not a complete build source checkout.
The coordinator must qualify complete projects, generated HIDL providers,
transitive modules and toolchain inputs through its existing source plan.

Staging applies each patch with `--fuzz=0`, records its log, retains upstream
Blueprints under `provenance/blueprints/*.txt`, and replaces them with the
provided native recipe. The resulting root goes at
`device/hisense/hlte556n/rc1m-batch3/codec2-source`. Add that namespace to the
coordinator's existing namespace imports. Build these module names together:

| Native module | Installed target |
| --- | --- |
| `a9_rc1m_c2_plugin_store` | `vendor/lib64/a9-video/libc2plugin_store.so` |
| `a9_rc1m_v4l2_codec2` | `vendor/lib64/a9-video/libv4l2_codec2.so` |
| `a9_rc1m_c2_hidl_service` | `vendor/bin/hw/android.hardware.media.c2@1.2-service-v4l2-64` |

`source-stage.json` supplies provider, installed-path, intermediate and native
`meta_lic` hints. Resolve actual unique arm64 providers and metadata from the
fresh native graph; do not use a guessed intermediate as successful evidence.
The recipe has `vendor: true`, `compile_multilib: "64"`, platform `libc++`, and
C++17. It never changes NDK libc++ namespaces. Its two local shared-library
stems preserve the names consumed by the service and the C2 plugin loader.

The codec module compiles all original `common`, `components` and `v4l2` source
groups into `libv4l2_codec2.so`; plugin-store sources remain a distinct library.
Native `libcodec2-hidl-defaults` supplies HIDL1.0/1.1/1.2 service support. Direct
public dependencies also include `libcodec2_vndk`, `libcodec2_soft_common`,
`libsfplugin_ccodec_utils`, `libstagefright_bufferpool@2.0.1`, the bufferqueue
helper, stagefright foundation, libchrome, libyuv, UI/nativewindow, HIDL/base,
libhardware, libcutils, liblog and libutils. `libcodec2_internal` and
`libgtest_prod_headers` supply the existing private/platform header interfaces.
No source is changed to AIDL bufferpool2 ownership.

## Source, ABI and distribution boundaries

The selected platform still declares HIDL1.2 and `C2PooledBlockPool::VER_HIDL`.
Exact required declaration/header hashes are recorded, but this is not compile
or ABI proof: the first native build may expose changed internal APIs, vendor
variant availability or visibility. Such a failure must be reported verbatim;
no donor ELF fallback, generic version relabel, or fabricated success receipt is
permitted. The existing integration producer owns init, media XML, properties
and seccomp policy. This recipe installs only the three assigned native files.

The private `a9-video` runtime dependency closure must come from qualified native
source providers; native `DT_NEEDED` collection and the existing loader path
remain coordinator work. In particular, a system/APEX donor closure from the
old standalone NDK recipe is not an input to this producer. Platform libc++ is
an `llvm_prebuilt_library_shared` provider in `prebuilts/clang/host/linux-x86`;
its exact toolchain archive/source/license provenance must follow the shared
build plan. The copied historical external/libcxx license is reference material,
not proof of the selected compiler/runtime version.

Complete copied primary source notices accompany the pinned direct source
projects in `notices/`, alongside the upstream Codec2 BSD notice. The root
license applies only to Codec2 source and its preserved modifications; it does
not incorrectly flatten dependency licenses to BSD. The coordinator must retain
actual native license metadata and full transitive notices for all built/packed
providers. Header and generated-interface licenses also remain part of that
source-derived graph. See `MODIFICATIONS.txt` for the exact staging changes.

Validation: `python3 scripts/los24/vendor-source/codec2-source/test_stage.py`
uses four pure fixture groups. The author also replayed the exact public source
export and fourteen patches against hash-checked immutable platform-source
exports. No native compilation, QEMU, device test or runtime qualification is
claimed by this source-stage work.

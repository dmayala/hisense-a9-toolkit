# A610 Vulkan on msm DRM

GPU images already contained Mesa's `lib64/hw/vulkan.adreno.so`, built alongside
freedreno GLES. They selected SwiftShader with `ro.hardware.vulkan=pastel` and
also installed `com.google.cf.vulkan.apex`. Its bootstrap init set `ro.vulkan.apex`
and its permissions advertised Vulkan1.3, hardware level1 and a dEQP level. The
Turnip file was not the selected Vulkan implementation. Integ24's vendor image
confirms this layout; its Turnip SELinux label is `same_process_hal_file`.

GPU builds now select `ro.hardware.vulkan=adreno`, require the existing Turnip
member in Mesa's SHA256SUMS, and verify that the vendor's EGL/GLES/Gallium bytes
come from that same build. They remove the Cuttlefish Vulkan APEX and its CPU/
APEX selector properties. The HAL keeps the same_process_hal_file label used by
EGL. Fresh `build-vendor.sh --gpu`, integrated vendor refresh and incremental
`reboot/build14.py` all consume the shared `gpu/vulkan.py` payload. The incremental
installer accounts explicitly for the removed APEX and newly added feature XMLs.
No stock KGSL blob, kernel change, firmware rebuild or new Mesa compilation is
needed: the existing Mesa recipe uses `-Dvulkan-drivers=freedreno` and
`-Dfreedreno-kmds=msm`.

## A610 feature declarations

The local build's BUILDINFO pins Mesa26.2.5 to
`ddaf85e353442d9d7f192fdcf1823e652e3f2ee3`, tree
`530997e99b40566a33cc61d22b921c08873dd65e`, clean source. Its capability declarations
are more specific than the generic Turnip Vulkan1.3 description:

- [freedreno_devices.py at the built revision](https://chromium.googlesource.com/chromiumos/third_party/mesa/+/ddaf85e353442d9d7f192fdcf1823e652e3f2ee3/src/freedreno/common/freedreno_devices.py):
  A610 at294 inherits a6xx_gen1_low at297; that group has has_hw_multiview=false
  at170.
- [tu_device.cc at the built revision](https://chromium.googlesource.com/chromiumos/third_party/mesa/+/ddaf85e353442d9d7f192fdcf1823e652e3f2ee3/src/freedreno/vulkan/tu_device.cc):
  tu_has_multiview at179 uses that hardware flag unless TU_DEBUG=noconform is
  requested. Physical-device apiVersion at1296 returns Vulkan1.0 without it,
  despite the driver's global instance-version support. No noconform override is
  installed. Features at425-462 include ETC2 and all Android hardware-level1
  requirements, including geometry/tessellation on chips other than A702.
- [Android's hardware-level definition](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/core/java/android/content/pm/PackageManager.java):
  level1 requires fullDrawIndexUint32, imageCubeArray, independentBlend,
  geometryShader, tessellationShader, sampleRateShading, ASTC_LDR,
  fragmentStoresAndAtomics, shaderImageGatherExtended and uniform-buffer/sampled-
  image array dynamic indexing. All are enabled for A610 by the source above.

The vendor therefore installs the standard AOSP declarations:
`android.hardware.vulkan.level=1` and
`android.hardware.vulkan.version=4194307` (Vulkan1.0.3/0x400003). It does not claim
Vulkan1.1/1.3, a dEQP level or CPU Vulkan from the removed Cuttlefish APEX. Source
support is not a CTS result. Recheck these declarations when changing Mesa's
pinned revision; a newer driver's generic instance version is not the A610
physical-device version.

[Android's loader documentation](https://source.android.com/docs/core/graphics/implement-vulkan)
describes both the vendor HAL selector and the separate APEX selector; changing
only the filename or property would have left the inherited APEX feature claims.
The current GSI's system permissions do not add Vulkan declarations.

## Host checks

Run `python3 -B scripts/mainline/android/gpu/test-vulkan.py`.

Four focused groups cover property/XML selection, same-build provenance and
missing-driver refusal, fresh staging plus both real ext4 incremental/refresh
paths with metadata/readback, and actual Android16 bionic/QEMU RTLD_NOW loading
of the existing Turnip HAL. The last test checks its public Vulkan HMI entry;
it never creates an instance, opens DRM or submits GPU work. The temporary
filesystems contain only synthetic configs and Mesa libraries and are removed
by the test.

The existing built-image `android/tests/test-gpu-egl-props.sh` now checks Turnip
selection, driver presence, these XMLs, and absence of the Cuttlefish Vulkan
APEX/CPU claim. Physical-device enumeration, presentation, compute/render output
and Android CTS remain untested until a coordinator-owned phone run. No hardware
PASS is inferred from these host checks. Non-GPU software images retain their
existing SwiftShader selection.

## Android import layout correction (dogfood 2026-10-27)

Turnip selection above was only host-load qualified. The coordinator subsequently
observed garbled Flutter Impeller Vulkan output on dogfood `-4-dev`. Screencap
contained the corruption too. `debug.mesa.tu.debug=noubwc` changed its pattern;
selecting a nonexistent Vulkan HAL made Flutter's GLES fallback render correctly.
These observations are coordinator evidence, not another worker phone run.

The retaining vendor uses the standalone Cuttlefish allocator service (AIDL v2),
minigbm stable-C mapper v5 (also exposing the HIDL v4 camera factory), and the
patched generic minigbm core from `video/minigbm`. Its vkms dumb backend allocates
linear RGB dma-bufs; DRV_MSM is disabled. This is not Qualcomm stock gralloc.
The allocator's ordinary render/texture usage does not negotiate Adreno tiling.
See [the allocator bundle](../../video/minigbm/README.md).

At the exact built Mesa revision the contract breaks here:

1. [u_gralloc_fallback.c](https://chromium.googlesource.com/chromiumos/third_party/mesa/+/ddaf85e353442d9d7f192fdcf1823e652e3f2ee3/src/util/u_gralloc/u_gralloc_fallback.c)
   reports `DRM_FORMAT_MOD_INVALID`, one RGB plane, offset zero and
   `pixel_stride * bytes_per_pixel`. Only Qualcomm's `gmsm` handle changes that
   modifier to explicit LINEAR or QCOM_COMPRESSED. Minigbm handles do not do so.
2. [vk_android.c](https://chromium.googlesource.com/chromiumos/third_party/mesa/+/ddaf85e353442d9d7f192fdcf1823e652e3f2ee3/src/vulkan/runtime/vk_android.c)
   passes that modifier and pitch through unchanged. Legacy ANB creation,
   deferred ANB swapchain binding and dedicated AHardwareBuffer import all reach
   `tu_image_init` with explicit plane layouts. The AHB path resides in
   [tu_device.cc](https://chromium.googlesource.com/chromiumos/third_party/mesa/+/ddaf85e353442d9d7f192fdcf1823e652e3f2ee3/src/freedreno/vulkan/tu_device.cc).
3. [tu_image.cc](https://chromium.googlesource.com/chromiumos/third_party/mesa/+/ddaf85e353442d9d7f192fdcf1823e652e3f2ee3/src/freedreno/vulkan/tu_image.cc)
   starts with TILE6_3 and eligible UBWC. Only an explicitly LINEAR modifier
   disables both. INVALID therefore keeps tiling, even with an explicit pitch.
   Disabling UBWC alone leaves TILE6_3.
4. SurfaceFlinger's GLES consumer takes the other interpretation:
   [fd6_resource.cc](https://chromium.googlesource.com/chromiumos/third_party/mesa/+/ddaf85e353442d9d7f192fdcf1823e652e3f2ee3/src/gallium/drivers/freedreno/a6xx/fd6_resource.cc)
   handles unknown imported modifiers as LINEAR/no UBWC after trying BO metadata.
   Producer and consumer consequently interpret the same bytes differently.

`mesa-patches/0001-turnip-android-linear-implicit-imports.patch` fixes the shared
Turnip entry point: on Android, INVALID plus explicit external plane layouts
becomes LINEAR before layout calculation. All three imports above get the same
pitch, zero offset and uncompressed linear storage as GLES. Internal images
have no explicit plane layouts and retain optimal storage. Explicit compressed
imports keep their metadata. No allocator, kernel or E Ink change is needed.
This is the existing freedreno import convention; it does not add a tiled
minigbm contract or make unknown nonlinear allocators compatible.

`build-mesa.sh` applies the patch and records the exact source diff in BUILDINFO.
`vulkan.py` accepts this specific diff on the existing pinned revision, in
addition to the original clean stage; arbitrary dirty trees are refused.
Install the **complete** manifest-verified rebuilt Mesa bundle in `-6-dev` and
keep `ro.hardware.vulkan=adreno`. Do not replace the shared default Mesa stage
or old frozen images in place. Future builds should select the patched stage
using `A9_GPU_WORK` / the vendor builder's Mesa input. The original clean stage
remains loadable by the helper for existing image workflows, but carries this
known presentation bug and must not be chosen for daily-driver Vulkan.

Reproduce the focused layout check after building (host only):

```sh
nix-shell -p ninja --run 'python3 -B scripts/mainline/android/gpu/test-import-layout.py --work /path/to/A9_GPU_WORK --out /path/to/evidence/layout'
A9_GPU_WORK=/path/to/A9_GPU_WORK python3 -B scripts/mainline/android/gpu/test-vulkan.py
```

The layout check links the actual Android Turnip objects and FDL, runs them under
bionic/QEMU without a Vulkan instance or device, then substitutes only the
original `tu_image.cc` object as a negative control. Original INVALID imports
fail the required linear contract; patched imports pass. Explicit LINEAR,
internal optimal and explicit QCOM_COMPRESSED layouts pass in both versions.
This proves layout selection, not phone rendering or CTS. The coordinator still
needs to qualify Sorayomi presentation and screencap on `-6-dev`.

Emergency switch, **off by default**: the coordinator's already measured
`resetprop ro.hardware.vulkan nonexistent` hides the vendor HAL until reboot;
restart the affected app so it selects GLES. Android also tries
`ro.board.platform`, so this relies on the current vendor having no matching
board-named HAL or Vulkan APEX selector. It does not require changing EGL/HWUI
or restarting SurfaceFlinger. A future permanently hidden profile must also
remove Vulkan feature XMLs and any APEX/board-named fallback driver. This switch
is not used in the default patched `-6-dev` build.

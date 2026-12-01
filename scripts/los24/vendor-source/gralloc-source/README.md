# A9 vkms camera and decoder minigbm core

R9 uses minigbm with two A9 backend patches, not stock QTI gralloc. The normal
LOS libminigbm_gralloc lacks those patches and rejects RGBA8888 camera output
usage 0x20930. This module restores both published patches on the pinned public
LOS minigbm revision. The sole API adaptation retains the newer bo_export
callback, which was not part of the older patch base.

The changes are confined to backend_vkms: admit CPU-written RGBA camera buffers,
resolve camera display implementation-defined requests to RGBA, preserve private
NV12 CPU/encoder streams, align Venus decoder NV12 storage, and retain the YUV
display refusal needed by Mesa's fallback importer. Other backend definitions
stay unchanged. The core ABI and global SONAME remain the pinned LOS version.
The allocator/mapper executables and DSOs are not replaced by stock blobs.

source-pins.json records each original public file and installed source hash;
patches contains the historical patches and explicit newer-API adaptation.
The modified files retain the original BSD license. The core is built with the
same minigbm_cros_gralloc_defaults and generic heap flag as the platform module,
as an uninstalled own module. Only its receipt-qualified core DSO is shipped.
A non-shipped layout probe exercises actual functions with a mock CREATE_DUMB;
it opens no DRM device. It includes the exact observed RGBA1/usage0x20930 request,
implementation-defined camera display, NV12/video/private, protected refusal,
YUV display refusal and other-backend checks. Hardware camera qualification is
separate.

The accompanying vendor_service_contexts integration source preserves all19
public LineageOS entries and appends mapper/minigbm with the existing public
hal_graphics_mapper_service type. Existing SELinux grants are used; no allow
rule or broad default_android_service permission is added. Public Lineage
source and license attribution are carried in integration-source.json.

/* Exercise the actual Turnip/FDL layout code without creating a Vulkan device.
 * Compile/link through test-import-layout.py against the Android Mesa build.
 */
#include "tu_device.h"
#include "tu_image.h"
#include "drm-uapi/drm_fourcc.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>

static tu_physical_device physical;
static tu_device device;

static tu_image layout(unsigned width, unsigned height, uint64_t modifier,
                       const VkSubresourceLayout *plane)
{
   tu_image image = {};
   image.vk.format = VK_FORMAT_R8G8B8A8_UNORM;
   image.vk.image_type = VK_IMAGE_TYPE_2D;
   image.vk.extent = {width, height, 1};
   image.vk.mip_levels = 1;
   image.vk.array_layers = 1;
   image.vk.samples = VK_SAMPLE_COUNT_1_BIT;
   image.vk.usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_SAMPLED_BIT;
   VkImageCreateInfo create = {};
   create.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO;
   create.imageType = image.vk.image_type;
   create.format = image.vk.format;
   create.extent = image.vk.extent;
   create.mipLevels = create.arrayLayers = 1;
   create.samples = image.vk.samples;
   create.tiling = VK_IMAGE_TILING_OPTIMAL;
   create.usage = image.vk.usage;
   VkResult result = tu_image_init<A6XX>(&device, &image, &create, modifier, plane);
   if (result != VK_SUCCESS) {
      std::fprintf(stderr, "layout returned %d\n", result);
      std::exit(2);
   }
   return image;
}

static bool linear(const char *name, unsigned width, unsigned height,
                   uint64_t modifier, unsigned pitch)
{
   VkSubresourceLayout plane = {};
   plane.rowPitch = pitch;
   tu_image image = layout(width, height, modifier, &plane);
   const fdl_layout &l = image.layout[0];
   bool ok = l.tile_mode == TILE6_LINEAR && !l.ubwc &&
             fdl_pitch(&l, 0) == pitch && l.slices[0].offset == 0 &&
             image.total_size <= uint64_t(pitch) * ((height + 63) & ~63);
   std::printf("%s tile=%u ubwc=%u pitch=%u offset=%u bytes=%llu %s\n", name,
               l.tile_mode, l.ubwc, fdl_pitch(&l, 0), l.slices[0].offset,
               (unsigned long long)image.total_size, ok ? "PASS" : "FAIL");
   return ok;
}

int main()
{
   fd_dev_id id = {};
   id.gpu_id = 610;
   physical.dev_info = fd_dev_info(&id);
   physical.info = &physical.dev_info;
   device.physical_device = &physical;
   bool ok = true;
   ok &= linear("ANB-824x1648", 824, 1648, DRM_FORMAT_MOD_INVALID, 832 * 4);
   ok &= linear("AHB-1280x960", 1280, 960, DRM_FORMAT_MOD_INVALID, 1280 * 4);
   ok &= linear("explicit-LINEAR", 824, 1648, DRM_FORMAT_MOD_LINEAR, 832 * 4);
   tu_image internal = layout(1280, 960, DRM_FORMAT_MOD_INVALID, nullptr);
   bool optimal = internal.layout[0].tile_mode == TILE6_3 && internal.layout[0].ubwc;
   std::printf("internal-optimal tile=%u ubwc=%u %s\n", internal.layout[0].tile_mode,
               internal.layout[0].ubwc, optimal ? "PASS" : "FAIL");
   ok &= optimal;
   VkSubresourceLayout compressed_plane = {};
   compressed_plane.rowPitch = fdl_pitch(&internal.layout[0], 0);
   compressed_plane.offset = internal.layout[0].slices[0].offset;
   tu_image compressed = layout(1280, 960, DRM_FORMAT_MOD_QCOM_COMPRESSED, &compressed_plane);
   bool ubwc = compressed.layout[0].tile_mode == TILE6_3 && compressed.layout[0].ubwc;
   std::printf("explicit-COMPRESSED tile=%u ubwc=%u %s\n", compressed.layout[0].tile_mode,
               compressed.layout[0].ubwc, ubwc ? "PASS" : "FAIL");
   ok &= ubwc;
   return ok ? 0 : 1;
}

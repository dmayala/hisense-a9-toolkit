#include <cstddef>
#include <cstdint>
#include <type_traits>
#include <aidl/android/hardware/common/NativeHandle.h>
#include <aidl/android/hardware/graphics/common/BlendMode.h>
#include <aidl/android/hardware/graphics/common/BufferUsage.h>
#include <aidl/android/hardware/graphics/common/ChromaSiting.h>
#include <aidl/android/hardware/graphics/common/Compression.h>
#include <aidl/android/hardware/graphics/common/Cta861_3.h>
#include <aidl/android/hardware/graphics/common/Dataspace.h>
#include <aidl/android/hardware/graphics/common/ExtendableType.h>
#include <aidl/android/hardware/graphics/common/HardwareBuffer.h>
#include <aidl/android/hardware/graphics/common/HardwareBufferDescription.h>
#include <aidl/android/hardware/graphics/common/Interlaced.h>
#include <aidl/android/hardware/graphics/common/PixelFormat.h>
#include <aidl/android/hardware/graphics/common/PlaneLayout.h>
#include <aidl/android/hardware/graphics/common/PlaneLayoutComponent.h>
#include <aidl/android/hardware/graphics/common/PlaneLayoutComponentType.h>
#include <aidl/android/hardware/graphics/common/Rect.h>
#include <aidl/android/hardware/graphics/common/Smpte2086.h>
#include <aidl/android/hardware/graphics/common/StandardMetadataType.h>
#include <aidl/android/hardware/graphics/common/XyColor.h>
static_assert(!std::is_polymorphic<::aidl::android::hardware::common::NativeHandle>::value, "unexpected virtual state");
static_assert(std::is_same<decltype(::aidl::android::hardware::common::NativeHandle::fds), std::vector<::ndk::ScopedFileDescriptor>>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::common::NativeHandle::ints), std::vector<int32_t>>::value, "field type differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::BlendMode>::value, "unexpected virtual state");
static_assert(std::is_same<std::underlying_type<::aidl::android::hardware::graphics::common::BlendMode>::type, int32_t>::value, "enum backing differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::BufferUsage>::value, "unexpected virtual state");
static_assert(std::is_same<std::underlying_type<::aidl::android::hardware::graphics::common::BufferUsage>::type, int64_t>::value, "enum backing differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::ChromaSiting>::value, "unexpected virtual state");
static_assert(std::is_same<std::underlying_type<::aidl::android::hardware::graphics::common::ChromaSiting>::type, int64_t>::value, "enum backing differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::Compression>::value, "unexpected virtual state");
static_assert(std::is_same<std::underlying_type<::aidl::android::hardware::graphics::common::Compression>::type, int64_t>::value, "enum backing differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::Cta861_3>::value, "unexpected virtual state");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::Cta861_3::maxContentLightLevel), float>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::Cta861_3::maxFrameAverageLightLevel), float>::value, "field type differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::Dataspace>::value, "unexpected virtual state");
static_assert(std::is_same<std::underlying_type<::aidl::android::hardware::graphics::common::Dataspace>::type, int32_t>::value, "enum backing differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::ExtendableType>::value, "unexpected virtual state");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::ExtendableType::name), std::string>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::ExtendableType::value), int64_t>::value, "field type differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::HardwareBuffer>::value, "unexpected virtual state");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::HardwareBuffer::description), ::aidl::android::hardware::graphics::common::HardwareBufferDescription>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::HardwareBuffer::handle), ::aidl::android::hardware::common::NativeHandle>::value, "field type differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::HardwareBufferDescription>::value, "unexpected virtual state");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::HardwareBufferDescription::width), int32_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::HardwareBufferDescription::height), int32_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::HardwareBufferDescription::layers), int32_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::HardwareBufferDescription::format), ::aidl::android::hardware::graphics::common::PixelFormat>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::HardwareBufferDescription::usage), ::aidl::android::hardware::graphics::common::BufferUsage>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::HardwareBufferDescription::stride), int32_t>::value, "field type differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::Interlaced>::value, "unexpected virtual state");
static_assert(std::is_same<std::underlying_type<::aidl::android::hardware::graphics::common::Interlaced>::type, int64_t>::value, "enum backing differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::PixelFormat>::value, "unexpected virtual state");
static_assert(std::is_same<std::underlying_type<::aidl::android::hardware::graphics::common::PixelFormat>::type, int32_t>::value, "enum backing differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::PlaneLayout>::value, "unexpected virtual state");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::PlaneLayout::components), std::vector<::aidl::android::hardware::graphics::common::PlaneLayoutComponent>>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::PlaneLayout::offsetInBytes), int64_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::PlaneLayout::sampleIncrementInBits), int64_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::PlaneLayout::strideInBytes), int64_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::PlaneLayout::widthInSamples), int64_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::PlaneLayout::heightInSamples), int64_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::PlaneLayout::totalSizeInBytes), int64_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::PlaneLayout::horizontalSubsampling), int64_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::PlaneLayout::verticalSubsampling), int64_t>::value, "field type differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::PlaneLayoutComponent>::value, "unexpected virtual state");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::PlaneLayoutComponent::type), ::aidl::android::hardware::graphics::common::ExtendableType>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::PlaneLayoutComponent::offsetInBits), int64_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::PlaneLayoutComponent::sizeInBits), int64_t>::value, "field type differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::PlaneLayoutComponentType>::value, "unexpected virtual state");
static_assert(std::is_same<std::underlying_type<::aidl::android::hardware::graphics::common::PlaneLayoutComponentType>::type, int64_t>::value, "enum backing differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::Rect>::value, "unexpected virtual state");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::Rect::left), int32_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::Rect::top), int32_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::Rect::right), int32_t>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::Rect::bottom), int32_t>::value, "field type differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::Smpte2086>::value, "unexpected virtual state");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::Smpte2086::primaryRed), ::aidl::android::hardware::graphics::common::XyColor>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::Smpte2086::primaryGreen), ::aidl::android::hardware::graphics::common::XyColor>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::Smpte2086::primaryBlue), ::aidl::android::hardware::graphics::common::XyColor>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::Smpte2086::whitePoint), ::aidl::android::hardware::graphics::common::XyColor>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::Smpte2086::maxLuminance), float>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::Smpte2086::minLuminance), float>::value, "field type differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::StandardMetadataType>::value, "unexpected virtual state");
static_assert(std::is_same<std::underlying_type<::aidl::android::hardware::graphics::common::StandardMetadataType>::type, int64_t>::value, "enum backing differs");
static_assert(!std::is_polymorphic<::aidl::android::hardware::graphics::common::XyColor>::value, "unexpected virtual state");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::XyColor::x), float>::value, "field type differs");
static_assert(std::is_same<decltype(::aidl::android::hardware::graphics::common::XyColor::y), float>::value, "field type differs");
extern "C" {
__attribute__((used, section(".a9_layout"))) extern const uint64_t a9_layout[] = {
4699871529692779860ULL,
2,
19,
0,
sizeof(::aidl::android::hardware::common::NativeHandle),
alignof(::aidl::android::hardware::common::NativeHandle),
2,
0,
__builtin_offsetof(::aidl::android::hardware::common::NativeHandle,fds),
sizeof(decltype(::aidl::android::hardware::common::NativeHandle::fds)),
__builtin_offsetof(::aidl::android::hardware::common::NativeHandle,ints),
sizeof(decltype(::aidl::android::hardware::common::NativeHandle::ints)),
1,
sizeof(::aidl::android::hardware::graphics::common::BlendMode),
alignof(::aidl::android::hardware::graphics::common::BlendMode),
0,
4,
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::BlendMode::INVALID)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::BlendMode::NONE)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::BlendMode::PREMULTIPLIED)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::BlendMode::COVERAGE)),
2,
sizeof(::aidl::android::hardware::graphics::common::BufferUsage),
alignof(::aidl::android::hardware::graphics::common::BufferUsage),
0,
26,
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::CPU_READ_MASK)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::CPU_READ_NEVER)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::CPU_READ_RARELY)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::CPU_READ_OFTEN)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::CPU_WRITE_MASK)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::CPU_WRITE_NEVER)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::CPU_WRITE_RARELY)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::CPU_WRITE_OFTEN)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::GPU_TEXTURE)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::GPU_RENDER_TARGET)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::COMPOSER_OVERLAY)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::COMPOSER_CLIENT_TARGET)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::PROTECTED)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::COMPOSER_CURSOR)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::VIDEO_ENCODER)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::CAMERA_OUTPUT)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::CAMERA_INPUT)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::RENDERSCRIPT)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::VIDEO_DECODER)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::SENSOR_DIRECT_DATA)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::GPU_CUBE_MAP)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::GPU_MIPMAP_COMPLETE)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::HW_IMAGE_ENCODER)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::GPU_DATA_BUFFER)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::VENDOR_MASK)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::BufferUsage::VENDOR_MASK_HI)),
3,
sizeof(::aidl::android::hardware::graphics::common::ChromaSiting),
alignof(::aidl::android::hardware::graphics::common::ChromaSiting),
0,
4,
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::ChromaSiting::NONE)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::ChromaSiting::UNKNOWN)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::ChromaSiting::SITED_INTERSTITIAL)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::ChromaSiting::COSITED_HORIZONTAL)),
4,
sizeof(::aidl::android::hardware::graphics::common::Compression),
alignof(::aidl::android::hardware::graphics::common::Compression),
0,
2,
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::Compression::NONE)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::Compression::DISPLAY_STREAM_COMPRESSION)),
5,
sizeof(::aidl::android::hardware::graphics::common::Cta861_3),
alignof(::aidl::android::hardware::graphics::common::Cta861_3),
2,
0,
__builtin_offsetof(::aidl::android::hardware::graphics::common::Cta861_3,maxContentLightLevel),
sizeof(decltype(::aidl::android::hardware::graphics::common::Cta861_3::maxContentLightLevel)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::Cta861_3,maxFrameAverageLightLevel),
sizeof(decltype(::aidl::android::hardware::graphics::common::Cta861_3::maxFrameAverageLightLevel)),
6,
sizeof(::aidl::android::hardware::graphics::common::Dataspace),
alignof(::aidl::android::hardware::graphics::common::Dataspace),
0,
60,
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::UNKNOWN)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::ARBITRARY)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_SHIFT)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_MASK)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_UNSPECIFIED)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_BT709)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_BT601_625)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_BT601_625_UNADJUSTED)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_BT601_525)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_BT601_525_UNADJUSTED)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_BT2020)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_BT2020_CONSTANT_LUMINANCE)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_BT470M)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_FILM)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_DCI_P3)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::STANDARD_ADOBE_RGB)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::TRANSFER_SHIFT)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::TRANSFER_MASK)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::TRANSFER_UNSPECIFIED)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::TRANSFER_LINEAR)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::TRANSFER_SRGB)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::TRANSFER_SMPTE_170M)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::TRANSFER_GAMMA2_2)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::TRANSFER_GAMMA2_6)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::TRANSFER_GAMMA2_8)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::TRANSFER_ST2084)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::TRANSFER_HLG)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::RANGE_SHIFT)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::RANGE_MASK)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::RANGE_UNSPECIFIED)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::RANGE_FULL)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::RANGE_LIMITED)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::RANGE_EXTENDED)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::SRGB_LINEAR)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::SCRGB_LINEAR)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::SRGB)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::SCRGB)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::JFIF)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::BT601_625)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::BT601_525)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::BT709)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::DCI_P3_LINEAR)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::DCI_P3)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::DISPLAY_P3_LINEAR)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::DISPLAY_P3)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::ADOBE_RGB)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::BT2020_LINEAR)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::BT2020)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::BT2020_PQ)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::DEPTH)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::SENSOR)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::BT2020_ITU)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::BT2020_ITU_PQ)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::BT2020_ITU_HLG)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::BT2020_HLG)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::DISPLAY_BT2020)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::DYNAMIC_DEPTH)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::JPEG_APP_SEGMENTS)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::HEIF)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::Dataspace::BT709_FULL_RANGE)),
7,
sizeof(::aidl::android::hardware::graphics::common::ExtendableType),
alignof(::aidl::android::hardware::graphics::common::ExtendableType),
2,
0,
__builtin_offsetof(::aidl::android::hardware::graphics::common::ExtendableType,name),
sizeof(decltype(::aidl::android::hardware::graphics::common::ExtendableType::name)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::ExtendableType,value),
sizeof(decltype(::aidl::android::hardware::graphics::common::ExtendableType::value)),
8,
sizeof(::aidl::android::hardware::graphics::common::HardwareBuffer),
alignof(::aidl::android::hardware::graphics::common::HardwareBuffer),
2,
0,
__builtin_offsetof(::aidl::android::hardware::graphics::common::HardwareBuffer,description),
sizeof(decltype(::aidl::android::hardware::graphics::common::HardwareBuffer::description)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::HardwareBuffer,handle),
sizeof(decltype(::aidl::android::hardware::graphics::common::HardwareBuffer::handle)),
9,
sizeof(::aidl::android::hardware::graphics::common::HardwareBufferDescription),
alignof(::aidl::android::hardware::graphics::common::HardwareBufferDescription),
6,
0,
__builtin_offsetof(::aidl::android::hardware::graphics::common::HardwareBufferDescription,width),
sizeof(decltype(::aidl::android::hardware::graphics::common::HardwareBufferDescription::width)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::HardwareBufferDescription,height),
sizeof(decltype(::aidl::android::hardware::graphics::common::HardwareBufferDescription::height)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::HardwareBufferDescription,layers),
sizeof(decltype(::aidl::android::hardware::graphics::common::HardwareBufferDescription::layers)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::HardwareBufferDescription,format),
sizeof(decltype(::aidl::android::hardware::graphics::common::HardwareBufferDescription::format)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::HardwareBufferDescription,usage),
sizeof(decltype(::aidl::android::hardware::graphics::common::HardwareBufferDescription::usage)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::HardwareBufferDescription,stride),
sizeof(decltype(::aidl::android::hardware::graphics::common::HardwareBufferDescription::stride)),
10,
sizeof(::aidl::android::hardware::graphics::common::Interlaced),
alignof(::aidl::android::hardware::graphics::common::Interlaced),
0,
3,
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::Interlaced::NONE)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::Interlaced::TOP_BOTTOM)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::Interlaced::RIGHT_LEFT)),
11,
sizeof(::aidl::android::hardware::graphics::common::PixelFormat),
alignof(::aidl::android::hardware::graphics::common::PixelFormat),
0,
29,
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::UNSPECIFIED)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::RGBA_8888)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::RGBX_8888)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::RGB_888)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::RGB_565)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::BGRA_8888)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::YCBCR_422_SP)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::YCRCB_420_SP)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::YCBCR_422_I)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::RGBA_FP16)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::RAW16)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::BLOB)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::IMPLEMENTATION_DEFINED)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::YCBCR_420_888)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::RAW_OPAQUE)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::RAW10)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::RAW12)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::RGBA_1010102)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::Y8)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::Y16)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::YV12)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::DEPTH_16)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::DEPTH_24)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::DEPTH_24_STENCIL_8)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::DEPTH_32F)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::DEPTH_32F_STENCIL_8)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::STENCIL_8)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::YCBCR_P010)),
static_cast<uint64_t>(static_cast<int32_t>(::aidl::android::hardware::graphics::common::PixelFormat::HSV_888)),
12,
sizeof(::aidl::android::hardware::graphics::common::PlaneLayout),
alignof(::aidl::android::hardware::graphics::common::PlaneLayout),
9,
0,
__builtin_offsetof(::aidl::android::hardware::graphics::common::PlaneLayout,components),
sizeof(decltype(::aidl::android::hardware::graphics::common::PlaneLayout::components)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::PlaneLayout,offsetInBytes),
sizeof(decltype(::aidl::android::hardware::graphics::common::PlaneLayout::offsetInBytes)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::PlaneLayout,sampleIncrementInBits),
sizeof(decltype(::aidl::android::hardware::graphics::common::PlaneLayout::sampleIncrementInBits)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::PlaneLayout,strideInBytes),
sizeof(decltype(::aidl::android::hardware::graphics::common::PlaneLayout::strideInBytes)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::PlaneLayout,widthInSamples),
sizeof(decltype(::aidl::android::hardware::graphics::common::PlaneLayout::widthInSamples)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::PlaneLayout,heightInSamples),
sizeof(decltype(::aidl::android::hardware::graphics::common::PlaneLayout::heightInSamples)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::PlaneLayout,totalSizeInBytes),
sizeof(decltype(::aidl::android::hardware::graphics::common::PlaneLayout::totalSizeInBytes)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::PlaneLayout,horizontalSubsampling),
sizeof(decltype(::aidl::android::hardware::graphics::common::PlaneLayout::horizontalSubsampling)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::PlaneLayout,verticalSubsampling),
sizeof(decltype(::aidl::android::hardware::graphics::common::PlaneLayout::verticalSubsampling)),
13,
sizeof(::aidl::android::hardware::graphics::common::PlaneLayoutComponent),
alignof(::aidl::android::hardware::graphics::common::PlaneLayoutComponent),
3,
0,
__builtin_offsetof(::aidl::android::hardware::graphics::common::PlaneLayoutComponent,type),
sizeof(decltype(::aidl::android::hardware::graphics::common::PlaneLayoutComponent::type)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::PlaneLayoutComponent,offsetInBits),
sizeof(decltype(::aidl::android::hardware::graphics::common::PlaneLayoutComponent::offsetInBits)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::PlaneLayoutComponent,sizeInBits),
sizeof(decltype(::aidl::android::hardware::graphics::common::PlaneLayoutComponent::sizeInBits)),
14,
sizeof(::aidl::android::hardware::graphics::common::PlaneLayoutComponentType),
alignof(::aidl::android::hardware::graphics::common::PlaneLayoutComponentType),
0,
8,
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::PlaneLayoutComponentType::Y)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::PlaneLayoutComponentType::CB)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::PlaneLayoutComponentType::CR)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::PlaneLayoutComponentType::R)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::PlaneLayoutComponentType::G)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::PlaneLayoutComponentType::B)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::PlaneLayoutComponentType::RAW)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::PlaneLayoutComponentType::A)),
15,
sizeof(::aidl::android::hardware::graphics::common::Rect),
alignof(::aidl::android::hardware::graphics::common::Rect),
4,
0,
__builtin_offsetof(::aidl::android::hardware::graphics::common::Rect,left),
sizeof(decltype(::aidl::android::hardware::graphics::common::Rect::left)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::Rect,top),
sizeof(decltype(::aidl::android::hardware::graphics::common::Rect::top)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::Rect,right),
sizeof(decltype(::aidl::android::hardware::graphics::common::Rect::right)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::Rect,bottom),
sizeof(decltype(::aidl::android::hardware::graphics::common::Rect::bottom)),
16,
sizeof(::aidl::android::hardware::graphics::common::Smpte2086),
alignof(::aidl::android::hardware::graphics::common::Smpte2086),
6,
0,
__builtin_offsetof(::aidl::android::hardware::graphics::common::Smpte2086,primaryRed),
sizeof(decltype(::aidl::android::hardware::graphics::common::Smpte2086::primaryRed)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::Smpte2086,primaryGreen),
sizeof(decltype(::aidl::android::hardware::graphics::common::Smpte2086::primaryGreen)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::Smpte2086,primaryBlue),
sizeof(decltype(::aidl::android::hardware::graphics::common::Smpte2086::primaryBlue)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::Smpte2086,whitePoint),
sizeof(decltype(::aidl::android::hardware::graphics::common::Smpte2086::whitePoint)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::Smpte2086,maxLuminance),
sizeof(decltype(::aidl::android::hardware::graphics::common::Smpte2086::maxLuminance)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::Smpte2086,minLuminance),
sizeof(decltype(::aidl::android::hardware::graphics::common::Smpte2086::minLuminance)),
17,
sizeof(::aidl::android::hardware::graphics::common::StandardMetadataType),
alignof(::aidl::android::hardware::graphics::common::StandardMetadataType),
0,
22,
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::INVALID)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::BUFFER_ID)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::NAME)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::WIDTH)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::HEIGHT)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::LAYER_COUNT)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::PIXEL_FORMAT_REQUESTED)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::PIXEL_FORMAT_FOURCC)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::PIXEL_FORMAT_MODIFIER)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::USAGE)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::ALLOCATION_SIZE)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::PROTECTED_CONTENT)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::COMPRESSION)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::INTERLACED)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::CHROMA_SITING)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::PLANE_LAYOUTS)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::CROP)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::DATASPACE)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::BLEND_MODE)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::SMPTE2086)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::CTA861_3)),
static_cast<uint64_t>(static_cast<int64_t>(::aidl::android::hardware::graphics::common::StandardMetadataType::SMPTE2094_40)),
18,
sizeof(::aidl::android::hardware::graphics::common::XyColor),
alignof(::aidl::android::hardware::graphics::common::XyColor),
2,
0,
__builtin_offsetof(::aidl::android::hardware::graphics::common::XyColor,x),
sizeof(decltype(::aidl::android::hardware::graphics::common::XyColor::x)),
__builtin_offsetof(::aidl::android::hardware::graphics::common::XyColor,y),
sizeof(decltype(::aidl::android::hardware::graphics::common::XyColor::y))
};
}

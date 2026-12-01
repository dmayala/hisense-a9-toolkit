/*
 * Copyright (C) 2018 The Android Open Source Project
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *      http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
#define LOG_TAG "android.hardware.health-service.cuttlefish"

#include <memory>
#include <string_view>

#include <android-base/logging.h>
#include <android/binder_interface_utils.h>
#include <health-impl/Health.h>
#include <health/utils.h>

using ::aidl::android::hardware::health::BatteryHealth;
using ::aidl::android::hardware::health::BatteryStatus;
using ::aidl::android::hardware::health::HalHealthLoop;
using ::aidl::android::hardware::health::Health;
using ::aidl::android::hardware::health::HealthInfo;
using ::aidl::android::hardware::health::IHealth;
using ::android::hardware::health::InitHealthdConfig;
using ::ndk::ScopedAStatus;
using ::ndk::SharedRefBase;
using namespace std::literals;

namespace aidl::android::hardware::health {

// Source equivalent of A9 patch-health.py: retain BatteryMonitor telemetry.
// Base Health has an empty UpdateHealthInfo hook and implements every getter.
class HealthImpl : public Health {
 public:
  using Health::Health;
  virtual ~HealthImpl() {}
};

}  // namespace aidl::android::hardware::health

int main(int, [[maybe_unused]] char** argv) {
#ifdef __ANDROID_RECOVERY__
  android::base::InitLogging(argv, android::base::KernelLogger);
#endif
  // Cuttlefish does not support offline-charging mode, hence do not handle
  // --charger option.
  using aidl::android::hardware::health::HealthImpl;
  LOG(INFO) << "Starting health HAL.";
  auto config = std::make_unique<healthd_config>();
  InitHealthdConfig(config.get());
  auto binder = SharedRefBase::make<HealthImpl>("default", std::move(config));
  auto hal_health_loop = std::make_shared<HalHealthLoop>(binder, binder);
  return hal_health_loop->StartLoop();
}

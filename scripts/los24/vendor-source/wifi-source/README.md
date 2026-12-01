# Source-built private Wi-Fi legacy backend

The generic LOS product links AOSP's fallback Wi-Fi vendor initializer. That
function returns WIFI_ERROR_NOT_SUPPORTED immediately. The AIDL service then
tries its optional vendor_hals directory and fails to start. A complete dynamic
symbol closure does not establish a useful function table.

Working r9 used the Goldfish generic legacy backend. This module combines that
backend with the normal platform driver/common/HalTool sources. It uses generic
route Netlink for interface information; association remains in the existing
wpa_supplicant -Dnl80211 process. It does not replace firmware or the kernel's
radio driver, change controller identity, or select a proprietary QCOM HAL.

`source-pins.json` records each original public Git project, revision, path and
SHA256. Copies retain their original headers and license. The new Blueprint
builds `a9_rc1m_wifi_hal` with stem `libwifi-hal`, vendor CFI and integer-overflow
instrumentation. Both the shared library and its pure table test are uninstalled
Soong modules, avoiding a duplicate global install path. The materializer selects
only the shared library for `/vendor/lib64/a9-wifi/hal/libwifi-hal.so` through its
completed native receipt. All other private libraries, wrapper paths and readiness
properties remain unchanged.

The table test calls only init_wifi_vendor_hal_func_table and checks required
callback slots. It never calls wifi_initialize or opens a controller or socket.
The test executable is build evidence and is not shipped. Source/lock restoration
uses the existing coordinator lifecycle; the native runner is offline and needs
a fresh output and local CID file. AOSP's own NOTICE resolver receives the new
module metadata and merges its result into the existing vendor NOTICE appendix.

An outsider stages this directory under the pinned A9 device tree as rc1m-wifi,
builds the explicit shared-library and table-test output paths in the normal
pinned LOS environment (installable:false modules are hidden from Make, so
their short module names are not build targets),
then seals the library/meta_lic into the Wi-Fi native receipt. The published
wifi_native.py automates that operation from an explicit site plan; --execute
is coordinator-only and its default invocation is read-only. No old vendor ELF
or private donor cache supplies the production library.

# Integ38 boot ANR: Power HAL ordering and remaining attribution gap

Host-only investigation from main `1f7d601`, fresh worktree
`/home/user/A9-wt/integ38-boot-anr`. No device access, sudo or push.
Evidence: `/home/user/A9-build/mainline/integ38-boot-anr-host/`.
**The Phone ANR root cause and a zero-ANR boot remain unproved.**

## What integ38 actually retains

`/home/user/A9-build/mainline/sweep-integ38-f1-20261026/` contains one
`com.android.phone` event, cause_code2 (Safety Center refresh). Its 55,317-byte
trace summary differs from integ33: main is in `BinderProxy.transactNative`
through `IActivityManager.registerReceiverWithFeature`, `ContextImpl` and
`SatelliteAccessController.registerDefaultSmsAppChangedBroadcastReceiver`
during `PhoneInterfaceManager` construction / `PhoneGlobals.onCreate`.
This is an ActivityManager RPC, not a satellite HAL wait. The same summary
persists across restart; it is not a new event on the second boot.

The 120,397-byte `system_server` summary has main in
`PowerManagerService.nativeInit` through `SystemServer.startBootstrapServices`.
It is a bootstrap diagnostic, not a contemporaneous server-side trace of that
Phone RPC. There is no retained system_server ANR event. The supporting power
statistics, suspend, composer and other process sections are dump subjects,
not proof those services caused a separate incident.

Each summary exhausted the collector's global 128-frame budget. Its fixed
thread categories contain no lock owner, Binder transaction correlation or
sample time. Native sections have no retained frames. Both boots' `anrs.jsonl`
and `logcat.log` are empty, crash summaries report zero logger captures, and
`mainline.tar` contains no raw `/data/anr` files. The 55,317 / 120,397 byte
counts describe original files, not saved raw payloads. These missing bytes
cannot be recovered by decoding the JSON. The later bootstrap sample must
not be used as the owner of the earlier Phone call.

## Stock first: same endpoint, different measured startup opportunity

Selected files were read directly from the stock firmware package's LP/ext4
members with the existing `fingerprint/stock-package.py` reader; no mount,
firmware modification or full image extraction. Hashes: `stock-inputs.json`.
The stock vendor's `etc/vintf/manifest/power.xml` declares AIDL
`android.hardware.power.IPower/default`. Its `android.hardware.power-service.rc`
starts `vendor.power` in class hal, with no lazy-start interface line.
Stock uses the same endpoint; it is not a mainline-only requirement.

REA inspection of stock `libandroid_servers.so` identifies nativeInit at
`0x186844` calling `connectPowerHalLocked` at `0x1854a8`. The latter calls
`waitForDeclaredService<android::hardware::power::IPower>` for the default
instance. Evidence IDs: `ev_0b86b4a3f7a7ba8ec58f88d00af649951e5ae9866a6f6b5119a415e758418b48`,
`ev_f8472fd8340c04450f1d03b93e0dee512efe184d218179a2141d8514275057ee`.

The verbose stock boot retained in golden `lun0/kdebuginfo.bin`,
`/kmon_log/kexmlog_0/kmonlog_2026_0811_105015`, records zygote starting at
7.292407s and vendor.power at7.967583s: a **675.176ms service-start gap**.
It records class_start hal completing at8.112125s. These are init timestamps,
not measurements of the framework RPC or HAL registration latency; the other
stock boots do not retain those exact service-start lines. Stock init also
queues zygote-start before boot. No stock ANR/no-ANR conclusion follows.

## Confirmed image ordering gap and repair

The exact integ38 SYSTEM `libandroid_servers.so` hashes to
`e42d5980b402e86d138beefe519308f84e85ddf3e759c5b8fc6a66c9af88022a`.
Its nativeInit at `0x1934a8` calls `PowerHalController::init`, which connects
to the HAL. Actual integ38 `libpowermanager.so` hashes to
`ba4d80650124ba0bc5e97cdaf5ba69e1c22fa650648f0f9f5d6cb60fd17da6b6`;
`PowerHalLoader::loadAidl` at `0x126e64` tests the declaration, then calls
`AServiceManager_waitForService` and `getInterfaceVersion`. REA IDs:
`ev_741037c9a9dd74335088405d2052bb186b8e3c3f089abd11187e70129c65db47`,
`ev_083a041532cdca84aeb60539bcfa09047d139c05dab4d14bd7cecbdff1a26335`.
This matches [AOSP nativeInit](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/android16-release/services/core/jni/com_android_server_power_PowerManagerService.cpp)
and [PowerHalLoader](https://android.googlesource.com/platform/frameworks/native/+/refs/heads/android16-release/services/powermanager/PowerHalLoader.cpp).
The trace does not distinguish lookup, mutex or reply wait inside nativeInit.

The GSI's Cuttlefish power APEX declares that endpoint and provides
`vendor.power-default`, class hal, without a lazy-start interface. Integ38's
hardware RC already starts power **statistics** and memtrack in post-fs-data,
but omits the separate Power HAL. Zygote-start is followed by early-boot,
whose synchronous GPU selection and E Ink setup run before boot/class_start
hal. Thus the PowerManager bootstrap dependency remains unnecessarily behind
those actions. Unlike stock's measured short service-start gap, mainline's
existing early-boot actions can hold init there. The exact integ38 elapsed
HAL wait is unavailable.

`android/early-stats.rc` now directly starts the existing `vendor.power-default`
alongside statistics/memtrack in post-fs-data, after APEX config loading and
before queued zygote-start. Full and incremental builders already consume
this action; marker-based replacement updates an inherited integ38 vendor.
No replacement HAL, timeout relaxation, ANR suppression or kernel change is
introduced. This removes the late-start dependency behind early-boot setup;
it is **not proof that it repairs the later Phone ANR**.

## Validation and remaining work

Five existing STAB groups pass, including cached Android shell execution,
pre-zygote service ordering, actual packaged power declarations, and refreshing
an inherited statistics-only action without disturbing other RC bytes.
Diff whitespace passes. A private candidate was built from clean commit
`e587c95850e4d8e357bade2f5bbeebf63df98565`, changing only the existing hardware
RC through the production `early_stats` renderer. Readback, mode/owner/SELinux
label/timestamps, complete vendor init verification and `e2fsck -fn` pass.
No kernel or SYSTEM rebuild is needed for this init change.

Candidate: `/home/user/A9-build/mainline/integ38-boot-anr-host/candidate/vendor.img`,
847,532,032 bytes, SHA256
`b77bb7b27134ffe475c3220cabc7556cea52a0715e6cde91f22ac07171eb1fc6`.
Base is integ38 vendor `253969bf13bcf1d3eeda9e684748a7d7b97c82ea36db59d937bba87d25f00d4f`.
The original remains untouched. Build driver `/tmp/integ38-power-vendor.py`;
`candidate/result.json`, `install.log`, `fsck.log` and `init-verify.log` retain
the host results. No device boot or ANR qualification was performed.

The missing causal evidence is a contemporaneous system_server Java/native
trace and Binder transaction/lock owner during the Phone startup RPC. Android's
early-boot app-only ANR collection, documented in
[the integ26/27 report](../runs/phone-anr-integ26-27-20261025.md), also prevents
assuming that an original app trace necessarily contained the remote server.
Obtain that evidence through the next coordinator-owned diagnostic capture;
this host-only task does not access the phone. Keep A_stability failed until
an actual boot proves otherwise.

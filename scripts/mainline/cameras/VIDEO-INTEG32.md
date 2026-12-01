# Integ32 camera video shutdown repair

Host-only investigation, 2026-10-26. No adb, fastboot, EDL or phone access.

Integ31 passed both video rows. Integ32 front video delivered181 frames and
encoded182 samples, then blocked at device.close (camera_stop_phase3), without
encoder EOS. Rear video then failed at open with camera_error2 and zero frames.
The rear row did not reach stream configuration, so its AF setting is not
an established cause. The completed-run log audit below confirms that the front disconnect blocks the
subsequent rear connect.

## Exact installed payload comparison

These are readbacks from the delivered vendor images, not source-marker claims.
Full readback hashes and extracted members are retained in
`/home/user/A9-build/mainline/integ32-camera-video/{31,32}/`.

| Vendor-relative file | Integ31 SHA256 | Integ32 SHA256 |
|---|---|---|
| lib64/hw/camera.default.so | 6b67befe6e519feac0b354a9c8a60aefa60970b7afa0fd3e2aeca0448237f0b7 | 00b626606c451687746087303f408eb43f96e60c1a7e033f9ebd8147119f533e |
| lib64/a9-camera/libcamera.so | 75d135b631517b52ac8fbf493a3a66077de64c9abfd43de2db92e8ad6d576175 | 2f443461a47f3405fe056befe99d18c19499278c0271b5b73277daaabdb7ef69 |
| share/libcamera/ipa/simple/s5k3l6.yaml | cd409e0624de1182bcaa88c786848fb1c7076e31f2f95a01cfccf090bc16b177 | cbe42361f419ffe40e0853ba2afbcd98001d5fdfba377ec269ee3551a02adda2 |

The base library, IPA and worker are byte-identical. IPA SHA256 is
`6b9b32c182f8ec354ab1dbcbcf4a840f05bfcecd197fe0d08e776faabfb43103`;
worker is `11a1017d824c4c0ebe4956325cfdb09c2b00ed1f2c45592d0fb736aecebaa515`;
base is `cd51edff7cbb09cf9444e51a34c2d5dbeba10c80eb1b41396eef8ed1a3290028`.

The actual cached core producer is
`agent-integ29-lease-camera-20261025/android`, whose overlay hash matches the
integ31 installed core. Its patched src tree is identical to integ32's fresh
src tree. Both markers are dcf3258605fa1e5f134890aa9c7cb2a2e457ecd2d3c281c23b04f6dc7c5c7979;
the generated version timestamps differ. In particular0009 lens-map renewal,
0008 bionic child handling and the0004 statistics lifecycle are already in
that cached producer; there is no new lens-map or SoftwareIsp stop source
change between these two core builds. Camera kernel modules and boot match.

The inherited old HAL corresponds to the pre0007 HAL in
`cameras-20261020/android`. Integ32 newly ships0007's HAL torch ownership,
request guard/error handling, callbacks and flash metadata. The generated
rear tuning now includes Af, enabling rear AF metadata. This delivery gap was
closed by f1ea2fa; rolling it back would lose the passing AF/torch features.

## Reproduced lifetime defect and fix

CameraDevice::stop called camera_->stop(), discarded descriptors_, then cleared
streams_. A HAL post-processing worker may still own a StreamBuffer pointer
inside a discarded descriptor, and CameraStream's destructor released its
internal buffers before joining that worker. The HAL flush path likewise
returned before post-processing had drained.

Patch0010 makes stop/flush drain every stream worker first, returning queued
jobs with errors while allowing the active job to complete. Flush joins and
restarts the empty worker for later requests. Stream destruction joins before
releasing buffers. No sensor, lens, AF, torch or encoder configuration changes.

The production Android HAL under host QEMU reproduces the old bug with a blocked
postprocessor; the shipped integ32 library fails the assertion that its active
descriptor is still alive. The patched HAL passes active+queued stop, ordered
buffer return, and flush/reuse/close. Production preview conversion and AF/torch
replays pass too. A pristine upstream191e202 source received the complete
patchset through production build.sh; all229 native build steps completed.

This is a proven shutdown lifetime bug and host repair. The completed-run audit
below confirms the HAL shutdown stall and its effect on the rear open, but the
saved native stacks do not establish the exact blocked worker. Attribution to
this lifetime defect and physical recovery still need confirmation. Do not
report either video row as passed.

## Integ33 vendor delivery

Fresh matched build/package is at
`/home/user/A9-build/mainline/integ32-camera-video/android`.
Pass this directory as build14.py's `--camera-android-build` argument, or consume
its verified overlay with the same incremental assembly used for integ32.
The old .patched cache must fail the new patchset verification; do not relabel it.

The behavior change is in `/vendor/lib64/hw/camera.default.so`. A full native
rebuild also changes `/vendor/lib64/a9-camera/libcamera.so`'s generated version.
Ship the matching core/HAL/IPA/worker/rear tuning set from native-payload.py;
retain the matching `/vendor/lib64/a9-camera/libcamera-base.so` as in integ32.
Read back final vendor members and verify their build hashes. No new kernel,
camera module, DT, SYSTEM image, or acceptance APK is required by this fix.
The adjacent payload.json records exact packaged hashes and comparisons to32.

Evidence: `/home/user/A9-build/mainline/integ32-camera-video/` contains
build.log, android/hal-build.log, stream-stop-integ32.log (expected failure),
stop-fixed.log, preview.log, af-torch.log, package.log and payload.json.
Hardware regression needed: both video rows must close, deliver EOS and a
valid recording, while rear AF/torch and both photos continue passing.


## Completed-run native audit of cc7de29 (2026-10-26)

The full delivered archive and rotated logcat were examined host-only. The
video rows are causally connected, but the saved provider stacks do not prove
the precise lifetime mechanism fixed by cc7de29. No additional code amendment
is justified by this capture; retain that repair and qualify it on hardware.

References below are line numbers in
`sweep-integ32-f1-20261026/boot-0000000150/logcat.log.prev`.
Use line order and the embedded monotonic timestamps: Android's wall clock
changes during this run.

| Evidence | Lines | Meaning |
|---|---|---|
| Front frame181 delivered to SoftISP; disconnect starts | 31450, 31456 | Capture worked until the requested shutdown. |
| Three pending front requests are cancelled | 31457–31459 | Shutdown has entered the HAL/core cancellation path. |
| InflightRequests, RequestThread and Stream0 remain active; HAL drain times out | 31488–31494 | Framework cannot finish disconnect. |
| HIDL close reports one remaining inflight buffer | 31498 | HAL buffer return is incomplete at close. |
| Rear connect begins, then is rejected as too many other clients connecting | 32284, 32319 | Rear camera_error2 is a framework admission failure caused by the outstanding disconnect; it never reaches the rear HAL stream/AF configuration. |
| Watchdog aborts during disconnectImpl and signals provider/IPA | 53314–53318, 53544 | The later native deaths are watchdog cleanup of the blocked shutdown, not evidence of an independently crashing rear video pipeline. |

An earlier rear controls shutdown already exhibits the same failure family:
request cancellation at28637–28639, drain timeout at28734, disconnect error
at28738, and watchdog abort at29306–29309/29462. This occurs before the restarted
cameraserver opens the front video at30507. AF/torch metadata observations can
pass despite a subsequent shutdown stall; those PASS rows do not prove an
undisturbed camera-service lifetime.

The provider tombstones in `boot-0000000150/tombstones.jsonl` have
`prefix_truncated=1`. Their retained crashing thread is the main hwbinder
ioctl loop. IPA worker main threads are polling IPC; cameraserver's fatal
thread is CameraServiceWatchdog. The saved summaries omit the other provider
threads, and rotated logcat's fatal backtraces likewise do not identify the
blocked postprocessor, its request mutex, a torch callback, or the HAL close
caller. Therefore a stack-confirmed use-after-free/deadlock diagnosis would
overstate this evidence. No SIGSEGV/allocator failure is established by these
camera tombstones; their signal is the externally requested SIGABRT.

The existing production-HAL host regression still proves that the original
stop path can destroy descriptors before a postprocessor finishes, and that
cc7de29 repairs that path. The observed one-buffer shutdown stall is consistent
with it. These logs confirm the rear failure is secondary, while they leave
the exact front-stall mechanism and hardware recovery unproven. No new native
code or tests were added in this documentation amendment.

Private host audit artifacts:
`/home/user/A9-build/mainline/integ32-camera-video/native-followup/camera-chain.txt`
contains only selected camera log lines; `confirmation.json` binds source-log
hashes, the provider stack limitations, findings and review scope. The original
capture remains untouched. The integ33 payload hashes and build instructions
above are unchanged.

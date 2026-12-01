# integ31 sweep: drain, ANRs, restart and rear camera controls

Host-only analysis, 2026-10-25. No adb, fastboot, EDL or phone access.
Evidence: `/home/user/A9-build/mainline/sweep-integ31-f1-20261025/`, its
`onb.log`, and sibling `.out`. Frozen image inputs are in
`/home/user/A9-build/mainline/integ-20261025-31/`. Work began from main1502263
in `/home/user/A9-wt/integ31-sweep-analysis`; existing dirty worktrees and
frozen runtime/image files were preserved.

The owner `.out:62` reports B **PASS**, hold7200s, elapsed7370s. Row18 passes
hardware encoder qualification:30 Surface frames, hardware AVC/HEVC20 frames
each, roundtrip30, MP4 host verification30 frames/3000ms/320×240, successful
CPU-read parameter restoration and cleanup. These measured successes stand.

## Hourly drain: final validation rejection, exact predicate not retained

`onb.log:82`, `drain-result.json`: attempted1, failed_phase7, measured0,
start_capacity85, primary_restored1, restored1. `drain-watchdog.json` has
reason2 (normal DONE), attempts1, command_groups_cleared1, stopped groups0.
The stage ran approximately21:21–22:21 in host file times.

Phase6's hourly loop finished: it did not fail the USB/Wi-Fi/screen/charging
conditions or battery margin that stopped integ29. **de334aa** repaired the
old Android basic-grep alternation error; phase7 is a different failure.

At phase7 the original code can reject:

| Predicate | Possible rejection |
|---|---|
| BOOTTIME/MONOTONIC pair | Measured interval outside3600–3660s, negative awake time, inconsistent suspend delta. |
| Relative charge delta | Charge increase/counter reset or delta larger than design FCC. |
| Dedicated QG coverage | Nonpositive elapsed counter, decreasing wakeup count, counter/clock disagreement greater than1s, or coverage outside99–101%. |

No endpoints, sample count, coverage values or exception category were saved.
All these paths collapse to the same phase7 result. **The saved evidence cannot
identify which predicate failed.** Assigning clock drift, QG coverage or a gauge
reset as the actual root cause would invent evidence. The established harness
defect is loss of the decisive diagnostics. Commit **5dedd54** saves private
numeric endpoints before validation and adds fixed `validation_error` codes
1=clock,2=counter,3=QG coverage, retaining the rejected numeric values. Three
focused synthetic rejections prove the distinction without weakening a limit.

Both saved `onb-root-failed-*.sh` commands are optional wakeup-source reads.
Their failures explain `wakeup_sources_before/after=0`; `wakeups()` catches
those failures and returns False. They did not cause phase7.

The user's later instruction supersedes attached-USB drain as the default.
**d736346** implements the detached, unplugged logger and bounded local lease:
[operation, units and counter limitation](mainline-unplugged-drain.md).
Attached USER input suspension remains an explicit diagnostic fallback.
No new physical drain PASS or measurement has been claimed.

## Stability: two real phone ANRs; three files are not three crashes

`stability-events.jsonl` contains exactly two saved events, both boot index0:

| Process | Event | Evidence and supported attribution |
|---|---|---|
| `com.android.phone` | `am_anr`, cause2 | SafetySourceReceiver `REFRESH_SAFETY_SOURCES` broadcast timeout during initialization. |
| `com.android.phone` | `am_anr`, cause1 | Failed-to-complete-startup timeout. The small retained timeout file has no named stack section; it is not a third named process. |

The first63397-byte phone trace has its main thread in
`BinderProxy.transactNative → IServiceManager.checkService2 → ServiceManager`
lookup, reached through `TelephonyServiceManager.ServiceRegisterer.get`,
`SatelliteManager.getITelephony`, `PhoneGlobals.onCreate`, `PhoneApp.onCreate`.
This establishes a real framework Binder/service-manager startup wait. It is
not evidence of a radio HAL wait: `radio_wait=0`. Other phone threads contain
APN initialization and a UserManager Binder call; these are supporting context,
not separately proved ANR causes.

This resembles the unresolved initial Binder startup class in
`runs/phone-anr-integ26-27-20261025.md`, but the retained main-thread RPC is now
service lookup rather than the earlier receiver-registration/DeviceConfig RPCs.
The remote service-manager/server thread or lock is absent, so neither the
exact deadlock nor an image-level causal repair is established. Integ31's
manifest records the services.jar82/83 bind-timeout repair; that does not prove
the retained second event is another instance of the repaired timer defect.
The two events must not be dismissed as a harness artifact.

`stability-traces.jsonl` explains the file counts:

| First retained sample | File summary | Interpretation |
|---|---|---|
| boot0/sample0/slot1 |63397B, `com.android.phone`,128 frames retained | Phone startup Binder stack; repeated Cmdline sections are the same named process. |
| boot0/sample0/slot2 |1002B, startup_timeout1, no sections | Small timeout diagnostic; no additional process identity established. |
| boot1/sample4/slot1 |114613B, primary `system_server` | Bootstrap dump: main thread in `PowerManagerService.nativeInit` via `SystemServer.startBootstrapServices`. It contains other service sections as dump context. |
| boot1/sample4/slots2,3 | Same63397B phone summary and1002B timeout summary | Persistent records repeated across the deliberate reboot, not evidence of two new ANRs. |

The large system_server file's `startup_timeout` hint is not an `am_anr` event
for system_server. The saved event list has no such event or fatal exception.
Its composer, power-stats, suspend, servicemanager, vold, keystore, camera,
netd and statsd sections are dump subjects, not established crash victims.
Java summaries cap at128 frames and native frames are absent here; do not
assign a specific remote lock from this bootstrap snapshot.

The old **crash_or_rotation_observations=3** is reproducible from the code:
initial nonempty inventory contributes1; resetting the baseline after warm
reboot counts retained files again (+1); changed persistent inventory adds1
more. Within-boot signature changes remain0 because that comparison is in a
separate restart branch. It is not a unique incident count.

**de6a168** removes the repeated nonempty post-reboot baseline count and exposes
`reboot_artifact_changes` separately. A changed persistent inventory still
counts once, and initial startup ANRs still fail stability. The host replay
gives2 observations for the integ31-style inventory change, not a PASS.

Final evidence has240 successful probes, lost0, dialogs0, tombstones0,
system_server_fatals0, signature changes0 and three retained `/data/anr` files.
The50 phone and46 server process-summary observations are repeated sampling,
not additional incidents. `A_stability` remains a real failure for the phone
ANRs, with an inflated old observation total and an unclassified server dump.

## Restart: one reboot, provisional FAIL printed before health completed

`onb.log:88–89` is one `restart()`/`restart_health()` sequence. After observing
a changed boot ID and completed B boot, `restart()` unconditionally wrote a
FAIL placeholder with health_verified0. Health then reinstalled/checked probes,
verified mute, real data, sensors and cameras, and replaced it with PASS.
Both rows have request_count1. There is no second reboot attempt in this pair.
The later PASS in the final table is the same saved result printed again.

**0fa1101** persists NOT_RUN/health_pending1 during that interval and prints
`RESTART_PENDING`. Only the completed health check emits the final row verdict.
Broken health still fails; a transport-complete reboot alone cannot pass.

## Rear AF/torch: incremental packaging omitted HAL and tuning

Stock supports both rear features. The NOT_RUN/implementation_missing verdict
correctly describes missing runtime exposure, not hardware N/A. However,
integ31 already contains the host implementation's DT and driver pieces:

- Offline parsing of final `integ.dtb` finds `lens@c` (`hisense,a9-dw9714p`),
  rear `lens-focus`, `torch@d300` (`hisense,a9-pmi632-torch`) and `flash-leds`.
- `integrated-build.json.camera_af_torch` records installed `dw9714p-a9.ko`
  and `pmi632-a9-torch.ko`, refreshed loader, libcamera core, IPA and proxy.
- `cameras/android/native-payload.py` refreshed only those last three binaries;
  it omitted the Android HAL and rear AF tuning. The final vendor image
  therefore inherited **older `/lib64/hw/camera.default.so`** and a rear
  `/share/libcamera/ipa/simple/s5k3l6.yaml` with **no `Af` algorithm**.

Offline vendor extraction verifies the mismatch:

| File | Installed integ31 SHA256 | Cached AF/torch build SHA256 |
|---|---|---|
| `camera.default.so` | `6b67befe6e519feac0b354a9c8a60aefa60970b7afa0fd3e2aeca0448237f0b7` | `00b626606c451687746087303f408eb43f96e60c1a7e033f9ebd8147119f533e` |
| `s5k3l6.yaml` | `cd409e0624de1182bcaa88c786848fb1c7076e31f2f95a01cfccf090bc16b177` | `cbe42361f419ffe40e0853ba2afbcd98001d5fdfba377ec269ee3551a02adda2` |

The cached comparison root is
`/home/user/A9-build/mainline/agent-stab4-20261024/android/overlay`.
The updated YAML contains `- Af:` and the documented A9 fallback parameters.
The Android HAL carries AF mode/result translation and torch availability,
request/result controls and manager callbacks; shipping only the core cannot
replace those pieces. This is a confirmed packaging omission, rather than
proof that the new kernel drivers failed to bind.

**f1ea2fa** adds both files to the required incremental payload. Its synthetic
test checks delivery and refusal when either is absent. The existing patchset
identity check remains. The cached build's `.patched` marker currently fails
that check against main, so **rebuild from current patches before packaging**;
do not bypass the marker or qualify those cached comparison binaries.

Still missing: delivery of that coherent rebuilt HAL/core/IPA/tuning set in a
new image, runtime lens/torch binding and control enumeration, actual near/far
focus/parking and genuine AF lock, and visible torch on/off plus manager and
capture-result verification. Optical calibration and fault/close cleanup remain
physical qualifications. Front AF/torch remain hardware N/A. No new lens/LED
power behavior was implemented or exercised by this packaging repair.

## Changes and verification

All fixes were committed and fast-forwarded to main promptly after their
focused host checks. No independent safety review or physical run is claimed.

| Commit | Scope | Validation |
|---|---|---|
|5dedd54|Retain rejected drain endpoints/category|Three focused phase7 rejections; retained attached-mode tests.|
|0fa1101|Pending restart health instead of a provisional failure|Single-reboot success/broken-health replay; acceptance selftest and USB reconnect fixtures.|
|de6a168|Avoid recounting persistent files after reboot|Unchanged/changed inventory replay, initial ANRs still FAIL; existing stability tests.|
|f1ea2fa|Include Android AF/torch HAL and rear tuning in incremental payload|Required-member/missing-member host fixture; offline installed-vs-build file comparison.|
|d736346|Default unplugged logger, local bounded lease, human prompt, collection/calculation|Five host groups including actual Android-shell replay; NDK clock build, enforcing policy compile, existing selftest/drain/lease tests.|

No phone admissions, running commands, owned device jobs or pending phone
cleanup. Worker checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/codex-d60bdfc658123ccd70072457.md`.

# Drain ARM run: the test image inhibited Android suspend

Host-only investigation, 2026-10-27, from main `02ad1fb`. No device command,
phone access, push or sudo. Evidence: `/home/user/A9-build/mainline/drain-arm-20261027`
and its `.out`; analysis and host tests:
`/home/user/A9-build/mainline/drain-no-suspend-host-20261027`.

The mainline test vendor acquires **`a9ml_test_awake` at boot** and the drain
never released it. This is an intentional, indefinite kernel wakelock left
from an early E Ink test that lost USB on resume. It prevents Android's normal
wakeup-count handshake from reaching a suspend attempt. The block is present
in the actual integ41 vendor image, independently read back with `debugfs`;
`test-inhibitor-readback.json` records the member hash. Earlier plain-idle and
GNSS sleep tests explicitly released this same lock and restored it afterward;
the drain omitted that step. This is a test-path defect, not evidence that the
stock suspend HAL needs replacing.

## What the saved run actually establishes

| Observation | Saved evidence / interpretation |
|---|---|
| Physical unplug/replug | User unplugged 00:41Z, replugged about02:25Z; autonomous journal completed. |
| Measurement | 21 complete samples over3602.030s; capacity96→89, approximately6.996 percentage points/hour as a capacity observation. |
| System sleep | BOOTTIME and MONOTONIC advanced together; computed suspend time0ms; every success/failure counter remained0. No system-suspend transition is observed. |
| Android conditions | Wi-Fi1 in all21 samples; **screen_off0 in sample0**, then1 in the remaining20. The first sample alone explains the old `standby_conditions=0` verdict. Screen-off does not prove kernel suspend. |
| Wakeup attribution | All21 wakeup files are empty and `wakeup_sources=0`. These mean unavailable collection, not zero active wake sources. The old journal did not record the test lock's actual held state. |

The first-sample race is separate from the sustained sleep inhibitor. Android
can wake when USB is removed after the host's screen-off command. The old
logger accepted that first awake sample immediately and then measured an hour
with the test inhibitor still held.

There are additional gauge limitations: changing the historical screen0 to1
in a **synthetic replay** still fails the unchanged QG coverage validation.
The relative counter also rises922→1070313, whereas the current collector
expects discharge to reduce it. Coverage, polarity and current calibration
remain unqualified. This change does not take an absolute value, relax the
coverage threshold, claim an average current or turn this failed run into PASS.
`saved-run-summary.json` preserves the failed conditions plus time and counter
availability; the original logs/verdict remain unchanged.

## Stock comparison

The stock QFIL package's actual
`/system/bin/hw/android.system.suspend@1.0-service` was extracted read-only
through the existing sparse-super/LP/ext4 reader. SHA256:
`d93d5a70d72dd5acdb94a6a8dbee3b50e1735030c99404e21a3b04c2f344b7a7`.
Its init service is `system_suspend`, class `early_hal`, user `system`, group
`system wakelock`, capability `BLOCK_SUSPEND`. These inputs and member hashes
are in `stock-suspend-inputs.json`; no firmware is committed.

REA/Ghidra confirms `SystemSuspend::enableAutosuspend` at`0x10b59c` starts
the autosuspend thread. The thread at`0x10cb04` reads the wakeup-count FD,
waits for its userspace suspend counter to become zero, writes back the
wakeup count, then writes **`mem`** to the state FD. The two full REA evidence
records are retained as `rea-stock-0x10b59c.json` and
`rea-stock-0x10cb04.json`. This agrees with the
[AOSP SystemSuspend implementation](https://android.googlesource.com/platform/system/hardware/interfaces/+/91ad816e2e8be9edd0de7388572f9a1e127462dd/suspend/1.0/default/SystemSuspend.cpp).
Power HAL interactive/performance hints are separate from this suspend worker.

Both the saved stock kernel config and integ41 have `CONFIG_SUSPEND=y`,
`CONFIG_PM_WAKELOCKS=y` and **`CONFIG_PM_AUTOSLEEP` unset**. Android's userspace
suspend worker supplies the state write; kernel autosleep is not required.
The indefinite test wakelock blocks the wakeup-count read before a state write,
which accounts for zero successes **and** zero failures. The old collector
cannot identify additional runtime blockers; the new diagnostic reads will
make those visible instead of treating missing evidence as absence.

CPU/platform power collapse is a separate limitation. Actual integ41 has
`CONFIG_CPU_IDLE=y`, `CONFIG_ARM_PSCI_CPUIDLE` unset and `cpuidle.off=1`, with
clock/domain/regulator ignore-unused boot flags. These can limit energy savings
after a successful logical suspend; they do not explain why the suspend
attempt counters never move. Stock's Qualcomm LPM/PSCI/RPM coordination and
the earlier mainline successful logical-sleep evidence are detailed in
[the existing SoC sleep investigation](plans/soc-sleep-20261024.md). This fix
does not claim RPM vmin/CXSD residency or enable an unqualified idle driver.

## Evidence collection and its overhead

The image's **compiled enforcing policy** allowed reading debugfs
`wakeup_sources`, but denied the diagnostic domain's `sysfs_wakeup` directory,
symlink and file reads. Both `/sys/class/wakeup` and its virtual-device targets
carry this label. Without a readable debugfs table, the fallback's denied glob
returned no entries and silently created empty files. Baseline policy queries
reproduce those denials (`baseline-policy.log`). The fix adds only those
read permissions and read access to `sysfs_wake_lock`; it adds no diagnostic
write to wake locks, generic power state or wakeup counters.

While unplugged, the host performs no root-script pushes/lease writes: its
readiness probe cannot reach the absent USB transport. The detached shell
helper renews a **file timestamp**, not a kernel wakelock. Its one-second poll
and ordinary processes are freezable; they are not a persistent suspend
inhibitor. The root journal requests framework samples every180s. The QG
collector deliberately uses BOOTTIME alarms (up to30s apart;106 recorded QG
wakeups here), takes a temporary device wake lock for its freezable work and
calls `pm_relax` afterward. Idle-after-measurement floor/lease alarms remain
bounded by the original owner deadline. These wakeups and process costs belong
in the measurement; they are not free, and this task does not establish their
current cost. None requires the permanent `a9ml_test_awake` hold.

## Fix and verification

The existing vendor-preparation overlay installs fixed init property handlers
from `acceptance/drain-suspend.rc`. For a boot-completed test B, requesting
`vendor.a9ml.drain.suspend=1` releases **only** `a9ml_test_awake`; requesting0
reacquires it. Init already owns that interface. The common drain helper
records whether this lock was initially held, checks both handler acknowledgement
and actual lock readback, and restores only owned state. Other wake locks and
the ordinary test boot behavior remain intact. There is no forced state write
or framework wake-lock bypass.

The unplugged logger makes a normal `KEYCODE_SLEEP` request after physical
unplug, confirms the first screen-off receipt, releases the test inhibitor and
then takes its timed baseline. It restores the inhibitor in its exit trap,
including failure/replug/deadline. The attached mode uses the same helper and
its existing independent restoration watchdog; charging restoration remains
first. Release/restore errors fail the row, and a failed inhibitor restore
also fails cleanup. Fresh floor, kernel handoff, QG bounds, lease freshness,
absolute device/host deadlines and unconditional return to A remain unchanged.

Wakeup fallback files now retain entry names, field names and values, with
explicit availability/field counts. Every sample records `test_awake_held`.
Failed standby conditions retain elapsed/awake/suspend evidence and identify
the first bad sample, rather than discarding the useful hour's diagnostics.

Focused host checks execute the actual Android shell against synthetic sysfs
and init handlers: owned lock release/restore, preservation of absent/other
locks, denied release, logger error restoration, screen-off after unplug,
nonempty wakeup fallback and historical failure replay. The production overlay
was built from integ41 without modifying its original image; init/policy
readback, metadata preservation and fsck passed. Ten compiled-policy queries
verify the new reads and existing init-only writes, and deny generic diagnostic
power writes. Attached fault/parent-death/deadline restoration and the existing
ARM/logger tests also pass. This is host qualification; a physical run must
still demonstrate successful suspend/resume and usable USB reconnect.

Fresh pinned acceptance assets are prepared at
`/home/user/A9-build/mainline/drain-no-suspend-assets-20261027`. The retained
worktree is `/home/user/A9-wt/drain-no-suspend`. A future owned launch must use
this runtime and these assets: its normal b-try overlay supplies the new init
handlers/policy even with the existing integ41 images. Reusing the frozen old
ARM runtime cannot fix its inhibitor. `prepare_assets` and image packaging now
require the new suspend-helper source pins. No launch was performed here.

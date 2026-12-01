# Unplugged hourly drain POC

Prepared on the host only, 2026-10-25. No phone commands or runtime
qualification. `A9_SWEEP_DRAIN=1` now selects **unplugged** measurement by
default. The measured integ31 run used the older attached-USB implementation;
its result is not an unplugged standby measurement.

## Coordinator operation

Build a fresh vendor/runtime and acceptance asset bundle from these sources.
The clock executable, source pins and enforcing policy have changed. Do not
edit a frozen running image or reuse its old asset manifest. Allow a long
owned B hold (7200 seconds is the existing integrated sweep default).

1. Drain runs first by default, after bounded boot/assets/mute/Wi-Fi
   prerequisites. See [drain-only launch](../scripts/mainline/reboot/DRAIN-STANDALONE.md).
   The sweep reserves max(4500,3600+unplug_window+600) seconds:4800 by default.
   It requires the existing Wi-Fi row to pass. PIN/encoder and final USB/restart
   stages retain their separate reservations.
2. Arming checks the current B boot and reads
   `/sys/module/a9_boot_deadline/parameters/boot_completed == 1`. This getter
   proves the kernel's one-way deadline handoff completed. USB removal does
   not re-arm that completed state. No watchdog is disabled or rewritten.
3. The host installs a detached root logger and an ordinary-shell helper in
   a unique `/data/local/tmp/a9-drain-*` directory. Both use `nohup setsid`,
   closed stdin and file output. Each launcher waits for readiness before its
   transport group is reaped. The shell helper arms the existing vendor
   deadman lease before the root logger acknowledges readiness.
4. The hook prints **`A9_DRAIN_UNPLUG_NOW`**; b-try forwards that exact line to
   its console while retaining it in `onb.log`. Notify the human to unplug
   USB and leave the screen off with Wi-Fi connected. The device allows
   `A9_DRAIN_UNPLUG_WINDOW_S` seconds to unplug (default600); missing the window
   fails cleanly. `A9_DRAIN_REPLUG_NOW` is forwarded65 minutes after observed
   disconnection. Reconnect on that cue.
5. Root waits for the real USB supply's `present=0`, then samples for at least
   3600 seconds. Every180 seconds a `CLOCK_BOOTTIME_ALARM` wakes it for a
   sample. A regular sleep cannot provide observations through suspend.
   The driver's QG FIFO collector wakes within its hardware sampling window.
   No charging/input-suspend, forced-suspend or battery-simulation writes occur.
6. The host waits for adb to return within its original absolute owner budget,
   pulls the completed numeric journal and wakeup tables, and restores the
   previous stay-awake setting and screen state. Intentional USB absence does
   not enter stability-loss accounting. B-try keeps its original timeout and
   exclusive final restore path. There is no second phone lifecycle owner.

The root logger records the charge counter, capacity, design capacity,
BOOTTIME/MONOTONIC clock pair, `/sys/power/suspend_stats` counters and bounded
wakeup-source tables. The shell helper obtains numeric screen-off and
connected-Wi-Fi state for each requested sample. Raw `cmd wifi` and `dumpsys`
output is filtered on device and never saved. A matching sequence prevents a
stale helper response from supplying an endpoint.

The root alarm requests also drive local lease renewal every three minutes.
The helper stops renewing at its pre-armed BOOTTIME deadline or a stop file;
that deadline is within the original host owner end and the existing21600s
uptime cap. The original600s freshness expiry remains: a hung or finished
logger cannot renew indefinitely. Normal Android watchdog behavior remains.
The enforcing addition grants only the root logger's alarm capability and
read access to suspend statistics/the deadline getter. No policy is permissive.

## Result and limits

The host retains private `drain-unplugged.log`, `drain-result.json` and
`drain-wakeup-N.txt`. Original device files remain in their unique directory
for later inspection. No credential or photo data enters the journal.

- Mean current in mA = discharged uAh ×3600 / elapsed seconds /1000.
- Charge-based percent/hour = discharged uAh ×3600 ×100 / elapsed seconds /
  design uAh. `drain_millipercent_per_hour` keeps three decimal places as an
  integer; the console prints decimal units.
- Suspend permille = (BOOTTIME delta − MONOTONIC delta) ×1000 / BOOTTIME delta.
  Suspend-success/failure count deltas provide separate diagnostics.
- Capacity percent/hour is also recorded. Whole-percent capacity is coarse;
  it does not supply a fabricated mA value.

The parser requires a complete hour, ordered samples, USB absent at every
sample, Wi-Fi connected, screen off, battery above35%, sane clock intervals
and a valid non-increasing charge counter. Early reconnect, truncated journal,
counter reset or missing evidence cannot pass. Sampling overhead is included.
Presence checks are sampled observations, not proof that no brief cable
insertion occurred between samples.

**QG counter for unplugged suspend:** the root logger now arms the battery's
root-only `drain_measure` control after observing physical USB removal. This starts the
existing relative QG FIFO/partial-accumulator collector independently of the
USB USER input-pause control. The logger reads `drain_snapshot`, including
charge in uAh and hardware sampled/elapsed milliseconds, instead of the legacy
sampled `battery/charge_counter`. Each inter-sample interval must have99–101%
hardware coverage and agree with BOOTTIME within1s. Missing/overflowed QG data,
a collector error or a reset cannot supply mA or a drain PASS.

The legacy Android charge counter still returns ENODATA after a >5s sample gap;
its endpoint current is not extrapolated over sleep. Stock's own counter is
cached SOC times FCC, which is too coarse for this measurement. The new QG path
is explicitly armed, survives USB removal and suspend, and is stopped by the
logger's exit trap. The existing35% floor,70-minute kernel bound and master-hold
release retry apply. Kernel alarms wake at half the smaller FIFO/S3 window,
capped at30s; their overhead is part of measured drain. This is hardware-sampled
charge with periodic wakes, not an uninterrupted hour of sleep.

Stock addresses, host evidence, and integ32 delivery details:
[unplugged QG driver fix](../scripts/mainline/pmic/battery/unplugged-qg.md).
Hardware coverage/current calibration and physical unplugged qualification
remain for the coordinator's owned run; all validation of this fix was host-only.

On completion/cancellation, a stop flag ends helper renewals; a root logger
sleeping on its alarm observes the flag at its next bounded wake. Without
reconnect, its on-device deadline still ends collection and renewal. UI
restoration requires returning transport. Physical reconnection is manual.

Integ32 failed before the unplug prompt at host phase2: detached logger
startup (framework `framework-ready`, then root `armed`). Phase1 had already
verified the kernel deadline handoff. The framework helper first tried to read
the vendor deadman script for its lease path, then set `vendor.a9ml.maxstay`
in ordinary shell. The packaged enforcing policy denies both operations in
shell and permits them in `a9ml_rootsh`. Path discovery and the bounded property
write/readback now use the existing boot-bound root channel. Only the two
existing allowlisted lease paths can be passed to the framework helper.
Shell still owns Android queries and the volatile FBE lease
touch. No SELinux permission or timer/freshness limit changes.

Failures now retain a fixed `failed_reason` alongside `failed_phase`, including
separate framework/root startup reasons and fixed device startup receipts.
Arbitrary exception/transport text is never included in verdicts. The original
integ32 result contains no reason. Saved boot150/151 logs confirm repeated
shell `sed` read denials on `a9ml-deadman.sh`; the property write was never
reached. Its SELinux verdict ran before logger startup, so that earlier AVC
count alone could not establish the cause. Full attribution and final hold
failure: [integ32 findings](mainline-integ32-drain-bt.md).

The outer host lease keeper had the same vendor-script read and property write,
reflected in integ32's repeated `HOLD_LEASE renewed=0`. It now discovers the
allowlisted path and sets/readbacks the bounded property through `onb-root.py`,
then touches the FBE heartbeat through ordinary
shell only after that succeeds. The original owner deadline, cap, freshness,
parent-death handling and refusal on slotA remain. A host-only query of the
packaged integ32 binary policy confirms shell property set is denied, root
property set is allowed, and shell heartbeat writes are allowed.

For the explicit attached-USB diagnostic fallback only, set
`A9_SWEEP_DRAIN_MODE=usb-input-suspend`. It retains the original USER pause,
restoration watchdog and QG coverage validation; results carry
`usb_attached_fallback=1`. That mode is not representative unplugged standby.

## Host verification

`python3 -I scripts/mainline/acceptance/test-unplugged.py`: five groups cover
calculation/refusal, the actual Android-shell root logger, actual Android-shell
lease/helper bound, fake arm/disconnect/replug/pull/UI restoration plus console
prompt forwarding, and default/fallback reservations. No real transport, RTC
or power supply is accessed. Attached-mode tests, acceptance selftest and the
existing lease tests pass. The expanded clock compiles statically with the
Android NDK. Updated enforcing policy compiles against the actual integ31
vendor CIL and pinned platform inputs.

Host evidence: `/home/user/A9-build/mainline/integ31-unplugged-host/` and
`/tmp/integ31-{unplugged-test,drain-test,selftest,hold-lease-test}.log`.

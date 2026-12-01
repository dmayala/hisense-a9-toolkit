# Arm and forget, with the existing B owner

`A9_DRAIN_ARM=1` selects drain-only, first after B boot verification, pinned
asset installation, muting and Wi-Fi validation. Prerequisites have the existing
120-second hook budget. Normally the console reaches `A9_DRAIN_UNPLUG_NOW`
within about five minutes. Unplug whenever convenient: the arm window defaults
to **21000 seconds**, configurable with `A9_DRAIN_UNPLUG_WINDOW_S` (1..21600).
Waiting alone never fails the row. If USB is never removed, the result is
**`NOT_RUN reason=not_unplugged`**, followed by cleanup and return to A.

The **device** detects physical USB removal and starts its 60-minute journal
then. It stops QG collection after the hour and idles until USB returns; there
is no timed replug window. `A9_DRAIN_REPLUG_NOW` remains an informational cue
65 minutes after the host observes disconnection. Reconnect later at your
convenience, within the original device/owner bound. The host collects the
journal, restores UI state, cleans up and unconditionally returns to A through
the original b-try owner. Intentional USB absence does not count as stability
loss. The detached shell helper renews the existing lease during waiting,
measurement and idle; its original deadline still terminates it.

The **21600-second device cap includes boot, preparation, waiting, measurement
and return margin**. ARM defaults to a maximum 21600-second host hold, clamped
to B's remaining device uptime; it never resets the original owner deadline.
Collection/cleanup retain their margins, so the effective wait may be shorter
than requested. A 21000-second wait plus a full hour cannot both fit this cap:
a late unplug with insufficient time produces `NOT_RUN reason=insufficient_time`
without starting QG measurement, then waits for replug within the same bound.
The reused integ41 image has a 7200-second Wi-Fi session (its
`integrated-build.json` records `wifi_session_seconds=7200`); that independent
deadline is also preserved. The session builder currently permits at most
14400 seconds. If
Wi-Fi has already expired at unplug, the row is `NOT_RUN reason=wifi_prerequisite`.
An hour that loses Wi-Fi midway remains a failed standby measurement. For a
complete hour, unplug at least an hour before these existing deadlines. Replug
must precede the original cap; after it, the existing device return-to-A deadline
wins. The fresh battery floor (>35%), one-way kernel handoff, 600-second lease
freshness and QG's 70-minute maximum are unchanged. Floor/read/firmware errors
still fail; no incomplete hour is reported as measured.

## Explicit attached fallback (disabled by default)

`A9_DRAIN_MODE=charge_suspend` keeps **physical USB attached**, measures the
hour immediately and records `usb_stays_attached=1, charge_suspend=1`. It uses
the existing root-only Qualcomm USER input-suspend path, preferably
`/sys/class/power_supply/a9-usb/input_suspend` (compatible `usb`/`battery`
`input_suspend` nodes are accepted). It requires input-suspend, reads it back,
and unconditionally clears it/restores charging on success, error, floor,
deadline or parent loss using the existing independent restoration watchdog.
It returns to A after collection. This is an attached diagnostic; USB traffic
and USB suspend behavior remain part of its measured overhead. It is never
selected automatically, including when an unplug window expires.

Stock exposes the Qualcomm `POWER_SUPPLY_PROP_INPUT_SUSPEND` battery property,
whose sysfs attribute is `input_suspend`; setting it calls the USER-vote USB/DC
input-suspend setter. See Qualcomm's [battery property registration/setter](https://android.googlesource.com/kernel/msm/+/6a0ab4082beb6e83dc402e4d32063e25cf2192bc/drivers/power/supply/qcom/qpnp-smb5.c),
[USER input-suspend implementation](https://android.googlesource.com/kernel/msm/+/6a0ab4082beb6e83dc402e4d32063e25cf2192bc/drivers/power/supply/qcom/smb5-lib.c)
and [sysfs attribute](https://android.googlesource.com/kernel/msm.git/+/b11404df6e6f68708aa4f113c3ad317d6ad65881/drivers/power/supply/power_supply_sysfs.c).
The exact A9 stock ELF independently confirms the setter/getter at
`0xffffff8008a2eaf0`/`0xffffff8008a2db88`, and its OEM `charging_enabled` branch
inverts the boolean into that input-suspend call. The saved ELF hash, addresses
and existing mainline equivalent are in [stock evidence](../pmic/battery/drain-stock.md).
No new charger/kernel policy is introduced here.

## Exact prepared launches

For the coordinator after the current phone owner has finished. **Neither
command was executed by this host-only task.** These use the retained frozen
worktree, fresh pinned assets and existing integ41 images, with the existing
disposable-data `FORMAT=1` lifecycle. Keep this worktree frozen during execution.

Physical unplug, ARM default 21000-second window:

```sh
env -u A9_SWEEP_SECONDS -u A9_BTRY_HOLD \
  A9_HOME=/home/user/A9-wt/drain-no-suspend \
  A9_DEVICE_JSON=/home/user/A9/local/device.json \
  A9_BTRY_LOGS=/home/user/A9-build/mainline/drain-arm-suspend-20261027 \
  A9_BTRY_FORMAT=1 A9_DRAIN_ARM=1 A9_DRAIN_MODE=unplugged \
  A9_DRAIN_UNPLUG_WINDOW_S=21000 \
  A9_SWEEP_ASSETS=/home/user/A9-build/mainline/drain-no-suspend-assets-20261027 \
  /home/user/A9-wt/drain-no-suspend/scripts/mainline/acceptance/run.sh \
  /home/user/A9-build/mainline/integ-20261026-41
```

Explicit attached fallback, no human unplug/replug action:

```sh
env -u A9_SWEEP_SECONDS \
  A9_HOME=/home/user/A9-wt/drain-no-suspend \
  A9_DEVICE_JSON=/home/user/A9/local/device.json \
  A9_BTRY_LOGS=/home/user/A9-build/mainline/drain-charge-suspend-20261027 \
  A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
  A9_DRAIN_ARM=1 A9_DRAIN_MODE=charge_suspend \
  A9_SWEEP_ASSETS=/home/user/A9-build/mainline/drain-no-suspend-assets-20261027 \
  /home/user/A9-wt/drain-no-suspend/scripts/mainline/acceptance/run.sh \
  /home/user/A9-build/mainline/integ-20261026-41
```

The ordinary `A9_SWEEP_DRAIN=1` path without ARM retains its 600-second default,
first-row behavior and legacy explicit `A9_SWEEP_DRAIN_MODE=usb-input-suspend`
alias. Source changes require rebuilding assets with this worktree's
`scripts/mainline/acceptance/build.py --out`. Host evidence:
`/home/user/A9-build/mainline/drain-no-suspend-host-20261027/`. Physical measurement
on this revision remains unqualified until an owned device run.

The physical ARM run exposed a retained test suspend inhibitor. These prepared
commands now use the corrected runtime/assets; see [no-suspend findings](../../../docs/mainline-drain-no-suspend.md). The original frozen ARM runtime remains unchanged.

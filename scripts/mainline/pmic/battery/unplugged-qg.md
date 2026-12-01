# Unplugged QG charge across suspend

Host-only implementation on branch `fix/battery-unplugged`, based on main
540b309. No adb, fastboot, EDL, phone access or physical qualification.

The unplugged logger now uses QG-accumulated relative charge from
`battery/drain_snapshot`. Its new root-only `battery/drain_measure` control
arms collection before unplug without a USB input-pause vote. Collection
continues across suspend/resume and cable removal; its FIFO/partial samples,
coverage, wakeups and elapsed time survive those transitions. This fixes the
missing charge delta/mA path without extrapolating an endpoint current over
an hour. The legacy Android `battery/charge_counter` retains ENODATA after
unknown sample intervals; cached Android SOC remains a separate estimate.

## Stock first

Original 4.19 stock ELF:
`/home/user/A9-build/mainline/venus-hfi-host-20261024/stock/vmlinux.elf`,
SHA256 `258f157ce827c8997be7e358c06b91fdcb0032d423e978c248d7f5fc858291b5`.
Reused retained REA/Ghidra results under `drain-gauge-host/`; independently
verified all three excerpt segments against original ELF bytes. Original
virtual addresses are preserved. Derived ELF SHA256
`022782cec6b15f004c9184212c88d4e6cde86cd3076d464c75b51f103a811a91`.
New verification and current disassembly are in
`/home/user/A9-build/mainline/battery-unplugged/stock-{verified.json,current.txt}`.

| Stock address | Observed behavior and consequence |
| --- | --- |
| `0xffffff8008a45928`, charge-counter case `0xffffff8008a45aa8..0xffffff8008a45e50` | `qg_psy_get_property` derives charge counter from FCC times rounded/clamped cached `cc_soc` at object offset0x6f4. It does not read an autonomous coulomb register. Copying this property would give coarse SOC steps, not a standby integral. |
| `0xffffff8008a47cf8`, read at `0xffffff8008a47db4` | `qg_get_battery_current` holds burst data with4842 bit0, reads signed16 LAST_BURST_AVG_I at48c6, scales by152588/1000 for subtype3 or305176/1000 otherwise, then releases. Instantaneous current is not charge accumulated through suspend. |
| `0xffffff8008a480a8` | `qg_get_ibat_avg` reads S2_NORMAL_AVG_I at4882 and falls back to burst current for0x8000. An average current property is still not a wall-time charge counter. |
| `0xffffff8008a468d0` | `qpnp_qg_suspend_noirq` inspects FIFO/S3 qualification. When necessary it clears/sets master-hold4841 bit0, harvests `qg_process_rt_fifo`, releases and records sleep time. It does not suspend USB input to collect QG samples. |
| `0xffffff8008a46cb8` | Resume examines4809 bit1 and reads S3 good OCV at4874, then schedules sleep-data processing. Stock reconciles sleep with its model; it does not integrate the last instantaneous current over arbitrary sleep. |
| `0xffffff8008a427f8`, `0xffffff8008a42a88` | RT/FIFO paths use completed signed16 FIFO averages at48a0 plus signed24 partial accumulator488b/count488e. Existing mainline batch accounting already follows this path. |
| `0xffffff8008a473e0`, `0xffffff8008a47480` | Actual ADC count is `1 << ((4851 & 7)+1)` and PMI632 sample interval is4852 times10ms. These supply charge integration time and FIFO/S3 wake bounds. |

Earlier address-specific REA details and source cross-checks:
[drain-stock.md](drain-stock.md). This change reuses that hardware collector;
it does not port Qualcomm's full SOC/learning model or persistent SDAM state.

## Driver and logger behavior

`drain_active` is separate from `drain_user_suspend`. The new control exclusively
owns the existing QG FIFO collector; a competing start returns EBUSY. The
attached diagnostic USER pause still uses its original input/charging cleanup.
Measurement-only start/read/stop and error cleanup change only volatile QG
master hold and the existing alarm. Normal charger safety policy and suspend
charging-stop behavior remain in force.

The collector alarm wakes at half the smaller FIFO/S3 qualification window,
capped at30s. It retains actual sampled duration and never fills master-hold,
S3 or overflow gaps with inferred current. Errors, low fresh/integrated SOC
(35%) and the70-minute bound stop collection. Failed QG release retries on
the existing one-second alarm. Inactive/failed snapshots return an error
instead of a misleading zero counter. There is no automatic background
collector outside an explicitly selected drain stage.

The logger starts collection while attached, then obtains both measurement
endpoints after physical unplug. Subtracting those endpoints excludes the
attached prefix. Its exit trap stops the collector; the kernel bound covers a
lost logger. The journal records the atomic snapshot, source marker and coverage.
The parser requires99–101% hardware coverage in every sample interval, QG elapsed
agreement with BOOTTIME within1s, consistent source/design capacity, and ordered
non-increasing charge. Reset/missing/incomplete data cannot yield a drain PASS.
Periodic collector and logger wake overhead is included in the reported drain.
This is not an uninterrupted hour of deep sleep.

## Host validation and integ32 delivery

Only **`lib/modules/pmi632-battery.ko`** changes among kernel modules
(version **r22f**). The battery node/DT, kernel Image and exported ABI do not
need changes for this fix. Also rebuild acceptance assets (`drain-unplugged.sh`,
`unplugged.py`) and vendor enforcing policy for the exact new `drain_measure`
sysfs label. Generic battery sysfs writes remain denied; ordinary shell cannot
write the measurement control. The existing incremental builder already builds
and pins the battery payload from these sources.

Built artifact:
`/home/user/A9-build/mainline/battery-unplugged/module-final/pmi632-battery.ko`,
SHA256 `5403d7a3616d4ca55964c8385edb83f3f8a065ca4eaf92548efb92a86d8dc425`.
`module-final/battery-build.json` records exact source/config/export identities.
Native ARM64 Kbuild W=1 and modpost passed; all51 import CRCs and vermagic
match integ31's7.2.10-a9+ inputs. Revalidate against integ32 exports if changed.

The default prepared cache `6r3-host/q6/obj` contains links to a removed scratch
tree. Build evidence retains that failed attempt. Successful build used the
private `battery-unplugged/prepared` tree: matching-config generated headers
from `rpmb-scsi-r6-gk-20261024/kernel-compile/obj`, real7.2.10 host tools/wrappers
from `enc-hang-host/obj`, and exact matching autoconf. All private input hashes
are in `prepared-sha256.json`; shared outputs were not repaired or mutated.
The existing module builder's `build(out, kernel, prepared=...)` accepts this
private prepared tree for the next integration build.

Passing evidence under `/home/user/A9-build/mainline/battery-unplugged/`:

- `test-kernel.log`: five groups, including a3609.6s simulated unplugged hour
  through actual suspend/resume functions, exact signed QG charge, zero charger
  writes in the new control path, exclusive starts, unavailable inactive
  snapshots, read/hold-release retry/overflow/deadline failures, and cleanup.
- `test-unplugged.log`: five groups including actual Android mksh logger/helper
  replay,100mA calculation and coverage/reset/source rejection. The root logger
  arms/stops the control and emits QG fields without real battery/RTC access.
- `policy/`: compile against actual integ31 vendor CIL and pinned platform;
  existing queries prove root-only exact controls and deny generic battery writes.
- `test-attached.log`, `test-selftest.log`, `test-legacy.log`, `test-notify.log`:
  attached fallback, acceptance selftest, legacy gap and event behavior pass.
- `module-final/build.log`, `battery-build.json`: clean ARM64 compile/modpost
  and ABI/source verification. `stock-verified.json`: original/excerpt identity.

Author scoped diff check completed; no independent review claimed. Actual
PMI632 sampling coverage, RTC wake behavior, current calibration and hourly
unplugged drain remain physical qualification for the phone owner.

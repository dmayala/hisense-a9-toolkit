# Dogfood Phone startup loop: restored netmgr label aborts radio preparation

The immediate repair is to relabel ordinary `/data/vendor/netmgr` data before
stock-radio preparation changes its metadata. The restored recovery directory
has an obsolete SELinux type. Enforcing policy rejects `chown`, preparation
fails, and neither declared stock radio endpoint starts. Phone reaches its RIL
constructor and waits for the missing HIDL `IRadio/slot1` endpoint. Empty SIM
slots do not remove that initialization requirement.

This is host-only analysis for agent; agent owns dogfood images. No device
commands, sudo, push, flash or image mutation were performed. No device or
subscriber identifiers are reproduced here. Hardware repair remains untested.

## Evidence and startup wait

Inputs: `/home/user/A9-build/mainline/dogfood-bugs-20261027/phone-anr-loop/`.
Derived facts, input hashes, shipped dev4 policy/helper, static code evidence,
old-helper reproduction and focused test log:
`/home/user/A9-build/mainline/dogfood-phone-startup-host-20261027/`.
`analyze.py` regenerates `findings.json` without printing raw logcat.

| Logcat line | Observation |
| --- | --- |
| 975–978 | Init synchronously starts `a9ml-stock-radio-prepare`. |
| 1015 | `vendor_netmgr_recovery_data_file` is invalid under the loaded policy and left unmapped. |
| 1016 | `vendor_init` is denied directory `setattr` from `chown` on `recovery`, enforcing; effective target is `unlabeled`, raw context is the obsolete recovery type. |
| 1017 | Preparation exits status 1 after 8.044 seconds. |
| 9330–9331 | Phone **main** logs the first PhoneFactory network mode and `RIL: init allowedNetworkTypes`. |
| 9333–9358 | AIDL radio interfaces are absent, as expected for this HIDL vendor. |
| 9359 onward | HIDL `android.hardware.radio@1.4::IRadio/slot1` lazy-start requests repeatedly fail; the stock service is configured for explicit eager startup. |
| 13884 | First Phone ANR, Safety Center broadcast. |
| 14573 onward | Repeated Phone `failed to complete startup` ANRs and deaths. |

The full capture has **146 Phone ANRs: 145 startup timeouts and one broadcast
timeout**, with 146 process-death events and zero Phone `am_crash` events.
The median interval between startup ANRs is 7.713 seconds. There are 3,979
log lines containing the slot1 interface/start-request name, including paired
request/diagnostic lines; these are not 3,979 independent transactions.
No QCRIL service-start or IRadio1.4 registration is recorded. Captured properties
agree: `phase=database`, `count=134`, `ready=0`, `state=failed`.

The failing helper has already copied and checksummed the MCFG profiles, and
passed the seed database copy/metadata operations. It then reaches
`chown radio:radio /data/vendor/netmgr/recovery`. Its final recursive
`restorecon` is later, so it cannot repair the label before this failure.
`stock.netmgr=blocked-kernel-abi` is set unconditionally at helper entry; it is
not the reason this file-preparation invocation failed. IPA's separate probe
failure does not veto QCRIL publication in the current helper.

Static REA inspection of dev4 SYSTEM confirms `PhoneGlobals.onCreate` calls
`PhoneFactory.makeDefaultPhones`; RIL construction calls `getRadioProxy`
synchronously before logging its first HAL version. `getRadioProxy` tries
IRadio1.6, 1.5, then 1.4 with **retry=true**. The declared 1.4 slot endpoint
therefore remains a blocking startup dependency. This explains why missing
AIDL interfaces themselves are not the failure and why restarting Phone
repeats the same wait.

There is **no current Phone thread dump** in the supplied ANR text: it contains
only a Settings battery broadcast timeout, with its worker waiting on
`IBatteryStats.getBatteryUsageStats`. The precise current Phone stack is an
inference from its last main-thread logs, persistent HIDL requests and shipped
code, not a claimed captured stack. The analogous actual IRadio wait chain is
retained in [the INTEG24 startup report](../scripts/mainline/cellular/stock/STARTUP.md).
There is no evidence here for a TelephonyProvider database lock or a hung
running qcrild/IMS service; QCRIL is withheld before launch.

REA records in `rea-telephony.json`:

- PhoneGlobals initialization: `ev_38bc80f21bc500839b48f93acb4f736f3245a1edff928bdd4ff45fffd3743a39`.
- RIL constructor: `ev_6fd5d6105552e56ebfde038064e298840662f3d9102d4b9aa9669e4ae34b05fc`.
- Blocking proxy lookup: `ev_5a934be42ebcbfa22cd7ed98375efffaeea0fb21eed112e9b54e1d331c8c6754`.

The provider accepts APKs rather than framework JARs. For the latter two
queries, `telephony-common-inspection.apk` is a static inspection carrier with
**unchanged JAR DEX bytes** and the dev4 TeleService manifest. `dex-carrier.json`
records the transformation and hashes. It is not an installed artifact or
runtime observation. No target was executed.

[e3d4d3b / integ40](mainline-integ40-phone-anr.md) improved retention of early
Phone and remote server stacks. That earlier sample was a synchronous AMS
visual-voicemail receiver-registration RPC, after PhoneFactory initialization;
it is not evidence that today's missing radio endpoint is an AMS deadlock.

## Live repair for agent, without an image

These are instructions for the existing phone owner, **not commands executed
by this worker**. In the owned Android root shell on the same slot B with
cellular/session prerequisites unchanged:

```sh
ls -Zd /data/vendor/netmgr /data/vendor/netmgr/recovery
[ ! -e /data/vendor/netmgr/recovery/recovery_info ] || ls -Z /data/vendor/netmgr/recovery/recovery_info
restorecon -RF /data/vendor/netmgr
ls -Zd /data/vendor/netmgr /data/vendor/netmgr/recovery
[ ! -e /data/vendor/netmgr/recovery/recovery_info ] || ls -Z /data/vendor/netmgr/recovery/recovery_info
```

Expected labels, verified against the **shipped dev4** `vendor_file_contexts`:

| Path | Before | After |
| --- | --- | --- |
| `/data/vendor/netmgr` | Expected `u:object_r:vendor_netmgr_data_file:s0`; no denial observed here. | `u:object_r:vendor_netmgr_data_file:s0` |
| `/data/vendor/netmgr/recovery` | Effective `u:object_r:unlabeled:s0`; MAC-admin readers may show raw `u:object_r:vendor_netmgr_recovery_data_file:s0`. | `u:object_r:vendor_netmgr_data_file:s0` |
| Existing `recovery/recovery_info` | Not captured; may retain the same obsolete recovery type. | `u:object_r:vendor_netmgr_data_file:s0` |

Use the mapped context, not the obsolete recovery type. `restorecon -RF`
repairs the tree using current path rules, including existing children; no
`chcon`, deletion, data wipe or broader radio-tree relabel is needed for the
observed denial. Abort the retry if relabeling fails or the resulting labels
do not match. These are netmgr private files, not protected modem/NV stores.

Confirm the captured stopped state still holds before retrying:

```sh
getprop init.svc.a9ml-stock-radio-prepare
getprop init.svc.vendor.qcrild
getprop init.svc.vendor.qcrild2
getprop vendor.a9ml.cellular.stock.ready
```

With prepare and both QCRIL services `stopped`, and ready `0`, request the
**existing preparation service**:

```sh
setprop ctl.start a9ml-stock-radio-prepare
```

**No reboot is required** to retry this failed oneshot. Its successful ready
publication triggers the existing init actions for both QCRIL instances.
Do not manually set ready, toggle cellular, restart MPSS/WLAN, or restart
SurfaceFlinger. The helper also refuses to overwrite preparation files while
any QCRIL/IMS client is already running. When preparation finishes, inspect:

```sh
getprop vendor.a9ml.cellular.stock.state
getprop vendor.a9ml.cellular.stock.phase
getprop vendor.a9ml.cellular.stock.ready
getprop init.svc.vendor.qcrild
getprop init.svc.vendor.qcrild2
```

Expected: `phase=complete`, `ready=1`, state `starting` (briefly `prepared`),
both clients `running`. `netmgr=blocked-kernel-abi` remains expected. Fresh logs
must then show IRadio publication for both slots and Phone staying alive; AMS
already restarts Phone automatically. Preparation success alone does not
establish HAL registration, IMEI availability, packet data or cellular service.
Capture any next failure rather than assuming this removes every radio defect.

## Source fix, verification and image intake

The helper now runs `restorecon -RF /data/vendor/netmgr` immediately after
checking/creating the parent, before its ownership changes and before descent
into recovery. Failure still exits without publishing ready. Existing final
labeling, checksums, symlink restrictions, data contents, opt-in and service
release conditions remain intact. No SELinux permission or telephony feature
change is needed.

The dev4 helper is byte-identical to the pre-fix source. An actual Android mksh
replay with a synthetic restored-label denial reproduces its status1,
`phase=database`, `ready=0`. Five focused existing-fixture checks pass with the
repair: restored directory success with recovery file contents retained,
relabel failure withholding clients, symlink refusal, checksum refusal and
cellular opt-out. Stubs model the observed label denial; they do not execute
SELinux on the host. `old-helper-replay.log` and `focused-tests.log` retain results.

Compiled dev4 policy TE queries confirm `vendor_init` can relabel from
`unlabeled` to `vendor_netmgr_data_file`, while its read/search/setattr on an
unlabeled directory are denied. `policy-query.json` records the focused
queries. Only unsupported policycap12 is cleared in a disposable host-parser
copy, using the existing acceptance helper; the shipped policy is unchanged.
These queries do not establish live relabel success.

agent was sent the failure chain and is holding final dev9 intake for this
fix. An incremental retaining vendor update must explicitly refresh
`bin/a9ml-stock-radio-prepare.sh`; inheriting dev4 bytes would omit the repair.
The main stock integration recipe already sources this helper. This task
builds no image and claims no post-repair phone qualification.

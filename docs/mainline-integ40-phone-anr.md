# Integ40: recurring Phone ANR and missing remote-server evidence

**The Phone ANR is real; its remote blocking operation remains unidentified.**
Integ39's clean Phone event count did not establish that the Power HAL ordering
repair eliminated this intermittent failure. Integ40 again records a Safety
Center broadcast timeout while Phone initialization waits on ActivityManager.
The supplied archive does not contain the contemporaneous server trace needed
to distinguish an AMS lock owner, Binder congestion, permission/package work,
or general startup scheduling delay. No causal repair or zero-ANR result is
claimed by this change.

Host-only work from main `816489b` (integ40 frozen source `e96e78e`), fresh
worktree `/home/user/A9-wt/integ40-phone-anr`. No adb/fastboot/EDL, phone access,
sudo, push or modification of the captured sweep. Evidence and host results:
`/home/user/A9-build/mainline/integ40-phone-anr-host/`.

## The retained incident

Source: `/home/user/A9-build/mainline/sweep-integ40-f1-20261026/` and its sibling
`.out`. There is one event: `am_anr`, `com.android.phone`, boot index0,
cause_code2 (`REFRESH_SAFETY_SOURCES` broadcast timeout). Its 58,122-byte trace
summary places **main** in:

```
BinderProxy.transactNative / transact
IActivityManager.registerReceiverWithFeature
ContextImpl.registerReceiverInternal / registerReceiver
CarrierVvmPackageInstalledReceiver.register
PhoneGlobals.onCreate / PhoneApp.onCreate
ActivityThread.handleBindApplication
```

The endpoint is the framework ActivityManager service. This is registration of
the visual-voicemail package receiver, not a radio HAL, satellite service or
the Safety Center receiver executing its callback. The initializing main
thread cannot dispatch the timed-out broadcast while waiting on that RPC.
This is a different registration site from integ38's SatelliteAccessController
and a different call from integ33's permission check.

Another Phone Binder thread is importing APNs through
`TelephonyProvider.restoreDefaultAPN` / `initDatabase` / `loadApns`, sampled in
SQLite statement finalization. It is concurrent work in Phone, **not evidence
of a system_server lock owner**. Replacing the APN importer or moving a receiver
to a worker based on this stack would lack a demonstrated causal chain.

## The system_server file is a post-restart bootstrap diagnostic

The 119,283-byte system_server summary first appears at boot index1, sample4.
Its main thread is `SurfaceControl.nativeGetCompositionDataspaces` through
`DisplayManagerService.<init>` and `SystemServer.startBootstrapServices/run/main`.
Its watchdog thread retains `Watchdog.collectThreadDumps`. The earlier Phone
summary also persists at that sample. All within-boot signature-change counts
are zero; there is one inventory change across the intentional restart and no
system_server ANR/fatal event.

This bootstrap dump is from the later boot, not the remote server at the
boot0 Phone timeout. Its stack was **not missed**: integ39's classifier returned
zero unless *every* ANR file in the inventory was recognized bootstrap evidence.
The persistent Phone file prevented that all-or-none result. Reporting now
counts individually recognized bootstrap files, while an exemption still
requires the whole observation to contain only diagnostics. For integ40 the
final count becomes1; the real Phone ANR and FAIL remain. This does not infer
that the underlying display-startup delay is repaired.

## Stock Hisense comparison

Selected OEM package files were read with the existing LP/ext4 reader, without
mounting or extracting a complete image. `stock-inputs.json` records hashes.
Actual stock TeleService is Android11/SDK30, SHA256
`a70195e1f32294685cb85fd2d78c79640b8e4872e850b8064486bcfff287f11b`.
REA confirms its `PhoneGlobals.onCreate` synchronously calls
`CarrierVvmPackageInstalledReceiver.register`, and that method calls
`Context.registerReceiver` for package-added/removed events. The OEM does not
avoid this registration by using a stub or moving it off main. Its inspected
883-class APK contains no `SafetySourceReceiver` class; the 2188-class current
TeleService does. Thus the particular Android16 Safety Center trigger is also
a platform/app difference. This does not prove why the ActivityManager reply
was delayed here, or that stock never experiences slow startup registration.

Actual stock `services.jar` is
`75c546013377af50825ed5345e6f08ab8c0b2341d8f79dcda138f4764b254268`.
Its ANR consumer selects app-only dumps for reports queued over **one minute**;
it has no ten-minute early-boot app-only check. The current GSI consumer uses
a **ten-second** queued-report limit **or** uptime under **ten minutes**.
These are diagnostic-selection limits, not the broadcast's ANR deadline.
No timeout is changed to match stock.

The current integ40 SYSTEM's `services.jar` hashes to
`4fabc43726c375f869cb96b055fb3a9aa5c1e73a5503009af54b988ed0086b58`;
TeleService hashes to
`74973495f61d48cf75c466491f50f1c14889a74874c74d7215a5c0e12f4ac340`.
Stock REA observations and original DEX instruction listings are retained
under the evidence directory, including `stock-rea-complete-evidence.json`.

## Why the current traces cannot identify the remote owner

Both per-boot `anrs.jsonl` and `logcat.log` files are empty. `mainline.tar`
contains kernel/info files and empty logcat files, not raw `/data/anr` payloads.
`stability-traces.jsonl` contains capped method summaries, not the 58,122-byte
Phone dump itself. All three summaries exhausted the old 128-frame budget.
No lock addresses, thread-owner edges, transaction IDs, native server wait or
contemporaneous remote system_server section survives. An alternative full
host capture path was requested; none was supplied during this task.

There are independent losses to repair before the next attempt: the GSI
deliberately omits remote traces for early app ANRs, and the collector's global
frame cap can discard them even when present. Its native-frame pattern also
missed ART's `native:` prefix; C++ signatures with arguments failed its symbol
validation. The following changes address
those diagnostic defects. They are **not a substitute for the missing cause**.

## Diagnostic changes prepared for the next owned run

`phone-anr/diagnostics.py` copies a pinned SYSTEM or patches a pinned jar. It
composes with the existing persistent-startup timer repair. The DEX patch:

- Requests normal server-inclusive collection for Phone reports during early
  boot only when their queue delay is at most the existing ten-second limit.
- Includes Phone's parent/server trace list even for a background/silent ANR.
  It preserves the silent status used by later handling and keeps the original
  `onlyDumpSelf` guard. Expired reports and other apps retain their policy.
- Leaves ANR detection/deadlines, error handling, event reporting and the
  persistent restart cleanup intact. It adds no fake service or ANR exemption.

The existing framework collector controls dump budgets and scheduling; remote
collection can still lag if AMS itself is blocked. Physical completeness is
unqualified. The new image is an opt-in diagnostic candidate.

The bounded text reader now examines at most1MiB and4096 frames per file,
instead of256KiB/128 frames. It retains per-section thread ordinals and monitor
waiter-to-owner edges. Raw JVM/OS thread IDs, lock addresses, arbitrary thread
names, source lines, command arguments and timestamps stay excluded. Unresolved
owners and existing prefix/frame/read limits remain explicit. This replaces
the observed lossy cap; it does not introduce another admission gate.

Both production builders accept `--phone-anr-diagnostics` together with
`--phone-anr-system INPUT`. The flag is opt-in and requires a SYSTEM source;
boot/vendor-only updates cannot change framework ANR collection. Refresh the
host acceptance runtime too, to consume the expanded reader.

## Host validation

The diagnostic jar passes five executions of its **actual rewritten DEX
prefix**: fresh early Phone, expired Phone, another app, post-boot policy, and
an already full dump. Original method suffix, consumer/threshold code,
`isSilentAnr` and persistent restart cleanup are checked unchanged. The
trace-list change is checked at its exact guarded branch. This is not an ART
boot test.

Two focused tests exercise the actual cached Android shell/AWK: a remote server
after more than128 Phone frames and300KiB of input survives, its anonymous
monitor owner resolves, and raw test IDs/names/addresses are absent. A mixed
bootstrap/Phone inventory reports one diagnostic while preserving failure.
The existing27 acceptance/stability/integ31/integ39 tests and dev/release
builder-handoff tests pass. Python syntax and diff whitespace pass.

A private SYSTEM candidate was built from clean source commit `e3d4d3b`:
`/home/user/A9-build/mainline/integ40-phone-anr-host/candidate/system.img`,
3,569,860,608 bytes, SHA256
`1f6222eddb4d34ac9983aa70d799c5b685731c20587973b3d0d9cea319f7f615`.
Input SYSTEM SHA256 is
`a0d2d58c2502020b24a3b9b08efaeb43c8e512ceae2a865d783ed0860e60bafb`.
Installed services.jar SHA256 is
`dc8e3bab21a392d58e39b989e98b065fac50d84f9226a6559e15928b63d0b469`.
Jar readback, mode/owner/SELinux/timestamp preservation and `e2fsck -fn` pass;
the 15GiB host free-space floor remains. `candidate/result.json` explicitly
records `anr_root_cause_fixed=false` and `phone_tested=false`. The original
image is untouched. No hardware qualification or ART boot was performed.

`classification-replay.json` checks the actual retained mixed inventory and
reports one bootstrap file, one Phone ANR and the unchanged FAIL. It does not
invent missing raw stack frames or replace the saved sweep verdict.

The next causal step requires an owned capture of the same Phone timeout with
the remote server stack/monitor owner, or a full contemporaneous host capture
not present here. Keep A_stability failed. Do not disable Safety Center, skip
the event, raise ANR deadlines or claim the intermittent defect is fixed.

# Integ42 Phone ANR: remote capture obtained, earlier blocker unresolved

The new server-inclusive capture worked. Integ42 still has one real startup
`com.android.phone` ANR, but its retained dump samples Phone after it has left
application initialization. It does not identify the earlier ActivityManager
RPC blocker seen in integ33/38/40. No causal kernel/image repair or zero-ANR
result is established, and `A_stability` correctly remains **FAIL**.

Host-only analysis followed completion of both INTEG43 dogfood bundles. Fresh
worktree `/home/user/A9-wt/integ42-phone-anr`, from main `e878ffe`; no device
commands, sudo, push or capture modifications. Inputs:
`/home/user/A9-build/mainline/sweep-integ42-f1-20261027` and its sibling `.out`.
Reproducible assertions, input hashes and selected stacks are in
`/home/user/A9-build/mainline/integ42-phone-anr-host/{analyze.py,findings.json,analyze.log}`.

## The incident and the actual Phone stack

`stability-events.jsonl` contains exactly one `am_anr`, boot0,
`com.android.phone`, cause_code2: the Safety Center broadcast-timeout category.
The first trace record, boot0/sample0, describes a 666,863-byte ANR file. It
contains both Phone and system_server. Reader return code0, complete1,
prefix_truncated0 and frame_limit_reached0 confirm that the expanded reader
retained these sections without exhausting its read/frame limits.

Phone's 193 retained Java frames put **main** in:

```
java.lang.Thread.nativeCreate / start
ThreadPoolExecutor.addWorker / ensurePrestart
ScheduledThreadPoolExecutor.delayedExecute / schedule / execute
Executors$DelegatedExecutorService.execute
NullCipherNotifier.scheduleOnEnabled / disable
GsmCdmaPhone.handleNullCipherNotificationPreferenceChanged
GsmCdmaPhone.handleRadioAvailable / handleMessage
Handler.dispatchMessage / Looper.loop
ActivityThread.main
```

The native frames include libc `__rt_sigprocmask`, `__init_static_tls` and
`pthread_create`, followed by ART `Thread::CreateNativeThread`. There is no
`BinderProxy.transact` frame in this Phone section. This is a radio-available
message handler creating a security-notification worker; it is not
`PhoneGlobals.onCreate` registering a receiver. A stack sample in thread creation
does not establish a prolonged pthread stall, resource exhaustion or a kernel
TLS defect. The retained record lacks the duration and scheduler evidence to
make that claim.

This differs materially from [integ40](mainline-integ40-phone-anr.md), where
main was still in the synchronous visual-voicemail receiver registration RPC.
The same broadcast-timeout category does not prove that every occurrence has
the same immediate blocking call. Integ42's dump cannot reconstruct the earlier
main-thread activity over the broadcast deadline.

## What system_server is doing in the same report

The report now includes **1,528 system_server Java frames**. Its real main
thread is idle in `MessageQueue.nativePollOnce` → `Looper.loop` →
`SystemServer.run/main`. No retained server frame is in
`registerReceiverWithFeature`.

Several permission/package paths are active: UID permission checks through
UserManager/PermissionService, PackageManager snapshots, package-information
requests, default-role initialization and service teardown. Seven threads have
`Thread.holdsLock` at the top of a `PackageManagerService.snapshotComputer`
stack. That method tests lock ownership; this frame alone is **not** evidence
that they are blocked acquiring a PackageManager monitor. The sanitized records
do not preserve every thread state, held-monitor annotation or RPC association.
These stacks do not identify a Phone-serving Binder transaction or its delay.

The one retained monitor waiter edge is JobScheduler handler ordinal3 → owner
ordinal98. Owner98 has no Java frames; its native frames are Binder
`talkWithDriver`/`joinThreadPool`. This is not a demonstrated AMS/Phone wait
chain or a deadlock. Thread dumps are not an atomic trace of every thread's
history; this edge cannot justify changing JobScheduler, package permissions or
Binder limits. Ordinals are local to this section, not process/thread IDs.

The ANR consumer itself is present in
`ProcessErrorStateRecord.appNotResponding` → `StackTracesDumpHelper` →
`Debug.dumpJavaBacktraceToFileTimeout`. Thus the remote capture missing from
integ40 is physically represented here. There is no Phone registration wait in this capture. The next causal evidence must cover the
deadline interval and its transaction/monitor/scheduler timing, rather than
assuming the later sampled server work caused it.

## The separate system_server file is a later bootstrap diagnostic

At boot1/sample5, a **119,324-byte** file has system_server main in
`SurfaceControl.nativeGetCompositionDataspaces` →
`DisplayManagerService.<init>` → `SystemServer.startBootstrapServices`.
The classifier already reports `bootstrap_dump_files=1`; it was not missed.
The 666,863-byte Phone report also reappears after this intentional restart,
with identical retained sections. Its nested system_server section is not a
second independent system_server ANR.

The 7,110-second acceptance window reports one Phone ANR event, zero
system_server fatals/crash loops, zero within-boot artifact signature changes,
and one inventory change across the deliberate reboot. The persistent Phone
incident prevents the bootstrap-only exemption. Reclassifying this observation
as PASS would hide a real ANR; no classifier change is appropriate.

## Stock comparison and limits

The earlier [stock binary comparison](mainline-integ40-phone-anr.md#stock-hisense-comparison)
established that Hisense Android11 also synchronously registers the
visual-voicemail receiver from `PhoneGlobals.onCreate`. It does not avoid that
call with a stub or worker. The current Android16 Safety Center trigger and
telephony initialization differ from that stock platform. This later sample
does not show why stock would reply faster, nor demonstrate a missing service
that can safely be supplied or removed to cure this occurrence. Previous
console and Power HAL ordering repairs remain useful but are not proven to
eliminate the intermittent ANR.

The supplied `mainline.tar` still contains no raw `/data/anr` payloads. Both
per-boot `anrs.jsonl` and `logcat.log` files are empty. Consequently CPU load,
ANR detection-versus-dump timing, complete thread states, locked-monitor
annotations and Binder transaction timing cannot be recovered from that
archive. `complete=1` describes successful bounded parsing, not retention of
all original dump metadata.

No timeout increase, Safety Center suppression, Phone event exemption, speculative
thread-creation patch or services.jar change is made. Dogfood2's daily SYSTEM
remains the exact requested v8 base (with release-only finalization in strict);
this analysis does not insert the diagnostic SYSTEM into either daily bundle.
The intermittent boot ANR remains a documented known issue.

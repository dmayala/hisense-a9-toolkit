# Integ32 unplugged startup and Bluetooth evidence

Host-only investigation, 2026-10-26. No adb, fastboot, EDL, phone commands,
retry, or changes to the frozen running sweep. The original coordinator owns
the sweep and its cleanup. Evidence:
`/home/user/A9-build/mainline/sweep-integ32-f1-20261026`, its `.out`, and
`onb.log`. Image `integ-20261025-32`, source `e4120b5`, recorded main `c1f45b4`.

## Unplugged failed_phase2

In `d736346`/`e4120b5`, phase1 reads the completed kernel deadline handoff,
saves UI state, installs the clock/logger and prepares the sleeping screen.
Phase2 starts the detached framework helper, waits for `framework-ready`,
then starts the root helper and waits for `armed`. Only phase3 prints
`A9_DRAIN_UNPLUG_NOW`. Thus this failure was before measurement or physical
unplug, after deadline verification. The old catch discarded its exception.

The framework helper first reads `/vendor/bin/a9ml-deadman.sh` to find the
lease path, then writes `vendor.a9ml.maxstay`, under `set -e`. Integ32's
packaged enforcing policy denies shell both the vendor-file read and the
property write. The read fails first. The outer host lease keeper contains
the same sequence; its log contains only `renewed=0`.
The policy already permits `a9ml_rootsh` to set that property and permits shell
to touch the FBE hold file. Root already has the alarm capability.

This was checked against `vendor.img`'s actual `precompiled_sepolicy`, using
libsepol and the existing host-only functionfs capability parsing adjustment.
No device policy was changed. Query/tool evidence is under
`/home/user/A9-build/mainline/integ32-policy-access{.c,.log}` and
`integ32-policy-{host.bin,access}` (the original binary is `integ32-policy.bin`).

The drain now discovers the existing lease path and writes/readbacks the same
bounded property through its existing boot-bound root channel; shell retains
framework queries and the heartbeat. Only the two existing fixed lease paths
can pass to shell; an arbitrary root response is refused.
The host keeper likewise uses the existing root helper for path discovery/the property and
ordinary shell for the heartbeat. Timer bounds, freshness and cleanup stay in
place. No new policy grant or permissive domain is required.

`failed_reason` now identifies the fixed operation or a fixed device startup
receipt. Both attached and unplugged paths retain reasons. The sweep verdict
filter accepts only the explicit fixed reason vocabulary, never arbitrary
exception text. Startup failures still do not announce unplug or report an
attempt. Numeric device journal failure codes also have fixed reason names.

The row with825 AVCs ran **before** the drain started. Its comparison with
integ31's612 is not a drain-specific denial count. The saved logs now confirm
the vendor-script denial: boot150 `kernel.log:4149` and many later records
have `comm=sed`, `name=a9ml-deadman.sh`, source `shell`, target `vendor_file`,
class `file`, denied `read`, enforcing. There are70 such kernel records in
boot150 and1363 in boot151. They include repeated keeper attempts; they are
not counts of unique drain attempts. Boot150 `logcat.log.prev:57176` records
another such denial during drain preparation, immediately after the regular
keeper denial at57132. Both original consumers use this failing read under
`set -e`. No root logger alarm/measurement denial was found; original control
flow fails before starting that logger. The property denial is a separate
next blocker proved by binary policy, rather than the first observed syscall.

## Bluetooth

The original row has `seen_on=1`, `disabled=1`, `dropped=0`, `probes=24`,
`window_s=344`, `crash_or_evidence_loss=1`. The last flag combines a failed or
malformed sample, a framework crash-count change, and a matching crash-log
signature change (which also includes log rotation). It does not by itself
prove a Bluetooth crash. The live sanitized stability trace inventory has
camera and `soft_ipa_proxy` records, with no Bluetooth process attribution.

Rows now retain separate numeric `evidence_losses`,
`framework_crash_count_changes` and `log_signature_changes`. Existing verdict
criteria remain. No raw Bluetooth address, log hash or payload is exported.
The complete pulled evidence identifies the **recorded crashes as camera**:

| Boot150 `logcat.log.prev` | Retained evidence |
|---|---|
|29134,29306,29462|CameraServiceWatchdog pre-watchdog, abort, and abort message naming `disconnectImpl`.|
|44707,53314,53544|A second CameraServiceWatchdog pre-watchdog/abort with the same `disconnectImpl` message.|
|29307–29310 and53315–53318|Each cameraserver abort also signals the camera provider and two `soft_ipa_proxy` children.|

The sanitized `tombstones.jsonl` has two cameraserver, two camera-provider and
four IPA-helper records. Boot151 repeats these persistent records after the
intentional reboot; they are not eight new Bluetooth crashes. The camera
stream/flush lifetime repair `05cfebc` was independently merged into main as
`cc7de29`; this sweep used the earlier frozen image and does not validate it.

There is **no retained Bluetooth am_crash, am_anr, native fatal, service crash
or Bluetooth tombstone** in either saved boot. Boot150's retained Bluetooth
dump activity stays in one process. Its sole process death follows the
explicit `disable(android, true)` at `logcat.log.prev:55422`, through normal
ON → TURNING_OFF → BLE_ON → BLE_TURNING_OFF → OFF, unbind at55888 and death
at56029–56040. That is requested shutdown, not a demonstrated stack crash.

The old flag's precise trigger remains **unknown**: failed/malformed sample,
crash-count formatting/availability change or matching log-signature change
were not separately retained. The earliest portion of the344s test is also
outside the retained logcat rotation (boot150's oldest saved log begins at
Android wall time10-17 16:04:43, whereas the adapter's retained creation time
is16:02:17). Therefore a complete crash-free window cannot be certified, nor
can an earlier lost crash be ruled out. Preserve FAIL; do not invent a
Bluetooth driver fix or attribute camera tombstones to Bluetooth. New counters
make the next run's failure branch explicit. Android wall time changes during
this boot; kernel uptime and boot/file/line references avoid that ambiguity.

## End-of-hold HANG and late evidence failures

Boot151 `kernel.log:4324` records boot completion at105s and a5400s Android
hold. At15223 it explicitly records **`firing (hold-expired) at 5508s: reboot
to bootloader`**. This is the existing deadman firing after105+5400s, not a
kernel crash or a newly rearmed boot-deadline watchdog. All host keeper
renewals failed at vendor-script lookup, so the FBE heartbeat never kept this
post-restart boot held through the owner's remaining host window.

The host `.out` then records `HANG detail=fastboot_during_hold elapsed=7361s`.
The original owner performed one TWRP data-format repair during return toA,
pulled both saved boots, and ended with `slot_A=1`. This worker neither
performed nor took ownership of any recovery operation.

The final rows remain failures and must not be relabeled:

- `A_stability`: `anrs=-1`, `tombstones=-1`, lost185; native/events/window
  losses92 each, incomplete snapshots92, diagnostic loss1. Negative inventory
  means unreadable after transport loss, not negative/zero incidents. The8
  crash/rotation observations combine inventory transitions; they are not a
  unique crash count. Earlier camera aborts/ANR evidence remain real problems
  independently of this late loss. Saved captures also include startup
  system-server dumps; no system-server fatal/crash loop was retained.
- `30_fp_no_dumps`: files0, scan_errors1, scans2. The late scan was unreadable
  after loss; this is not a discovered fingerprint dump or a passed final scan.
- `cleanup`: completed0, app stop/BT disable/E Ink close0; Wi-Fi status rc1
  after12 failed polls. The stage could not verify cleanup after B left Android.
  Separate owner return-to-A completion does not turn this sweep row into PASS.

The keeper/path fix addresses the missing hold renewal that caused this late
loss. There has been no retry or phone qualification of the fixed image.
Sanitized attribution/counts and coverage are retained at
`/home/user/A9-build/mainline/integ32-runtime-attribution.json`.

## Host validation and commits

- `a6ade3f`, merge `60db698`: drain root property write/startup reasons.
- `964cf31`, merge `dc37ba4`: fixed reason export through the verdict filter.
- `6d47324`, merge `79e81a1`: host lease keeper root property write.
- `bc88c1b`, merge `f7c6736`: Bluetooth failure-branch counters and initial report.
- `40eedc0`, merge `bda7bb7`: root vendor-script discovery and strict lease-path validation.
- `07da2bf`: readable numeric request cue and Android-shell mode check.
- Unplugged5 groups PASS: actual Android mksh root/helper, denied shell setter,
  root alarm refusal, fake disconnect/replug and startup refusal, reason export.
- Attached drain6 and integ31 regressions5 PASS.
- Acceptance selftest5 PASS, including separate Bluetooth evidence-loss,
  framework crash-count and signature transitions.
- Lease3 PASS: Android-shell replay with shell property writes refused,
  reboot against the original owner deadline, slotA refusal, cap/freshness and
  keeper parent death using fake transport.

Logs: `/home/user/A9-build/mainline/integ32-{unplugged-test,drain-test,drain-integ31-test,acceptance-selftest,bluetooth-selftest,hold-lease-test}.log`.
Review tier: author host smoke and source check; ordinary plumbing, no new
power behavior, policy permission, credential path or device qualification.

The root logger's numeric `request` file also needs mode0644 for the ordinary
shell helper to read it: root's umask077 otherwise leaves it root0600. This
later sampling blocker was found during source inspection, not reached in the
original phase2 failure. It now uses the same readability as the numeric
journal and wakeup files; the parent directory stays private to shell/root.
The Android-shell replay checks the request mode before simulating a reply.

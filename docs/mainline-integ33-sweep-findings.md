# integ33 sweep: probe boot selection and precise ANR reporting

Host-only analysis, 2026-10-26, starting from main `16de68d` in a fresh
`/home/user/A9-wt/integ33-harness` worktree. Evidence is private under
`/home/user/A9-build/mainline/sweep-integ33-f1-20261026/` and its sibling
`.out`. No phone access or push was performed.

Every functional row passed, including video, Bluetooth, hardware encoding,
PIN, MTP and restart. B completed its 7200-second hold. These successes remain
valid; stability is a separate failure.

## Hardware encoder verdict used the wrong boot

Saved boot 152 contains the passing qualification: native_pass=1,
firmware_response_records=18, buffer_completions=5, no timeouts, firmware
errors or kernel splats, diagnostics_ok=1. Boot 153 follows the deliberate
restart and has probe_seen=0. The owner only accepted diagnostics from the
latest boot, incorrectly turning the run into
`HANG detail=hvenc_qualification_diagnostics`.

The owner now selects the latest saved boot **containing a probe**. A later
boot without a probe leaves that result intact; a later partial or failed
probe replaces the earlier success. Native completion and clean diagnostics
are still required. Host qualification results and synthetic MP4 are offered
to both saved boots, and the existing extractor attaches them only where a
probe is present. The later unprobed boot does not receive those artifacts.

## One confirmed phone ANR; two retained files

`stability-events.jsonl` contains one unique event: boot index 0,
`com.android.phone`, `am_anr`, cause_code=2 (Safety Center
`REFRESH_SAFETY_SOURCES` broadcast timeout). There is no saved
failed-to-complete-startup event in this run. This differs from the two real
phone events in [integ31](mainline-integ31-sweep-findings.md).

The 67,294-byte phone trace starts with the main thread in
`BinderProxy.transactNative` → `IActivityManager.checkPermissionForDevice` →
`PermissionManager.checkPermissionUncached`, reached from
`PhoneInterfaceManager.enforceModifyPermission` / `registerMmTelFeatureCallback`
and IMS feature initialization. It establishes a framework permission-check
Binder wait. `radio_wait=0`; the remote server lock/thread is not retained,
so neither a radio HAL wait nor an exact deadlock cause is established.

The final two `/data/anr` files are:

| File summary | Supported interpretation |
|---|---|
| 67,294 bytes, primary subject `com.android.phone`, unchanged across restart | Persistent trace supporting the confirmed phone ANR; not a new event on boot 1. |
| 119,614 bytes, primary subject `system_server` | Bootstrap dump, main thread in `PowerManagerService.nativeInit` via `SystemServer.startBootstrapServices`; supporting service sections are dump subjects. |

The saved pre-restart system_server dump is 114,644 bytes. Its replacement
explains the one `reboot_artifact_changes` observation. There is no recorded
system_server ANR event or fatal exception. Both dump readers cap retained
frames; a dump alone does not establish another ANR incident.

`anrs=2` previously counted files, while `signature_changes.anrs=0` counted
changes **within** a boot. Initial nonempty crash evidence and the changed
persistent inventory across restart account for the two
`crash_or_rotation_observations`. Zero within-boot changes do not excuse the
startup ANR. The row now reports `anr_files`, `anr_events`, per-process event
details (boot, numeric cause and count), primary `anr_dump_subjects`, and
unparsed event records. Repeated snapshots are deduplicated; subject names
come from the existing restricted parser. Existing failure criteria remain.
Cause codes: 0=unclassified, 1=startup timeout, 2=Safety Center refresh,
3=credential-protected data from direct boot.

## Return to A

**Update after integ34:** the B-side preparation below failed before its
format command and consumed the A repair allowance. It has been reverted;
the A-side repair remains available. See the
[integ34 return findings](mainline-integ34-return-a-findings.md).

The saved return logs show `formatted=1 A_entered_recovery=1`. The first A
boot entered TWRP; the existing bounded format succeeded without the metadata
retry, and the next Android A boot completed. The logs do not retain A's
failed-boot reason or prove a stale BCB. No miscellaneous-partition change
is justified by that evidence beyond the existing TWRP BCB-clear hook.

For a run that successfully formatted data and completed B boot, the runner
now prepares that disposable shared data in B TWRP before its first Android A
boot, if fresh B identity is available. The formatter verifies recovery slot
B before writing and after the existing bounded metadata/recovery retry.
It checks TWRP's existing BCB-clear hook, then uses the normal bootloader
selection of A and requires Android completion. The single repair allowance
is consumed before entry, preventing a second repair after log collection.
Preparation failure still attempts A return and vetoes a final PASS.
Unformatted runs and unavailable B transport retain the existing A fallback.

This removes the deliberate first A attempt against B's formatted data; it
does not prove every recovery entry will disappear. The exact recovery diff
received independent source review (GO); physical effectiveness is untested.

## Host validation and local delivery

- ANR reporting: existing integ31 regressions plus one event/file distinction
  replay, and the five stability tests, including the cached Android parser.
- HVENC: five fake-transport cases covering probe before/after restart,
  incomplete native result, firmware timeout and a later partial probe.
- Return: five focused inert shell groups covering ordering, once-only repair,
  ordinary/unavailable return, wrong-slot refusal, format/BCB failures and
  bounded metadata retry; one complete fake FORMAT lifecycle.
- Shell syntax and diff whitespace checks pass. No real transport was used.

Changes are committed and merged locally as their host checks pass; no push.
Task checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/codex-f8221df0b4362e3500f935c0.md`.

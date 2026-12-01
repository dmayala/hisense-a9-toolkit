# Integ39 stability: bootstrap dumps and a separate app crash

The retained system_server stacks are **boot-time diagnostics**, not evidence
of a system_server ANR during steady operation in the 7112-second window.
The classifier incorrectly treated the initial nonempty dump inventory and
its change across the deliberate restart as failure observations.

There is also a real recorded **Digital Wellbeing app crash**. Correcting the
dump classification leaves integ39's A_stability **FAIL** for that event.
It does not establish a clean run or justify discarding the event.

Host-only task from main `eb74fdf` (includes `c5a3347`), fresh worktree
`/home/user/A9-wt/integ39-stability`. No adb/fastboot/EDL, phone access, sudo,
push, image mutation or sweep launch. Original captures remain unchanged.

## What the saved samples establish

Inputs: `/home/user/A9-build/mainline/sweep-integ39-f1-20261026/`, including
`acceptance.json`, `stability-traces.jsonl`, `stability-events.jsonl`,
`stability-evidence.json`, and the sibling `.out`.

| First retained observation | Trace summary | Attribution |
|---|---|---|
| Boot index0, sample0, slot1 | 117,425 bytes; primary system_server | Already present at the initial baseline. |
| Boot index1, sample4, slot1 | 117,840 bytes; primary system_server | First seen at the post-restart baseline. |
| Boot index1, sample4, slot2 | 117,425 bytes; same earlier summary | Persistent bootstrap evidence across restart. |

Every primary main-thread stack is
`SurfaceControl.nativeGetCompositionDataspaces` →
`SurfaceControl.getCompositionColorSpaces` → `DisplayManagerService.<init>` →
`SystemServiceManager.startService` → `SystemServer.startBootstrapServices` →
`SystemServer.run` / `main`. This places the sampled work in system_server
construction, querying SurfaceFlinger composition dataspaces. It is no longer
the PowerManager nativeInit stack seen before the Power HAL ordering repair.
Supporting power, suspend, composer and other process sections are dump
subjects, not additional ANR events.

The final row has 506 window probes, lost=0, dialogs=0, anr_events=0,
system_server_fatals=0, tombstones=0. All three **within-boot** signature-change
counters are zero. The single persistent-inventory change occurs across the
intentional restart. Thus there is no retained evidence of a newly generated
system_server diagnostic during either sampled running interval. The overall
7112 seconds includes that restart and its startup.

The collector retained methods and file sizes, not raw ANR payloads, creation
times or watchdog reasons. Its 128-frame cap was reached after retaining the
bootstrap main stack. Per-boot `anrs.jsonl` / `logcat.log` are empty and crash
capture counts are zero. Exact dump creation times, byte identity of the
recurring summary, native transaction owner and startup delay remain unknown.
No fatal watchdog or system_server ANR is established by a file in `/data/anr`.
This classification does not declare the underlying startup delay repaired.

## The event omitted from the original row's attribution

`stability-events.jsonl` has one record: boot index0, `am_crash`,
`com.google.android.apps.wellbeing`, cause_code3. The retained reason category
is **Cannot access credential-protected data from direct boot**. There is no
Phone ANR event and no system_server ANR event. Repeated row printouts are not
additional events.

The crash was present in the initial boot's event buffer; the scrubbed record
does not locate it precisely relative to the host window start. Existing
acceptance policy includes real startup crashes present at the first sample.
That policy remains. No app stack or cause beyond the direct-boot exception
is retained, so this change neither patches nor suppresses Wellbeing.

## Classifier repair

`acceptance/onb.py` now recognizes a bootstrap diagnostic only from a complete
current trace inventory matching the snapshot's ANR and tombstone counts.
Every ANR file must have a complete, non-prefix-truncated primary system_server
section whose **main** thread contains `startBootstrapServices`, `run` and
`main`. Merely naming system_server is insufficient. The full current read is
used even when its summaries have already been saved and deduplicated.

Only an initial boot baseline, and a change between two recognized boot
baselines during the explicit restart, can receive this attribution.
Within-boot changes still fail, including a change first seen by the final
snapshot. Unknown files, incomplete reads/inventories, real ANR/crash events,
tombstones, dialogs, system_server fatals and observation loss retain their
failure behavior. No filename-wide or process-wide exception is added.

The raw counters remain visible. The verdict uses the count after excluding
observations containing **only** recognized bootstrap diagnostics. Parsed
app crashes now receive the same per-process/cause reporting as ANR events.

| Integ39 replay field | Revised value |
|---|---:|
| anr_files / bootstrap_dump_files | 2 / 2 |
| anr_events / crash_events | 0 / 1 |
| crash_or_rotation_observations | 2 |
| boot_diagnostic_only_observations | 1 |
| failure_observations | 1 |
| reboot_artifact_changes | 1 |
| A_stability | FAIL: Wellbeing crash, boot0, cause3 |

The initial observation combines the crash and a diagnostic, so it remains a
failure observation. Only the reboot's diagnostic-only change is excluded.
A separate counterfactual replay without the crash event passes with the same
two bootstrap files; that is a classifier test, not a hardware PASS.

## Validation and consumption

Evidence: `/home/user/A9-build/mainline/integ39-stability-host/`.
The saved typed trace/event replay uses synthetic metadata equality labels to
reproduce the recorded unchanged-within-boot / changed-at-restart relations;
it is not a recovered raw snapshot stream. `replay.json` retains input hashes,
both results and that limitation. No historical acceptance file was rewritten.

All 27 tests pass: five focused integ39 groups, seven integ31 regressions,
five stability groups, five STAB groups (including the cached Android parser),
and five acceptance selftest groups. Cases cover the retained bootstrap chain,
restart persistence, Wellbeing cause/count, real ANRs, unknown/partial traces,
inventory mismatch, tombstones and a final-snapshot mutation. Diff whitespace
and Python syntax checks pass. All transports are inert fixtures.

Stage the updated host `acceptance/onb.py` in the next frozen runtime bundle.
No kernel, HAL or SYSTEM change is required for this classifier repair.
The current integ39 run remains failed for the recorded app crash; a new owned
run must establish the next actual stability verdict.

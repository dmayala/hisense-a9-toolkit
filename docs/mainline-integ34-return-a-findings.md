# integ34: restore the A-side data repair

Host-only investigation, 2026-10-26, from local main `61cc141` in fresh
worktree `/home/user/A9-wt/integ34-return-a`. Evidence:
`/home/user/A9-build/mainline/sweep-integ34-f1-20261026/` and its sibling
`.out`. No phone access or push was performed.

## Failure boundary

B completed its 7200-second hold. The return then printed the new
`prepare disposable data in B TWRP` marker, selected A, and observed
`Android A entered recovery before boot_completed`. The final verdict was
`NOUSB ... slot_A=0 detail=return_A_failed`. The user's subsequent manual
TWRP format and `scripts/twrp.sh exit` brought A back.

The saved preparation evidence is narrower than "B formatted data and A
rejected it":

- `boot-probe.log` records a successful `pre_return_b` probe.
- `return-a-repair.log` is only 32 bytes:
  `formatted=1 prepared_before_A=1`.
- Neither `return-a-format.log` nor `return-a-format-retry.log` exists.
- There is no unexpected-recovery-slot diagnostic in the `.out` file.

In `3c6fa17`, the preparation marker is written **before** requesting recovery.
The formatter opens `return-a-format.log` before executing `twrp format data`.
The absent file therefore establishes that this preparation never reached
the format command. The unrecorded recovery reboot status and recovery wait
leave the exact transport/reboot failure unresolved; those two steps precede
the slot check and format. The metadata-clear retry is later still, so it did
not run. The BCB-clear hook after preparation was not reached either.

The definite runner bug is `a_repair_attempted=1` **before** preparation:
failure to reach B TWRP consumed the allowance needed by the subsequent
A-side fallback. Thus the run does not compare A's TWRP format against B's,
and does not establish a metadata or filesystem incompatibility caused by
the new preparation. B's Android writes to shared data and the pending
recovery reboot/BCB are possible contributors to A's recovery entry, but the
saved artifacts contain no failed-A mount, vold, recovery-reason or BCB
readback that distinguishes them. Initial setup did successfully format data
and metadata before B; that is separate from the failed return preparation.

## Change

Revert the runner and its README to the exact pre-`3c6fa17` behavior. Remove
B-side preparation and its failure verdict. Always attempt the normal A
return first. A failed first boot retains its one A-side repair allowance
whenever this run formatted data or A entered recovery. Require recovery
slot A, format there, invoke the existing BCB-clear hook, reboot, and wait
once more for Android A completion.

The allowance is consumed only by that A repair and remains once-only across
later return/log-collection calls. The existing bounded `In use` recovery
retry and its slot-A recheck remain. A healthy A return needs no format.
This restores the previously successful fallback and removes an optimization
that integ34 did not validate. It does not claim a physical root cause for
A's first recovery entry or a new hardware result.

## ANR report confirmed

`stability-events.jsonl` contains exactly one record: boot index 0,
`com.android.phone`, `am_anr`, `cause_code=2` (Safety Center refresh broadcast
timeout). `acceptance.json` reports `A_stability.anr_events=1` with the same
process, boot, cause and count; `saved_event_records=1` and
`unparsed_event_records=0`. Two retained ANR files have primary subjects
`com.android.phone` and `system_server`. They are correctly reported as
`anr_files=2`, not two events. `system_server_fatals=0` and
`system_server_crash_loop=0`. No reporting change is needed.

## Host verification

- Five focused inert return test groups execute the production Android A
  wait, recovery detection, repair and return functions with a virtual clock.
  They cover healthy return, first-A recovery with/without initial FORMAT,
  wrong-slot refusal, failed format/Android retry, and bounded metadata retry.
- Two complete fake FORMAT lifecycles exercise the production launcher and
  runner: ordinary B success/A return, and first-A recovery followed by
  successful A repair. Fake transports are isolated from real tools/USB.
- Existing event-versus-file regression and direct saved-event/report
  comparison confirm the ANR report. Shell syntax and diff whitespace pass.

Host evidence: `/home/user/A9-build/mainline/integ34-return-a-host/`.
Review tier: offline revert of existing return logic; no new phone operation
or independent review required by current host-only policy. Checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/codex-e497111627f4464f7e6ac33a.md`.

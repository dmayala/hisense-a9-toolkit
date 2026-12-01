# Integ36 rear-video stop and restart investigation

Host-only, 2026-10-26. Fresh worktree
`/home/user/A9-wt/integ36-camera-stop`, based on main `c879537` (the delivery
record for frozen `b1756a9`). No adb, fastboot, EDL, USB/phone access or push.
Evidence directory: `/home/user/A9-build/mainline/integ36-stop-fix`.
Original captures are unchanged.

## Camera comparison and cause boundary

Compare [INTEG34.md](../reboot/INTEG34.md) and
[INTEG36.md](../reboot/INTEG36.md), including their final vendor readbacks:

| Member | Integ34 SHA256 | Integ36 SHA256 |
|---|---|---|
| `lib64/hw/camera.default.so` | `b81d1ad988dde67ecd54af2de32d2746b16936e17f0a7b7332d6fe1bb4a838d3` | identical |
| `lib64/a9-camera/libcamera.so` | `3738cb851a73cb0ecffedc9fc63556b8fc71ab80a8a18c4a543b13a4844af1d5` | `ebc1a085f39a0ee587730c820815b38c21e24be41b4c514870f8345c08d9a1a2` |
| IPA, worker, base library, rear tuning | all four identical | all four identical |

Both patchset hashes are
`248cfd79d7196105ce786f03bf40e2b8ff99695a6358435dae918c701c2e7c86`.
The retained producers have identical 979 source files and 167 include files.
Of 94 core object files, only generated `version.cpp.o` differs: version strings
contain `2026-10-26T06:54:10UTC` and `2026-10-26T10:47:34UTC`, respectively.
The other 93 objects match byte for byte. The linked cores have different string
placement and corresponding instructions/relocations, so their full ELF hashes
are not interchangeable. This does not demonstrate a camera implementation
regression. The HAL containing the integ32 descriptor/worker lifetime repair
is exactly the same binary in both deliveries; retain that repair.

Integ36 front video closes and delivers EOS. Rear video delivers 281 callback
frames and 283 encoded samples, then times out at `camera_stop_phase=3`:
`CameraDevice.close()` has been entered and has not returned. The IOException
at the recording validation line (`error_kind=4`) is the probe rejecting missing
EOS/completion, not a recovered native exception. AF and torch already worked.
Unlike integ32's secondary rear-open failure, this rear camera opened and
recorded successfully before disconnect stalled.

The evidence supports a residual intermittent shutdown failure despite the
integ33/34 passes. It does not identify the blocked HAL/core/framework thread.
Both saved logcats are empty; no camera native stack was captured. Neither the
precise native cause nor a kernel/timing contribution can be excluded host-only.
Do not claim that the old lifetime bug recurred or that a particular native
deadlock has been proved.

## Root/restart timeline

References are lines of
`/home/user/A9-build/mainline/sweep-integ36-f1-20261026/onb.log`.

| Lines | Observation |
|---|---|
| 75–76 | Front video PASS, rear close timeout FAIL. |
| 77–85 | Wi-Fi/BT, cleanup, HVENC, PIN and another cleanup succeed afterward. |
| 86 | MTP PASS, including framework readback and `transport_ready=1`. |
| 87–95 | Restart cannot observe a new boot, then snapshots and cleanup lose transport. |

`hold-lease.log` records seven successful renewals, then only
`phase=1 rc=1 kind=1`. The first saved failed script is timestamped
11:44:08 UTC. The 69 `onb-root-failed-*.sh` files include the first-command copy:
64 are lease scripts (including that copy), five are other later native calls.
They are not 69 independent nc-server failures. Phase 1 is the **adb push**,
before connecting to root TCP port 2324; kind 1 is offline/missing device.
The later sweep diagnostics likewise report push failure, not a remote root
exit or a hung camera command occupying the root shell.

The archive also contains distinct boot IDs in `boot-0000000157/info.txt` and
`boot-0000000158/info.txt`, both with slot-B command lines. Their device file
timestamps differ by 583 seconds. Thus `boot_id_changed=0` cannot establish
that no reboot occurred: it means the host never observed the changed ID.
The second capture is consistent with the attempted warm reboot, but the saved
early-only kernel logs do not establish whether that request or another reset
caused it, or why Android/adb did not return within the observation window.

There is no evidence that the camera immediately wedged the root channel:
native cleanup remained usable afterward. The later failure is loss of adb
transport around the restart attempt. An indirect relationship cannot be
proved or ruled out without the missing shutdown/next-boot logs.

The 780-second termination follows the existing failure policy: failed
post-restart cleanup makes acceptance return 1; `b-try.sh` then ends the hold
with `onb_failed_rc_1`. A camera row FAIL alone does not end the hold.
Continuing a two-hour unattended hold with missing transport and unverified
cleanup would not repair that failure.

## Change and host validation

The recording client now waits up to three seconds for a fresh session
`onReady` notification after `stopRepeating`, while the recording caller
continues draining codec output. It closes the session/device after that
drain opportunity. This reduces disconnect with outstanding repeating buffers;
the earlier implementation closed the device immediately after requesting
session closure. This is client shutdown hardening, not a stack-confirmed
native repair. A missing idle callback still fails the row and proceeds to
the existing close attempt. No failed readiness/close/EOS is promoted to PASS.
`camera_stop_idle` records readiness; phase 6 means waiting for session idle.
Existing phase 3/4/5 meanings and all recording validity requirements remain.

Restart evidence now retains `request_rc`, probe counts, last probe rc,
offline observations and `boot_observation_missing`. Raw adb errors/identifiers
are never saved. The warm reboot remains a single request. The change does not
retry an uncertain reboot, restart root/adbd, bypass health, or claim recovery
when the transport is missing. The existing independent row ordering is retained.

Host commands used absolute script/output paths under the worktree/evidence
directories. All final checks below returned zero:

- `acceptance/test-recording-stop.py`: real Java helper, four JVM cases:
  drain-before-close with concurrent codec progress, stop error, missing close
  callback, and missing idle callback. No premature EOS.
- `acceptance/test-integ31.py`: seven tests, including successful request with
  permanently offline boot getters, one reboot only and private error filtering.
- `acceptance/test-independent-rows.py`: eight tests, including integ36's
  exact rear phase-3 timeout followed by successful Wi-Fi/BT/HVENC/cleanup/restart.
- `acceptance/test-usb-reconnect.py`: two inert reconnect/restart tests.
- `acceptance/selftest.py`: five complete fake sweep groups.
- `acceptance/build.py --out <evidence>/acceptance-assets`: complete offline
  APK/native asset build, SDK Java compilation, dex/package/signature checks.
- `git diff --check`.

The first new row-isolation test accidentally called restart twice because
`execute()` already includes it; that test failed, was corrected to one
execution, and passed. No production retry was added. Final logs are
`recording-stop.log`, `restart.log`, `independent-rows.log`, `reconnect.log`,
`selftest.log` and `apk-build.log`. `investigation.json` and
`core-object-comparison.json` retain numeric/hash comparisons.

The rebuilt acceptance APK is
`/home/user/A9-build/mainline/integ36-stop-fix/acceptance-assets/acceptance.apk`,
SHA256 `da41cbd752599e53ddb90c1921990e258ae33de1e8d0aeba7810465f37589fcb`.
No new firmware images were assembled. A later delivery must rebuild/restage
the acceptance assets and current `onb.py`; unchanged camera binaries need no
rebuild for this client change. Host/source review only; no independent review
is required for this plumbing tier. Physical stop/reboot recovery remains
unqualified and the exact native blocker remains unresolved.

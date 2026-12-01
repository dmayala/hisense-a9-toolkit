# LineageOS 24 RC1 for the Hisense A9

**Draft — not a publication announcement.** Final RC1 image, recovery and
installation qualification is still pending. The results below describe measured
project hardware tests, including earlier development builds. They are not a
claim that every feature has passed on the final secure RC1 tuple.

RC1 targets the Hisense A9 (HLTE556N). It uses a public base assembled locally
with firmware inputs extracted from the owner's own supported stock firmware.
The public base alone is not a complete installation. Keep the assembled private
package and your firmware backups private.

## What has worked in hardware testing

| Feature | Measured behavior and scope |
| --- | --- |
| E Ink display and controls | Balanced, Clear, Smooth and Speed modes have been exercised, with earlier optical comparisons and later mode readbacks. Manual clear, remembered per-app modes and opt-in scroll/activity refresh have worked. This does not establish identical ghosting or latency in every app. |
| AOD and standby | Clock/date/battery AOD, minute updates, last-screen standby, imported AOD backgrounds and removal of the overlay on wake have been demonstrated. A displayed standby image is not proof of low power consumption. |
| Frontlight and warmth | Brightness and off controls work in recorded tests; warmth changes the white/warm LED balance. Earlier ambient-light-driven operation was measured. Final optical range, color neutrality and adaptive response still need acceptance. |
| Wi-Fi | Connection and saved-network auto-join worked on earlier builds. The RC1-A r7 hardware run connected using the owner's own Wi-Fi identity. Repeated cold-boot and suspend/resume reliability still need final checks. |
| Bluetooth | Enable/discovery and earlier physical pairing were measured; RC1-A r7 powered Bluetooth on at boot. Reconnect and Bluetooth audio/call routes are not established by that result. |
| Sensors | RC1-A r7 exposed four hardware sensors. Earlier builds produced motion, magnetic and ambient-light readings. Enumeration does not prove every sensor's accuracy, proximity response, batching or recovery after sleep. |
| Encrypted storage and PIN | The persistent LOS24 path used file-based encryption and hardware-wrapped keys. PIN unlock after reboot, PIN change and rejection of the old PIN were measured. Repeat these checks on the final release installation. |
| TWRP | Earlier LOS24 tests decrypted PIN-protected Data. A separate Data/Boot backup-and-restore round trip passed before the PIN test. The new release recovery build and full PIN-protected restore acceptance remain pending. |
| Audio | Audible game playback worked on an earlier integrated build after the audio-period fix. Microphone samples were captured in earlier tests. This is not acceptance of every speaker, earpiece, wired-headset or Bluetooth route. |
| Cameras | Earlier builds captured front/rear photos and video; later LOS24 tests showed upright front preview and exercised rear autofocus and torch with cleanup. Final RC1 capture and photographic quality remain unqualified. |
| Video and USB | Earlier tests demonstrated small-frame H.264 encoding, AVC/HEVC decoding, awake large ADB transfers and MTP file copies. These results do not qualify every app, resolution, codec profile or USB sleep state. |

The RC1-A r7 run recorded zero crashes during its test. That is a scoped result,
not a crash-free lifetime guarantee or final RC1 reader/glass acceptance.

## Untested, limited or unsupported

- **Cellular service is unverified.** No SIM/carrier has been tested for this
  release: calls, SMS, mobile data and VoLTE are unverified. Modem startup alone
  is not a working phone-service result. In-call microphone, earpiece, speaker
  and headset routing are also unqualified.
- **GNSS/navigation is unqualified on RC1.** An earlier mainline build obtained
  an outdoor fix. Later LOS24 testing received satellite status without a fix,
  and the later persistent-build probe did not produce terminal success. A current
  RC1 location fix, reacquisition and sustained navigation have not been qualified.
- **Camera quality is not production-qualified.** Color, exposure, low light,
  tap-to-focus, photographic flash synchronization and repeated recording/reopen
  need further testing. A preview, autofocus state or torch callback does not
  prove picture quality. The front camera has no autofocus or torch feature.
- **Full-panel hardware video encoding is unsupported.** H.264 encoding passed
  at 320×240 and 640×480 in bounded tests. A previous full-panel portrait encode
  attempt caused a hard reset whose cause was not established. Full-panel
  recording, sustained recording and HEVC encoding are not qualified.
- **Audio/accessory coverage is incomplete.** Headset insertion/rerouting,
  headset microphones, Bluetooth media/SCO, pops and latency need attended tests.
- **Sleep, charging and battery life remain open.** Screen-off/AOD is not proof
  of kernel suspend. Wall-charger behavior, overnight charging, unplugged drain,
  fast charging and thermal behavior under sustained load are not qualified;
  wall-charger testing is deferred. No battery-life figure is promised.
- **Reader and input acceptance is incomplete.** Screen-off page keys have been
  exercised in a focused reader test. Arbitrary reader apps, physical inputs,
  secure-lock behavior and rapid paging still need final glass/interaction checks.
- **Other gaps remain.** Fingerprint unlock on the final RC, USB while asleep,
  USB OTG/role switching, complete sensor/proximity response and broad GPU/app
  stress are unqualified. Actual shutdown-image retention and optional extra AOD
  widgets/styles are not promised. DRM factory registration does not establish
  protected playback, license/decryption support or Widevine L1.

## Before installing

You need an **unlocked bootloader**, the **TWRP supplied for this release**, a
supported stock-firmware input set from your own phone, and enough computer and
phone storage for the full assembly and backups. Keep the bootloader unlocked;
do not relock it with these images.

Before any installation, make and verify an owner backup on a separate computer.
Include encrypted Data, internal storage, the original booted-slot images and
original stock inputs as required by the installation guide. A TWRP Data backup
alone does not include internal storage. Charge the phone to at least 50 percent.
A new installation or incompatible Data transition may require wiping Data;
keeping the same OTA certificate does not make existing Data compatible.

Use the matching release's owner-local assembly and installation guide. Install
its complete private package through TWRP; do not flash the incomplete public
vendor base or mix boot, DTBO, vendor, system or recovery from different releases.
The release design is an unrooted user build with authenticated, nonroot ADB.
Owner host-key authorization is separate from image signing; no host key is
bundled in the images.

## Google apps and signing

**No GApps are bundled.** If you want Google apps, obtain and install your own
compatible package. Google sign-in, Play installs, certification and protected
streaming are not claimed as qualified RC1 features. Optional additions are not
promised to survive a full manual update.

RC1 keeps **public test keys**, by the user's current decision. Their signatures
are not proof of private production signing or independent authenticity: other
people can possess those development keys. Check release hashes through the
maintainer's trusted publication channel. Do not infer verified boot or a safe
bootloader relock from a signing label.

## Updates and rollback

Updates use a **full public base and a newly assembled owner-local full ZIP**.
There are no public owner-specific OTAs, incremental/Virtual A/B updates or
supported in-Android updater. The release configuration omits LineageOS Updater.
Slot selection and installation stay in TWRP.

A normal update writes the inactive slot and preserves the current source slot.
It requires a verified backup, exact installed version/image receipts, unchanged
platform/Data identity and Data schema, and an explicitly qualified predecessor.
For this first rollback policy, SDK/full SDK and system/vendor patch levels must
remain equal; they must never go backward. An advance or identity change needs
a separately qualified Data migration, not an assumed old-slot fallback.

Rollback uses a separately prepared, checked owner-local full rollback ZIP in
TWRP. Do not blindly toggle slots, reuse a fresh-install ZIP as an update, or
bypass a compatibility refusal. Both slots share Data. Keep the old private tuple,
version descriptor and verified backups. A failed write or interrupted super
metadata update needs recovery reconciliation; automatic fallback at every power
loss boundary is not promised. Real RC1-to-RC2-to-RC1 qualification remains
pending before any successor is advertised as rollback-compatible.

## Internal evidence appendix — omit from the public release copy

These are internal evidence references, not download links or installation
commands. Dates and build scopes matter; final release acceptance must be added
before publication. Coordinator acceptance of RC1-A r7 on November 13 supersedes
its source report's older pending wording. Publication remains held until the
user explicitly instructs it.

| Claim / limit | Evidence path and scope |
| --- | --- |
| Earlier integrated display, optical mode, audio, camera, sensors, GNSS and remaining parity gaps | [runs/parity-matrix.md](/home/user/A9/runs/parity-matrix.md), feature rows 02–08, 12–25 and 29–31. These are dated earlier mainline results. |
| LOS24 modes, per-app/scroll clear, light/warmth, AOD and camera-control readbacks | [runs/los24/parity-los23.md](/home/user/A9/runs/los24/parity-los23.md), E02–E19 and H04–H12. Backend/fixture results retain their stated optical and interaction limits. |
| Persistent wrapped FBE, PIN lifecycle, TWRP decryption and backup/restore | Same parity report, November 2 appendix, S03/S04/Y08. Backup/restore preceded PIN acceptance; do not combine them into an unmeasured full PIN restore. |
| Awake USB transfers and bounded codec success superseding older failures | Same November 2 appendix, Y04/Y05/H10: 1 GiB ADB and bidirectional MTP copies; 320×240/640×480 encoding. Earlier October transfer failures are not asserted as current failures. |
| Earlier outdoor GNSS fix | [runs/gnss-outdoor-fix6-20261023.md](/home/user/A9/runs/gnss-outdoor-fix6-20261023.md), boot-69 correction; not an RC1 navigation qualification. |
| Later GNSS no-fix/timeout and remaining daily-use acceptance | [runs/los24/parity-los23.md](/home/user/A9/runs/los24/parity-los23.md), H06; [runs/los24/gnss-bundle-r61.md](/home/user/A9/runs/los24/gnss-bundle-r61.md); [runs/los24/rel2-readiness.md](/home/user/A9/runs/los24/rel2-readiness.md), R18–R20. |
| Camera implementation and image-quality limits | [docs/mainline-cameras.md](/home/user/A9/docs/mainline-cameras.md), including rear 3A/color limitations; parity H07/H08 and earlier camera acceptance distinguish preview/capture/AF/torch from quality. |
| RC1-A r7 hardware scope | [runs/los24/rc1a-runtime-identity.md](/home/user/A9/runs/los24/rc1a-runtime-identity.md) and coordinator's November 13 acceptance: Bluetooth on at boot, four hardware sensors, owner-derived Wi-Fi identity and zero crashes. No identifiers are reproduced here. |
| Current RC1 qualification gaps | [runs/los24/rel2-status-rc1.md](../../runs/los24/rel2-status-rc1.md) and [runs/los24/rc1k-hardware-qualification.md](../../runs/los24/rc1k-hardware-qualification.md): final user/G tuple, host-free cold boot, reader/glass, PIN/recovery, media and charging remain distinct checks. |
| Charging/suspend limits | [runs/los24/r131-udc-vbus.md](/home/user/A9/runs/los24/r131-udc-vbus.md) and REL2 R19; source/host changes do not establish physical wall-charger or drain acceptance. |
| Release-matched recovery and owner installation | [RC1-I local recovery handoff](/home/user/A9/local/rc1/byakuya/A9-rc1i/runs/los24/rc1i-native-recovery-build.md), [RC1-F owner installer](/home/user/A9/local/rc1/byakuya/A9/runs/los24/rc1f-owner-install.md), [docs/release/install-los24.md](install-los24.md). Recovery build and full owner-install qualification remain pending. |
| Manual update/rollback policy and host implementation | [docs/release/update-los24.md](update-los24.md), [runs/los24/rc1o-update-policy.md](../../runs/los24/rc1o-update-policy.md), accepted in 13c409aa. Host tests are not hardware transition acceptance. |
| Distribution and signing choices | Coordinator/user decisions, November 13, 2026: test keys retained, no bundled GApps, publication only on user instruction, wall-charger test later. The status table records these decisions. |

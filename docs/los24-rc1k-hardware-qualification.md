# RC1-K coordinator hardware qualification kit

Toshiro, 2026-11-13. This prepares the coordinator's run; no phone operation has been performed by this worker. Current coordinator evidence: H3 accepted; native fresh-filesystem tail-slack control PASS; all five dry-rc1h3 exports GATE PASS. RC1-J owns the 21 FOSS exceptions/IW provenance; RC1-D2 owns stock extraction. The three non-stock firmware inputs have a subsequent coordinator decision to become pinned public linux-firmware, not owner inputs.

## Fixed scope and prerequisites

Target is explicitly **slot A**, currently LOS24 RC1-A r7; TWRP is on both recovery slots. This coordinator instruction overrides the old generic test-B convention for this run. The kit preserves shared Data and slot B, writes only A SYSTEM/vendor/boot/DTBO plus liblp metadata, and does not format Data, replace recovery/vbmeta/firmware, alter GPT manually, provision identities, change a PIN, install GApps or weaken adbd/SELinux. Failure leaves TWRP running; there is no automatic reboot or replay.

Wait for completed r4 user SYSTEM, accepted RC1-G clean kernel/modules, accepted release recovery and resolved J/D2/licence inputs. Integrate those source commits and receipts before freezing the release recipe. **H3's old controller still pins R7/R131 hashes** in `coordinator_release.py`, `artifacts.py`, `assemble.py` and `final_check.py`; it must receive the accepted G integration and real new source/hash bindings before this run. Do not put G bytes behind an R7 receipt, edit hashes in a frozen bundle or call an old tuple final. G NOTICE rows must be promoted only against its accepted published-source rebuild. K is the hardware kit, not a fabricated G build result.

Retain a coordinator-owned, hash-verified current-r7 rollback set and a fresh TWRP Data backup on the host. The rollback directory must contain the actual original A `boot.img`, `system.img`, `vendor.img`, `dtbo.img` with their full captured lengths. Installation rechecks their hashes against A before any partition mutation. Keep the verified LP layout, recovery and existing compatibility/signing/wrapped-FBE evidence alongside that backup. Reuse Data only after the final unchanged-signing/Keymaster patch/wrapped-FBE compatibility checks pass; this kit has no format or conversion fallback. Confirm the existing owner PIN works before starting. Do not place a PIN or private key in commands, reports or source.

After the accepted recovery has been installed by its coordinator-owned procedure, boot **TWRP on A**, decrypt Data once, and keep Data mounted. Mount physical Cache and Metadata through TWRP. Do not remount/unmount Data: its installed fscrypt keys belong to that mounted superblock. Recovery must provide the accepted static `a9-owner-lp`, `bootctl`, `dmctl`, `lpdump`, and matching contexts. Its LP helper is the existing RC1-F helper with dry `plan`, strict preservation and readback, not a new LP writer.

All commands below are **COORDINATOR-RUN**, not worker actions. Use the existing host environment/locks for native release tools; one coordinator owns the phone. `T` below means the coordinator-selected numeric adb transport ID, not a device serial. No command discovers or prints a unit identifier. The source and output paths are fixed examples; choose a fresh output suffix if one exists.

## Freeze and measure AVAILABLE_SUPER_BYTES read-only

COORDINATOR-RUN: python3 -B /home/user/A9/local/rc1/toshiro/h3/A9/scripts/los24/qualification/stage.py --device /home/user/A9/local/rc1/toshiro/h3/device --out /home/user/A9-build/los24-rc1/toshiro/rc1k

Freeze only clean integrated source. This creates `rc1k/release/` with fresh source pins and `rc1k/qualification/` plus checksums. The already accepted `rc1h3/` bundle is not edited. If source changes again, stage a new bundle. Set K to `/home/user/A9-build/los24-rc1/toshiro/rc1k/qualification` and R to `/home/user/A9-build/los24-rc1/toshiro/rc1k/release` for the commands below; these are ordinary task variables, not HOME overrides.

COORDINATOR-RUN: python3 "$K/coordinator.py" --transport-id "$T" measure --out /home/user/A9-build/los24-rc1/toshiro/rc1k-space.json

The phone commands are read-only `lpdump --slot=0`, `--slot=1`, and `--slot=0 --json` plus recovery/slot checks. No dm creation, resize, mount, LP metadata write, snapshot merge or partition write occurs during measurement. Both complete text tables must agree. JSON alone is insufficient: Android lpdump JSON omits other-slot partitions.

The host computes a conservative admissible slot-A budget from the first logical sector (metadata reservation), every preserved B extent, target-group limits, reclaimed A SYSTEM/vendor/product/system_ext and alignment loss for two new allocations. It caps the result at the release's 4 GiB envelope. It does not confuse free physical super bytes with target-group capacity or use 32-bit Android shell arithmetic. The exact liblp allocation plan is still mandatory immediately before writing; total space alone does not prove fragmentation is allocatable. Unsupported/COW/overlapping layouts, nonzero alignment offsets or disagreeing metadata copies refuse.

COORDINATOR-RUN: AVAILABLE_SUPER_BYTES=$(python3 -c 'import json;print(json.load(open("/home/user/A9-build/los24-rc1/toshiro/rc1k-space.json"))["AVAILABLE_SUPER_BYTES"])')

## Exact coordinator-release order

Use fresh `/share/build/los24-rc1/toshiro/rc1k` native outputs. These commands never restart r4. Do not use `all` to hide intermediate failures.

1. **assemble**: accepted G-integrated runtime boot/vendor recipe + completed r4 SYSTEM; secure user text/policy/NOTICE transforms.
2. **prepare**: retain native signer roles/metadata and construct exact target-files for the tuple.
3. **check**: final freshly extracted image security/boot/strict policy, signing, runtime linkage, decoded PII, notices and measured super-space gates. Every status must be PASS. Resolve any compliance/materialization gap in source, commit/restage to a fresh output, rerender and repeat; do not force PASS.
4. **public**: fresh allowed-inventory public vendor base, final archive owner/PII/NOTICE gates. This is a separate public-distribution result; the incomplete vendor base must never be flashed.
5. **ota**: owner-local complete OTA, if wanted. K's TWRP path uses the exact complete tuple directly, not the public base or a different installer envelope.

COORDINATOR-RUN: python3 "$R/coordinator-release.py" assemble --out /share/build/los24-rc1/toshiro/rc1k

COORDINATOR-RUN: python3 "$R/coordinator-release.py" prepare --out /share/build/los24-rc1/toshiro/rc1k

COORDINATOR-RUN: python3 "$R/coordinator-release.py" check --out /share/build/los24-rc1/toshiro/rc1k --available-super-bytes "$AVAILABLE_SUPER_BYTES"

COORDINATOR-RUN: python3 "$R/coordinator-release.py" public --out /share/build/los24-rc1/toshiro/rc1k

COORDINATOR-RUN: python3 "$R/coordinator-release.py" ota --out /share/build/los24-rc1/toshiro/rc1k

The last command explicitly enters the controller's owner-local OTA route. Keep that complete vendor/OTA private. R4's original checked-out trees and running output/controller remain untouched.

## Prepare and install the complete tuple on A

Pass the accepted recovery image and its static LP helper paths explicitly. ROLLBACK is the coordinator's verified current-r7 A backup directory; RECOVERY and LP_HELPER are accepted recovery build artifacts, not a stock recovery or arbitrary cached helper. No unknown native receipt is treated as qualified.

COORDINATOR-RUN: python3 "$K/coordinator.py" prepare --images /share/build/los24-rc1/toshiro/rc1k/tuple --validation /share/build/los24-rc1/toshiro/rc1k/validation/validation.json --rollback "$ROLLBACK" --recovery "$RECOVERY" --lp-helper "$LP_HELPER" --out /home/user/A9-build/los24-rc1/toshiro/rc1k-phone-kit

This requires exact final native validation PASS, zero permissive domains, unchanged signing, matching debug inventory and all tuple hashes. It generates four-member new/original inventories, recovery hashes, a rendered verifier bound to five installed file hashes read from the exact images, and final init/APEX service rules. Functional disabled-on-boot services such as authenticated adbd are allowed to run when their owners request them; disabled diagnostic services must remain stopped. No blank inventory grants completeness.

COORDINATOR-RUN: adb -t "$T" shell 'df -k /sdcard | tail -n 1 | awk "{print \$4}"'

Ensure free internal storage exceeds the private kit's image sizes plus headroom. Data is retained. Copy the private kit, check its complete SHA inventory, and copy only executable tools to RAM because `/sdcard` is noexec. This host command writes ordinary installer files; the later install command performs the explicitly authorized A partition writes.

COORDINATOR-RUN: adb -t "$T" push /home/user/A9-build/los24-rc1/toshiro/rc1k-phone-kit /sdcard/RC1-K

COORDINATOR-RUN: adb -t "$T" shell 'cd /sdcard/RC1-K && sha256sum -c SHA256SUMS && mkdir /tmp/RC1-K-tools && for n in common.sh install-a.sh a9-owner-lp images.tsv original-images.tsv recovery.tsv; do cp "$n" /tmp/RC1-K-tools/ || exit 1; done && ln -s /sdcard/RC1-K/images /tmp/RC1-K-tools/images && chmod 700 /tmp/RC1-K-tools/a9-owner-lp'

In TWRP unmount System/System Root, Vendor, Product and System Ext as applicable. **Keep Data and Metadata mounted.** The installer refuses mounted target logical filesystems; it does not force unmount or stop keymaster. If recovery cannot release those mounts, reconcile with its owner rather than killing services or weakening encryption.

COORDINATOR-RUN: adb -t "$T" shell sh /tmp/RC1-K-tools/install-a.sh

Before mutation it validates TWRP/A/active-slot/unlocked state, battery >=50%, physical Cache/Metadata, idle snapshots, helper self-test, exact nonempty inventories, both accepted recovery hashes, all new image hashes/sizes and all original A readbacks. It claims a durable exclusive session on Cache; any consumed attempt refuses replay. It dry-plans A with liblp, blocks A during writes, applies only the target layout, writes/readbacks SYSTEM and vendor, then DTBO and boot last, fsyncs, clears only the BCB's first 2048 misc bytes, and selects A. Source/preserved B allocations and physical images are not written. It never automatically boots Android. On failure remain in TWRP with the journal and backups; coordinator owns reconciliation.

## Owner-equivalent host authorization and first-boot proof

A real secure user build accepts no baked host key and no root adbd. Provision only the **owner Data store** while decrypted in TWRP; never add `/adb_keys` or a vendor/system key, disable authentication, replace adbd, set `ro.adb.secure=0` or add a root service.

COORDINATOR-RUN: python3 "$K/coordinator.py" --transport-id "$T" authorize --public-key "$HOME/.android/adbkey.pub" --out /home/user/A9-build/los24-rc1/toshiro/rc1k-owner-key.json

The host validates Android's 524-byte RSA2048 public encoding and strips the host comment. The public token travels through stdin, never argv/logs. TWRP preserves old authorized entries and adds the chosen key idempotently with a generic comment. It rejects linked stores/unmounted or undecrypted Data. Metadata follows selected Android init/AdbdKeyStoreStorage: `/data/misc/adb` system:shell (1000:2000), mode 2750; `adb_keys` system:shell, mode 0640; both `u:object_r:adb_keys_file:s0`. Explicit chcon is checked rather than trusting recovery's possibly different restorecon map. Reboot only after `owner_data_key_authorization=PASS`. No metadata file or key bytes are read from the wrapped-key directory; existence is checked only.

After releasing the owned normal adb server as described below, reboot System from TWRP UI into A while `prove-adb` waits. **On this first Android boot**, retain or enable USB debugging through the owner's Developer Options UI if needed. Writing a key does not itself enable USB debugging. Do not tap Allow on an unknown-key prompt. If the new build asks for the configured PIN, enter it on the phone; never pass it to a shell.

For exact-key proof, stop/release only the coordinator-owned normal host adb server after all recovery operations finish and before rebooting System, so it does not own the USB transport. Do not kill somebody else's server or restart adbd. If the normal server is shared, release only the selected A9 transport with the coordinator's supported libusb detach procedure; keep other transports running. `prove-adb` owns a fresh localhost port and tears down only its own server. Both proof servers use `--one-device` with the same physical USB port captured from the coordinator-selected recovery transport. Keep that port unchanged; other attached devices are not contacted. It needs unprivileged `bwrap` on the host; lack of namespace support is a proof failure, not permission to fall back to a multi-key server.

COORDINATOR-RUN: adb -P "$COORDINATOR_ADB_PORT" kill-server

Set COORDINATOR_ADB_PORT to the server you exclusively own (normally 5037). Start the proof observer below, then use TWRP UI to reboot System; it waits through the root recovery transport and credits only the secure Android shell.

COORDINATOR-RUN: python3 "$K/coordinator.py" prove-adb --private-key "$HOME/.android/adbkey" --authorization /home/user/A9-build/los24-rc1/toshiro/rc1k-owner-key.json --port 5041 --out /home/user/A9-build/los24-rc1/toshiro/rc1k-first-boot-adb.json

This derives the public token from the selected private key and matches the TWRP receipt. In a read-only-root mount namespace it hides the real `HOME/.android` with a private credential directory, without changing HOME or the real store, and unsets vendor/socket key inheritance. It does **not** rely on ANDROID_USER_HOME (ignored by the selected AOSP adb). First the single selected key must yield an authorized shell UID 2000 on HLTE556N/A with properties 1/1/0/user. Then an independently generated, never-authorized host key must show `unauthorized`. If it gets a shell the proof fails. Device enumeration is captured and reduced; serials, key tokens and host comments are never printed/stored. The report is actual evidence only after this coordinator run succeeds; worker synthetic tests do not prove first boot.

## Read-only hardware snapshots and manual observations

Restart/select your normal coordinator-owned adb connection, take its numeric T again, and run the rendered script. It writes nothing on the phone: no setting/service changes, playback, log clearing, private key/identifier reads or debug mode. The host saves only allowlisted states/counters/hashes. The first snapshot should be awake, on the owner network, BT on, four sensors registered and audio idle for >=30 seconds.

COORDINATOR-RUN: python3 "$K/coordinator.py" --transport-id "$T" verify --script /home/user/A9-build/los24-rc1/toshiro/rc1k-phone-kit/verify.sh --out /home/user/A9-build/los24-rc1/toshiro/rc1k-awake.json

Equivalent direct collection: `adb -t "$T" shell sh -s < .../rc1k-phone-kit/verify.sh`. Parse/check the report with the host command above for automated assessment; direct output alone is not a final PASS.

Coverage: ro.debuggable=0/ro.adb.secure=1/ro.build.type=user/ro.secure=1; shell UID2000; selected shipped file and running policy hashes; getenforce Enforcing plus independently parsed **running** policy permissive-domain count0; no readable su/Magisk/root-adbd/baked-key paths or running forbidden processes; init service states compared to the exact final debug allowlist; Wi-Fi enabled/connected without SSID/MAC/IP, BT on without addresses/names, four sensors, E Ink counters/faults, wakefulness/display AOD state, audio output standby/PCM not RUNNING, current crash-buffer event count without log text, suspend counters, battery/charging and UDC state, encrypted/file crypto, real f2fs/dm-backed Data, wrapped-key/metadata-encryption fstab flags and CE unlock state.

Unavailable data is explicitly UNAVAILABLE and cannot satisfy a required check. The selected policy-v30 parser refuses another version or truncated bitmaps. If shell policy read is unavailable, coordinator can read/pull it using the same authenticated shell and run the r4 native `sepolicy-analyze` tool read-only on the host; if inaccessible it remains unproved, not zero. No root adbd or permissive mode is an alternative. `suspend_stats` may be blocked in a secure user build: record that limitation, use accessible `/sys/power/suspend_stats`, and preserve prior approved kernel/recovery evidence rather than starting a debug collector. Fstab flags and runtime readiness establish configuration/functional evidence; bind the existing R6/R7 wrapped-FBE implementation evidence to the final kernel/vendor and perform the real PIN roundtrip. Do not call a configuration flag alone proof of key wrapping.

Perform these owner-visible checks; no test/fixture APK is installed by K:

- Move/rotate/cover the device and observe the four functional sensor responses in existing UI (brightness/proximity/rotation as supported). A four-entry dump alone is enumeration.
- Use the owner's existing Wi-Fi network and BT accessory. Verify network traffic and the intended accessory behavior in UI; avoid dumping their identities/credentials. Bluetooth ON alone is not an RF/paired-accessory test.
- Redraw/scroll and observe the physical E Ink panel. Record increasing updates/frames with zero stall/rail/commit faults. Turn screen off normally, wait for AOD, observe the actual clock/panel and take a separate snapshot; wake by normal input. A persisted E Ink image alone does not prove rendering or AOD.
- Keep audio off; no playback probe is authorized by this kit. Observe no sound and zero running playback/standby faults. If audio playback qualification is desired later, coordinate it with the owner present.
- Reboot/lock to require the existing PIN, record CE locked/not available where observable, enter the PIN on the phone, and rerun the snapshot to establish CE unlocked and existing owner data readable. ADB trust before/after unlocking is separate from PIN authorization. Never disclose PIN or owner file contents.
- Compare suspend success/fail counts before/after screen-off. A USB-attached snapshot may inhibit suspend; the no-host stage below is the survival test. Charging and UDC states must match physically attached/unplugged conditions. Capture crash counts in each phase; do not clear them to obtain zero.

Use fresh `--out` filenames for AOD, post-unlock and post-cold snapshots. Reports always keep `hardware_qualification=PENDING_MANUAL_AND_COLD_BOOT`; coordinator combines the manual observations, exact image/readback records, first-boot authentication and cold evidence. There is no checkbox that fabricates an overall hardware PASS.

## Cold boot without a host: one hour

Run with exclusive host USB ownership and the chosen owner key. The observer performs no reboot, power, USB configuration or keepalive command on the phone during the interval.

COORDINATOR-RUN: python3 "$K/coordinator.py" cold --private-key "$HOME/.android/adbkey" --authorization /home/user/A9-build/los24-rc1/toshiro/rc1k-owner-key.json --port 5041 --seconds 3600 --out /home/user/A9-build/los24-rc1/toshiro/rc1k-cold.json

At its prompt disconnect the cable physically, power off, wait 15 seconds, then cold boot with the power button within 120 seconds. Leave it running without any host connection for the full interval; do not feed a deadline/beacon/watchdog. The host observes that its USB port is absent for 3720 seconds. When prompted, reconnect without rebooting. It requires a fresh boot event and surviving boot uptime >=3600 seconds, so a deadline/beacon reboot near the end cannot be credited. Physical cold power-off/on and custody of the same phone remain coordinator observations; a host cannot infer physical power cycling solely from software timestamps. The report prints no boot UUID or unit identifier. Then run the post-cold read-only snapshot, confirm Wi-Fi/BT/sensors/E Ink/AOD/crypto still recover and inspect crash/suspend/charging states.

## Validation and limits

Five focused synthetic groups cover both-slot LP/accounting/zero-length extents and reject COW/overlap, key-store preservation/idempotence/refusal, running-policy bit counts/unsupported version, exact tuple/rendered service rules (authenticated disabled-on-boot adbd is allowed), and positive/negative exact-host authorization behavior. Shell syntax is checked. These tests do not execute adb, bwrap, liblp or native image operations, and do not claim a physical first-boot/hardware PASS. Actual coordinator results are recorded by the commands above. Native recovery/RC1-G/r4/J/D2 integration is a prerequisite, not bypassed by K.

TOSHIRO DONE

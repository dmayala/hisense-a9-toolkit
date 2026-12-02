# LineageOS 24 for the Hisense A9 (HLTE556N), release candidate 2

**Release candidate 2.** The facts below come from my own test runs on one phone. The final ZIP and installer completed two clean installs on my phone. Anything not listed as tested has not been tested.

This is an unofficial port of LineageOS 24 (Android 17, SDK 37, build `CP2A.260605.016`) to the Hisense A9 E Ink phone (model HLTE556N, Snapdragon 662). It runs a mainline Linux kernel (7.2.10) with its own E Ink display driver. This is a release candidate. It runs on my phone, but I have tested it on very little hardware and with no SIM card.

**Work in progress, not a daily driver.** Phone service (calls, SMS, mobile data) most likely does not work: I cannot test phone service in my country, so I have never tried it. Do not rely on this phone for emergency calls.

The flashable ZIP is the main way to install this release. I tested it from stock InkOS on both slots, through TWRP, to LineageOS. This release is mainly for developers: the source is all here, and contributions are welcome (issues and pull requests on GitHub). The owner kit, a computer build of the vendor image, is still there under "Advanced".

**You can brick this phone.** Read the whole guide before you start. Do not skip the backups. Nobody is responsible for your phone but you.

## What you get

* A LineageOS 24 **user build** (`ro.build.type=user`, adb needs authorization) signed with the public AOSP **test keys**. Anyone can sign with them, so the signatures prove nothing: check the file hashes (see "Check the downloads") instead.
* **No Google apps** and no Updater. Install your own GApps package if you want them. Google sign-in and Play Store are not tested.
* Not rooted. Rooting with the normal Magisk app works (see below).
* Hardware-backed (wrapped-key) file encryption, the same type the stock firmware uses.
* E Ink controls: Settings > E Ink, and a bottom sheet opened by the phone's E Ink key (refresh mode, dynamic refresh, frontlight, dark text, clear interval); also manual clear, warmth, Always On Display and a power-off image. I looked at the E Ink screen on the RC2 user build on 2026-12-01 and it looks good; the screenshots below were taken from this build.
* No over-the-air updates. Updating means reinstalling (see "Updating").

## What works, what does not (honest list)

Tested by me on one phone, **without a SIM card**:

| Works | Notes |
|---|---|
| Boot, setup wizard, lock screen with PIN | Boots in about 85-90 seconds. A PIN set from the shell was verified and cleared (on-screen entry was not tested). |
| Encryption | Fresh wrapped-key storage is created at first boot and survives reboots. |
| Wi-Fi | A scan returned 15-16 networks. Joining and the hotspot were tested on earlier builds, not on the user build. |
| Bluetooth | Turns on and off on the user build. Pairing worked on an earlier build. |
| Modem, audio, sensors services | Modem firmware comes up about 100-120 seconds after boot (not within 60 s). Audio and sensors report ready. |
| Standby battery | 18.9 mA over one hour, screen asleep, radio idle, muted, no SIM (stock firmware: 53.4 mA in the same test). |
| Magisk | The stock Magisk 30.7 patch flow works on this boot image; the phone stayed up 11 minutes with Magisk. |
| Unplugged boot | Rebooted with USB power off for 14 minutes: booted, no reset, no drop to the bootloader. A cold power-on from off was not tested. |

| Not tested or not working | Notes |
|---|---|
| **Calls, SMS, mobile data, VoLTE, emergency calling** | **Likely not working, never tested.** I cannot test it in my country, and I had no SIM. **Do not rely on this phone for emergency calls.** |
| GPS, fingerprint reader | Not tested on this release. |
| E Ink screen (rendering, refresh) | Checked by eye on the RC2 user build on 2026-12-01: the screen looks good. Each individual refresh mode was not timed or compared. |
| Frontlight, Always On Display, camera, speaker | Not verified on the user build. They worked on earlier builds. |
| Video recording at full panel size | An earlier build crashed; untested here. |
| Wall charging, fast charging, thermals under load | Not tested. Charge from a computer or a known-good charger and watch the first charges. |
| Widevine L1 / protected video | Not supported. |
| An install that is interrupted (power cut, cable pulled) | Can need manual recovery from the bootloader. |
| Updates from any earlier test build | Not supported. Fresh install only. |

## Before you start

You need:

* A Hisense A9, model HLTE556N only, charged above 50%. Other models and regions are not supported.
* A USB data cable and the standard `adb` and `fastboot` platform tools, on any computer.
* About 4 GB of free space on the computer for the downloads, and 2 GB free on the phone for the ZIP.
* A **separate** place for the backups (another disk). The install erases the phone's storage.

The Linux computer, the roughly 30 GB of disk space and the stock firmware package are needed only for the optional owner kit (see "Advanced: build the vendor image yourself").

### 1. Unlock the bootloader

The bootloader must be unlocked. A locked phone needs the Hisense-specific `fastboot` (by Denzil Ferreira); the Google one does not have the command. The community wiki links it as a Google Drive folder with Windows and Linux builds: [custom fastboot](https://drive.google.com/drive/folders/1TB3I6_ejs7Y8GyEumty0aDFiJvycEgWH) (take `linux-x86.zip` on Linux). It is a third-party download that I do not host. **Verify this hash** of the Linux `fastboot` binary inside the zip (14,251,920 bytes): `2c8b23f63e8e6d06e20956e381cd7f90de7fc90bfed30bd1581a06a2a69f74eb`. Use it only for the unlock command; use the normal platform-tools for everything else.

* The command is `fastboot Hisense unlock`. It **wipes the phone**. Back up your data first.
* **Never** run `fastboot Hisense lock`, `fastboot flashing lock` or `lock_critical` afterward. With custom images a locked bootloader can leave the phone unbootable.
* Keep the bootloader unlocked for as long as you run this ROM. On an unlocked phone the boot screen shows the orange warning; this is expected.

### 2. Back up your phone

Do all three; losing your IMEI costs far more.

1. **Your data**: boot the stock ROM, copy photos and documents to the computer, and note your apps.
2. **A TWRP backup of Data** (made in step 5): copy it off the phone to your computer.
3. **A full EDL backup** (everything except user data, including the modem calibration partitions and the IMEI/QCN data). Use bkerler's `edl` command-line tool in Qualcomm 9008 mode: `edl rl <dir> --memory=ufs --loader=<programmer> --skip=userdata --genxml`. On my phone this takes about 20 minutes and writes roughly 7 to 12 GB. EDL needs a real USB controller: it does not work through virtual machine USB passthrough. This is the only copy of your IMEI and radio calibration if something goes wrong. The programmer is `prog_firehose_ddr_001360E1.elf` (the `_001360E1` variant; the plain `prog_firehose_ddr.elf` in the same package differs). The community wiki links it as a Google Drive file: [FireHose ELF for A9](https://drive.google.com/file/d/16tMxSO-fa9BHyBZqoZD7rywGcmyZC_aW/view). It is also inside the stock package folder above. Third-party link, not hosted by me. **Verify this hash** (638,972 bytes): `ace5afb567f625184055998f66cdc1990ef435833410d46951547832afd2d8e7`.

Keep the backups until you have used the ROM for a while and are happy.

## Install

Files for the install: `recovery.img` (TWRP), `los24-rc2-hisense-a9.zip`, `SHA256SUMS` and `SHA256SUMS.sig`. The other files (`boot.img`, `system.img.xz`, `vendor.img.xz`, `dtbo.img`, `a9-owner-lp`, `release.json`, `a9-owner-kit-RC2.tar.xz`) are the parts of the ZIP and the owner kit, listed for developers.

### 3. Check the downloads

```sh
sha256sum -c SHA256SUMS
```

Put the files in one folder first. Every line must say `OK`. Stop if anything does not match. `SHA256SUMS` is also printed in the release notes: compare the two copies.

`SHA256SUMS` is signed with the maintainer's GitHub SSH key (file `SHA256SUMS.sig`, namespace `a9-release`). To verify it, build the allowed-signers file from the keys GitHub publishes for the maintainer and check the signature with `ssh-keygen`:

```sh
curl -fsSL https://github.com/dmayala.keys | sed 's/^/a9-release /' > allowed_signers
ssh-keygen -Y verify -f allowed_signers -I a9-release -n a9-release -s SHA256SUMS.sig < SHA256SUMS
```

It prints `Good "a9-release" signature` when it matches. (The owner kit's `verify-release.sh` does both checks in one go.) This shows only that the holder of that GitHub key published the files. Compare the key fingerprint with the one in the release notes if you want to be sure.

### 4. Install the recovery (TWRP)

Flash from the **bootloader** fastboot screen (power off, hold Volume Up, plug in USB). It must not be fastbootd: `fastboot getvar is-userspace` has to print `no`. A recovery written from fastbootd reports success and writes nothing.

```sh
fastboot flash recovery_a recovery.img
fastboot flash recovery_b recovery.img
```

**Use the TWRP in this release (`recovery.img`, build from CI run 46682032114, device repository commit `c780683`, SHA-256 `16001f4787dee152c15db5429647638e330f3c9f8ccd88a61c4eecad484dd6be`).** Earlier TWRP builds carry an older `a9-owner-lp` that refuses the stock partition layout and cannot run the installer. Write both slots and leave the active slot alone. Then boot recovery (`fastboot reboot recovery` or Power plus Volume Up). TWRP must show an E Ink screen with Install, Wipe, Backup, Restore, Mount; it comes up authorized over `adb`. The image is 96 MiB, v2 boot header, with the recovery DTBO embedded.

### 5. Back up Data in TWRP

Boot into TWRP (`fastboot reboot recovery`, or Power plus Volume Up) and decrypt Data with your PIN if you set one. In **Backup**, select **Data**, use internal storage, and name it `pre-los24`. Then copy the backup folder off the phone to your computer (MTP or `adb pull`) and keep it private. This is your way back to your own apps and files; it does not hold the system.

### 6. Install the ZIP and run the finish step

The install needs 1.4 GB free on the phone's internal storage and wipes it, so make sure step 5 is safely on your computer.

1. Copy `los24-rc2-hisense-a9.zip` to the phone (MTP, or `adb push los24-rc2-hisense-a9.zip /sdcard/`).
2. Confirm that you have a backup. In the TWRP terminal (Advanced, Terminal) or over `adb shell`:
   ```sh
   mkdir -p /sdcard/A9-Install
   echo I-HAVE-A-BACKUP > /sdcard/A9-Install/confirm
   ```
   The installer refuses without this file. The format in the finish step erases it, so a second install needs a new one.
3. In **Install**, select the ZIP. It checks the model, battery, bootloader state and slot, copies its tools to `/sdcard/A9-Install/`, then writes and reads back boot, DTBO, system and vendor on the **other** slot (the one you are not running), and builds the vbmeta from your own phone's. It blocks your original slot. It does **not** format Data and does not reboot. In my test I started it with `twrp install` over adb; I did not use the Install screen. If it refuses, TWRP prints the reason.
4. **Run the finish step yourself.** TWRP does not show the installer's instruction to do this, so the install looks finished when it is not. Do not reboot yet. In the TWRP terminal run:
   ```sh
   sh /sdcard/A9-Install/owner.sh finish
   ```
   It formats Data exactly once (it refuses to repeat), saves the version receipt, clears the boot command and selects the new slot with TWRP's `bootctl`. In my test it took about 15 seconds.
5. Choose **Reboot, System**. The first boot sets up encryption and can take several minutes; do not unplug it. The setup wizard comes next.

If an attempt fails halfway, the half-finished session stays in `/cache` and the next run refuses with "prior session exists". I have not written a clean way to clear it yet; ask in an issue before deleting anything.

### 7. First boot

* **Finish the setup wizard first.** On an unprovisioned user build Android 16 and later appear to keep the phone in "trade-in mode" (my phone accepted the adb connection but refused every service; this is the likely cause, not proven). After setup the phone was not in trade-in mode (`tradeinmode getstatus` reports it unavailable) and `adb` worked as normal.
* **adb is off at first**, and the USB mode is file transfer only. Open **Settings, About phone**, tap **Build number** seven times, then turn on **USB debugging** in **Developer options**. Approve the computer on the phone. `adb root` is not available on this user build.
* Wait about two minutes after boot for the modem to come up.
* Do not wipe Cache in TWRP during or after install.
* The phone reads its own Wi-Fi and Bluetooth identity and calibration data from its own partitions at boot. Never copy another phone's data onto it.
* No Google apps are included. RC2 has not been tested with any GApps package.

## Advanced: build the vendor image yourself

The ZIP already contains the vendor image that I built. If you would rather build it from your own phone and your own stock firmware, use the owner kit. It needs these extra things:

* A Linux computer (x86-64 or ARM64) with Python 3, a C compiler and about 30 GB free disk space for the backup and the assembly (details in `DEPENDENCIES.md` inside the owner kit). The owner kit does not run on Windows or macOS.
* The **original Hisense stock firmware package `L2037.6.04.06.00`** (the QFIL/EDL package from 2022-07-12). Four files from it are needed: `NON-HLOS.bin`, `NON-HLOS_001360E1.bin`, `BTFM.bin`, `super_2.img`. The kit checks each by SHA-256 and refuses any other version. I cannot ship these files. The community wiki [aimindseye/hisense-a9](https://github.com/aimindseye/hisense-a9) links the package as a Google Drive folder: [stock ROM L2037.6.04.06.00](https://drive.google.com/drive/folders/1_5PvcvgA9TltEU_XwmiL-t2Eh0VM6C40). That is a third-party link I do not control. It answered when I checked on 2026-12-01, but I did not download the package from it. **Verify this hash** for each file before you use it (they are also pinned inside the kit):

  | File | SHA-256 |
  |---|---|
  | `NON-HLOS.bin` (103,256,064 bytes) | `500bfb9ebc446fe82152fdfe7ec37555bec26ea3134ed53cbf4bcb14e5bc4eb1` |
  | `NON-HLOS_001360E1.bin` (104,042,496 bytes) | `b6caadf56572732e3dc182f966787a8c455eb323408337f36d014c2099762ef2` |
  | `BTFM.bin` (1,028,096 bytes) | `97c0f68adcd0b5ed7bab01e995b7be79d8a1c9bd2a5b9d76fdef82cc71a704ce` |
  | `super_2.img` (4,273,311,744 bytes) | `645323843390057afc5e4cf25a5c78f4115bc4e5a8716e7f85fa8744ea3165e6` |

  If the folder has gone or the hashes differ, I know of no other trustworthy public source; do not use a file that does not match.

(The kit builds from the same pinned inputs as the ZIP; the ZIP simply carries the result.)

### A1. Back up in TWRP and read your firmware inputs

The vendor image needs some files from your own stock firmware (modem, Wi-Fi, GPU, sensor and E Ink calibration data). The ZIP already contains them. With the kit you build them yourself on your computer from your own phone and your own stock package.

1. Boot your stock ROM once to check it works, then boot TWRP on the same slot and decrypt Data with your PIN.
2. In TWRP **Backup**, select **Data**, use internal storage, name it `pre-los24`.
3. On the computer, unpack the owner kit and make the tools folder: `tar xf a9-owner-kit-RC2.tar.xz && cd a9-owner-kit && ./a9-owner-build.sh --tools-only --release ../rc2-assets --out ../A9-Tools`. Copy `A9-Tools` to the phone's internal storage over MTP. In **Advanced, Terminal**: `sh /sdcard/A9-Tools/owner.sh backup`. It copies your Data backup, internal storage, the original boot, DTBO, vbmeta, recovery and system images and your signed modem and keymaster firmware into `A9-Owner/backup`. It does not read your IMEI, `persist` or the modem calibration partitions.
4. Copy the whole `A9-Owner/backup` folder to the computer and keep it private. Run `sha256sum -c SHA256SUMS` inside it.

### A2. Build your package on the computer

Read the kit's `DEPENDENCIES.md`, and put the downloaded release files in one folder (`rc2-assets` below). Then run the single entry point from the kit folder:

```sh
./build-tools.sh        # only if your e2fsprogs is not 1.47.4 or patchelf is not 0.15.2
./a9-owner-build.sh --backup ../A9-Owner/backup --stock-package ../stock \
                    --release ../rc2-assets --out ../build-out
```

It verifies the assets against `SHA256SUMS` and `release.json`, builds `vendor.img` from your own files (a few minutes; scratch space about 20 GB), checks that the result equals the hash in `release.json`, and writes `rc2-owner.zip` plus `A9-Tools/`. At the end it prints the command that confirms your backup on the phone. The ZIP it writes contains firmware derived from your phone. It is not the public ZIP: **do not share or upload it.**

### A3. Install the ROM

1. Boot TWRP. Copy `rc2-owner.zip` to the phone. Decrypt Data. In **Mount**, mount Cache and Metadata and leave system and vendor unmounted.
2. In the terminal, confirm the backup and request a fresh install (the build printed the first line):
   ```sh
   echo <hash printed by the build> > /sdcard/A9-Owner/BACKUP-EXPORTED
   echo fresh > /sdcard/A9-Owner/request
   ```
3. In **Install**, select the ZIP. It checks the model, battery, slot and your backup, then writes and reads back boot, DTBO, vbmeta, system and vendor on the **other** slot (the one you were not running), records that step and blocks your original slot. It does **not** format Data and does not reboot (TWRP's format command cannot run inside a ZIP). Do not reboot yet.
4. Back in the TWRP terminal, finish the install:
   ```sh
   sh /sdcard/A9-Tools/owner.sh finish
   ```
   This formats Data exactly once (it refuses to repeat), saves the version receipt, clears the boot command and selects the new slot with TWRP's `bootctl`. A second fresh install for the same backup is refused.
5. Choose **Reboot, System**. The first boot sets up encryption and can take several minutes; do not unplug it. The setup wizard comes next. The two-step flow (ZIP, then `owner.sh finish`) completed twice on my phone, including a resume after an interrupted `finish`.

## Rooting with Magisk

The release boot image works with the normal Magisk app flow. Tested with Magisk 30.7 (a patch of this boot image with the app's own script, flashed, booted, root daemon running 11 minutes). The app's UI was not opened in the test.

1. Install the Magisk app. Copy `boot.img` to the phone and choose **Install, Select and Patch a File**.
2. Copy the patched image to the computer. Reboot to the bootloader (not fastbootd) and flash it to the active slot's boot partition: `fastboot flash boot_a magisk_patched.img` or `boot_b`, matching the slot the installer selected (`fastboot getvar current-slot`).
3. Boot. Open the Magisk app; it may ask for another reboot.
4. To remove root, flash the original `boot.img` to the same slot.

Root is optional and is not needed for any feature of the ROM.

## Updating

There is no OTA updater. A newer release is installed like a fresh install and wipes Data. Updating from RC1 or any earlier test build to RC2 is **not supported**: reinstall from stock.

## Going back to stock

1. Boot TWRP on the LOS24 slot. Copy `A9-Tools` and your original, verified `A9-Owner/backup` back to internal storage and recreate `A9-Owner/BACKUP-EXPORTED` with the original manifest hash. Keep the computer copy: the next format deletes the local one.
2. Mount Cache and Metadata and run `sh /sdcard/A9-Tools/owner.sh return`. It checks that your original slot is unchanged, resets Data once, blocks the LOS24 slot and selects your original slot. **Untested in RC2.** Use it only if you have a backup and can reflash your original firmware.
3. Boot the original slot once so it creates its own encrypted storage, then restore your data from TWRP.
4. If that fails, the full EDL backup from step 2 is the last resort: restore it with the same `edl` tool. Do not write the `devinfo` or `diag` partitions, never flash part of the boot chain from another firmware package (the phone's bootloader is newer than the 2022 package), and do not relock the bootloader.

## Known issues

* No cellular, GPS or fingerprint testing for this release. No SIM was ever inserted.
* The modem and DSP start on demand: the modem stays offline until Wi-Fi is switched on, and `wlan0` appears only then. After you enable Wi-Fi, the first scan can take up to about one minute.
* adb is off on a fresh install. Finish the setup wizard first, then turn on Developer options, USB debugging.
* Recovery from an interrupted `owner.sh finish` (power cut, cable pulled): boot TWRP again and re-run `sh /sdcard/A9-Tools/owner.sh finish`; it resumes without formatting a second time. If you would rather go back, run `fastboot set_active <your old slot letter>` from the bootloader.
* Test keys: the build is signed with public keys. Verify hashes, and do not treat the phone as secure against someone with physical access to a flashing tool.
* The boot image is for this one device and the unlocked bootloader; the verified-boot flags are set to disabled in your own vbmeta copy.
* TWRP: after a wrong PIN the next decrypt can hang; cancel and retry.
* A failed install can leave the phone in the bootloader. Boot recovery with Power plus Volume Up (or `fastboot reboot recovery`) and retry. If both slots are unbootable, use `fastboot set_active` from the bootloader, or the EDL backup.
* SELinux policy still logs some denials at boot (a graphics property read, uevent reads by two system apps); the system works.
* Standby is the result of one 1-hour run (18.9 mA). Longer runs on the user build were not made.
* One file in the owner kit (and so in your vendor image), a SELinux policy comment, mentions a build-machine worktree directory name (listed in `KNOWN-ISSUES.txt`); harmless, no personal data.

## Source code and license

* LineageOS and AOSP parts: Apache-2.0 and their own licenses.
* Kernel and kernel modules: GPL-2.0-only. Source: the `hisense-a9-kernel` repository (https://github.com/dmayala/hisense-a9-kernel), tag `los24-rc2`, commit `38be39e152783fff964b9f2ca9f2b1c76aebdcb4` (also named in `kernel/build-result.json` of the owner kit). The exact recipe that rebuilds the shipped `Image.gz` (sha256 `3626294f7432771c5881293b6a248f15cdc4d1b6a864e09e05a2ed45716be392`) and the 103 modules is `scripts/mainline/kernel/rc2/` (README there): the clean RC1-G source, the files of `rc2/overlay/`, and `rc2/kernel.config`. Rebuilt from that tag, the image and 102 modules are byte-identical to the shipped ones; the shipped `msm.ko` carried a wrong author string and the kit's `msm.ko` is rebuilt from the corrected source.
* The kernel inside `recovery.img` is **not built by this project**. It is the unmodified Hisense stock Linux 4.19.157 kernel binary taken from the phone's own recovery, the same one the stock recovery runs. I hold no source for it. As of 2026-12-01 I found no Hisense source release for the A9 (HLTE556N): Hisense's GitHub organization (`opensource-hisense`) lists only TV sources, and A9 forum threads report that no source has been published. To obtain the source, ask Hisense (the manufacturer) for the GPL source of the A9 kernel, quoting the model HLTE556N and kernel version 4.19.157; I cannot host a copy I do not have. Nothing else in this release (boot image, modules, ROM) uses that kernel.
* Recovery: TWRP, built from the public device tree (commit `c780683`) and recovery repositories by GitHub Actions (run 46682032114). See "Third-party binaries" below.
* Owner kit: contains no Hisense- or Qualcomm-authored stock file (the public linux-firmware GPU blob `a630_sqe.fw` ships with its `LICENSE.qcom`); `NOTICE.md` inside the kit lists every part and its license. The `vendor.img` the kit builds is the same one the ZIP carries.
* This project ships Hisense and Qualcomm vendor firmware in `vendor.img` and the recovery binaries below, but not the stock Google apps.

### Third-party binaries

`recovery.img` (TWRP) includes unmodified stock binaries: the Qualcomm keymaster, gatekeeper and `qseecomd` decryption set, `libhmct_epd.so` (Hisense E Ink display library), Hisense's stock 4.19.157 recovery kernel and DTBs, and the Hisense power-off logo. They are redistributed as they are so that TWRP can show the E Ink screen and decrypt `/data`. They are not under an open license. The recovery kernel source is available only from Hisense (see above). `vendor.img` (also inside `los24-rc2-hisense-a9.zip`, and as `vendor.img.xz`) now contains Hisense and Qualcomm vendor firmware: modem, Wi-Fi, Bluetooth, GPU, sensor and E Ink calibration files. I redistribute it as LineageOS device builds redistribute vendor blobs, and it is not under an open license. I checked that it holds no per-phone data (it is built only from files of the stock firmware package, each pinned by hash). The system, boot, dtbo and owner-tool assets contain no Hisense or Qualcomm proprietary files.

## Credits

* **Damian** ([damianmqr](https://github.com/damianmqr)) for [A9PatchingService](https://github.com/damianmqr/A9PatchingService), the original E Ink support for Android on the Hisense A9. The E Ink controls, refresh modes, frontlight and Always On Display work in this ROM started from his patches.
* The [aimindseye/hisense-a9](https://github.com/aimindseye/hisense-a9) community wiki, for collecting the stock firmware and tools.
* Denzil Ferreira, for the Hisense `fastboot` that unlocks the bootloader.
* bkerler, for [edl](https://github.com/bkerler/edl).
* PaddleStroke, for the [Hisense A6L LineageOS 24 port](https://github.com/PaddleStroke/hisense-a6l-lineageos). It showed a mainline kernel plus LineageOS 24 could work on a Hisense E Ink phone, and I borrowed a lot from its flashing, logging and E Ink notes.
* The LineageOS, TWRP (TeamWin), Magisk and mainline Linux (Qualcomm SM6115) projects.

## Support and links

* Downloads, hashes and signature: https://github.com/dmayala/hisense-a9-toolkit/releases/tag/los24-rc2. Bug tracker: https://github.com/dmayala/hisense-a9-toolkit/issues.
* Signing key: the maintainer's GitHub SSH key (`https://github.com/dmayala.keys`), ed25519, fingerprint `SHA256:b9waAcupkmJbWDQhg+9tL0I/hkF3bUpCnqCwvyFmpVw`. `SHA256SUMS.sig` is an `ssh-keygen -Y sign -n a9-release` signature; `a9-owner-kit/verify-release.sh` checks it.
* When reporting a problem, include what you flashed (file names and hashes), what you saw, and the recovery log if the install failed. Do not post your backup folders, IMEI, serial number or MAC addresses.

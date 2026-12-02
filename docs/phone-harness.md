# Phone harness: never strand the phone (2026-12-01)

Status: implemented and tested offline (`tests/run-tests.sh`, fake phone). First real run 2026-12-01 (r231) found
six defects, fixed the same day (section "r231 fixes" below); the gate-from-TWRP path is NOT yet run on the phone. Evidence: `runs/los24/r230-public-boot-gate.md`.

Why: on 2026-11-30/12-01 a runner booted the public RC2 boot (user build, no deadline token) three times
and lost adb; each time the user had to power-cycle. A boot with no deadline and no adb has no software escape.

## Rule

Phone runners use `scripts/los24/a9-escape.sh` for every boot-changing action. Never boot a no-deadline
image without `scripts/los24/public-boot-gate.sh` passing. Every refusal names the stranding case and the
command that makes it safe.

## The three historical cases

| # | State | Why adb is gone |
|---|---|---|
| 1 | fresh /data, not provisioned | adbd in Android 16 trade-in mode (`persist.adb.tradeinmode=1`: only `adb shell tradeinmode`, keys ignored) until `device_provisioned` and `user_setup_complete` are 1 (`packages/modules/adb/docs/dev/adb_tradeinmode.md`) |
| 2 | fresh /data | `adb_enabled` unset, no host key in `/data/misc/adb/adb_keys` |
| 3 | `adb_enabled=1` set under adbsafe | see below |

Case 3 root cause (source: `frameworks/base/services/core/java/com/android/server/adb/AdbService.java`):
`systemReady()` (lines ~253-262) computes `mIsAdbUsbEnabled = containsFunction(SystemProperties.get("persist.sys.usb.config"), "adb")`
and then WRITES `Settings.Global.ADB_ENABLED` from it, overwriting whatever was in the settings DB;
`bootCompleted()` starts adbd only from `mIsAdbUsbEnabled`. The adbsafe ramdisk (`/force_debuggable` +
`/adb_debug.prop`: `ro.debuggable=1 ro.adb.secure=0 ro.secure=0 persist.sys.usb.config=adb`) injects that
property as an ordinary non-persisted property, so `getprop` shows `adb` while `/data/property/persistent_properties`
does not contain it; and `settings put global adb_enabled 1` under adbsafe is a no-op (already 1), so
`UsbDeviceManager` (`UsbDeviceManager.java:~1068`, which persists `persist.sys.usb.config=adb` when adb is toggled)
never writes it. The public boot then reads an empty persisted value, forces `adb_enabled=0`, and comes up
MTP-only. (2026-12-01 live: AdbService logged `setAdbEnabled(true), mIsAdbUsbEnabled=false` only after the user
tapped USB debugging on the screen, 71 min after boot; `runs/los24/r230-live/adb-recovered.txt`.)

## The gate: `scripts/los24/public-boot-gate.sh [--fix]`

Runs in TWRP (root, decrypted /data, **on a /data that has booted once**: the better place, no extra boot) or on
the adbsafe boot (root adb; needed for a FRESH, never-booted /data: no `persistent_properties` yet, the script
exits 2 and points at the adbsafe first-boot path). It refuses a non-root shell. It reads the PERSISTED store
(`base64 /data/property/persistent_properties`, decoded by `persist-decode.py`; getprop is not trusted)
and checks: persisted `persist.sys.usb.config` contains adb; `persist.adb.tradeinmode` not 1/2; no armed
`/metadata/tradeinmode/wipe`; on Android `tradeinmode getstatus` (read-only; never `evaluate`/`testing`) not
trade-in; the host key (`$A9_HOST_ADBKEY`, default `~/.android/adbkey.pub`)
is in `/data/misc/adb/adb_keys` with owner/mode/label `1000 2000 640 u:object_r:adb_keys_file:s0`.
Settings (`adb_enabled`, `device_provisioned`, `user_setup_complete`) are **informational notes, not failures**:
AdbService overwrites `adb_enabled` from the persisted usb config at every boot, and trade-in mode only activates
with ADB disabled (`adb_tradeinmode.md` condition 1), so with adb persisted they cannot strand the phone. In TWRP they
are read from `/data/system/users/0/settings_{global,secure}.xml` by `abx-decode.py` (plain XML or Android Binary XML,
auto-detected; the ABX layout is from BinaryXmlSerializer, tested against a synthetic encoder, not yet a real A16 file).

`--fix` on Android: `setprop persist.sys.usb.config adb` (init writes the store), settings puts, key append +
chown/chmod/restorecon, re-verify. `--fix` from TWRP is limited to the **property store and adb_keys** (settings XML
is never written): `persist-edit.py` edits the protobuf on the host (other properties kept; `persist.sys.usb.config`
= `adb`, exactly what `UsbDeviceManager.java:1068` writes; `persist.adb.tradeinmode` 1/2 -> 0), the file is rewritten
IN PLACE (`cat >`, same inode so owner/mode/label stay), the old copy is kept in `runs/public-boot-gate/`,
owner/mode/label are printed before and after, then re-verify. adb_keys is only appended to (label kept); a
new file gets chown 1000:2000, 640, restorecon/chcon. A label TWRP cannot read is a note. On pass it runs `sync`
and writes `runs/public-boot-gate/pass.json` (data_id, boot_id, time, mode). Exit 1 = a named stranding case.

`data_id` = `f2fs-` + the f2fs superblock UUID (bytes 1132..1147) of the device mounted on `/data`, read through the
mount (so TWRP and Android root see the same decrypted value). `mkfs.f2fs` generates a random UUID (verified on a
scratch image: two runs, two UUIDs), so a format changes it and tokens never carry over to a new /data.
(`stat %W` is `?` in TWRP; the inode+birth-time id was replaced for that reason.)

## Writing the boot: `scripts/los24/write-public-boot.sh <img> <a|b>` (TWRP)

Reads the boot header cmdline: a `a9_deadline=` / `androidboot.a9_deadline=` token = "escaping" (adbsafe, lab
images; no token needed), otherwise "public": refused unless a pass token for the current `/data` is younger than
30 min (`A9_GATE_MAX_AGE`). Writes with `dd conv=fsync`, `sync`, exact-length readback sha256.

## `scripts/los24/a9-escape.sh`

| Subcommand | Refuses when |
|---|---|
| `session-start` | no adb and no fastboot (rc 2, "STRANDING RISK [unreachable]"); fastbootd |
| `session-end` | not in Android; public boot whose persisted usb config lacks adb or `adb_enabled`!=1 (STRANDING RISK); screen awake or music not muted (NOT CLEAN, rc 1) |
| `write-boot` | not in TWRP; public image without a fresh token |
| `classify-slot` | (TWRP) records what `boot_<slot>` holds |
| `set-active` | target boot public without a valid gate token, or content unknown. An unbootable MARK alone is not a reason (set_active clears it; a deadline boot self-escapes) |
| `set-unbootable` | the other slot is not provably bootable (TWRP `bootctl is-slot-bootable N` prints nothing: exit 0 = bootable, 70 = not, else unknown); reverts if both end up unbootable |
| `reboot-system` | active slot's boot is public without token; from TWRP it goes through `twrp.sh exit` (clears the BCB) |
| `reboot-recovery` | already in recovery |
| `reboot-bootloader` | never (the bootloader always offers fastboot); rc 2 only if no phone is visible |
| `format-data` | the active slot's boot is not an escaping one (fresh /data on a public boot = cases 1/2); removes the token |
| `power-off` | always (off-mode charging with USB attached strands the phone) |
| `flash-recovery` | not bootloader fastboot (fastbootd writes nothing) |
| `lint <script>` | adb/fastboot/edl call without `timeout` (every call in the harness goes through `adbq`/`fbq`) |

Runner procedure from TWRP on a /data that has booted once: `public-boot-gate.sh --fix`, `write-boot <public> <slot>`
if needed, `a9-escape.sh reboot-system`, then `session-end` from Android. After a format (fresh /data) on a user build: write adbsafe (`write-boot`), boot, provision (a9-los-setup),
`public-boot-gate.sh --fix`, back to TWRP, `write-boot <public> <slot>`, `reboot-system`, `session-end`.

## r231 fixes (2026-12-01, offline-tested)

1. `flash-recovery.sh` accepts bootloader fastboot (a9-escape `flash-recovery` runs from there); its `.sha256` sidecar is checked.
2. TWRP `bootctl is-slot-bootable` prints nothing; the harness reads the exit code (0 yes, 70 no, else unknown). The
   both-unbootable guard was silently inactive before.
3. FALSE REFUSAL fixed: `set-active` no longer refuses on the unbootable mark (see table).
4. `data_id` = f2fs superblock UUID (above).
5. `reboot-bootloader` added.
6. Gate works from TWRP (above).

## First-run checklist (cannot be confirmed offline)

1. adbsafe boot: `adb shell id -u` is 0 and `base64 /data/property/persistent_properties` works (toybox `base64`).
2. `setprop persist.sys.usb.config adb` from the adbsafe root shell is allowed by SELinux AND the value appears in the
   persistent file afterwards (`public-boot-gate.sh` re-verifies from the file). If denied, use `--fix` output and
   toggle `adb_enabled` 0 -> 1 instead. **Run the toggle DETACHED** (`scripts/los24/persist-adb.sh`, or `nohup sh -c 'settings put global adb_enabled 0; sleep 3; settings put global adb_enabled 1' &`): turning adb off drops the host connection, a foreground `adb shell` dies with it and never runs the `1` (r236, 2026-12-02: phone left MTP-only on its first LineageOS boot).
3. Owner/mode/label of `adb_keys` on a known-good phone really is `1000 2000 640 u:object_r:adb_keys_file:s0`
   (inferred from AOSP defaults, not measured).
4. `tradeinmode getstatus` output on adbsafe: the regex only trips on "foyer"/"evaluation"; the authoritative
   check is `persist.adb.tradeinmode`.
5. `data_id` (f2fs UUID through the `/data` mount) is the same in TWRP and Android root, and `grep ' /data ' /proc/mounts` finds the dm device in TWRP.
6. `dumpsys audio` "Muted: true" format. (bootctl: measured, exit code.)
7. TWRP: `persistent_properties` and `settings_*.xml` are readable, the settings file is ABX or text, `stat %C` labels work.
8. The proof itself: gate pass, write public, reboot: adb present at boot WITHOUT touching the screen.

## Bug 8 (r231 part 2): which slot does TWRP `reboot-system` classify

`ro.boot.slot_suffix` in TWRP is the slot TWRP booted from, not the slot the bootloader boots next (owner.sh finish
selects the next one). `reboot-system` from TWRP now asks `bootctl get-active-boot-slot` (HAL 1.2 only; this phone's TWRP
has 1.1, so usually no answer). If answered, that slot is classified. If not, BOTH boots are classified and the reboot
is allowed only if both carry deadline tokens; otherwise it refuses with `next-slot-unknown` and the safe route:
`a9-escape.sh classify-slot <slot>` (TWRP), `reboot-bootloader`, then `reboot-system` from fastboot (`current-slot` is exact).

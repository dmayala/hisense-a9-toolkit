# PM6125 wall clock and Qualcomm ATS compatibility

The restored-data dogfood2 phone showed 2026-10-17. Its vendor has no
time_daemon. The frozen INTEG43 RTC DT node has no nvmem or UEFI offset source;
upstream `rtc-pm8xxx` therefore exposes the PM6125 counter without the user's
Unix-time offset. The framework's date floor is not an RTC correction.

The actual OEM time_daemon was extracted through the existing stock LP/ext4
reader: 46,600 bytes, SHA256
`ca3c611528cfe7a02d2c39933cbc4ef37d55aefb94d86d39081cac5ebfea4e64`.
REA `main.cfi`, `rtc_get`, `time_persistent_memory_opr`, `genoff_get` and
`genoff_opr` show RTC_RD_TIME → milliseconds plus persisted ATS offset →
settimeofday. The files contain one eight-byte little-endian uint64 offset.
Stock normally reads `/data/vendor/time`; its delta-time property can select
physical persist instead. Stock writes both Data and physical persist. At boot
it restores TOD (`ats_1`), falling back to base18 when TOD's offset is zero,
before initializing its QMI clients. `libtime_genoff` is a local `time_genoff`
socket client; QMI distributes modem/WLAN time, and is unnecessary for the
standalone wall-clock restore. A user-time update also updates TOD and WLAN16.
Stock init uses UID/GID system and SYS_TIME, `/data/vendor/time` mode0700,
and `/dev/rtc0` mode0660 system:system. TWRP's existing QCOM_RTC_FIX reads the
compatible ATS user offset; see the device BoardConfig clock notes.

`a9-time` implements the wall-clock portion with a small static ARM64 service:

* After the real wrapped mount in late-fs, post-fs-data restores ATS_USER
  (`ats_2`), falling back to ATS_TOD (`ats_1`). The synchronous restore finishes
  before the queued zygote-start event. Invalid/missing files leave Android to
  obtain network or manually selected time. No offset or current date is baked.
* The watcher arms a nonblocking CLOCK_REALTIME timerfd with ABSTIME and
  CANCEL_ON_SET. ECANCELED triggers a save; a cancellation/rearm race does not
  terminate the service. One-second realtime-versus-boottime sampling also
  detects a missed clock step or unavailable timerfd. CLOCK_BOOTTIME includes
  suspend, so elapsed sleep alone is not a clock correction. No alarm clock or
  suspend inhibitor is used.
* Init finishes restore before starting the observer, which never saves its
  initial clock value. The floor is the maximum of `ro.build.date.utc` and
  `/system` mtime: in this GSI the directory is newer than the property. Values
  within the build-floor-to-floor-plus-boottime interval are ignored, including
  subsequent ticking/sleep. Valid earlier manual dates remain eligible. A later
  network/manual set outside that interval counts;
  this is not a blanket discard of the first event. The save path rechecks the
  floor against its fresh clock read. A missing `/system` stat is logged and
  stops the oneshot rather than guessing the floor.
* A trusted restored clock or accepted correction also refreshes ATS every
  60 elapsed seconds (on resume if suspended). This uses the existing one-second
  observer and does not wake the phone. LOS24's init service additionally stops
  the observer and synchronously runs `--save` during shutdown, before init's
  shutdown_done and Data unmount. Raw RTC/build fallback is skipped at shutdown.
  Restore logs `restore started`, followed by success, missing-offset, or error;
  a stopped restore oneshot is normal after it has returned.
* Accepted changes atomically rewrite/fsync `ats_1`, `ats_2` and `ats_16`, then
  fsync the directory. Main logcat tag `a9-time` gets one record per successful
  three-file save, plus startup, floor-ignore and error records. Logging uses
  nonblocking local logdw datagrams and has no liblog/QMI dependency.
* RTC is opened read-only, and RTC_RD_TIME is the sole RTC ioctl. This does not
  write PMIC counters, nvmem, physical persist, partition nodes or modem state.
  It does not implement stock QMI time distribution or its socket protocol.
  Only the Data-backed ATS path is supported; a fresh Data filesystem still
  needs Android network/manual time before it has an offset to retain.
* The `a9_time` domain has SYS_TIME, RTC read and its own Data directory access.
  It has no RTC file-write, physical-persist, generic vendor/app-data or block
  write grant. Restoring the Data time directory's label does not relabel
  physical persist. The service has no suspend inhibitor or slot/reset action.

The common `credentials/prepare-vendor.py` path builds/stages the binary,
service, file contexts and compiled enforcing policy, so cumulative and ordinary
integrated builders consume the fix. The Oct28 investigation found the daily
`build-retaining.py` and `build-dogfood-vendor.py` paths could carry forward an
older vendor without the service. Both now explicitly stage the clock payload
and policy. The binary gets `a9_time_exec` on disk as well as in file contexts,
so the first launch can transition into its domain. The r1 phone test exposed a
missing source-side execute grant: a transition alone does not permit init to
execute the file. The policy now explicitly grants init read/open/getattr/execute
on `a9_time_exec`, alongside the transition and destination entrypoint grants.
The watcher is `disabled` + `oneshot`: it stays running while healthy and remains
stopped on a failed launch or later exit, before init's updatable-service crash
counting. Existing images stay frozen.

To add only this fix to an existing wrapped-data vendor, using the exact paired
SYSTEM and cached tools (no network or device operations):

```
python3 -B scripts/mainline/time/build-candidate.py \
  --base-vendor /path/to/current/vendor.img \
  --system /path/to/paired/system.img --out /path/to/fresh/output
```

The recipe first reproduces the current precompiled policy from SYSTEM and
vendor CIL, then adds only the clock policy. It builds the static helper,
verifies init syntax, payload metadata and unrelated regular files, and checks
the actual precompiled-policy selection and ext4 filesystem. It also queries
the exact installed binary policy for init execute, the resulting process
type transition, destination entrypoint and runtime grants/denials. The cached
host libsepol gets only the Android bit12 capability-name lookup added; no
policy bytes or capability bitmap are altered for these queries. It writes
`image/vendor.img`, `SHA256SUMS`, `verification.json` and `ROLLBACK.txt`.
At least 15 GiB plus the sparse vendor's allocation and 64 MiB scratch must be
free before starting. The image inherits private payloads and stays local.

Host evidence is under
`/home/user/A9-build/mainline/dogfood-usb-time-host-20261027`:
`stock-time-rea.json` is the complete native analysis, `time-tests.log` covers
legacy format/milliseconds, fallback/corruption, fresh Data, saved corrections
and failed atomic saves, including the production watch loop receiving a fake
clock-change notification. Host RTC/clock-setting calls are replaced by stubs;
no host or phone clock was changed. The static ARM64 binary, complete vendor
installation/readback, labels/modes, init verification and fsck pass. Actual
selected policy has zero permissive domains. Eight TE queries confirm the
listed positive and negative grants; the old host libsepol query uses a private
copy omitting unsupported Android policycap metadata, with rule/type/attribute
bytes unchanged. That query copy is never installed.

This remains a source/host-tested repair. Correct time before network access,
and retention after a manual/network correction and cold reboot, require the
phone owner's next image test. A fresh Data filesystem needs one network/manual
correction; a reset of the PMIC counter invalidates an older offset until a new
correction is saved. No fixed date or device-specific offset is embedded.

R2 phone results confirmed the stale-offset restore but found no saved network
correction. R3 evidence under `boot-time-20261028-r3` covers the production loop
through stale restore -> floor -> network -> three-file rewrite -> offline
restore, with normal cancellation, unavailable timerfd, rearm ECANCELED and
suppressed notifications. The logdw packet and exact final-policy create,
rename, directory/file write, and log transport permissions are checked too.
R2's precise runtime failure remains unknown: its stderr-only errors were lost.

LOS24 R54 layers `scripts/los24/init.a9-time.rc` and this helper onto pinned R53
vendor images with `scripts/los24/make_time.py`. `make_persistent.py` stages the
same payload for future persistent renders. The existing post-fs-data event
runs after the late-fs wrapped mount and platform installkey/DE setup, before
zygote-start. R54 adds `vendor.a9.trace.time_restore=entered/returned` dispatch
markers, not a fabricated restore-success property. No boot image or policy
change is required. A deliberately selected time inside the exact build-fallback
interval is indistinguishable from fallback using clocks alone and is skipped.
Existing TWRP prefers physical `/persist/time` and falls back to Data; compatible
Data ATS bytes do not prove recovery chooses the new offset. R54 never changes
physical persist or recovery. Phone retention and TWRP display require runtime
qualification; see `runs/los24/y03-time-r54.md`.

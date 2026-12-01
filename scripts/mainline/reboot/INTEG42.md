# INTEG42 host delivery

Frozen current main: `129436826f7d9fc07e56cd5de0cb61d3c73ea508` (`1294368`, fix(build): verify config settings for completed kernel reuse).
Clean detached frozen worktree: `/home/user/A9-wt/integ42`.
Output: `/home/user/A9-build/mainline/integ-20261027-42`.
Evidence and drivers: `/home/user/A9-build/mainline/integ42-host`.
Procedure: [INTEG41.md](INTEG41.md), with requested DRAIN=0.
Main was rechecked immediately before production kernel reuse, clean camera
build, qualification build, acceptance build and image assembly. Every read
matched the named commit; see `freeze.json` and `main-before-*.json`.

Includes `25b8100` / `2b7870a`: first-row drain, configurable unplug/replug
cues, bounded A9_DRAIN_ARM arm-and-forget and explicit charge_suspend fallback.
Current sources/assets remain bundled; the requested launch uses DRAIN=0. Includes `17248ad`: vendor was rebuilt through current prepare-vendor.py
and fresh enforcing policy, then the exact drain-suspend.rc action was read
back from etc/init/hw/init.hlte556n.rc. Init releases only a9ml_test_awake
for a completed mainline B boot and restores the owned inhibitor afterwards.
Root telemetry reads are allowed; generic wake-lock/power writes stay denied.
Wi-Fi uses the existing plain builder parameter A9_WIFI_SESSION_SECONDS=14400,
the maximum accepted by stage-session.py. Installed session.conf, session and
build manifests, Android metadata and unchanged other configuration bytes
were verified. The inherited conf was 7200s while its old manifest said 3600s;
both now report 14400s. No deadline is raised beyond that supported max.

The kernel fragment changed only in a prose comment. Host guard `1294368`
compares all settings, including disabled options, while checking other native
inputs byte-for-byte; focused tests reject setting changes. The unchanged
embedded config, raw Image, CRCs, native source replay and statuses still pass.
The diagnostic SYSTEM from integ41 is independently copied and verified,
including installed services.jar metadata and actual DEX-prefix checks.
No physical drain/suspend/QG or new ANR repair is claimed.

All 58 current build/check return-code files and 56 retained
native kernel return-code files were read and are zero. All delivered images
are nonempty and match their SHA256 manifests. HOST-ONLY: no real adb,
fastboot, EDL, phone/USB access, sudo, git push or sweep launch. No device
jobs, attempts, locks or mounts were created.

| Image | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `3ed72bcbbdeec5b1d1120616015b8984ca3fa1d4b46098354d6f68bf26489755` |
| `recovery_dtbo.img` | 391 | `cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0` |
| `system.img` | 3569860608 | `1faac4e99844af6a6fb0fa03c6e0bcd5a3f4a248d459cb09d747d3ef9573b051` |
| `vendor.img` | 847532032 | `93a437f2ac152f800c7b2938c0105ef8d3ccae694c682b0268235cd309ae0e10` |

## Kernel reuse and fresh payloads

Production `reboot/build14-kernel.py --reuse-completed` passed against the
integ41 kernel origin. All 83 current input hashes were recorded; native source
records, embedded configuration, exports/CRCs, original raw Image, native
build return codes and exact nonpixel replay were verified; config settings are unchanged and its prose-only edit is recorded.
No kernel compilation was needed. Actual native compilation origin:
`b1756a9739a70ba78f825a53c54ec2656256ea8b`; current validation: `129436826f7d9fc07e56cd5de0cb61d3c73ea508`.
Evidence: `reuse-check.json`, `kernel-reuse.log`,
`kernel-current/integ14-kernel.json`.
Image.gz SHA256: `f2a58573725ee1049f8c79fec5ba2258362a2dcb890b2cd7efb563c9a1025093`; identical to integ41.
The 0067 dm-default-key bypass and 0066 durable FBE evidence remain.
Boot was repackaged with a fresh logger. Embedded kernel and DT match the
delivery, console initializer remains [1,4,1,1], and loglevel=1 is retained.
Installed module ABI: 103 modules, 6362 imports,
zero CRC/vermagic failures. Both vendor kernel digests match Image.gz.

Fresh pristine libcamera v0.7.2 `191e202178f02430b5942397c70d215cdd2056fa`
received current patches through production build/package helpers, with no
camera objects or patched marker reused. Patchset:
`248cfd79d7196105ce786f03bf40e2b8ff99695a6358435dae918c701c2e7c86`. Rear AF tuning and all six camera payloads
were read back with Android metadata preserved. Battery, logger, acceptance
APKs/native assets, Vulkan and drain clock were rebuilt. Vendor enforcing
policy was freshly compiled, installed and read back. The HVENC qualification
bundle was freshly built with current `build.py`, including `verdict.py` in
its source manifest. Runtime sources, new verdict helper and system delivery
helpers match frozen main. SYSTEM is an independent verified copy of integ41's diagnostic image; the
original diagnostic build artifacts are retained and DEX behavior/readback
checks rerun. The encoder payload and 83 private dependencies,
source pins, qualification bundle and shipped inert Sweep.prepare_assets()
passed verification.

ABL, image fsck, HAL closure, init, module ABI, camera stop/AF/lens-map,
recording-stop, independent rows, restart, acceptance selftest, host adb,
lease/drain/runtime assets, STAB/Power HAL ordering, HVENC verdict,
FORMAT/return, bootstrap-dump classification, expanded Android trace reader,
server-trace DEX and builder handoff, and durable-FBE/dm-default-key tests pass. The integ41 isolated
unplugged fixture retains all five original test groups and timeouts. FORMAT
uses the full current test source, including ba80bb8 pre-Android preparation cases, with only the
integ41 atomic virtual-clock fix and frozen ROOT adaptation. Commands,
logs and actual statuses: `host-checks.json`, `return-codes.json`, `*.log`.

The first host validation attempt hit the existing 30-second subprocess
limit in the suspend fixture. Its failed status and logs are retained in
`failed-host-attempt-1/`; final current statuses below are from the completed
validation, with production sources and fixture timeout unchanged.

## Normal sweep launch (not executed)

FORMAT=1, HOLD=7200, PIN=fresh-disposable-formatted-b,
**A9_SWEEP_DRAIN=0**, HVENC qualification/CPU_READ=1, variants/linear=0;
audio disabled, adjacent SYSTEM and pinned acceptance assets included.
The requested run omits drain testing. No ARM launch is required.

```sh
cd /home/user/A9-wt/integ42
nohup env A9_HOME=/home/user/A9-wt/integ42 \
  A9_DEVICE_JSON=/home/user/A9/local/device.json \
  A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ42-f1-20261027 \
  A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
  A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
  A9_DRAIN_ARM=0 A9_SWEEP_DRAIN_ONLY=0 A9_SWEEP_DRAIN=0 A9_SWEEP_HVENC_QUALIFY=1 \
  /home/user/A9-build/mainline/integ-20261027-42/run-sweep.sh \
  > /home/user/A9-build/mainline/sweep-integ42-f1-20261027.out 2>&1 < /dev/null &
```

## Disk, record and worktrees

The 15 GiB reserve was preserved. Integ40 outputs were copied to
`$A9_DATA/mainline-archive/integ42-space-20261027/integ-20261026-40`.
All 282 file hashes, symlinks and full path sets were verified and source
rechecked before replacing it with an archive link. Integ39 was already
archived; integ41 and native evidence are retained. Receipts:
`archive-40-verified.json`, `archive-complete.json`. No sudo.
Free before record: 22383767552 bytes (20.85 GiB).

This record is committed and merged locally to main; the frozen build worktree
remains clean at the named build commit. Merged clean inactive worktrees are
pruned, keeping integ41, integ42, agent/process cwds and dirty/unmerged/locked
trees. Final evidence: `worktree-prune.json`, `record-merge.json`,
`completion.json`, `source-handoff.json`. Checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/integ42.md`.

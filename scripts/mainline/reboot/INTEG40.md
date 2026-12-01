# INTEG40 host delivery

Frozen current main: `e96e78ee6e6e58d3b9d33a9d73f5136bd5089bee` (`e96e78e`, Merge branch 'fix/integ39-return-lease').
Clean detached frozen worktree: `/home/user/A9-wt/integ40`.
Output: `/home/user/A9-build/mainline/integ-20261026-40`.
Evidence and drivers: `/home/user/A9-build/mainline/integ40-host`.
Procedure: [INTEG39.md](INTEG39.md), with requested DRAIN=0.
Main was rechecked immediately before production kernel reuse, clean camera
build, qualification build, acceptance build and image assembly. Every read
matched the named commit; see `freeze.json` and `main-before-*.json`.

Includes `491193c`: stability classifies complete recognized system_server
bootstrap dumps at boot/restart baselines separately from incidents, while
retaining real crash/ANR, unknown/partial trace and observation-loss failures.
The typed integ39 replay, stability, STAB, integ31 and selftest groups pass.
The recorded integ39 Wellbeing crash remains a failure; this build makes no
new hardware stability claim. See [the investigation](../../../docs/mainline-integ39-stability.md).
Includes `ba80bb8`: b-try prepares disposable shared data in verified slot-A
TWRP before the first Android A boot after a formatted B attempt. Entry
failures preserve the existing fallback; formatting consumes the repair
allowance. Lease renewal waits for completed B boot before root admission,
retaining owner deadlines and real failure reporting. Current FORMAT,
return-A and hold-lease regressions pass with inert transport. Details:
[INTEG39.txt](../boot-deadline/INTEG39.txt).
The prior early Power HAL action remains installed and metadata-verified.

All 49 current build/check return-code files and 56 retained
native kernel return-code files were read and are zero. All delivered images
are nonempty and match their SHA256 manifests. HOST-ONLY: no real adb,
fastboot, EDL, phone/USB access, sudo, git push or sweep launch. No device
jobs, attempts, locks or mounts were created.

| Image | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `3ed72bcbbdeec5b1d1120616015b8984ca3fa1d4b46098354d6f68bf26489755` |
| `recovery_dtbo.img` | 391 | `cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0` |
| `system.img` | 3569860608 | `a0d2d58c2502020b24a3b9b08efaeb43c8e512ceae2a865d783ed0860e60bafb` |
| `vendor.img` | 847532032 | `74b7ad4e5f4b7bfe3fa4652ede6c2a8bdb284049c8b139144385c8879d6e5fcf` |

## Kernel reuse and fresh payloads

Production `reboot/build14-kernel.py --reuse-completed` passed against the
integ39 kernel origin. All 83 current input hashes, native source
records, embedded configuration, exports/CRCs, original raw Image, native
build return codes and exact nonpixel replay were verified unchanged.
No kernel compilation was needed. Actual native compilation origin:
`b1756a9739a70ba78f825a53c54ec2656256ea8b`; current validation: `e96e78ee6e6e58d3b9d33a9d73f5136bd5089bee`.
Evidence: `reuse-check.json`, `kernel-reuse.log`,
`kernel-current/integ14-kernel.json`.
Image.gz SHA256: `f2a58573725ee1049f8c79fec5ba2258362a2dcb890b2cd7efb563c9a1025093`; identical to integ39.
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
helpers match frozen main. SYSTEM is an independent sparse copy of integ39
with verified parent hashes. The encoder payload and 83 private dependencies,
source pins, qualification bundle and shipped inert Sweep.prepare_assets()
passed verification.

ABL, image fsck, HAL closure, init, module ABI, camera stop/AF/lens-map,
recording-stop, independent rows, restart, acceptance selftest, host adb,
lease/drain/runtime assets, STAB/Power HAL ordering, HVENC verdict,
FORMAT/return, bootstrap-dump classification and durable-FBE/dm-default-key tests pass. The integ39 isolated
unplugged fixture retains all five original test groups and timeouts. FORMAT
uses the full current test source, including ba80bb8 pre-Android preparation cases, with only the
integ39 atomic virtual-clock fix and frozen ROOT adaptation. Commands,
logs and actual statuses: `host-checks.json`, `return-codes.json`, `*.log`.

## Launch

FORMAT=1, HOLD=7200, PIN=fresh-disposable-formatted-b, **A9_SWEEP_DRAIN=0**,
HVENC qualification=1, CPU_READ=1, variants=0, linear=0; encoder enabled,
audio disabled, adjacent SYSTEM included. No hardware qualification is claimed.

Prepared command, **not executed**:

```sh
cd /home/user/A9-wt/integ40
nohup env A9_HOME=/home/user/A9-wt/integ40 \
  A9_DEVICE_JSON=/home/user/A9/local/device.json \
  A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ40-f1-20261026 \
  A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
  A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
  A9_SWEEP_DRAIN=0 A9_SWEEP_HVENC_QUALIFY=1 \
  /home/user/A9-build/mainline/integ-20261026-40/run-sweep.sh \
  > /home/user/A9-build/mainline/sweep-integ40-f1-20261026.out 2>&1 < /dev/null &
```

## Disk, record and worktrees

The 15 GiB reserve was preserved. Integ38 delivery outputs were copied to
`$A9_DATA/mainline-archive/integ40-space-20261026/integ-20261026-38`. All 281 file hashes, symlinks and complete
path sets were verified, and the source was rechecked before replacing the
local delivery directory with an archive symlink. Prior native evidence and
integ39 outputs remain local. Receipts: `archive-verified.json`,
`archive-complete.json`. No sudo. Free before record: 20227457024 bytes
(18.84 GiB).

This record is committed and merged locally to main; the frozen build worktree
remains clean at the named build commit. Merged clean inactive worktrees are
pruned, keeping integ39, integ40, agent/process cwds and dirty/unmerged/locked
trees. Final evidence: `worktree-prune.json`, `record-merge.json`,
`completion.json`, `source-handoff.json`. Checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/integ40.md`.

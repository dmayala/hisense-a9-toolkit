# INTEG41 host delivery

Frozen current main: `c80a9a296b0e4a11d54414eb79ca889cace955c5` (`c80a9a2`, Merge integ40 Phone ANR evidence repairs).
Clean detached frozen worktree: `/home/user/A9-wt/integ41`.
Output: `/home/user/A9-build/mainline/integ-20261026-41`.
Evidence and drivers: `/home/user/A9-build/mainline/integ41-host`.
Procedure: [INTEG40.md](INTEG40.md), with requested DRAIN=0.
Main was rechecked immediately before production kernel reuse, clean camera
build, qualification build, acceptance build and image assembly. Every read
matched the named commit; see `freeze.json` and `main-before-*.json`.

Includes `e3d4d3b` / `fe83adf`: a freshly patched diagnostic SYSTEM asks for
normal server-inclusive traces for fresh early Phone ANRs, including the
parent/server list for silent reports while preserving onlyDumpSelf and
expired-report policy. The runtime collector retains up to 1 MiB / 4096
frames per file, per-section thread ordinals, native frames and anonymous
monitor-owner edges. Mixed bootstrap/Phone inventories report the bootstrap
dump while retaining the real incident failure. Detection deadlines and
persistent restart cleanup remain unchanged. This is diagnostic evidence
capture, not an ANR root-cause repair or a hardware stability PASS.
Investigation: [integ40 Phone ANR](../../../docs/mainline-integ40-phone-anr.md).
The earlier pre-Android A data preparation, completed-B lease admission and
early Power HAL startup remain present and covered by current host checks.

All 53 current build/check return-code files and 56 retained
native kernel return-code files were read and are zero. All delivered images
are nonempty and match their SHA256 manifests. HOST-ONLY: no real adb,
fastboot, EDL, phone/USB access, sudo, git push or sweep launch. No device
jobs, attempts, locks or mounts were created.

| Image | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `3ed72bcbbdeec5b1d1120616015b8984ca3fa1d4b46098354d6f68bf26489755` |
| `recovery_dtbo.img` | 391 | `cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0` |
| `system.img` | 3569860608 | `1faac4e99844af6a6fb0fa03c6e0bcd5a3f4a248d459cb09d747d3ef9573b051` |
| `vendor.img` | 847532032 | `19697f29ef0c658d704c2dc64111866c852d30c85db05b9142ef87d19b0e925b` |

## Kernel reuse and fresh payloads

Production `reboot/build14-kernel.py --reuse-completed` passed against the
integ40 kernel origin. All 83 current input hashes, native source
records, embedded configuration, exports/CRCs, original raw Image, native
build return codes and exact nonpixel replay were verified unchanged.
No kernel compilation was needed. Actual native compilation origin:
`b1756a9739a70ba78f825a53c54ec2656256ea8b`; current validation: `c80a9a296b0e4a11d54414eb79ca889cace955c5`.
Evidence: `reuse-check.json`, `kernel-reuse.log`,
`kernel-current/integ14-kernel.json`.
Image.gz SHA256: `f2a58573725ee1049f8c79fec5ba2258362a2dcb890b2cd7efb563c9a1025093`; identical to integ40.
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
helpers match frozen main. SYSTEM is a fresh private diagnostic copy of integ40
through production apply_phone_startup_fix(phone_anr_diagnostics=True), with
parent and final image hashes verified. The patched services.jar is read back
with mode/owner/SELinux/timestamps including nanoseconds preserved; actual
rewritten DEX prefix cases and unchanged suffix/policy checks pass. The encoder payload and 83 private dependencies,
source pins, qualification bundle and shipped inert Sweep.prepare_assets()
passed verification.

ABL, image fsck, HAL closure, init, module ABI, camera stop/AF/lens-map,
recording-stop, independent rows, restart, acceptance selftest, host adb,
lease/drain/runtime assets, STAB/Power HAL ordering, HVENC verdict,
FORMAT/return, bootstrap-dump classification, expanded Android trace reader,
server-trace DEX and builder handoff, and durable-FBE/dm-default-key tests pass. The integ40 isolated
unplugged fixture retains all five original test groups and timeouts. FORMAT
uses the full current test source, including ba80bb8 pre-Android preparation cases, with only the
integ40 atomic virtual-clock fix and frozen ROOT adaptation. Commands,
logs and actual statuses: `host-checks.json`, `return-codes.json`, `*.log`.

## Launch

FORMAT=1, HOLD=7200, PIN=fresh-disposable-formatted-b, **A9_SWEEP_DRAIN=0**,
HVENC qualification=1, CPU_READ=1, variants=0, linear=0; encoder enabled,
audio disabled, adjacent SYSTEM included. No hardware qualification is claimed.

Prepared command, **not executed**:

```sh
cd /home/user/A9-wt/integ41
nohup env A9_HOME=/home/user/A9-wt/integ41 \
  A9_DEVICE_JSON=/home/user/A9/local/device.json \
  A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ41-f1-20261026 \
  A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
  A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
  A9_SWEEP_DRAIN=0 A9_SWEEP_HVENC_QUALIFY=1 \
  /home/user/A9-build/mainline/integ-20261026-41/run-sweep.sh \
  > /home/user/A9-build/mainline/sweep-integ41-f1-20261026.out 2>&1 < /dev/null &
```

## Disk, record and worktrees

The 15 GiB reserve was preserved. Integ39 and integ35 delivery outputs were
copied to `$A9_DATA/mainline-archive/integ41-space-20261026/`.
All 561 file hashes, symlinks and complete path sets were verified, and each
source was rechecked before replacing it with an archive symlink. Prior
native evidence and integ40 outputs remain local. Receipts:
`archive-39-verified.json`, `archive-35-verified.json`, `archive-complete.json`.
SYSTEM was patched directly into one private copy and moved into the final
delivery, avoiding a second SYSTEM copy. No sudo. Free before record:
20174389248 bytes (18.79 GiB).

This record is committed and merged locally to main; the frozen build worktree
remains clean at the named build commit. Merged clean inactive worktrees are
pruned, keeping integ40, integ41, agent/process cwds and dirty/unmerged/locked
trees. Final evidence: `worktree-prune.json`, `record-merge.json`,
`completion.json`, `source-handoff.json`. Checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/integ41.md`.

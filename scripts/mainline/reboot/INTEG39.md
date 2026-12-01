# INTEG39 host delivery

Frozen current main: `c5a33478afa01a85f52afce9bcfcdd5cc23b2236` (`c5a3347`, Merge integ38 Power HAL startup ordering repair).
Clean detached frozen worktree: `/home/user/A9-wt/integ39`.
Output: `/home/user/A9-build/mainline/integ-20261026-39`.
Evidence and drivers: `/home/user/A9-build/mainline/integ39-host`.
Procedure: [INTEG38.md](INTEG38.md), with requested DRAIN=0.
Main was rechecked immediately before production kernel reuse, clean camera
build, qualification build, acceptance build and image assembly. Every read
matched the named commit; see `freeze.json` and `main-before-*.json`.

Includes `dcfb965`: the freshly bundled b-try uses saved encoder-row evidence
when qualification probe logs are absent, retains fatal diagnostics, and
captures failed-A boot diagnostics before the existing data-format repair.
Current verdict, FORMAT and return-A regressions pass using inert transport.
Includes `e587c95`: the delivered vendor hardware RC starts the existing
`vendor.power-default` in post-fs-data, before framework bootstrap, using
production `early_stats()`. Readback and Android inode metadata match;
pre-zygote ordering, packaged declarations, inherited-action refresh and init
verification pass. This is an image change. Phone ANR resolution remains
unproved; see [the investigation](../../../docs/mainline-integ38-boot-anr.md).

All 44 current build/check return-code files and 56 retained
native kernel return-code files were read and are zero. All delivered images
are nonempty and match their SHA256 manifests. HOST-ONLY: no real adb,
fastboot, EDL, phone/USB access, sudo, git push or sweep launch. No device
jobs, attempts, locks or mounts were created.

| Image | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `3ed72bcbbdeec5b1d1120616015b8984ca3fa1d4b46098354d6f68bf26489755` |
| `recovery_dtbo.img` | 391 | `cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0` |
| `system.img` | 3569860608 | `a0d2d58c2502020b24a3b9b08efaeb43c8e512ceae2a865d783ed0860e60bafb` |
| `vendor.img` | 847532032 | `2a346bc991dd983c6a4ff6b3108364d14184971614f0de3c3efc9d0c33d9c7c6` |

## Kernel reuse and fresh payloads

Production `reboot/build14-kernel.py --reuse-completed` passed against the
integ38 kernel origin. All 83 current input hashes, native source
records, embedded configuration, exports/CRCs, original raw Image, native
build return codes and exact nonpixel replay were verified unchanged.
No kernel compilation was needed. Actual native compilation origin:
`b1756a9739a70ba78f825a53c54ec2656256ea8b`; current validation: `c5a33478afa01a85f52afce9bcfcdd5cc23b2236`.
Evidence: `reuse-check.json`, `kernel-reuse.log`,
`kernel-current/integ14-kernel.json`.
Image.gz SHA256: `f2a58573725ee1049f8c79fec5ba2258362a2dcb890b2cd7efb563c9a1025093`; identical to integ38.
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
helpers match frozen main. SYSTEM is an independent sparse copy of integ38
with verified parent hashes. The encoder payload and 83 private dependencies,
source pins, qualification bundle and shipped inert Sweep.prepare_assets()
passed verification.

ABL, image fsck, HAL closure, init, module ABI, camera stop/AF/lens-map,
recording-stop, independent rows, restart, acceptance selftest, host adb,
lease/drain/runtime assets, STAB/Power HAL ordering, HVENC verdict,
FORMAT/return and durable-FBE/dm-default-key tests pass. The integ38 isolated
unplugged fixture retains all five original test groups and timeouts. FORMAT
uses the full current test source, including dcfb965 cases, with only the
integ38 atomic virtual-clock fix and frozen ROOT adaptation. Commands,
logs and actual statuses: `host-checks.json`, `return-codes.json`, `*.log`.

## Launch

FORMAT=1, HOLD=7200, PIN=fresh-disposable-formatted-b, **A9_SWEEP_DRAIN=0**,
HVENC qualification=1, CPU_READ=1, variants=0, linear=0; encoder enabled,
audio disabled, adjacent SYSTEM included. No hardware qualification is claimed.

Prepared command, **not executed**:

```sh
cd /home/user/A9-wt/integ39
nohup env A9_HOME=/home/user/A9-wt/integ39 \
  A9_DEVICE_JSON=/home/user/A9/local/device.json \
  A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ39-f1-20261026 \
  A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
  A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
  A9_SWEEP_DRAIN=0 A9_SWEEP_HVENC_QUALIFY=1 \
  /home/user/A9-build/mainline/integ-20261026-39/run-sweep.sh \
  > /home/user/A9-build/mainline/sweep-integ39-f1-20261026.out 2>&1 < /dev/null &
```

## Disk, record and worktrees

The 15 GiB reserve was preserved. Integ37 delivery outputs were copied to
`$A9_DATA/mainline-archive/integ39-space-20261026/integ-20261026-37`. All 279 file hashes, symlinks and complete
path sets were verified, and the source was rechecked before replacing the
local delivery directory with an archive symlink. Integ37 native evidence and
integ38 outputs remain local. Receipts: `archive-verified.json`,
`archive-complete.json`. No sudo. Free before record: 20541808640 bytes
(19.13 GiB).

This record is committed and merged locally to main; the frozen build worktree
remains clean at the named build commit. Merged clean inactive worktrees are
pruned, keeping integ38, integ39, agent/process cwds and dirty/unmerged/locked
trees. Final evidence: `worktree-prune.json`, `record-merge.json`,
`completion.json`, `source-handoff.json`. Checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/integ39.md`.

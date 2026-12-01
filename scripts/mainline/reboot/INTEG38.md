# INTEG38 host delivery

Frozen current main: `be0e295e6500a6a953f1b301cc7b525d7b0a4f80` (`be0e295`, fix(adb): recognize offline feature queries before push).
Frozen clean detached worktree: `/home/user/A9-wt/integ38`.
Output: `/home/user/A9-build/mainline/integ-20261026-38`.
Evidence/drivers: `/home/user/A9-build/mainline/integ38-host`.
Procedure: [INTEG37.md](INTEG37.md). Main was rechecked immediately before kernel reuse,
camera build, acceptance build and final assembly; all matched. See `freeze.json`
and `main-before-*.json`.

Includes `ffc3880` and `be0e295` host adb offline recovery, including offline
feature-query responses before push. The shared host helper is freshly bundled
and source-pinned in runtime and the acceptance manifest. Focused host adb,
restart and root/lease/runtime regressions pass using inert transport.
Details: [INTEG37-ADB.md](INTEG37-ADB.md). Hardware recovery remains unqualified.

All 41 current build/check return-code files and 56 retained
native kernel return-code files were read and are zero. All images are nonempty
and match their SHA256 manifests. HOST-ONLY: no real adb/fastboot/EDL, phone/USB
access, sudo, push or sweep launch. No device jobs, locks or mounts created.

| Image | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `3ed72bcbbdeec5b1d1120616015b8984ca3fa1d4b46098354d6f68bf26489755` |
| `recovery_dtbo.img` | 391 | `cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0` |
| `system.img` | 3569860608 | `a0d2d58c2502020b24a3b9b08efaeb43c8e512ceae2a865d783ed0860e60bafb` |
| `vendor.img` | 847532032 | `253969bf13bcf1d3eeda9e684748a7d7b97c82ea36db59d937bba87d25f00d4f` |

## Kernel and fresh payloads

Production `reboot/build14-kernel.py --reuse-completed` passed against the
integ37 kernel origin. All 83 current input hashes,
recorded native sources, embedded config, exports/CRCs, original raw Image,
successful native build statuses and exact nonpixel replay were verified.
No kernel compilation was needed. Actual native origin: `b1756a9739a70ba78f825a53c54ec2656256ea8b`;
current validation: `be0e295e6500a6a953f1b301cc7b525d7b0a4f80`. Evidence: `reuse-check.json`,
`kernel-reuse.log`, `kernel-current/integ14-kernel.json`.
Image.gz SHA256: `f2a58573725ee1049f8c79fec5ba2258362a2dcb890b2cd7efb563c9a1025093`, byte-identical to integ37.
The 0067 dm-default-key bypass and 0066 durable FBE evidence remain.
Boot was repackaged with a fresh logger; embedded kernel/DT match delivered files.
Console config, linked initializer [1,4,1,1] and loglevel=1 were verified.
Both vendor kernel digests match. Installed ABI: 103 modules,
6362 imports, zero CRC/vermagic failures.

Fresh pristine libcamera v0.7.2 `191e202178f02430b5942397c70d215cdd2056fa`
received current patches through the production build/package helpers; no camera
objects or patched marker reused. Rear AF tuning and all six camera payloads
were read back with Android metadata preserved. Patchset: `248cfd79d7196105ce786f03bf40e2b8ff99695a6358435dae918c701c2e7c86`.
Battery, logger, acceptance APKs/native assets, Vulkan and drain clock were rebuilt.
Vendor policy was freshly compiled from current enforcing CIL, installed and read
back. Runtime and system delivery helpers were refreshed from frozen main.
SYSTEM is an independent verified sparse copy of integ37. Encoder payload and
83 private dependencies, qualification bundle, source pins and shipped inert
Sweep.prepare_assets() passed verification.

ABL, image fsck, HAL closure, init, module ABI, camera stop/AF/lens-map,
recording-stop, independent rows, restart, acceptance selftest, host adb recovery,
lease/drain/runtime assets, FORMAT/return and durable-FBE/dm-default-key tests pass.
The existing integ37 isolated unplugged fixture runs all five original test groups
at their original timeout and assertions. The atomic virtual-clock FORMAT fixture
was adapted from integ37; unchanged production behavior retains prior coverage.
Commands, logs and statuses: `host-checks.json`, `return-codes.json`, `*.log`.

## Unplugged drain readiness and launch

Requested run: FORMAT=1, HOLD=7200, PIN=fresh-disposable-formatted-b,
**A9_SWEEP_DRAIN=1**, mode=unplugged, HVENC qualification=1, CPU_READ=1,
variants=0, linear=0; encoder enabled, audio disabled, adjacent SYSTEM included.
The launcher keeps its opt-in default DRAIN=0; this launch explicitly enables it.

The fresh acceptance bundle contains executable AArch64 `drain-clock`, SHA256
`739082b75b457c010c89b074d9a174791916e2c5a8d0fbf7d25535bd093617e9`, with its current source pinned in runtime. Current enforcing
policy permits root wake_alarm and required suspend/deadline reads, preserves
root-only drain control, and denies ordinary shell control writes. The installed
fresh pmi632-battery.ko matches its build hash and contains both `drain_measure`
and `drain_snapshot`. The actual delivered run-sweep exec chain was replayed
with inert hooks and forwards exact **A9_DRAIN_UNPLUG_NOW** through shipped
b-try logic. Evidence: `drain-bundle-check.json`, `compiled-policy.log`, battery
build and readback checks. See [unplugged drain operation](../../../docs/mainline-unplugged-drain.md).
Physical unplug/suspend/QG calibration remains for the owned hardware run.
Wait for A9_DRAIN_UNPLUG_NOW before unplugging; reconnect after 65 minutes.

Prepared command, **not executed**:

```sh
cd /home/user/A9-wt/integ38
nohup env A9_HOME=/home/user/A9-wt/integ38 \
  A9_DEVICE_JSON=/home/user/A9/local/device.json \
  A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ38-f1-20261026 \
  A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
  A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
  A9_SWEEP_DRAIN=1 A9_SWEEP_HVENC_QUALIFY=1 \
  /home/user/A9-build/mainline/integ-20261026-38/run-sweep.sh \
  > /home/user/A9-build/mainline/sweep-integ38-f1-20261026.out 2>&1 < /dev/null &
```

## Disk and record

The 15 GiB reserve was preserved. Integ36 delivery outputs were copied to
`$A9_DATA/mainline-archive/integ38-space-20261026/integ-20261026-36`;
all 279 file hashes, symlinks and path sets were verified before replacing the
local delivery directory with an archive symlink. NFS refused permission
preservation during copy; content verification passed. Integ36 native evidence
and integ37 remain local and intact. Receipts: `archive-verified.json`,
`archive-complete.json`. No sudo. Free before record: 21546958848 bytes (20.07 GiB).

This record is committed and merged locally to main; the frozen build worktree
remains clean at the named build commit. Final receipt: `completion.json` and
`source-handoff.json`. Checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/integ38.md`.

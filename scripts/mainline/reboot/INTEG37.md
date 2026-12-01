# INTEG37 host delivery

Frozen main: `708ae4ea7b2cd0e663400f8ff224ac499baa585b` (`708ae4e`, Merge integ36 camera shutdown hardening and restart investigation).
Fresh clean detached worktree: `/home/user/A9-wt/integ37`.
Output: `/home/user/A9-build/mainline/integ-20261026-37`.
Host evidence and drivers: `/home/user/A9-build/mainline/integ37-host`.
Template: [INTEG36.md](INTEG36.md).
Main was rechecked immediately before production kernel reuse, camera build,
acceptance build and final assembly; every read matched the frozen commit.
See `main-before-*.json` and `freeze.json`.

Includes `5bc6a652266413319c644c1b3a5f0eef8cabf216`: the acceptance APK
waits for a fresh recording-session readiness callback after stopRepeating,
continues codec draining while camera disconnect runs on the producer-stop
thread, and records missing readiness as a shutdown failure. Restart evidence
separates the reboot request return status from subsequent boot-observation
failures. The updated production Java helper replay, independent-row tests
and restart-status regressions all pass. Investigation:
[VIDEO-INTEG36.md](../cameras/VIDEO-INTEG36.md).

All 40 current build/check `.rc` files and all 56 retained
kernel-origin `.rc` files were read and are zero. Every delivered image exists,
is nonempty and matches its SHA256 manifest. HOST-ONLY: no adb, fastboot, EDL,
phone/USB access, sudo, git push or sweep launch. Transport replays use inert
stubs; native/Android-shell replays execute on the host. Hardware qualification
remains unclaimed.

| Image | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `3ed72bcbbdeec5b1d1120616015b8984ca3fa1d4b46098354d6f68bf26489755` |
| `recovery_dtbo.img` | 391 | `cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0` |
| `system.img` | 3569860608 | `a0d2d58c2502020b24a3b9b08efaeb43c8e512ceae2a865d783ed0860e60bafb` |
| `vendor.img` | 847532032 | `e8a4518592282eef35e4f05044ef516330fc0456348cc806d8fa4866befc5801` |

## Verified integ36 kernel reuse

Production `reboot/build14-kernel.py --reuse-completed` returned rc=0 using
`/home/user/A9-build/mainline/integ36-host/kernel` and integ36 config/exports.
It verified unchanged native inputs, recorded private sources, config,
export CRCs, successful native build return codes, the original raw Image,
embedded config and exact nonpixel source replay. All 83
current input hashes are recorded in `kernel-current/integ14-kernel.json`.
The actual native compilation origin stays `b1756a9739a70ba78f825a53c54ec2656256ea8b`;
current validation is `708ae4ea7b2cd0e663400f8ff224ac499baa585b`. No kernel was rebuilt.
Reuse evidence: `reuse-check.json`, `kernel-reuse.log` and
`kernel-current/integ14-kernel.json`.

`Image.gz`: 12649137 bytes, SHA256
`f2a58573725ee1049f8c79fec5ba2258362a2dcb890b2cd7efb563c9a1025093`; byte-identical to delivered integ36.
The restored 0067 dm-default-key bypass and 0066 durable FBE evidence remain.
0067 SHA256: `fae6501d031e3388460a161daee18972d41b8b42e571e86d997250acd2f13635`.
Boot was freshly packaged with the verified kernel and fresh logger.
Embedded kernel and DT match delivered files exactly. Target/embedded config
retains CONFIG_CONSOLE_LOGLEVEL_DEFAULT=1; retained printk object and linked
ELF both contain initializer [1,4,1,1]; boot retains loglevel=1. Both vendor
kernel hash members match the delivered Image.gz. Installed ABI audit:
103 modules / 6362 imports,
zero CRC or vermagic failures. Other than the freshly rebuilt battery module,
all installed modules match integ36 byte for byte.

## Fresh camera, policy, acceptance and runtime

Pristine libcamera v0.7.2 `191e202178f02430b5942397c70d215cdd2056fa`
received frozen-main patches through production cameras/android/build.sh.
No earlier camera build objects or .patched marker were reused. All 229 Ninja
steps completed; dependency archives were hash-verified. Production package.py
regenerated rear AF tuning. All six camera payloads match final vendor
readbacks, with Android inode owner/mode/SELinux labels/timestamps preserved.
Patchset SHA256: `248cfd79d7196105ce786f03bf40e2b8ff99695a6358435dae918c701c2e7c86`.

| Final vendor member | Fresh build = installed SHA256 |
|---|---|
| `/lib64/a9-camera/libcamera.so` | `1873f72d46f0ce1e6b95b2d2e2962505e0a629ee60a51db273ec12e57f432fff` |
| `/lib64/libcamera/ipa/ipa_soft_simple.so` | `6b9b32c182f8ec354ab1dbcbcf4a840f05bfcecd197fe0d08e776faabfb43103` |
| `/libexec/libcamera/soft_ipa_proxy` | `11a1017d824c4c0ebe4956325cfdb09c2b00ed1f2c45592d0fb736aecebaa515` |
| `/lib64/hw/camera.default.so` | `b81d1ad988dde67ecd54af2de32d2746b16936e17f0a7b7332d6fe1bb4a838d3` |
| `/share/libcamera/ipa/simple/s5k3l6.yaml` | `cbe42361f419ffe40e0853ba2afbcd98001d5fdfba377ec269ee3551a02adda2` |
| `/lib64/a9-camera/libcamera-base.so` | `cd51edff7cbb09cf9444e51a34c2d5dbeba10c80eb1b41396eef8ed1a3290028` |

Current battery module, logger, acceptance APKs/native probes/Vulkan shader
and drain clock were rebuilt; display firmware was restaged. Current vendor
init and battery were read back. Vendor preparation installed current rootsh
CIL, followed by an explicit fresh secilc compile. Policy/CIL readbacks and
metadata match; allow/deny queries pass, including FBE read access. No
permissive domain was added. SYSTEM is an independent sparse copy of integ36
with its exact parent hash verified. All parent delivery/runtime input hashes
were checked before copying. Runtime sources and system-delivery helpers
were refreshed from frozen main; all source/asset hashes and actual shipped
Sweep.prepare_assets() passed with inert transport. Encoder payload and 83
private dependencies were read back; unchanged native HVENC qualification
bundle was retained and verified.

ABL, vendor/SYSTEM e2fsck, HAL closure, init verification, module ABI,
camera stop/flush/AF/torch/lens-map, recording-stop, independent rows,
restart-status, acceptance selftest, BT/drain/lease/runtime asset tests,
FORMAT/return tests and complete dm-default-key/durable-FBE replays pass.
Copied launchers and registration hooks pass inert defaults, FORMAT refusal,
DRAIN override and independent child-failure replays. The integ36 atomic
virtual-clock FORMAT fixture was reused with ROOT adapted to integ37;
production sources are unchanged. See `test-b-try-format-fixture.json`.
The grouped unplugged replay twice exceeded its 30-second host-fixture
subprocess limit (actual rc=1). Both attempts and logs remain in
`host-checks-initial-failure.json` and `host-checks-retry-failure.json`.
An isolated tracing diagnostic, allowed a 120-second host limit, completed all
22 samples and assertions in 16.656 seconds. Final verification ran all five
original groups separately, with their original 30-second limit and unchanged
test assertions; all passed, including the root logger in 11.945 seconds.
No production or frozen-worktree sources changed. The reason for the grouped
timeouts is unestablished. Provenance: `unplugged-split-fixture.json`,
`unplugged-diagnostic.json`, `unplugged-diagnostic.log`, `test-unplugged.log`.
Commands and results: `host-checks.json`, `return-codes.json`, `*.log`.

## Defaults and launch

FORMAT=1, HOLD=7200, PIN=fresh-disposable-formatted-b, DRAIN=0,
HVENC Surface qualification=1, CPU_READ=1, variants=0, linear pre-step=0.
Encoder rows enabled; audio disabled. Adjacent SYSTEM uses the existing
recovery-RAM B-only compatibility/space/readback path. Unplugged drain stays
disabled; A9_SWEEP_DRAIN=1 opts in as documented in
`docs/mainline-unplugged-drain.md`.

Prepared command, **not executed**:

```sh
cd /home/user/A9-wt/integ37
nohup env A9_HOME=/home/user/A9-wt/integ37 \
  A9_DEVICE_JSON=/home/user/A9/local/device.json \
  A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ37-f1-20261026 \
  A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
  A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
  A9_SWEEP_DRAIN=0 A9_SWEEP_HVENC_QUALIFY=1 \
  /home/user/A9-build/mainline/integ-20261026-37/run-sweep.sh \
  > /home/user/A9-build/mainline/sweep-integ37-f1-20261026.out 2>&1 < /dev/null &
```

## Disk and continuity

The 15 GiB reserve was preserved throughout the build. No integ35 output
archive or deletion was needed. Free before record merge: 21872726016 bytes
(20.37 GiB). Integ36 delivery and native/camera evidence remain
intact. No sudo was used.

After the record commit and local main merge, merged clean inactive worktrees
are pruned, keeping integ36, integ37, agent cwd trees and dirty/unmerged/locked
trees. Final evidence: `worktree-prune.json`, `completion.json`,
`source-handoff.json`, `SHA256SUMS`. Checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/integ37.md`.
No phone jobs, attempts, locks or mounts were created.

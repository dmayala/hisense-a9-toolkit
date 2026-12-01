# INTEG33 host delivery

Frozen main: `cedeb3f548825afed80c197a21f3a2bfa9ddd8d0`. Includes camera video fix `05cfebc`,
lease/drain/BT fixes `a6ade3f`, `964cf31`, `6d47324`, `bc88c1b`,
`40eedc0`, `07da2bf`, and battery `e4120b5`.
Main was rechecked immediately before assembly and still matched this commit.
Fresh detached worktree: `/home/user/A9-wt/integ33`, clean at delivery.
Output: `/home/user/A9-build/mainline/integ-20261026-33`. Host evidence: `/home/user/A9-build/mainline/integ33-host`.

Build and host checks rc=0. Host-only: no adb, fastboot, EDL, USB or phone
access; no sweep launch or hardware qualification. Transport replays used inert
stubs; Android native/shell replays ran on the host.

| Image | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `52d2a2ab685cbe4bd2c12bee85ec0ad5f5950e9f8ac23d7b29e22e14deea7da3` |
| `vendor.img` | 847532032 | `f71c24a7083e9e53b9d3c6715bdd57f9e59fbb51680210a44634e67f6b04106c` |
| `system.img` | 3569860608 | `a0d2d58c2502020b24a3b9b08efaeb43c8e512ceae2a865d783ed0860e60bafb` |

## Fresh camera payload

A pristine local libcamera v0.7.2 checkout
(`191e202178f02430b5942397c70d215cdd2056fa`) received all current patches
through production cameras/android/build.sh, including the stream-worker drain
fix. No previous camera build outputs or .patched marker were reused.
All 229 Ninja steps completed, rebuilding HAL, core, base library, SoftISP IPA
and worker together. Unchanged static dependencies were retained after
verifying their pinned source archives.

Patchset SHA256: `248cfd79d7196105ce786f03bf40e2b8ff99695a6358435dae918c701c2e7c86`.
Production cameras/android/package.py regenerated rear tuning from the
stock colour table and current rear-af.yaml; the result contains `- Af:`.
All six files below were read from final vendor.img and matched the fresh
package byte for byte. Android owner/mode/SELinux labels/timestamps were preserved.

| Final vendor member | Fresh build = installed SHA256 |
|---|---|
| `/lib64/a9-camera/libcamera.so` | `344fc1d689b6333094b0ca5f17b7b09e049c0b07159fa9aa1fa90f069b55f2d1` |
| `/lib64/libcamera/ipa/ipa_soft_simple.so` | `6b9b32c182f8ec354ab1dbcbcf4a840f05bfcecd197fe0d08e776faabfb43103` |
| `/libexec/libcamera/soft_ipa_proxy` | `11a1017d824c4c0ebe4956325cfdb09c2b00ed1f2c45592d0fb736aecebaa515` |
| `/lib64/hw/camera.default.so` | `b81d1ad988dde67ecd54af2de32d2746b16936e17f0a7b7332d6fe1bb4a838d3` |
| `/share/libcamera/ipa/simple/s5k3l6.yaml` | `cbe42361f419ffe40e0853ba2afbcd98001d5fdfba377ec269ee3551a02adda2` |
| `/lib64/a9-camera/libcamera-base.so` | `cd51edff7cbb09cf9444e51a34c2d5dbeba10c80eb1b41396eef8ed1a3290028` |

The production HAL stop/flush QEMU regression passed with active and queued
post-processing, descriptor retention, buffer return, cancellation, stream reuse
and close. AF/torch and production IPA configure/lens-map/VFLIP replays passed.
Evidence: camera-preparation.json, camera-build.log,
camera-android/hal-build.log, camera-package.log, camera-readback.json
and camera-stream-stop.log. Optical focus, visible torch and actual camera
video stability remain hardware qualifications.

## Kernel, policy, runtime and checks

Kernel/DT/config/export inputs and battery sources match integ32. The 79
original kernel input pins, prepared artifacts, embedded configuration,
export hashes and encoder payload/dependency pins were reverified. Boot,
Image, DT, config/exports and SYSTEM were copied from integ32. Every one of
the 103 final vendor modules is byte-identical to integ32; the battery module
retains the e4120b5 implementation. No kernel/module rebuild was necessary.
module-reuse.json records all installed hashes. The fresh installed-image
ABI audit checked 6,362 imports with zero CRC/vermagic failures.

The production vendor preparation path rebuilt the runtime image inputs.
Its unchanged-policy shortcut was followed by an explicit fresh secilc
compile using current source rules and bundled platform inputs. Current CIL
and compiled policy were installed and read back from final vendor.img,
preserving inode metadata. Ten allow/deny queries against the actual compiled
policy passed; no permissive domain was introduced. Evidence:
vendor-policy/compile-command.json, vendor-policy/result.json,
compiled-policy.log.

Runtime sources were freshly restaged from frozen main, including the changed
lease, root path discovery, drain helpers and BT acceptance code. Acceptance
APKs/native probes/Vulkan shader/drain clock were rebuilt; display firmware
was restaged. Manifest asset/source pins, actual shipped Sweep.prepare_assets()
with inert transport, SYSTEM delivery tools and the retained HVENC qualification
bundle were verified. Unchanged qualification/native compilation evidence is
retained in integ32; it was not relabelled as a new build.

Host checks also passed ABL, vendor/SYSTEM e2fsck, HAL dependency closure,
init verification, installed encoder and 83 dependency readbacks, acceptance
selftest including BT evidence, attached/unplugged drain, Android-shell lease
renewal/deadman bounds, runtime asset staging, and camera payload regressions.
The actual copied launcher/registration hooks passed inert default propagation,
FORMAT validation and independent child-failure replay. DRAIN=1 supplied in
the environment reaches the copied owner. Commands/results are recorded in
host-checks.json; no hardware pass is claimed. The existing initial framework
Binder/phone ANR remains unresolved.

## Unattended defaults and user launch

run-sweep.sh defaults: FORMAT=1, HOLD=7200,
PIN=fresh-disposable-formatted-b, DRAIN=0, HVENC Surface qualification=1,
CPU_READ=1, variants=0 and linear pre-step=0. Encoder rows remain enabled.
Audio is disabled. SYSTEM is bound to the adjacent delivered system.img
and uses the existing recovery-RAM B-only compatibility/space/readback path.

Unplugged drain requires a human, so it is disabled for this unattended run.
It remains available with A9_SWEEP_DRAIN=1 (default mode unplugged);
a human must handle the unplug/reconnect stage described in
docs/mainline-unplugged-drain.md.

Prepared launch command, **not executed**:

```sh
cd /home/user/A9-wt/integ33
nohup env A9_HOME="$PWD" \
  A9_DEVICE_JSON=/home/user/A9/local/device.json \
  A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ33-f1-20261026 \
  A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
  A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
  A9_SWEEP_DRAIN=0 A9_SWEEP_HVENC_QUALIFY=1 \
  /home/user/A9-build/mainline/integ-20261026-33/run-sweep.sh \
  > /home/user/A9-build/mainline/sweep-integ33-f1-20261026.out 2>&1 < /dev/null &
```

## Space and continuity

Only integ31's image and host directories were archived and removed locally.
Sparse zstd tar preserves case-sensitive names on NFS; streaming SHA256,
remote archive SHA256 and tar source-byte/metadata comparisons passed before
each local deletion. Integ32, sweeps and other worktrees were retained.
Receipt: `$A9_DATA/mainline-archive/integ33-space-20261026/receipt.json`.
Free space at record creation: 17569849344 bytes (16.36 GiB), above
the 15 GiB floor.

Delivery receipts beside images: integrated-build.json, host-checks.json,
source-handoff.json, SHA256SUMS.
Own checkpoint: /home/user/A9/local/agent-continuity/checkpoints/integ33.md.
No owned build jobs, phone attempts, locks, mounts or cleanup remain at delivery.

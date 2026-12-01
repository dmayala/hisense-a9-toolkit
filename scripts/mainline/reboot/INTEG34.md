# INTEG34 host delivery

Frozen main: `126939579465509fb42e8cfd14b26c6475bd7521`. Main was rechecked immediately before
native kernel building and again immediately before image assembly; both reads
matched this exact commit. Includes `1269395` (early console quieting), the
integ33 harness return/diagnostic fixes, and all integ33 camera/lease/drain/BT
and battery fixes. Frozen clean detached worktree: `/home/user/A9-wt/integ34`.
Output: `/home/user/A9-build/mainline/integ-20261026-34`. Host evidence: `/home/user/A9-build/mainline/integ34-host`.
Template and delivery defaults: `scripts/mainline/reboot/INTEG33.md`.

All final build and host-check return codes are zero. Every image was checked
for existence, nonzero size and exact SHA256 before delivery. HOST-ONLY:
no adb, fastboot, EDL, USB or phone access, no git push, no sweep launch.
Transport replays use inert stubs; native Android/shell replays run on the host.
No hardware qualification is claimed.

| Image | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `a8500c72ce89f86227247efd4d01df24fc1b36ebad04906eb88c472d42dba8fb` |
| `vendor.img` | 847532032 | `d8121f7669e7e4eff2d37d1dd50ee44f24733bebf1c7be995964854684d380e3` |
| `system.img` | 3569860608 | `a0d2d58c2502020b24a3b9b08efaeb43c8e512ceae2a865d783ed0860e60bafb` |

## Fresh camera payload

Pristine local libcamera v0.7.2 checkout
`191e202178f02430b5942397c70d215cdd2056fa` received all frozen-main patches
through production `cameras/android/build.sh`. No earlier camera build outputs
or .patched marker were reused. All 229 Ninja steps completed, rebuilding HAL,
core, base library, SoftISP IPA and worker together. Unchanged static dependency
archives were checked against their pinned hashes before reuse.

Patchset SHA256: `248cfd79d7196105ce786f03bf40e2b8ff99695a6358435dae918c701c2e7c86`.
Production `cameras/android/package.py` regenerated the rear AF tuning.
All six payloads were read back from final vendor.img and matched the new
package byte for byte; Android inode owner/mode/SELinux labels/times were retained.

| Final vendor member | Fresh build = installed SHA256 |
|---|---|
| `/lib64/a9-camera/libcamera.so` | `3738cb851a73cb0ecffedc9fc63556b8fc71ab80a8a18c4a543b13a4844af1d5` |
| `/lib64/libcamera/ipa/ipa_soft_simple.so` | `6b9b32c182f8ec354ab1dbcbcf4a840f05bfcecd197fe0d08e776faabfb43103` |
| `/libexec/libcamera/soft_ipa_proxy` | `11a1017d824c4c0ebe4956325cfdb09c2b00ed1f2c45592d0fb736aecebaa515` |
| `/lib64/hw/camera.default.so` | `b81d1ad988dde67ecd54af2de32d2746b16936e17f0a7b7332d6fe1bb4a838d3` |
| `/share/libcamera/ipa/simple/s5k3l6.yaml` | `cbe42361f419ffe40e0853ba2afbcd98001d5fdfba377ec269ee3551a02adda2` |
| `/lib64/a9-camera/libcamera-base.so` | `cd51edff7cbb09cf9444e51a34c2d5dbeba10c80eb1b41396eef8ed1a3290028` |

HAL stop/flush, descriptor retention, buffer return, cancellation and stream
reuse/close QEMU regression passed. AF/torch and production IPA lens-map/VFLIP
replays passed. Evidence: camera-preparation.json, camera-build.log,
camera-android/hal-build.log, camera-package.log, camera-readback.json and
camera-stream-stop.log. Optical focus, visible torch and camera stability
remain hardware qualifications.

## Kernel, policy, runtime and checks

The kernel was rebuilt using current production `reboot/build14-kernel.py`
with private outputs and restored immutable native baseline objects. Printk,
SysRq, embedded config and the existing SCM/QSEE/deadline/UFS/cgroup/regulator/
SMMU additions were recompiled; native genksyms, modpost, linker, kallsyms,
objcopy and Image generation all completed with rc=0. No old Image or boot.img
was delivered. Full kernel/Module.symvers export tables match integ33 exactly.

`CONFIG_CONSOLE_LOGLEVEL_DEFAULT=1` is present in the target/generated/embedded
config. Both the new printk object and final linked ELF contain console_printk
initializer `[1, 4, 1, 1]` (console-initializer.json). Boot was repacked with the
new kernel using production boot packaging, and its command line now contains
`loglevel=1`. Current init.a9ml-debug.rc was installed and read back; its denied
late `/proc/sys/kernel/printk` write is removed. Both vendor kernel digest files
match the new Image.gz. Boot-embedded kernel and DT match delivered files.

The battery module was freshly rebuilt against the new config and exact
exports; its production check covered 51 imports. Installed-image ABI audit
checked all 103 modules and 6362 imports with zero CRC/vermagic
failures. The other 102 installed modules are byte-identical to integ33.
SYSTEM is copied from integ33 after exact image hash verification.

The production vendor preparation path refreshed kernel digest/runtime inputs.
An explicit fresh secilc compile followed the unchanged-policy shortcut.
Current CIL and compiled policy were installed and read back, retaining inode
metadata. Ten allow/deny queries against the actual compiled policy passed;
no permissive domain was introduced. Evidence: vendor-policy/compile-command.json,
vendor-policy/result.json, compiled-policy.log.

Runtime sources were restaged from frozen main, including current b-try return
handling and acceptance diagnostics. Acceptance APKs/native probes/Vulkan shader/
drain clock were rebuilt and display firmware restaged. Source/asset hashes,
actual shipped Sweep.prepare_assets() with inert transport, SYSTEM delivery
helpers, encoder payload and 83 private dependencies were verified.
The HVENC native qualification bundle was retained from integ33; the extract.py
comment-only source update was checked for identical Python AST and pinned
in the copied manifest. No new qualification native build is claimed.

Host checks passed ABL, vendor/SYSTEM e2fsck, HAL dependency closure, init
verification, installed module ABI, camera regressions, acceptance selftest,
BT/drain/lease/runtime asset tests, and changed harness FORMAT/return/diagnostic
regressions. The actual copied launcher/registration hooks passed inert default
propagation, FORMAT validation, DRAIN environment override and independent
child-failure replay. Commands and return codes are in host-checks.json and
return-codes.json. Actual phone/framework ANR recovery remains unqualified.

## Unattended defaults and user launch

run-sweep.sh defaults: FORMAT=1, HOLD=7200,
PIN=fresh-disposable-formatted-b, DRAIN=0, HVENC Surface qualification=1,
CPU_READ=1, variants=0 and linear pre-step=0. Encoder rows remain enabled.
Audio is disabled. SYSTEM is bound to adjacent delivered system.img and uses
the existing recovery-RAM B-only compatibility/space/readback path.

Unplugged drain requires a human and is disabled for this unattended run.
It remains available with A9_SWEEP_DRAIN=1 (default mode unplugged); see
`docs/mainline-unplugged-drain.md` for the unplug/reconnect stage.

Prepared launch command, **not executed**:

```sh
cd /home/user/A9-wt/integ34
nohup env A9_HOME="$PWD" \
  A9_DEVICE_JSON=/home/user/A9/local/device.json \
  A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ34-f1-20261026 \
  A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
  A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
  A9_SWEEP_DRAIN=0 A9_SWEEP_HVENC_QUALIFY=1 \
  /home/user/A9-build/mainline/integ-20261026-34/run-sweep.sh \
  > /home/user/A9-build/mainline/sweep-integ34-f1-20261026.out 2>&1 < /dev/null &
```

## Space and continuity

Superseded integ32 images were archived as sparse zstd tar and removed locally
only after stream SHA256, remote SHA256 and tar source-byte/metadata comparison
passed. Retained integ32 host evidence and integ33 images/worktree were preserved.
Receipt: `$A9_DATA/mainline-archive/integ34-space-20261026/receipt.json`.
The archived FIX11 native cache was restored for this kernel build. Its initial
copy returned 1 because NFS ACL metadata cannot be preserved locally; retry
with byte/timestamp copying returned 0 (cache-restore.json). Assembly also stopped once with rc=1 at the 15 GiB free-space assertion after
successful vendor preparation. Expendable private linker intermediates were
removed; verified image inputs were retained and assembly resumed with rc=0.
Evidence: assembly-space-stop.log and assembly-space-recovery.json. Every final
build/check rc was rechecked; neither earlier nonzero result is presented as a pass.

Free space before record merge: 16414494720 bytes (15.29 GiB), above 15 GiB.
Requested pruning of merged clean worktrees runs after this record is merged,
keeping integ33 and integ34; results are logged in `integ34-host/worktree-prune.json`.
Dirty/unmerged worktrees are retained. Delivery receipts: integrated-build.json,
host-checks.json, source-handoff.json, SHA256SUMS and integ34-host/completion.json.
Checkpoint: `/home/user/A9/local/agent-continuity/checkpoints/integ34.md`.
No phone jobs, attempts, locks or mounts were created.

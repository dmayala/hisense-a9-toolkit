# INTEG35 host delivery

**2026-10-26 device result: failed before boot_completed; returned to fastboot.**
The fscrypt rebuild dropped Android dm-default-key bio bypass hooks. See
[the host-tested repair and evidence](INTEG35-BOOT-REGRESSION.md). The original
images below are unchanged and are not the repaired delivery.

Frozen main: `3389c5c76406735c82d90264a05ac7d8d42e0ae3` (`3389c5c`, Merge host-only hold lease root-channel fix).
Main was rechecked immediately before native kernel compilation and clean camera
building at `51183905e78fb60029244a69c0e495ec82af389a`. It advanced before
image assembly, so the checkout was updated to the commit above, native inputs
were revalidated through production --reuse-completed, and main was rechecked
again immediately before final image assembly. The four-file hold-lease diff
does not change kernel, camera, battery or acceptance-asset build inputs.
Includes `ba45b99` (durable wrapped/native FBE evidence) and `40c74ed`
(restore A repair after failed return) and `513f026` (bounded root requests and
retained hold-lease failure diagnostics). Frozen clean detached worktree:
`/home/user/A9-wt/integ35`. Output: `/home/user/A9-build/mainline/integ-20261026-35`. Host evidence: `/home/user/A9-build/mainline/integ35-host`.
Procedure and defaults: `scripts/mainline/reboot/INTEG34.md`.

All 96 final build/check return-code files are zero. Every delivered
image was checked for existence, nonzero size and exact SHA256. HOST-ONLY:
no adb, fastboot, EDL, USB or phone access, no git push and no sweep launch.
Transport replays use inert stubs; Android-shell/native replays run on the host.
Hardware qualification remains unclaimed.

| Image | Bytes | SHA256 |
|---|---:|---|
| `recovery_dtbo.img` | 391 | `cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0` |
| `boot.img` | 14008320 | `67a10736fec15b28bef097f4e7b64c04b67ab19825697a9d9364ab66e2abca56` |
| `system.img` | 3569860608 | `a0d2d58c2502020b24a3b9b08efaeb43c8e512ceae2a865d783ed0860e60bafb` |
| `vendor.img` | 847532032 | `9ea9344a2e171c3356c73eba72fd94b782698f7b49b7b1554c070ff937c95a42` |

## Rebuilt kernel and durable FBE evidence

Current production `reboot/build14-kernel.py` rebuilt both `fs/crypto/keyring.o`
and `fs/crypto/inline_crypt.o` with patches 0062 and 0066, plus the established
SCM/QSEE/deadline/UFS/cgroup/regulator/SMMU/printk/SysRq/config additions.
Native genksyms, modpost, linking, kallsyms, objcopy and Image generation passed.
The new kernel record pins the exact 0066 patch SHA256. Both read-only parameter
names are present in their new objects and the actual linked Image. Public
kernel and complete Module.symvers export tables match integ34 exactly.
The actual native link origin remains `5118390`; its validated_source_commit is
the final frozen `3389c5c`. Native build evidence was retained without relabeling
its compilation origin. Evidence: kernel-current/integ14-kernel.json and
kernel-current-validation.log.

Production boot packaging rebuilt boot.img using this fresh kernel and logger.
The embedded kernel and DT match the delivered files. Target, generated and
embedded config retain `CONFIG_CONSOLE_LOGLEVEL_DEFAULT=1`; object and linked
ELF console_printk initializer is `[1, 4, 1, 1]`; boot retains `loglevel=1`.
Both vendor kernel digest files match the new Image.gz. Current vendor init
was installed/read back. The battery module was freshly rebuilt and read back.
Installed-image ABI audit covered 103 modules and
6362 imports with no CRC/vermagic failures;
the other 102 modules are byte-identical to integ34.

Vendor preparation installed current rootsh CIL, including the two exact
fscrypt parameter labels and read-only permissions. An explicit fresh secilc
compile followed production preparation. CIL and compiled policy were read
back with inode metadata preserved. Existing allow/deny queries and two
additional compiled-policy FBE read queries passed; shell remains denied.
No permissive domain was introduced. Evidence: vendor-policy/result.json,
vendor-policy/compile-command.json and compiled-policy-fbe.log.

`reboot/fbe-state.sh` is frozen in runtime, matches source and is included in
the fresh acceptance asset manifest. Updated acceptance and FBE hook consumers
are shipped. The focused production FBE regression passed complete changed
kernel-function replays, five actual Android-shell/acceptance-row cases and
private-output filtering. This proves the host paths, not successful FBE on a
phone. Evidence: fbe-state-replay/result.json and test-fbe-state.log.

## Camera, runtime and host checks

Pristine libcamera v0.7.2 checkout `191e202178f02430b5942397c70d215cdd2056fa`
received all frozen-main patches through production `cameras/android/build.sh`.
No earlier camera object outputs or .patched marker were reused. All 229 Ninja
steps completed; dependency archives were checked against pinned hashes.
Production package.py regenerated rear AF tuning. All six payloads were read
back from final vendor.img and matched the fresh package byte for byte with
Android owner/mode/SELinux labels/times retained.
Patchset SHA256: `248cfd79d7196105ce786f03bf40e2b8ff99695a6358435dae918c701c2e7c86`.

| Final vendor member | Fresh build = installed SHA256 |
|---|---|
| `/lib64/a9-camera/libcamera.so` | `b6678f670418ad1f9378a8386029bd9999b2e4d6c85fd895b8358e3790004bfb` |
| `/lib64/libcamera/ipa/ipa_soft_simple.so` | `6b9b32c182f8ec354ab1dbcbcf4a840f05bfcecd197fe0d08e776faabfb43103` |
| `/libexec/libcamera/soft_ipa_proxy` | `11a1017d824c4c0ebe4956325cfdb09c2b00ed1f2c45592d0fb736aecebaa515` |
| `/lib64/hw/camera.default.so` | `b81d1ad988dde67ecd54af2de32d2746b16936e17f0a7b7332d6fe1bb4a838d3` |
| `/share/libcamera/ipa/simple/s5k3l6.yaml` | `cbe42361f419ffe40e0853ba2afbcd98001d5fdfba377ec269ee3551a02adda2` |
| `/lib64/a9-camera/libcamera-base.so` | `cd51edff7cbb09cf9444e51a34c2d5dbeba10c80eb1b41396eef8ed1a3290028` |

SYSTEM is an independent sparse copy of integ34 after exact hash verification.
Acceptance APKs/native probes/Vulkan shader/drain clock were rebuilt, display
firmware restaged and runtime sources refreshed from frozen main, including
the latest b-try return repair. Source/asset hashes, actual shipped
Sweep.prepare_assets() with inert transport, SYSTEM delivery helpers, encoder
payload and 83 private dependencies were verified. The unchanged native HVENC
qualification bundle is retained from integ34 with its manifest verified.

ABL, vendor/SYSTEM e2fsck, HAL dependency closure, init verification, installed
module ABI, camera stop/flush/AF/torch/lens-map regressions, acceptance selftest,
BT/drain/lease/runtime asset checks and current harness FORMAT/return tests
passed. Copied launchers/registration hooks passed inert default propagation,
FORMAT refusal, DRAIN override and independent child-failure replays. Commands
and return codes are recorded in host-checks.json and return-codes.json.
Optical focus, visible torch, camera stability, actual FBE evidence and actual
phone/framework return recovery still require hardware qualification.

## Unattended defaults and user launch

run-sweep.sh defaults: FORMAT=1, HOLD=7200,
PIN=fresh-disposable-formatted-b, DRAIN=0, HVENC Surface qualification=1,
CPU_READ=1, variants=0 and linear pre-step=0. Encoder rows remain enabled.
Audio is disabled. Adjacent system.img uses the existing recovery-RAM B-only
compatibility/space/readback path. Unplugged drain requires a human and stays
disabled; A9_SWEEP_DRAIN=1 opts in using docs/mainline-unplugged-drain.md.

Prepared launch command, **not executed**:

```sh
cd /home/user/A9-wt/integ35
nohup env A9_HOME="$PWD" \
  A9_DEVICE_JSON=/home/user/A9/local/device.json \
  A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ35-f1-20261026 \
  A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
  A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
  A9_SWEEP_DRAIN=0 A9_SWEEP_HVENC_QUALIFY=1 \
  /home/user/A9-build/mainline/integ-20261026-35/run-sweep.sh \
  > /home/user/A9-build/mainline/sweep-integ35-f1-20261026.out 2>&1 < /dev/null &
```

## Space and continuity

Superseded integ33 images were archived as sparse zstd tar and removed locally
only after stream SHA256, remote SHA256 and tar source-byte/metadata comparison
passed. Integ33 host evidence and integ34 images/evidence were retained.
Receipt: `$A9_DATA/mainline-archive/integ35-space-20261026/receipt.json`.
After native linking, every regular file in the restored FIX11 native baseline
was verified against its existing archive and local bytes released. Its exact
absolute path now points to that verified archive, preserving native source
and object symlink inputs. Evidence: cache-release.json. Expendable private
linker intermediates were removed; linked ELF, Image and compilation evidence
remain. Evidence: native-temporary-cleanup.json.
Initial assembly returned 1 when main advanced; no images had been created.
The stop is preserved in assembly-main-moved.json/log, the checkout was updated
and native inputs revalidated before the successful assembly retry. Every
final return code was rechecked; the earlier stop is not reported as a pass.

Free space before record merge: 16827662336 bytes (15.67 GiB).
After merging this record, merged clean inactive worktrees are pruned, keeping
integ34+integ35 and all active, dirty or unmerged worktrees. Agent cwd holders
under ~/.codex/worktrees are preserved. Details: worktree-prune.json.
Delivery receipts: integrated-build.json, host-checks.json, source-handoff.json,
SHA256SUMS and integ35-host/completion.json. Checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/integ35.md`.
No phone jobs, attempts, locks or mounts were created.

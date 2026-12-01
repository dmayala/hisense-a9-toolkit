# INTEG36 host delivery

Post-run host investigation and client shutdown/restart diagnostic repair:
[VIDEO-INTEG36.md](../cameras/VIDEO-INTEG36.md). This delivery's images and hashes
below are historical; they do not include that later acceptance-client change.

Frozen main: `b1756a9739a70ba78f825a53c54ec2656256ea8b` (`b1756a9`, Merge INTEG35 fscrypt dm-default-key compatibility repair).
Main was rechecked immediately before native kernel compilation, clean camera
building and final image assembly; each read matched this commit. Includes
`b1756a9` and `16046a9` (fscrypt dm-default-key bypass repair).
Fresh clean detached worktree: `/home/user/A9-wt/integ36`.
Output: `/home/user/A9-build/mainline/integ-20261026-36`.
Host evidence/drivers: `/home/user/A9-build/mainline/integ36-host`.
Template: [INTEG35.md](INTEG35.md).
Regression: [INTEG35-BOOT-REGRESSION.md](INTEG35-BOOT-REGRESSION.md).

All 100 final build/check `.rc` files are zero. Every delivered image
exists, has nonzero size and matches SHA256. Two intentional production reuse
refusals have actual rc=1, expected rc=1, recorded in `reuse-check.json`.
Neither is reported as a successful reuse. HOST-ONLY: no adb, fastboot, EDL,
USB/phone access, git push or sweep launch. Transport replays use inert stubs;
Android-shell/native replays run on the host. Physical boot and hardware
qualification, including actual FBE/storage/ICE, remain unclaimed.

| Image | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `3ed72bcbbdeec5b1d1120616015b8984ca3fa1d4b46098354d6f68bf26489755` |
| `recovery_dtbo.img` | 391 | `cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0` |
| `system.img` | 3569860608 | `a0d2d58c2502020b24a3b9b08efaeb43c8e512ceae2a865d783ed0860e60bafb` |
| `vendor.img` | 847532032 | `a6fc9ddb6783a24f7fdb97a3c367dc6da393ef00afa48314a5ecbed3f07ad0fc` |

## Independently rebuilt fixed kernel

Production `reboot/build14-kernel.py` rebuilt the kernel from frozen main using
integ35's unchanged config/export tables and immutable FIX11 native baseline.
Both fscrypt objects were freshly compiled with 0062, **0067** (restore bypass),
then 0066 (durable evidence). Native genksyms, modpost, linking, kallsyms,
objcopy and Image generation passed. Compilation origin and validated source
commit are both `b1756a9739a70ba78f825a53c54ec2656256ea8b`.
Exact 0067 SHA256: `fae6501d031e3388460a161daee18972d41b8b42e571e86d997250acd2f13635`.

New `Image.gz`: **12649137 bytes**, SHA256
`f2a58573725ee1049f8c79fec5ba2258362a2dcb890b2cd7efb563c9a1025093`. Compared with agent's fixed kernel:
`/home/user/A9-build/mainline/integ35-boot-fix/kernel/Image.gz`.
The uncompressed Image differs only in its 20-byte GNU build-id descriptor at
byte offset 26,575,872 (0x1958400); every code/data byte and symbol address is
identical. Private native build paths appear in differing non-allocated DWARF
sections and explain the independent link ID. All private compiled source
hashes, kernel.config, Module.symvers, vmlinux.symvers and System.map match.
Initial strict Image comparison stopped with rc=1; the complete raw Image and
allocated ELF section comparison explains that stop, and final comparison rc=0.
New build ID: `55efb789a0ef7589c78c6f2aceab25a8787d79e6`;
agent build ID: `731c50de2de1c688a7acadaba9fa577957e21019`.
Normalized Image SHA256: `38653d4742f6b4cef57dcf9ae7c6d471d2ff064b8340cc4a4b59ce1ee54e915d`.
This delivery uses the independently rebuilt integ36 Image.
Evidence: `kernel-comparison.json`, `kernel-build.log`, `kernel/integ14-kernel.json`.

Current production `--reuse-completed` rejects original integ35 native output
(`integ35-host/kernel`) and its delivered validation record (`kernel-current`),
because native inputs now require 0067. Each returns 1 before creating output.
It accepts the new integ36 kernel (rc=0) and pins the exact 0067 digest in
`kernel-current/integ14-kernel.json`. Evidence: `reuse-check.json`, `reuse-*.log`.
Complete production fscrypt bio helpers replay against retained default_key_map:
inline/software encrypted contents bypass the metadata key, mixed bypass
requirements do not merge, and metadata still gets its key. Durable-evidence
regression passes changed kernel functions, immutable parameters, private
output filtering and five Android-shell/acceptance-row cases.
Evidence: `dm-default-key-replay/result.json`, `test-fbe-dm-default-key.log`,
`fbe-state-replay/result.json`, `test-fbe-state.log`.

Boot.img was freshly packaged with the rebuilt kernel and logger; embedded
kernel and DT exactly match delivered files. Target/generated/embedded configs
retain CONFIG_CONSOLE_LOGLEVEL_DEFAULT=1; printk object and final ELF contain
initializer [1,4,1,1]; boot retains loglevel=1. Both installed vendor kernel
digests match the new Image.gz. Current init and fresh battery were read back.
Installed ABI audit: **103 modules / 6362 imports**, zero CRC/vermagic failures.
The other 102 modules match integ35 byte for byte.

## Camera, policy, runtime and checks

Pristine libcamera v0.7.2 `191e202178f02430b5942397c70d215cdd2056fa` received frozen-main
patches through production cameras/android/build.sh. No earlier camera object
outputs or .patched marker were reused. All 229 Ninja steps completed;
dependency archives were hash-verified. Production package.py regenerated rear
AF tuning. All six payloads match final vendor readbacks, with Android inode
owner/mode/SELinux labels/times preserved. Patchset SHA256:
`248cfd79d7196105ce786f03bf40e2b8ff99695a6358435dae918c701c2e7c86`.

| Final vendor member | Fresh build = installed SHA256 |
|---|---|
| `/lib64/a9-camera/libcamera.so` | `ebc1a085f39a0ee587730c820815b38c21e24be41b4c514870f8345c08d9a1a2` |
| `/lib64/libcamera/ipa/ipa_soft_simple.so` | `6b9b32c182f8ec354ab1dbcbcf4a840f05bfcecd197fe0d08e776faabfb43103` |
| `/libexec/libcamera/soft_ipa_proxy` | `11a1017d824c4c0ebe4956325cfdb09c2b00ed1f2c45592d0fb736aecebaa515` |
| `/lib64/hw/camera.default.so` | `b81d1ad988dde67ecd54af2de32d2746b16936e17f0a7b7332d6fe1bb4a838d3` |
| `/share/libcamera/ipa/simple/s5k3l6.yaml` | `cbe42361f419ffe40e0853ba2afbcd98001d5fdfba377ec269ee3551a02adda2` |
| `/lib64/a9-camera/libcamera-base.so` | `cd51edff7cbb09cf9444e51a34c2d5dbeba10c80eb1b41396eef8ed1a3290028` |

Vendor preparation installed current rootsh CIL, including read-only FBE
parameter labels. An explicit fresh secilc compile followed production
preparation. CIL/policy readbacks and metadata match; allow/deny queries pass,
including rootsh FBE reads and denied shell reads. No permissive domain added.
SYSTEM is an independent sparse copy of integ35 after exact hash verification.
Acceptance APKs/native probes/Vulkan shader/drain clock were rebuilt, display
firmware restaged and runtime refreshed from frozen main. Source/asset hashes
and actual shipped Sweep.prepare_assets() passed using inert transport.
SYSTEM helpers, encoder payload and 83 private dependencies were verified;
unchanged native HVENC qualification bundle was retained and checked.
ABL, vendor/SYSTEM e2fsck, HAL closure, init verification, module ABI, camera
stop/flush/AF/torch/lens-map, acceptance selftest, BT/drain/lease/runtime asset
and current FORMAT/return tests pass. Copied launcher/registration hooks pass
inert defaults, FORMAT refusal, DRAIN override and independent child-failure
replays. The original FORMAT fixture failed two cases when its fake helper
read an empty virtual clock during concurrent truncate/write. An isolated
fixture copy pins ROOT to the frozen worktree and uses atomic clock replacement;
production sources are unchanged. Full suite rerun passes with that fixture.
Original rc=1/log and exact fixture hashes: test-b-try-format-fixture.json and
test-b-try-format-original-failure.log. Final commands/results: `host-checks.json`,
`return-codes.json`.

## Defaults and launch

FORMAT=1, HOLD=7200, PIN=fresh-disposable-formatted-b, DRAIN=0,
HVENC Surface qualification=1, CPU_READ=1, variants=0, linear pre-step=0.
Encoder rows enabled; audio disabled. Adjacent SYSTEM uses the existing
recovery-RAM B-only compatibility/space/readback path. Unplugged drain requires
a human and stays disabled; A9_SWEEP_DRAIN=1 opts in as documented in
`docs/mainline-unplugged-drain.md`.

Prepared command, **not executed**:

```sh
cd /home/user/A9-wt/integ36
nohup env A9_HOME=/home/user/A9-wt/integ36 \
  A9_DEVICE_JSON=/home/user/A9/local/device.json \
  A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ36-f1-20261026 \
  A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
  A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
  A9_SWEEP_DRAIN=0 A9_SWEEP_HVENC_QUALIFY=1 \
  /home/user/A9-build/mainline/integ-20261026-36/run-sweep.sh \
  > /home/user/A9-build/mainline/sweep-integ36-f1-20261026.out 2>&1 < /dev/null &
```

## Space and continuity

Superseded integ34 images were archived as sparse zstd tar. Stream SHA256,
stored SHA256 and tar source-byte/metadata comparison passed before local
removal. Integ34 host evidence and integ35 delivery/evidence were retained.
Receipt: `$A9_DATA/mainline-archive/integ36-space-20261026/receipt.json`.
Assembly initially stopped with rc=1 at the unchanged 15 GiB reserve after
successful vendor preparation; preserved in assembly-space-stop.json/log.
Selected large files from our native/camera build evidence were copied to
archive storage and byte-verified before releasing local bytes. Their original
absolute paths remain as individual archive symlinks; small files and immutable
input links remain local. A metadata-preserving directory copy failed on NFS
ACLs, then the directory retry refused case-folded header names. Neither attempt
released local inputs; partial directory copies are unused. The successful
file archive uses unique lowercase path digests and verifies every selected
file. Camera packaging initially refused chmod on an archived overlay output;
those writable overlay outputs were restored locally and production packaging
rerun successfully. See assembly-camera-archive-stop.json/log,
native-evidence-copy-stop.json, native-evidence-directory-stop.json
and native-evidence-archive.json. Final native-evidence-final-verification.json
confirms all 269 selected local/archive hashes match the original verified
bytes after packaging. The first continued assembly also stopped
on omitted manifest lists in the host continuation driver; those original
lists were restored (assembly-resume-manifest-stop.json/log). Assembly
completed with final rc=0.
Only expendable linker intermediates were removed without archiving, after
their linked outputs were validated; linked ELFs, sources, Image and logs remain.
Immutable native baseline and agent repair were not changed.
Free before record merge: 26272227328 bytes (24.47 GiB).

After record commit+merge, clean merged inactive worktrees are pruned, keeping
integ35+integ36, agent cwd trees, and dirty/unmerged/locked trees. Results:
`worktree-prune.json`. Final checks/hashes: `completion.json`,
`source-handoff.json`, `SHA256SUMS`. Checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/integ36.md`.
No phone jobs, attempts, locks or mounts were created.

# INTEG32 host delivery

Frozen main: `e4120b58703458a2d8519c745292cfa936975eb0` (includes `540b309`, `f1ea2fa`,
`d736346`, `5dedd54`, `0fa1101`, `de6a168` and `e4120b5`). Fresh detached worktree:
`/home/user/A9-wt/integ32`, clean at delivery.
Output: `/home/user/A9-build/mainline/integ-20261025-32`. Host evidence: `/home/user/A9-build/mainline/integ32-host`.

Build and host checks rc=0. Host-only: no adb, fastboot, EDL, USB or phone
access, no hardware qualification and no sweep launch. Transport tests used
inert stubs; Android native replays ran under host QEMU.

| Image | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `52d2a2ab685cbe4bd2c12bee85ec0ad5f5950e9f8ac23d7b29e22e14deea7da3` |
| `vendor.img` | 847532032 | `33989cfb9c857cb8cf69776416071839f190adcdba02fff25b5acf0224e99bd0` |
| `system.img` | 3569860608 | `a0d2d58c2502020b24a3b9b08efaeb43c8e512ceae2a865d783ed0860e60bafb` |

## Fresh camera build and installed readback

The old cached `.patched` build was not reused or relabelled. A pristine local
libcamera v0.7.2 checkout (`191e202178f02430b5942397c70d215cdd2056fa`) received
the current source patches through the production `cameras/android/build.sh`.
Patchset SHA256: `dcf3258605fa1e5f134890aa9c7cb2a2e457ecd2d3c281c23b04f6dc7c5c7979`.
The new Ninja build completed all 229 steps and rebuilt the Android HAL,
libcamera core and base library, SoftISP IPA and worker together. Unchanged
libyaml/JPEG/EXIF static dependencies were retained; their pinned dependency
archives were hash-verified. No compiled camera outputs or old marker were copied.

Production `cameras/android/package.py` regenerated the rear tuning from the
stock colour table and current `cameras/rear-af.yaml`; it contains `- Af:`.
The production incremental payload includes HAL/core/IPA/worker/tuning; this
assembly also installs the freshly built `libcamera-base.so`. All six files
were read back from final `vendor.img`, with exact build hashes and existing
Android inode metadata verified.

| Final vendor file | Fresh build = installed SHA256 |
|---|---|
| `/lib64/hw/camera.default.so` | `00b626606c451687746087303f408eb43f96e60c1a7e033f9ebd8147119f533e` |
| `/share/libcamera/ipa/simple/s5k3l6.yaml` | `cbe42361f419ffe40e0853ba2afbcd98001d5fdfba377ec269ee3551a02adda2` |

`camera-preparation.json`, `camera-build.log`, `camera-android/hal-build.log`,
`camera-package.log` and `camera-readback.json` retain the clean-source/build and
six-member readback evidence. The late battery commit changes no camera inputs;
all camera source pins were reverified at the final frozen main. AF/torch native QEMU and actual production IPA
configure-generation/lens-map/VFLIP replays passed. Existing AF/torch kernel
modules and final DT are retained from integ31. Optical focus, genuine lock,
visible torch and physical cleanup remain hardware qualifications.

## Kernel decision, policy and runtime

Main was read immediately before image assembly at `2026-10-26T00:09:36.443033+00:00`:
`e4120b58703458a2d8519c745292cfa936975eb0`. The battery commit `e4120b5` landed at00:00:45Z,
after the original540b309 assembly but before delivery. Integ32 was advanced to
that main, and its changed `pmi632-battery.ko` (r22f) was freshly rebuilt against
the exact retained kernel configuration/exports. All51 imports and vermagic
match. Every installed module was compared with integ31: only this battery
module differs. `battery-readback.json` records the fresh compile and exact
installed hash. `main-before-assembly.json` records the final main recheck.
Boot, Image, DT, export ABI and SYSTEM remain byte-identical to integ31.

Battery module SHA256:
`d69d58c8aa94e7535cd2cdb5352c859b7c7da334f46a549ca2deedd26738cd5a`.
The successful private build used the author's prepared headers under
`battery-unplugged/prepared`; shared caches were not modified. Integ32's own
native W=1 compile/modpost and source/import verification are retained under
`integ32-host/battery/`, with `battery-build.log`.
The original native kernel link is `d7de4677ff338d1863daa168aaedb9608121839c`;
all 79 producer input pins, prepared kernel artifacts, embedded configuration,
export CRCs, encoder payload and 83 private dependencies were reverified.
Image.gz SHA256: `a4a4f8c1a136bb45c2cf3fa96fccaa16429925c6b7adf194d543506882d01fdb`.
Module.symvers SHA256: `0cd4502fff9f3dc53c8eff13aa5bb871f76a4c796fc72cd74dcaff49cee7638f`.
Final boot-embedded kernel/DT match the standalone files; stock HVENC VMID11
and apps_smmu SID/mask `0x804 0xe0` remain intact.

The current production `boot-deadline/prepare-vendor.py` rebuilt and installed
vendor CIL and linked enforcing policy, including the unplugged logger's alarm,
suspend-statistics/completed-deadline reads and exact `drain_measure` label.
The final CIL and compiled binary both contain the new exact sysfs path. Ten allow/deny
queries against the actual compiled policy passed. No permissive domain was
introduced. The Wi-Fi session configuration retains its 7200-second owner bound.

Acceptance APKs, native probes, Vulkan shader and the expanded static Android
drain clock were rebuilt from this main; display firmware was freshly restaged. The runtime was freshly
restaged, including new unplugged Python/shell sources, all manifest-required
sources, B-try and SYSTEM delivery tools. Manifest pins and every staged asset
were verified, including the real shipped `Sweep.prepare_assets()` against
inert transport. The qualification bundle and launcher sources were checked.

Integ31 had one regenerated Python bytecode cache whose hash differed from its
old manifest. Its corresponding source still matched; derived caches were
excluded from the new runtime. `parent-derived-cache.json` retains both hashes.
The parent source/assets and installed-image hashes were verified. Integ31's
images/runtime were not modified.

Host checks passed: ABL; 103 installed modules and
6362 import checks, zero CRC/vermagic failures;
vendor/SYSTEM e2fsck; init verification; HAL dependency closure; installed
encoder/dependency readback; acceptance selftest; changed integ31 diagnostic
and unplugged drain groups (including actual Android-shell replay); the new
driver functions with a simulated3609.6-second QG hour across suspend/resume,
exclusive starts, no charger writes, coverage/error/deadline cleanup; attached
drain/lease and independent-row regressions; runtime manifest staging/refusal;
SYSTEM/FORMAT/B-only delivery and bounded reconnect; camera payload, AF/torch
and IPA regressions; qualification and CPU-read checks. Actual copied launcher
and registration hooks passed inert defaults, FORMAT refusal and independent
child-failure replay. `host-checks.json` records commands, logs and results.

The existing CPU-read test still omits the production loop variable `name` in
its eval context. The retained host-only fixture repair supplies `name='run.sh'`;
frozen source is unchanged. `cpu-read-fixture.json` records this limitation.
Initial assembly/check-recipe preflight failures are preserved in host logs;
final verification passed against the delivered integ32 directory.

## Defaults and user launch

`run-sweep.sh` defaults: FORMAT=1, HOLD=7200,
PIN=fresh-disposable-formatted-b, DRAIN=1, DRAIN_MODE=unplugged,
encoder rows enabled, HVENC Surface qualification=1, CPU_READ=1,
variants=0 and linear pre-step=0. No SKIP_ENCODER setting is imposed.
SYSTEM is bound to the adjacent delivered `system.img` and uses the existing
recovery-RAM B-only compatibility/space/readback path.

User launch command (prepared, **not executed**):

```sh
cd /home/user/A9-wt/integ32
A9_HOME="$PWD" A9_DEVICE_JSON=/home/user/A9/local/device.json \
A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ32-f1-20261026 \
A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
A9_SWEEP_DRAIN=1 A9_SWEEP_DRAIN_MODE=unplugged A9_SWEEP_HVENC_QUALIFY=1 \
/home/user/A9-build/mainline/integ-20261025-32/run-sweep.sh \
> /home/user/A9-build/mainline/sweep-integ32-f1-20261026.out 2>&1
```

The unplugged stage emits `A9_DRAIN_UNPLUG_NOW`: unplug USB within120 seconds,
leave the screen off with Wi-Fi connected, then reconnect after65 minutes.
The detached device logger/helper retains bounded renewal and the original
absolute owner deadline/final restore. See `docs/mainline-unplugged-drain.md`.
The updated logger uses the new dedicated QG FIFO/partial-sample relative
integral across suspend, independently of USB input pause. It arms before
unplug and subtracts endpoints after removal, excluding the attached prefix.
Every interval requires99–101% hardware coverage and clock agreement within1s;
missing/reset/incomplete evidence cannot pass. The legacy Android charge counter
still retains ENODATA for unknown gaps; it is no longer this logger's source.
Actual hardware QG coverage, calibration, RTC wake behavior and hourly unplugged
drain remain physical qualifications; no physical measurement is claimed here.
The existing initial framework Binder/phone ANR remains unresolved.

## Space and continuity

Only integ30's image and host directories were archived and removed locally.
Sparse zstd tar preserves case-sensitive names on NFS. Streaming SHA256,
remote archive SHA256 and tar source-byte/metadata comparison passed before
each local deletion. Integ31, sweeps and other worktrees were retained.
Receipt: `$A9_DATA/mainline-archive/integ32-space-20261025/receipt.json`.
Free space at record creation: 18255872000 bytes (17.00 GiB),
above the 15 GiB floor.

Delivery receipts beside images: `integrated-build.json`, `host-checks.json`,
`source-handoff.json`, `SHA256SUMS`. Checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/integ32.md`.
No own jobs, locks, mounts, phone attempts or cleanup remain at delivery.

# INTEG30 host delivery

Frozen main commit: `6551fabfc2cb3e03dff15be5fe44e725ee9445ec`.
Fresh detached worktree: `/home/user/A9-wt/integ30` (tracked and untracked clean).
Output: `/home/user/A9-build/mainline/integ-20261025-30`. Host evidence: `/home/user/A9-build/mainline/integ30-host`.
Main rechecked before assembly: `6551fabfc2cb3e03dff15be5fe44e725ee9445ec`.
The source remains frozen at the recorded main commit.

| Image | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `52d2a2ab685cbe4bd2c12bee85ec0ad5f5950e9f8ac23d7b29e22e14deea7da3` |
| `vendor.img` | 847532032 | `fe380271285346b8cc02bf659805cc946ae677eb867db7a840b40507f5a43037` |
| `system.img` | 3569860608 | `a0d2d58c2502020b24a3b9b08efaeb43c8e512ceae2a865d783ed0860e60bafb` |

Build rc=0; all image files exist and SHA256SUMS verified. Host only; no
adb, fastboot, EDL, USB or phone access during the build. Hardware qualification
was pending at build delivery; subsequent measured results are recorded below.

Includes 6551fab stock protected persist, stock internal-buffer sizes and the
encoder 384 MHz floor; 53a4a97 deadman lease renewal; 535cea8 camera lens-map /
VFLIP wire-format fix; de334aa encoder skip and drain ordering; dc0449d manifest
source staging; and 872a606 SYSTEM delivery through recovery RAM. All six
commits are ancestors of the frozen source; the relevant runtime files and
native input hashes were checked against that checkout.

The ready kernel and encoder stage came from
`/home/user/A9-build/mainline/stock-hvenc-kernel-20261025/{kernel-ready,encoder-stage-verified}`.
The native kernel was originally linked from d7de4677ff338d1863daa168aaedb9608121839c,
and its full compiled inputs/patch replay were validated by the producer against
6551fab. This build independently verified the producer receipts, current input
hashes, embedded configuration, exports and encoder source pins before reuse;
it does not claim a fresh native kernel link. Image.gz SHA256 is
`a4a4f8c1a136bb45c2cf3fa96fccaa16429925c6b7adf194d543506882d01fdb`;
Module.symvers SHA256 is
`0cd4502fff9f3dc53c8eff13aa5bb871f76a4c796fc72cd74dcaff49cee7638f`.
Existing export CRCs are preserved; `qcom_smmu_nonpixel_domain_ready` is the
additional export. Nine encoder payload files and 83 unchanged dependencies
were verified. `kernel-inputs.json` records the revalidation.

The actual boot-embedded DT, after the cumulative camera overlay, retains
`qcom,a9-stock-hvenc`, child `nonpixel`, compatible
`qcom,sm6115-venus-nonpixel`, secure VMID 11, and apps_smmu SID/mask
`0x804 0xe0`. The boot kernel and final DT match the verified standalone files.
The protected CP_NON_PIXEL persist IOVA window is 0x01000000..0x25800000;
320x240 scratch/scratch1/scratch2 floors are 1175552/385024/299008 bytes;
protected persist has a 20480-byte floor. The 384 MHz floor is
conditional on the protected persist allocation, not a blanket boot clock.
These kernel paths remain gated to SM6115 encode / HFI4 AR50LITE firmware 6.0.39.
Physical persist remains mounted read-only.

PG, MSM, battery, AF/torch and acceptance assets were freshly rebuilt. The
camera core, IPA and worker were taken together from the current nine-patch
camera build; patchset and all three binary hashes were verified, and the real
configure-generation/VFLIP serialization regression passed. Shared historical
Kbuild headers had been pruned. Private copies recovered missing inputs from
retained builds; the fresh module builds still require exact target configuration,
vermagic and every import CRC. Failed preflight/build logs are retained under
integ30-host; shared caches and the frozen checkout were not modified.

Host checks passed: ABL; 103 installed modules with zero CRC/vermagic failures;
compiled vendor policy queries; init verification; vendor and SYSTEM ext4;
both HAL dependency-closure gates; Android/QEMU linking; credential and RPMB
replays; sensor/radio source checks; lease renewal, skip/drain, camera and
SYSTEM delivery regressions. The runtime staging test compares every
`assets.json.sources` pin with the actual staged runtime. The actual shipped
`Sweep.prepare_assets()` also passed with inert transport, and corruption /
missing-source / stale-pin refusal tests passed. Launchers were exercised only
against host stubs, including FORMAT refusal and the manual defaults.

SYSTEM starts from the original unpatched v8 GSI
`$A9_DATA/roms/a16/a9-los23.2-dozeoff-gapps-20260603-hwcguard-v8.img`,
SHA256 `14525f4852a3c56f816a6de15fd45b93bdf390503b5c8e01b47b2ff6331ef793`.
The private image includes the framework timer repair; raw jar readback,
metadata, preopt removal, bytecode replay and e2fsck passed. The initial Binder
ANR remains unresolved. The launcher exports its built system.img; frozen
B-try stages, verifies and delivers SYSTEM from recovery RAM with B-only
compatibility, space and readback checks.

The original frozen user-run launcher defaults to FORMAT=1, HOLD=7200,
PIN=fresh-disposable-formatted-b, DRAIN=1 and SKIP_ENCODER=1. Surface qualification,
variants and the linear pre-step are off for this sweep. Encoder rows are
reported as skipped, never as a hardware encode pass. The registration-only
fingerprint observer and independent acceptance rows are retained. The drain
phase remains fixed at 60 minutes, using the matching 7200-second Wi-Fi owner,
35% restore margin, parent finally, host watchdog and kernel restoration bound.
The renewed deadman lease does not reset the original host owner deadline.

User launch command (not executed by the build agent):

```sh
cd /home/user/A9-wt/integ30
A9_HOME="$PWD" A9_DEVICE_JSON=/home/user/A9/local/device.json \
A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ30-f1-20261025 \
A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
A9_SWEEP_DRAIN=1 A9_SWEEP_SKIP_ENCODER=1 \
/home/user/A9-build/mainline/integ-20261025-30/run-sweep.sh \
> /home/user/A9-build/mainline/sweep-integ30-f1-20261025.out 2>&1
```

During the existing hold, run these manually, separately, with new output
directories. Both default to bidirectional DMA=Y, mapped EOS=Y, output/work
size overrides=N. Surface uses CPU_READ=1. The linear helper restores original
module parameters; the Surface helper resets all four flags to N. Neither
starts another boot or extends the owner's deadline.

```sh
/home/user/A9-build/mainline/integ-20261025-30/manual/linear-mmap.sh /home/user/A9-build/mainline/manual-integ30-linear
/home/user/A9-build/mainline/integ-20261025-30/manual/surface.sh /home/user/A9-build/mainline/manual-integ30-surface
```

Inspect the first result before starting the second; a reset is not a reason
for an automatic retry. `manual/README.md` and the exact frozen helpers are
bundled with the two wrappers.

Only integ27/28 image directories and their host directories were archived and
removed locally. Receipt:
`$A9_DATA/mainline-archive/integ30-space-20261025/receipt.json`.
Image copies passed rsync --checksum plus a checksum dry-run and image SHA256.
Host trees use sparse zstd tar to preserve case-sensitive kernel headers on the
case-insensitive NFS share; tar comparison, rsync --checksum and remote SHA256
passed before local deletion. Sweeps and other worktrees were preserved.
Final free disk space was 17568591872 bytes (16.36 GiB),
above the 15 GiB floor.

Evidence beside the images: `integrated-build.json`, `host-checks.json`,
`source-handoff.json`, `SHA256SUMS`; additional checks and archive receipts are
under integ30-host. No own jobs, locks, mounts or cleanup remain at delivery.

## Measured hardware results (2026-10-25)

On integ30, built from main `6551fab` with protected CP_NON_PIXEL persist,
stock internal-buffer sizes and the 384 MHz encoder floor, both manual hardware
encoder paths succeeded without a phone reset:

| Path | Measured result | Host evidence |
|---|---|---|
| Linear mmap | `HVENC_LINEAR_RESULT rc=0 vcl=1 input_done=1 bytes=2112`; one H.264 frame, host decode passed (`HVENC_LINEAR_HOST_DECODE_PASS`) | `/home/user/A9-build/mainline/manual-integ30-linear` |
| Surface | `HVENC_RESULT status=0`, `surface_frames=30`, `encoded_frames=30`, `encoder_eos=1`, `muxer_ok=1`; host ffprobe: H.264, 320×240, 30 frames | `/home/user/A9-build/mainline/manual-integ30-surface` |

Surface qualification also decoded AVC and HEVC inputs, 20/20 frames with EOS
for each, and decoded the encoded roundtrip, 30 frames with EOS. The successful
manual case used CPU_READ=1, mapped EOS=Y, bidirectional DMA=Y, and output-size
and stock-work-mode overrides=N. These are measured settings for this case,
not proof of every parameter combination or a long encoder soak.

The integrated acceptance sweep aborted because the **host adb server wedged**:
the transport stayed offline until `adb reconnect offline`. The phone did not
reset. This is a host transport failure, not a failed hardware encoding result
or a passing full acceptance sweep. B-try now makes a bounded reconnect of
offline transports and rechecks state before reporting a missing adb transport.

Fresh acceptance builds enable Surface qualification for row 18 by default.
`A9_SWEEP_HVENC_QUALIFY=0` retains ordinary AVC/HEVC probes;
`A9_SWEEP_SKIP_ENCODER=1` skips all encoder tests by explicit request. Variants
remain off. The earlier commands in this document describe the frozen launchers
and their original skip setting; rebuild from current main to obtain the new
defaults. No frozen image or launcher was modified for this update.

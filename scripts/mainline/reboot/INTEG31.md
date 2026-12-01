# INTEG31 host delivery

Frozen main commit: `27858620f585e02fb403f9a926dbfdd44316eafc`. Includes `2785862` acceptance
Surface qualification / bounded offline transport reconnect and `e3276ef`
integ30 measured-results record, on top of `6551fab` and integ30's ancestors.
Fresh detached worktree: `/home/user/A9-wt/integ31`, clean at delivery.
Output: `/home/user/A9-build/mainline/integ-20261025-31`.
Host evidence: `/home/user/A9-build/mainline/integ31-host`.

| Image | Bytes | SHA256 |
|---|---:|---|
| `boot.img` | 14012416 | `52d2a2ab685cbe4bd2c12bee85ec0ad5f5950e9f8ac23d7b29e22e14deea7da3` |
| `vendor.img` | 847532032 | `fe380271285346b8cc02bf659805cc946ae677eb867db7a840b40507f5a43037` |
| `system.img` | 3569860608 | `a0d2d58c2502020b24a3b9b08efaeb43c8e512ceae2a865d783ed0860e60bafb` |

Build and host checks rc=0. This delivery is host-only: no real adb, fastboot,
EDL, USB or phone access, and no hardware test or sweep launch was performed.
Tests used inert transport stubs. Integ30's hardware results remain evidence
for integ30; integ31's integrated acceptance sweep is pending.

All three images are byte-identical to the verified integ30 delivery. The
complete source diff from `6551fab` changes runtime acceptance/B-try, builder
defaults, tests and documentation; kernel, encoder, vendor and SYSTEM inputs
are unchanged. The build verified all integ30 artifact and runtime hashes,
79 current kernel input hashes, embedded kernel configuration, prepared kernel
artifacts, nine encoder payload files and all 83 installed private dependencies.
It reused those inputs and acceptance binaries without a native rebuild.
The acceptance manifest's compiled source pins and all binary hashes match.
`reuse-inputs.json` records the comparison and original native-link provenance.

Kernel/stage producer:
`/home/user/A9-build/mainline/stock-hvenc-kernel-20261025/`.
Original native link: `d7de4677ff338d1863daa168aaedb9608121839c`, previously
validated against `6551fab`; all 79 validated input pins match this checkout.
Image.gz SHA256:
`a4a4f8c1a136bb45c2cf3fa96fccaa16429925c6b7adf194d543506882d01fdb`.
Module.symvers SHA256:
`0cd4502fff9f3dc53c8eff13aa5bb871f76a4c796fc72cd74dcaff49cee7638f`.
The existing export CRCs are preserved, including the additional
`qcom_smmu_nonpixel_domain_ready` export. The boot-embedded kernel and final DT
match the standalone artifacts. The stock-HVENC node, secure VMID 11 and
apps_smmu SID/mask `0x804 0xe0` were rechecked in that final DT.

The runtime was freshly copied from this frozen main: 77 existing source files,
manifest-required acceptance/qualification sources and SYSTEM delivery tools.
It includes the current `acceptance/onb.py`, `acceptance/run.sh` and
`boot-deadline/b-try.sh`. Integ30's optional local variants experiment was
replaced with main's `video/qualification/variants.py`, and that runtime-only
manifest pin was refreshed. Qualification native binaries and synthetic clips
retain their verified hashes. Variants and the linear pre-step remain off.
The independent registration-only fingerprint observer is retained.

Rerun host checks passed:

- ABL; 103 installed modules, 6,362 import checks, zero CRC/vermagic failures.
- Vendor and SYSTEM `e2fsck -fn`; installed init verification; HAL dependency
  closure; six allow/deny queries against the actual compiled vendor policy.
- Every source/runtime/asset hash, real shipped `Sweep.prepare_assets()` with
  inert transport, and qualification bundle validation.
- Acceptance selftest, encoder opt-out/default-Surface tests, bounded offline
  reconnect, SYSTEM delivery/FORMAT/B-only readback regressions, manifest staging
  and refusal tests, deadman lease, drain ordering, independent rows, host
  qualification and CPU-readable Surface tests.
- Actual copied launcher/defaults, invalid-FORMAT refusal and the registration
  hook with independent child failures, using inert owner/child stubs.

The original CPU-read launcher test omitted the production loop variable `name`
now used by main's qualification default. Its initial NameError is retained;
a host-only AST fixture adapter supplied `name='run.sh'` and reran all four
CPU-read cases. The frozen source stayed unchanged. Details:
`cpu-read-fixture.json` and `test-cpu-read.failed-missing-loop-name.log`.

Unchanged native compilation and deeper subsystem replay evidence is retained
from integ30 under `reused-integ30-host-checks.json` and
`reused-integ30-build.json`; it is not presented as a fresh compilation.
`host-checks.json` lists the rerun commands' logs and return codes.

`run-sweep.sh` defaults: FORMAT=1, HOLD=7200,
PIN=fresh-disposable-formatted-b, DRAIN=1, encoder rows enabled,
Surface qualification=1, CPU_READ=1, variants=0, linear pre-step=0.
It contains no SKIP_ENCODER setting; the runtime retains main's explicit
encoder opt-out. SYSTEM is always bound to the adjacent built `system.img`.
Frozen B-try stages and verifies SYSTEM in recovery RAM using the existing
B-only compatibility/space/readback path. No separate fastbootd system flash
is introduced. The original Wi-Fi/drain owner and restoration deadlines remain.
The reused SYSTEM includes integ30's framework timer repair; the previously
observed initial Binder ANR is still unresolved.

User launch command (not executed by the build agent):

```sh
cd /home/user/A9-wt/integ31
A9_HOME="$PWD" A9_DEVICE_JSON=/home/user/A9/local/device.json \
A9_BTRY_LOGS=/home/user/A9-build/mainline/sweep-integ31-f1-20261025 \
A9_BTRY_FORMAT=1 A9_BTRY_HOLD=7200 \
A9_SWEEP_PIN_LIFECYCLE=fresh-disposable-formatted-b \
A9_SWEEP_DRAIN=1 A9_SWEEP_HVENC_QUALIFY=1 \
/home/user/A9-build/mainline/integ-20261025-31/run-sweep.sh \
> /home/user/A9-build/mainline/sweep-integ31-f1-20261025.out 2>&1
```

For space, only `/home/user/A9-build/mainline/integ-20261024-29` and
`integ29-host` were archived and removed locally. Both used sparse zstd tar
archives to preserve case-sensitive host files on NFS. Local tar comparison,
rsync checksum/dry-run and remote archive SHA256 passed before local deletion.
Receipt:
`$A9_DATA/mainline-archive/integ31-space-20261025/receipt.json`.
Integ30, sweep evidence and other worktrees were retained.
Free space at record creation: 18124988416 bytes (16.88 GiB),
above the 15 GiB floor.

Delivery evidence: `integrated-build.json`, `host-checks.json`,
`source-handoff.json`, `SHA256SUMS`, and the integ31-host directory.
Checkpoint:
`/home/user/A9/local/agent-continuity/checkpoints/integ31.md`.
No own jobs, mounts, locks, phone attempts or cleanup remain at delivery.

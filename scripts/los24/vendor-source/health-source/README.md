# Health source producer (offline batch III)

This subtree prepares three regular vendor rows. It does not compile, extract
images, acquire the LOS lock, fetch sources, or operate a device.

| Destination | Strict Soong target | Source |
|---|---|---|
| `vendor/bin/hw/android.hardware.health-service.cuttlefish` | `rc1m_health_real` | Selected public Cuttlefish health source with real-telemetry patch |
| `vendor/apex/com.google.cf.health.storage.apex` | `com.google.cf.health.storage` | Exact historical public Cuttlefish storage subtree |
| `vendor/etc/bpf/filterPowerSupplyEvents.o` | `filterPowerSupplyEvents.o` | Existing selected Android vendor `bpf` module |

Run `python3 stage.py --platform-root ANDROID` to verify public source pins.
Run `python3 stage.py --out FRESH_DIRECTORY` to stage the packaged source.
The optional platform root accepts Git projects at pinned revisions or regular
plain export files checked by size and SHA-256. Without Git, the common root
fetch/closure owns complete project identity; individual declared files remain
hash checked. The package itself contains every storage source and required
health source; historical Git is not needed to stage it.

The coordinator stages into `vendor/a9/rc1m-health-source`, adds the three product
packages, then builds the strict targets from `native-plan.json` in one combined
owned build. This worker does not mutate the shared tree. The root adapter must
bind installed outputs and validate their real architectures. The BPF row uses
the existing vendor common producer, whose exact generated Make alias and
intermediate are recorded in the plan; it is not an ARM64 shared library or host
ELF. Use the selected Android Clang `--target=bpf -mcpu=v1` backend and selected
bionic kernel UAPI, system/bpf headers and libcutils headers. Keep the Android
BPF program, license, critical and loader metadata sections.

## Historical public storage recovery

Upstream: https://android.googlesource.com/device/google/cuttlefish

The public removal commit `252b7f11b394de850fe58a03479583c277739609`
removed `guest/hals/health/storage`. Its parent
`43c11096d09793b80680ee4483184e7cb399a460` holds all eight files copied here,
including the original Android.bp, lazy-service RC, VINTF XML, APEX manifest,
contexts and no-op garbage-collection implementation. Local Git merge-base
against selected public `283645aacf6cdb56cc31a9362f54d412dbc132a1` is exactly
`43c11096d09793b80680ee4483184e7cb399a460`: it is an ancestor, not an invented
replacement module. `source-proofs.json` records the exact command and result.
The local full clone's configured aosp remote matches the public URL above.

`0002-restore-historical-storage.patch` restores exactly these files to the
selected source. Staging instead places the same files in a new subtree with
their unchanged original module names. Do either staging or patch restoration,
never both. No unrelated APEX is renamed or removed. Public upstream CF test
signing modules remain in use; all four signing input hashes are pinned without
copying the key bytes here. Root owns the final APEX/signature qualification.

## Seven-method source equivalence

The published `provenance/patch-health.py` is the existing r7 binary transform,
including its exact input SHA, seven virtual addresses, expected words and base
method branch targets. `source-proofs.json` maps each of its seven changes to
the source change. The original CF override replaces BatteryMonitor values with
fake constants. The patched class simply inherits Health's constructor and
getters and has no UpdateHealthInfo override. The selected base Health hook is
empty, and its getters read BatteryMonitor. Thus all seven binary-transform
operations have corresponding source semantics; the same InitHealthdConfig,
HalHealthLoop and main function remain byte-for-byte unchanged as source.
The existing A9 RC/XML remain authoritative. Health data is delegated to the
base implementation, not zeroed or fabricated. Watchdog defaults are untouched.

The source uses the selected health V5 API. This is functional source intent,
not byte identity or ABI/runtime equivalence with the old V4 CI binary. The old
health-gate.py executable hash must not be silently widened or treated as
satisfied. A separately qualified source-binary path and real sysfs/framework
comparison are still required by the coordinator.

## Licenses and validation

All copied upstream copyrights and license headers are preserved verbatim.
Selected sources and exact historical storage files declare Apache-2.0. Full
regular Git blobs for hardware/interfaces NOTICE and the Android Apache license
are in `notices/`; no symlink text is used as a license. The staged health module
has an explicit source license, and storage retains its original Android license
reference. All provenance blobs, revisions, Git object IDs, hashes and project
trees are in `source-stage-map.json`. Root owns final NOTICE coverage.

Four source-only fixtures validate patch application, unchanged main/staged
storage, delegation and corruption/path refusal. Native compilation, full ABI
closure, APEX verification, BPF kernel load and runtime health qualification
remain unperformed.

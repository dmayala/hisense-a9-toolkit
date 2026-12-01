# Daily vendor USB switching

Retaining daily builds use `stage-init-switching.py`: the platform
`init.usb.configfs.rc` owns none/adbd/binding/state, and the imported
`init.a9.usb.rc` supplies the A9 VID/PIDs and FunctionFS MTP/PTP links before
the platform actions. The gadget HAL declaration/service are withdrawn so
UsbDeviceManager selects its legacy property protocol. Early adbd/key setup
and the existing USB state/wake module remain; the helper no longer hands
ownership to the HAL. The migration also removes the test-only per-boot
brightness writes from the retaining hardware rc. It is wired into both
`build-retaining.py` and `build-dogfood-vendor.py`.

The helper uses `a9ml-usb-state` to wait on the UDC state file's `POLLPRI`
notifications. The former two-second sampler missed fast host resets followed
by the same configuration, which can leave a terminated MTP server without a fresh
configured broadcast. A notified configuration now publishes CONNECTED then
CONFIGURED through the existing compatibility module, even if the latest UDC
text is unchanged. Timeout reads stay deduplicated. The observer only reads
configfs and writes the Android state bridge; it never binds or changes USB
functions. `test-udc-state-monitor.py --out DIR` builds it and exercises the
state translation with cached Android/QEMU. The wake module stays unchanged.

The helper retains one bounded boot fallback: if no binding has been observed,
try a controller-only UDC write at 60 seconds from helper start or 20 seconds
after observing boot completion, whichever comes first. It sets ADB config
only when config is empty/none, checks the live UDC again before writing,
and retires permanently on any observed normal bind or its single attempt.
It never unbinds. `test-boot-fallback.py` runs the timing/race cases with the
cached Android shell under QEMU; no phone access is involved.

For an existing daily vendor, stage with `--base-vendor IMAGE --overlay DIR`
and install that overlay using `refresh-integrated-vendor.py --overlay-only`.
Host replay: `test-init-switching.py --vendor IMAGE --platform-init DIR`, where
DIR contains the paired system's `init.rc` and `init.usb.configfs.rc`. This
checks init/link ordering; enumeration and file transfers require a later
device test. Supported daily compositions are ADB, MTP, PTP and RNDIS, with
or without ADB. Accessory/audio-source/MIDI remain unsupported by this kernel.

# EVT diagnostic: fixed510 completion boundary

`dwc3-event-dma-ffs-diagnostics.patch` is opt-in and applies after the existing
ring4364459 patches and touch0068 (`c064fa5`). It changes accounting, not transfer,
mapping, AIO, HSYNC recovery, PM or recovery policy. Rebuild **ten built-in native
objects**, relink and repack the boot kernel. No adbd or vendor change is required.
The retained native baseline includes dev10's existing UDC USB-configured
boot-deadline hook and INTEG43 SMMU nonpixel export/header. These must survive
pristine replay; generic Linux sources are insufficient for these two objects.
The touch companion battery module remains separate and unnecessary for these
new kernel counters. Source schema: `event-diagnostic-schema.json`.

The read-only controller-level `event_accounting` debugfs file contains lifetime
counters, successful-START baselines, a64-entry numeric history and a64-entry
DMA request ledger. Recording uses fixed static storage and a short private
IRQ-safe lock, with no hot-path allocation. Reader snapshots allocate bounded
host-visible kernel memory only; they do not vote PM, read/write registers,
open endpoints or consume events. Request/context pointer keys are private;
output uses anonymous boot-relative request sequence numbers. Missing nodes and
ledger overflow are explicit. This diagnostic adds timing/locking overhead and
is not a proven repair.

Scope and interpretation:

- Normal event bytes copied/acknowledged/parsed should balance once stable.
  Setup/cleanup, discarded stale/invalid bytes, wrap, unknown/overflow/erratic
  events and pending-IRQ paths are separate. A single mid-batch imbalance can
  be transient. History stores only numeric event/command/completion metadata.
- Bulk-OUT gadget DMA calls distinguish zero/premapped no-ops, SG/single actual
  maps, failed dma_map_sg/single and invalid buffers. Successful maps are paired
  by request with unmaps; duplicate maps, unmatched unmaps and ledger overflow
  are explicit. With no anomalies, map_ok minus actual unmap_sg/unmap_single
  should equal outstanding live mappings (normally8 here), not zero. Highwater
  growth or alloc/free mismatch directs the leak investigation.
- Lower IOMMU SG/IOVA allocation, rollback, mapped/unmapped bytes apply only to
  the SM6115 USB sysdev DMA_FROM_DEVICE path. Check iommu_usb_filter_match and
  per-request iommu_backed before interpreting zero counts. API balance alone
  cannot prove internal allocator/cache freedom. SMMU context/global faults and
  report_iommu_fault counters are SYSTEM-WIDE, never silently attributed to USB.
- FunctionFS counts adb OUT/read entry, request allocation/free, queue results,
  async callback, copy work, ki_complete and optional fallback eventfd. AIO
  allocations/slot failures/submissions are scoped to the adbd process group;
  AIO completion/destroy/eventfd counts cover all FunctionFS files, both
  directions. Native/compat io_submit share the instrumented io_submit_one.
  Read/write context snapshots include ring capacity/head/tail/completed events
  and approximate global+per-CPU available slots; global0 alone is not exhaustion.
  Snapshot timestamps/context switch counts expose age and scope limits.
- Touch probe returns and input registration/live binding are counted separately.
  Every HSYNC recovery attempt increments counters independently of ratelimited
  logging, with success/error/completed-write totals and last status/errno.
  Collector dmesg output retains only fixed numeric A9_MXT_DIAG and
  A9_MXT_HSYNC_LOST messages; no raw dmesg/fault addresses/unique strings.

Stage all three CURRENT collector scripts together at
`/data/local/tmp/adb-out-diag/`. Owner supplies mounted debugfs and an initially
absent `/data/local/tmp/adb-out-queue-delayed.txt`. The delayedv2 wrapper records a
quick local memory-only baseline before sleeping; timestamps establish ordering
relative to the push (do not assume the background baseline necessarily precedes
it). Then it records the usual bracketed queue/counter/register capture plus
sanitized touch dmesg. No independent shell or connection is needed during stall.

```sh
/system/bin/toybox nohup /system/bin/sh /data/local/tmp/adb-out-diag/collect-adb-out-delayed.sh 45 --registers </dev/null >/dev/null 2>&1 &
```

Expected collector5/delayed2/event_accounting1, software3/command2/hardware1,
OUT127/IN255. Output stays0600, existing files/symlinks are preserved, no mount,
trace, reset, endpoint read, AIO drain or recovery action. Missing debugfs remains
`debugfs_not_mounted`; absent event node is available0, not measured zeros.

First interpret the SAME stall: event acknowledgement/parser imbalance or error
history selects event handling; growing DMA/request/AIO live counts or failures
select the resource stage. Balanced mappings (expected eight outstanding),
healthy AIO capacity and eight armed HWO TRBs with no hardware events keep the
hardware-facing RX/fetch/resource boundary. Touch bound/input_live and probe
messages answer its independent binding question. Zero HSYNC reports do not
prove the prior incident was or was not HSYNC loss.

Focused host checks (actual map/unmap/ledger/wrappers plus Android QEMU collector):
`test-event-dma-ffs-diagnostics.py --kernel-source <patched-private-source>`.
Supply a native CC through the environment. This supplements full ARM64 object
compiles/link/ABI checks and does not establish hardware qualification.

# A9 mainline USB gadget POC (B7)

## Cap9: stall survives with link ON; next test changes OUT ring length

The LPM trial failed the owner’s 64 MiB push (124 / 120 s). Vendor 949d5176 is
reported as 30b644d9 plus a late-start rc fix, with no USB change; that vendor
claim was not independently audited here. The owner restored boot_b to dev10.
The delayed capture completed successfully with all diagnostic nodes available.

| Measurement | Cap8 (diag2) | Cap9 (LPM-disable trial) |
| --- | --- | --- |
| Live HS link, both endpoints / both brackets | 2 = L1 Sleep | 0 = ON |
| OUT polled / successful UPDATEs | 517 / 517 | 525 / 525 |
| OUT command errors / timeouts | 0 / 0 | 0 / 0 |
| OUT prepares / reclaims / transfer events | 518 / 510 / 510 | 526 / 510 / 510 |
| Enqueue / dequeue | 8 / 0 | 16 / 8 |
| Observed enqueue / reclaim-path dequeue wraps | 2 / 2 | 2 / 2 |
| Started / active-window HWO / pending / cancelled | 8 / 8 / 0 / 0 | Same |
| Head remaining / head-request match / Link validity | 16384 / valid / valid | Same |
| Live events / INTMASK / EHB / CMDACT | 0 / 0 / 0 / 0 | Same |

Thus the sampled L1 state is removed without curing the stall. The built policy
and live ON state support the intended change; this observer does not directly
read DCFG.LPMCap or BOS, so those bits are not separately measured. No new LPM
or adbd repair is selected. Eight reads are staged in a ring with 247 free slots;
head HWO/full residual can persist until completion writeback and is not a packet
or byte counter. Both endpoints remain enabled/run-stop, frame fields advance,
and AP/runtime suspend counters stay zero. IN has 126 prepares/reclaims and no
counter backlog. Live events are empty/unmasked, not a visible pending IRQ queue;
this does not prove that no earlier event was lost.

### Important correction to the “second-wrap boundary” shorthand

The 510 reclaims and two wraps repeat, but cap9’s physical head is slot8, not
slot0. The source’s cancellation helper clears HWO and advances dequeue through
`dwc3_gadget_ep_skip_trbs()` without the v1 reclaim/progress hook. Numerically,
526 prepared - 510 reclaimed - 8 active = 8 unaccounted TRBs, consistent with
that missing skip accounting. STARTs2 / ENDs1 / ring resets1 also permit earlier
stop/restart history. This is not a measured eight-cancellation history, and
510 lifetime reclaims alone do NOT prove that hardware stopped on a Link TRB
or exactly at the second physical wrap. The existing dequeue_wraps counts only
reclaim-path wraps. Keep the ring-fetch lead, but do not turn that coincidence
into a root-cause claim.

### Next single experiment: shorter OUT ring, same allocation and IN ring

Apply opt-in `dwc3-ring-fetch-discriminator.patch` AFTER the LPM trial’s patches.
It changes only the logical OUT rings to 128 entries: 127 data + Link at slot127.
IN remains 256 entries: 255 data + Link at255. Both directions keep their original
256-slot / 4096-byte coherent allocation, DMA API, zeroing size and free size.
Index advance, reverse lookup, free-space masks, Link placement and observer
bounds all use the same direction-dependent count. There is no endpoint-layout,
public export, TRB flag, UPDATE mode, reset, recovery or PM-policy change.
This is an experiment on ring geometry, not a proven repair or a default change.
It applies to OUT rings in this opt-in test kernel, not just a named ADB request.
Linux’s [ring-layout documentation](https://docs.kernel.org/driver-api/usb/dwc3.html#trb-ring-size-limitation)
also describes the usual 256-entry / last-Link layout; it does not establish the
cause of this board’s failure.

New memory-only accounting records cancellation `skipped` TRBs and includes
skip-path wraps in command_state v2 dequeue_wraps. A successful, status-valid
START records its time, resource, dequeue origin and the current reclaim/skip/
wrap baselines. Failed/unconfirmed STARTs do not establish a new baseline.
software_state v3 reports ring_data_slots and ring_alloc_slots. No debug mux
writes, raw DMA addresses, identifiers or trace enablement are added. The live
hardware_state v1 path and its opt-in PM-reference contract remain unchanged.

Rebuild **gadget.o and debugfs.o** with the changed core.h/debug.h; relink/repack
boot retaining LPM-disable, ACK polling and all other LPM-trial inputs. No adbd,
vendor, module, DT or config replacement is proposed. No new full kernel or boot
image has been built for this analysis. Builders do not apply this patch by default.
Stage the CURRENT three scripts together; collector v4 accepts both old nodes and
new softwarev3/commandv2 fields. Old frozen delivery scripts cannot parse all new
fields. With owner-provided mounted debugfs and absent local output, start before
one same-workload push:

```sh
/system/bin/toybox nohup /system/bin/sh /data/local/tmp/adb-out-diag/collect-adb-out-delayed.sh 45 --registers </dev/null >/dev/null 2>&1 &
```

Output remains /data/local/tmp/adb-out-queue-delayed.txt (0600), without an
independent shell at collection time. The collector never mounts, resets or
opens endpoints. Inspect ring_data_slots=127 / ring_alloc_slots=256 on OUT.

Use C = reclaims - start_reclaims and S = skipped - start_skips. With a valid
current START/resource and no intervening reinitialization, dequeue should match
(last_start_dequeue + C + S) modulo ring_data_slots. S is software pointer motion,
not proof of hardware fetching. Prefer a generation without cancellations when
comparing C against ring laps; successful_starts/time and baselines expose that.

| Next result | Interpretation |
| --- | --- |
| Failure tracks roughly two 127-data-slot laps (about254 reclaims in a clean generation) | Strengthens a ring traversal/Link-fetch correlation. Compare origin, skips and events before selecting a repair. |
| Failure remains around510 reclaims despite127 data slots and more software wraps | Weakens “second ring wrap”; prioritize a fixed completion/transfer/resource limit or event loss rather than assuming Link corruption. |
| Push succeeds | Ring geometry/timing mattered, but one success does not prove the cause or justify promoting the reduced ring as a cure. |
| Commands, IN state or hardware events change | Follow the newly measured branch; do not force it into the wrap hypothesis. |

Four focused actual-helper/Android groups pass: OUT/IN geometry and free-space
math, cancellation skips, successful-START baselines, and new/old numeric parsing
with read-only fixtures. Full ARM64 gadget/debugfs objects and their pair link
pass; remaining references exist in the LPM kernel. No full-image or physical
qualification is claimed. Evidence: task cap9-summary.json and cap9-host/README.txt,
ring-tests.log, compile logs and pair-link-proof.json.


## Cap8: UPDATEs complete; test disabling gadget USB2 LPM

Diag2 booted with the same vendor30b644d9 as cap7. The owner reports64MiB push
124/120s, shell recovery after reconnect and restoration of boot_b to dev10 daily.
The capture is complete with registers available. This is a failed transfer,
not a failure of the delayed acquisition.

| Measurement, identical in both brackets unless noted | Reading |
| --- | --- |
| OUT UPDATEs517, polled517, polled_ok517, unconfirmed/errors/timeouts/status_errors0 | The ACK predicate actually ran and every recorded UPDATE completed successfully. Last polling took1read, statusvalid1/status0/resource2. |
| OUT prepares518/reclaims510/transfer_events510; enqueue/dequeue wraps2/2; ring_resets1 | Two software ring wraps are measured; eight requests remain. Reclaims stop at2*255. This is a competing wrap-boundary clue, not proof of a broken Link TRB. |
| OUT enqueue8/dequeue0,8started and8HWO/IOC, head remaining16384, valid head/Link | Same armed queue as cap7, with247free data slots. No ring exhaustion or absent FunctionFS reads. |
| Live link2 at HS, both IN/OUT and both brackets; software cache3 | Hardware reads HS Sleep/L1, whereas the software cache reads Suspend/L2. These are distinct from AP/runtime suspend. |
| Live eventcount0, IRQmask0, EHB0, commandactive0/status0; endpoint enabled/runstop1 | No currently queued event backlog or busy UPDATE command is visible. Does not prove that an earlier event could never have been lost. |
| Coreidle1, RXFIFOempty1, halt0, notready0; PHYsusphy/enblslpm0 | Core is running but no receive progress is visible. PHY sleep controls being clear do not disable gadget USB2 LPM capability. |
| IN prepares=reclaims=107, no active work inferred from that difference; counters flat | No unreclaimed IN TRB backlog is visible in the counters. IN's106unconfirmed UPDATEs are expected under the OUT-only ACK trial. |

All counters and queue state stay flat over the acquisition, roughly229.61–239.73s;
last OUT transfer184.792273886s and UPDATE184.792447167s. Live frame fields advance
(IN4385→10386, OUT5306→10875), so **continuous stuck-in-L1 residency is not proved**.
The samples may catch recurring/ordinary idle-L1 transitions after a receive
stall. Host URBs from cap4 are a separate reproduction and do not measure cap8
wire traffic. HWO/full residual also does not exclude partial packets/DMA before
writeback. Do not translate510TRBs into transferred bytes: earlier requests may
have completed short and no completion-byte history was collected.

### Next candidate: existing USB2 gadget LPM-disable policy

`dwc3-sm6115-disable-gadget-lpm-trial.patch` is an OPT-IN kernel workaround trial.
Apply after diag2's patches, retaining ACK polling and all diagnostics. It sets
the existing usb2_gadget_lpm_disable policy only under a qcom,sm6115-dwc3 parent.
Existing consumers then set gadget->lpm_capable=false (no gadget LPM advertisement)
and clear DCFG.LPMCap on connect-done. No new forced-wakeup, endpoint restart,
reset, TRB, command-mode, runtime/system-PM or recovery mechanism is introduced.
Other platforms retain their original property/default behavior; USB2 HOST LPM
policy is separate and untouched. Device USB2-L1 entry policy intentionally changes.

The exact INTEG43 DTB has dis_u2_susphy/dis_enblslpm/has-lpm-erratum and
hird-threshold16, but NO snps,usb2-gadget-lpm-disable. The binding explicitly
separates host usb2-lpm-disable from gadget usb2-gadget-lpm-disable. Clear PHY
SUSPHY/ENBLSLPM is therefore not evidence that the gadget advertises/rejects LPM.
The new flag uses the existing policy path rather than changing HIRD thresholds
or ring geometry at the same time. Cap8 did not read DCFG or BOS, so actual
on-device DCFG.LPMCap/BOS bits are inferred from inputs/source, not measured.

**Rebuild core.o**, relink Image.gz, repack trial/daily with the same DTB, opaque
Magisk ramdisks and cmdlines. Existing diag2 gadget.o/debugfs.o retain their
counters and --registers support; no adbd, vendor, module, DT or config replacement
is proposed. No new boot image has been built in this analysis turn. Builders do
not apply the candidate automatically. A full ARM64 core.o compile and reference
check pass; three focused actual-policy/consumer fixture groups pass.

On the same vendor30b644d9, repeat the same64MiB push with this one policy change.
Use diag2's current three collectors together and the same mounted-debugfs,
initially-absent-log delayed acquisition command from the next section:

```sh
/system/bin/toybox nohup /system/bin/sh /data/local/tmp/adb-out-diag/collect-adb-out-delayed.sh 45 --registers </dev/null >/dev/null 2>&1 &
```

Local output remains /data/local/tmp/adb-out-queue-delayed.txt0600 and collection
needs no independent connection during the stall. If transfers succeed, repeat
before promoting: disabling LPM changes timing as well as link policy, and a
success alone does not prove a specific exit handshake failed. If it stalls with
live link ON, successful UPDATEs and the same510reclaim/second-wrap boundary,
prioritize the ring-fetch/Link path; retain this failed workaround as evidence,
not an excuse to stack more speculative fixes. If live link2 persists, first
verify the built policy/DCFG/BOS before assuming it had disabled L1. If eventcount
or errors change, follow those new measurements instead.

Evidence/host checks: cap8-summary.json and cap8-host/ under the task artifact
root; queue-delayed SHA256798ed911829ca6474c20f241537cc90fc89cc13d5eef122053cd0d437ca91f6c.
This candidate is supported as the next controlled workaround experiment, not a
proven root-cause repair or device qualification.


## Cap7: ACK trial failed; next kernel records commands and fresh link state

The owner reports four failed64MiB pushes on ACK trial59bfc984 with vendor30b644d9;
cap7's first saved result is124/120s. This candidate is not a cure in that tested
configuration. Cap6 used vendor32a238e7, so the captures also have a vendor-change
confound. Cap7 has8started/8TRBs, flags0x4009, enq8/deq0,8HWO/IOC and no pending
SGs. All8HWO bits are inside the8-slot active window; the head matches its request,
is normal/IOC/HWO, and retains all16384bytes. LinkHWO/type/target are valid.
This excludes the aggregate-only ownership ambiguity from cap6. A full residual
with HWO set does not prove zero USB packets or partial DMA; hardware can defer
residual writeback until descriptor completion. It does not
measure DEPCMD status: head_status0 is a TRB field, not UPDATE completion.

The worker is back in eventfd read, and normal ACK UPDATE errors would generally
move started requests to cancellation. That is consistent with polling returning,
but cap7 has neither mode counters nor command-status history. It cannot prove
that every UPDATE took the polled branch or completed successfully (the special
-EAGAIN path is another limit). Keep that distinction explicit.

Cached software_link_state3 means HS SUSPEND, yet software_suspended=0. Reset/
wakeup paths can clear the flag or retain/store cached event information. Neither
that cache nor cached event_count0 proves the current hardware link/GEVNTCOUNT.
Do not select an LPM, IRQ or ring-wrap repair from those cached values alone.

### Proposed diagnostic kernel

Apply `dwc3-command-link-diagnostics.patch` AFTER the existing ACK trial patch
and observerv2, retaining2c86bef and the same INTEG43 config/DTB/ramdisk/cmdline.
Rebuild **gadget.o and debugfs.o** and relink/repack boot. `debug.h` gains declarations
and disabled-debugfs stubs; core/endpoint structure layouts and public exports
are unchanged. No adbd, vendor, DT or config change is proposed. The patch is
opt-in; existing builders do not apply it automatically. No new boot image has
been built for this proposal. Full ARM64 objects and their pair link pass.

New `command_state` nodes record per-endpoint object-lifetime counters: actual
polled/unconfirmed UPDATEs, successful status0 completions, errors/timeouts,
last status-valid/error/polls/resource/time, START/END, absolute TRB prepare/
reclaim/wrap/ring-reset counts and transfer-event progress. Counters use private
XArray records allocated/freed with the debugfs endpoint; no core.h layout change.
Missing allocation is record_available0, not zero measured traffic. Counter
reads are memory-only and do not acquire PM references. Source instrumentation
adds bookkeeping overhead but changes no return value, command, TRB or recovery
policy. Keep ACK polling for this diagnostic so its actual use can be measured.

New `hardware_state` nodes expose only selected numeric fields from non-clearing
DSTS/DCTL/DALEPENA/GUSB2PHYCFG/GEVNTCOUNT/GEVNTSIZ/DEPCMD and supported IMOD reads.
They issue no command or register write and never resume the device. For safe
MMIO they temporarily increment the usage counter only if runtime PM already
reports active AND in use, and drop it with put_noidle. This briefly pins an
already-active device; it is not the old observer's no-PM-reference path.
Inactive/not-in-use/PM-disabled/non-bulk endpoints report unavailable. The PM API
contract is documented in [Linux runtime PM](https://docs.kernel.org/power/runtime_pm.html).
The old software_state node remains free of MMIO and PM references.

### One delayed acquisition

Stage the CURRENT three scripts from the source USB directory or the cap7-host
artifact's adb-out-diag directory together at /data/local/tmp/adb-out-diag/.
Owner supplies mounted debugfs. The collector still explains debugfs_not_mounted
and never mounts it. Existing /data/local/tmp/adb-out-queue-delayed.txt must be
absent; logs and symlinks are never overwritten. Before the authorized push:

```sh
/system/bin/toybox nohup /system/bin/sh /data/local/tmp/adb-out-diag/collect-adb-out-delayed.sh 45 --registers </dev/null >/dev/null 2>&1 &
```

Then start the push promptly. The log is local0600; no independent shell/adb is
needed at collection time. Default collection omits hardware_state and its PM
pin; --registers explicitly selects it. Both active bulk IN and OUT command/
hardware states bracket the existing OUT software snapshot. Success footer is
still delayed_capture_rc0/complete1. Expect out_queue_capture_version3,
command_state_version1 and hardware_state_version1, plus software_state_version2.
Unknown/missing/malformed/unavailable fields remain incomplete observations.

| Observation at the stall | Next branch |
| --- | --- |
| OUT update_polled_ok advances, update_errors/timeouts0, last status valid0-error | UPDATE completion is measured; do not keep treating missing command acknowledgement as the cure. IN unconfirmed UPDATEs remain expected under the ACK patch. |
| OUT update_unconfirmed increases while the endpoint is HS | Check speed/predicate/build/generation before assigning polled-command success. |
| update_timeouts/errors increase | Inspect the recorded status/errno and live command/link state. No resets are added by this diagnostic. |
| Hardware event count positive while delivery counters stay flat, especially stable IRQ mask/EHB | Event/IRQ delivery or unmasking lead; compare both brackets, not a single transient value. |
| Fresh hardware link differs from cached3 | Cached link state was stale. If hardware reports suspend, investigate USB bus/PHY resume independently of AP system/runtime suspend. |
| Link ON, endpoint enabled, UPDATEs complete, head still HWO/full length, no hardware events | Descriptor/DMA/receive/link boundary remains. RX FIFO and IN state help distinguish the next leg; host submissions still do not prove wire traffic. |
| Wrap counters grow with ring_resets unchanged | A real wrap was measured. Modulo enq/deq0 alone never established that. |

Focused tests check actual counter/error/timeout distinctions, wrap/reset progress,
PM gate/no register writes/ref balance, and Android default/opt-in duplex parsing/
detached output. This is a diagnostic proposal, not a physical repair result.


## Cap6: OUT reads reach DWC3; command-acknowledgement trial

On the owner-reported a2175f1e observer kernel with vendor32a238e7, cap6 has
`ep1out` started=8, trbs=8, pending=cancelled=pending_sgs=0, flags0x4009,
enqueue16/dequeue8, HWO8/IOC8/CHN0. All those fields match at419.26 and427.83s.
This is an armed software receive queue, not an empty adbd/FunctionFS read
window or exhausted255-slot ring. Flags0x4009 mean enabled, transfer-started
and resource-allocated. They do not prove hardware accepted each UPDATE:
bulk endpoints get a no-op START at enable, and normal bulk UPDATE uses
No Response mode and returns0 without polling. Whole-ring HWO counts also do
not prove which TRB is at the hardware/current request head. See the updated
`runs/mainline-adb-stall-20261027.md` for the causal limits and raw-evidence hashes.

**No proven awake-stall repair yet.** The opt-in
`dwc3-sm6115-ack-out-update-trial.patch` changes only high-speed bulk OUT UPDATE
commands under a `qcom,sm6115-dwc3` parent to the existing CMDACT polling path.
It preserves the command's resource index and reserved-parameter handling,
does not request a command IRQ, and changes no TRBs, PM policy, transfers sizes
or resets. Existing command-status/timeout/cancellation paths handle failures.
It can test or work around unacknowledged UPDATE acceptance; cap6 does not prove
that mechanism failed. A successful transfer would still have a timing confound
from polling and would not alone prove a lost-command root cause.

This experimental gadget patch is **not automatically applied by any builder**.
Apply it explicitly to a detached private `gadget.c` derived from the same clean
source as dev10. Retain2c86bef and the software-state patch. Rebuild built-in
`drivers/usb/dwc3/gadget.o` for the candidate and `debugfs.o` for observerv2;
relink Image.gz and repack the intended boot retaining its DTB, Magisk ramdisk
and cmdline. No core.h/layout, adbd, vendor, DT, config or module replacement is
required. Reusing the old Image cannot activate the trial. Full ARM64 object
compiles and focused fixtures pass; no new linked/booted candidate is claimed.
The old a2175f1e image remains unchanged and contains neither new change.

Observerv2 fixes the aggregate ownership blind spot: head HWO/remaining/status,
head-to-request match, active-window versus outside HWO, Link-TRB HWO/type/target
validity (boolean only), resource index, cached link/suspend/connection and
cached event-buffer state. It never reads controller MMIO, takes PM references,
changes queues or prints addresses/data. `event_count` is a software cached
count, not GEVNTCOUNT; `software_link_state` is cached, not a DSTS read. Scalar
IRQ/hardware updates can race this snapshot; repeat observations matter.

Queue collectorv2 accepts those fields, remains compatible with observerv1,
and now explains missing nodes using its own `/proc/self/mountinfo`:
`software_state_unavailable_reason=debugfs_not_mounted`,
`software_state_missing_or_unreadable`, or `debugfs_mount_state_unavailable`.
It never mounts anything. Cap5 was an acquisition failure due to no debugfs;
cap6 was acquired after the owner mounted it and before the owner unmounted it.
Stage all three collector scripts together, then use the delayed wrapper from
the owner's root shell before the push. It writes
`/data/local/tmp/adb-out-queue-delayed.txt`, without another shell at stall time.
The log must initially be absent. The fixture checks HUP survival/local output
and all three mount-state outcomes under cached Android mksh/awk/Toybox.

Run `test-ack-out-update.py`, `test-software-state.py` and
`test-delayed-collector.py` with the cached compiler/Android fixture tools for
these changed paths. These are behavior/diagnostic tests, not a reproduction or
qualification of the real stall. No phone operations are performed by them.


## Restored-data dogfood USB suspend fix — 2026-10-27

Removing the test wakelock exposed a missing USB activity wake vote: the daily
phone deep-suspended while USB was configured and disappeared from the host.
The actual stock kernel's `dwc3_msm_resume` calls `pm_stay_awake`; successful
low-power entry in `dwc3_msm_suspend` releases it with `pm_relax`.
`dwc3_msm_pm_suspend` rejects system suspend with EBUSY while USB is outside
low power. The published [MSM driver](https://android.googlesource.com/kernel/msm/+/97e1676798166c57bee0d36856cb662a0f30e5c0/drivers/usb/dwc3/dwc3-msm.c)
corroborates this policy; the local OEM binary establishes the A9 comparison.
Complete REA and address-preserving code/data excerpt provenance are in
`/home/user/A9-build/mainline/dogfood-usb-time-host-20261027/stock-usb-rea.json`
and `stock-usb-carrier.json`.

The existing Android USB compatibility device now registers a wakeup source.
Real UDC CONNECTED/CONFIGURED samples hold its activity vote; DISCONNECTED or
SUSPENDED releases it. Bus suspend preserves the framework's connected state
and does not emit a false disconnect. Resume reacquires the vote even when
the prior framework state was already CONFIGURED. The ordinary and release
helpers forward SUSPENDED as well as the existing states. Unplugged operation
has no USB vote, and no global test lock or stay-awake setting is restored.
The existing two-second state forwarder supplies these observations; this is
the stock activity policy through the existing compatibility module, not a
port of MSM's complete controller/PHY resume machinery.

The cumulative builder rebuilds the module against the exact current kernel
config/prepared headers and verifies its import CRCs and vermagic. It must not
inherit the old module from the binary vendor baseline. The focused test runs
the production `state_store` with stubbed PM/events, and both helper blocks run
under the cached Android shell in qemu. The ARM64 module compiles with all20
imports matching INTEG43. Full vendor replacement metadata/readback and fsck
also pass. No kernel rebuild, phone operation or runtime USB pass is claimed.

The separate 82 MB adb-sync hang remains unqualified. Stock and mainline both
omit `no_disconnect` on ADB FunctionFS, and both use it on MTP/PTP. Stock's ADB
group is system instead of shell; that affects permissions, not a demonstrated
bulk size limit. Charger descriptors, FunctionFS buffers, SG behavior and adb
compression are unchanged. The reported `request ... was not queued to ep0out`
comes from `__dwc3_gadget_ep_dequeue` failing to find a control request being
cancelled; it is not an error identifying the bulk endpoint that carries file
data. The failure on both emulated storage and `/data/local/tmp` also does not
establish a FUSE-only cause. A full-size transfer with the corrected active-USB
vote is needed before deciding whether there is another transport defect.

The local `usb-time-vendor.img` is a host integration fixture built from the
normal frozen test vendor, not a retaining daily flashing bundle. The next
dogfood build must apply its normal retaining finalization and include the
independent Wi-Fi repair. Existing dogfood2 images are not modified.

## ADB stall audit follow-up — 2026-10-27

The exact dev10 vendor already ships the original activity-vote fix above.
However, this DWC3 driver's bus-suspend callbacks do not set the exported UDC
state to `USB_STATE_SUSPENDED`; the current helper normally keeps seeing
CONFIGURED. Therefore the SUSPENDED branch is not proof that a real sleep stall
released the vote. A proposed hold-through-SUSPENDED change was withdrawn after
checking this call path. Capture actual helper/wake-source state before assigning
the failure to missing or dropped votes.

The source-confirmed fix in `dwc3-propagate-gadget-resume-error.patch` propagates
`dwc3_gadget_resume()` errors in device and OTG-device resume, rather than
reporting successful PM resume after control-endpoint startup failed. The normal
suspend source builder applies and records it. This requires a built-in kernel
rebuild; replacing the compatibility module or cherry-picking source alone does
not update the frozen dev10 boot. It improves error handling; it is not a proven
repair for the large-transfer stall or the underlying EP0 hardware failure.
`test-resume.py` reproduces the old swallowed error and tests the actual patched
function with injected start errors, plus successful/host paths.

agent's awake dev10 capture reproduces a separate large-transfer stall with
system suspend counters zero and USB runtime active/configured. The DWC3 IRQ
counter plateaus across five successive samples. Six complete adbd snapshots
show epoll/futex/ppoll/eventfd/socket waits, without a sampled endpoint-enable,
submission or filesystem wait. This does not identify a causal kernel/adbd
repair; the resume-error patch above cannot explain a stall with no suspend.

`collect-adb-stall.sh` version 2 is a read-only, one-shot phone-side snapshot
for agent. Default collection skips logs and uses builtin scalar/process-name
reads. It adds allowlisted thread roles, syscall and FD categories, eventfd
counts, FunctionFS descriptor readiness, and DWC3 endpoint `transfer_type`.
That one debugfs callback reads software flags without runtime PM or MMIO;
registers, TRB rings, hardware queues and other PM-changing reads remain
excluded. Descriptors ready, an open FD and an enabled endpoint still do not
establish that requests are queued or completing. Global `aio-nr` measures
reserved context capacity, not outstanding USB requests.

The collector invokes no host device tool and writes nothing. It never opens
endpoints, enables tracing, reads gadget serial strings, arbitrary properties,
credentials or payloads. Raw thread names, syscall arguments, FD targets and
socket inode numbers are discarded internally; output contains only diagnostic
categories, counters and kernel symbols. Missing/denied evidence is incomplete.
`--logs` adds sanitized existing log categories with separate two-second command
timeouts. New start/fast-end/end uptime fields expose collection duration.

Use a baseline `--logs`, then bounded fast snapshots through an independent
existing root channel around the next authorized temporary-file transfer,
before reconnect. Compare a successful small transfer. Repeated collection can
prevent sleep, so reserve this sampling for the awake stall. No kernel rebuild
is needed for this collector. Run `python3 scripts/mainline/usb/test-collect.py`
for the focused Android mksh/awk/Toybox fixture smoke. See
`runs/mainline-adb-stall-20261027.md` for the causal reading and limits.

## Third awake capture and the next host observation

Capture 3 identifies the previously anonymous socket reader as a sync service.
The USB worker waits on an empty eventfd while DWC3 IRQ stays flat; no file-write
wait is observed. The destination never appearing favors a failure before file
streaming, but the current kernel stacks do not locate the sync read relative
to SEND/open. No causal kernel, adbd or host fix is established.

Collector version 3 fixes a diagnostic regression: mksh's byte-at-a-time builtin
read truncates these numeric `/proc/sys` handlers after their first digit.
Only the two AIO fields now use buffered awk reads. Version 2's `1`/`6` values
are invalid, not evidence of a changed AIO limit. The Android-shell fixture now
reproduces the legacy truncation against a read-only HOST sysctl and checks the
buffered result. The measured phone snapshots still take about 5–8 seconds;
another device-only polling loop is not the next requested discriminator.

`collect-host-usb-stall.py` is prepared for the phone owner to run on the host,
using an already accessible usbmon node and an owner-selected USB sysfs device
directory. It selects the ADB interface from class/subclass/protocol and reads
only endpoint metadata. It never invokes adb, changes USB/PM state, loads a
module, changes permissions or mounts a filesystem. The binary GETX call uses
`data=NULL, alloc=0`; no URB payload is copied into its process. Output contains
only relative times and anonymous per-direction cumulative submission/completion
counts, lengths, errno and pending ages, with monitor-drop/correlation limits.
It does not emit bus/device addresses, endpoint numbers, URB tags or USB strings.

The single next capture is a bounded host metadata trace across the unchanged
large push, ending before reconnect. HCD submissions without completions point
to the host-controller/device-endpoint boundary; no further OUT submission after
small exchanges points to host/protocol backpressure; substantial successfully
completed OUT bytes rule against a host-only failure to submit those bytes.
These are HCD observations, not proof of physical bus transactions or SEND
contents. Loss and initially outstanding requests must be accounted for.
Exact owner-run instructions and interpretation are in the report. No live
usbmon read, phone access or device/kernel rebuild was performed by this worker.
Run `python3 scripts/mainline/usb/test-host-usb-stall.py` for synthetic-only
selection, zero-payload ioctl and correlation/privacy checks.

## Cap4: host work is submitted; device queue state remains unknown

The loss-free host trace submits 7,453,120 OUT bytes, completes 3,258,744 and
leaves 4,194,376 pending. This excludes a client that never submitted the data;
it does not show the gadget's request lists, TRB ownership or FunctionFS copy
completion. Cap3's USB eventfd/sync socket waits are consistent with either
DWC3 progress loss or completion/read-order starvation. No causal transfer fix
is established, and the transfer size does not prove a TRB-ring wrap.

`dwc3-read-only-software-state.patch` adds a numeric, read-only per-endpoint
`software_state` file with pending/started/cancelled requests, SG/TRB counts,
flags, ring indices and HWO/IOC/chain counts. It excludes the Link TRB and
has no MMIO, runtime-PM, payload/address output or queue mutations. The suspend
builder applies and records it. **Rebuild debugfs.o, relink the kernel and
repack the test boot** to acquire this observer; no adbd/vendor/module/DT change
is needed. It is instrumentation, not an asserted transfer repair.

The owner stages `collect-adb-out-queue.sh` together with collector v3 and runs
it once through an existing independent root channel during a stall, before
reconnect. It brackets the normal snapshot and FunctionFS copy-worker stack
scan with the software queue state. No tracing, signals, endpoint opens, mounts,
PM calls or writes. Missing software_state returns2; do not substitute the
PM-changing old TRB debugfs callback. Exact instructions, flags and decision
matrix are in the report. `test-software-state.py` checks the actual patched
callback and the one-shot script with five focused host/Android fixture groups.
Full ARM64 debugfs.c object compile also passes; no linked image or runtime
qualification is claimed.

## Original HAL implementation and tests

`build-integrated.sh` now builds and stages the USB gadget AIDL V1 HAL by
default; `--without usb` preserves the R4 USB setup. R4 already builds
FunctionFS, RNDIS and NCM into the kernel. A small external compatibility module
uses the existing R4 module ABI; the boot kernel does not need rebuilding.

The gadget core and adapter derive from PaddleStroke's
`hisense-a6l-lineageos/device/hisense/a6l/usb/gadget/` (Apache-2.0), reference
commit `ede802bcb12d3c8854b8ed0e147d6477d0ea0f9d`.
The A9 discovers its UDC at runtime, clears UDC with an empty name as upstream
configfs requires (the reference's `none` string fails on this kernel), uses the frozen Android 16 V1 AIDL
definitions included in `aidl/`, and builds against the existing Binder/NDK
cache. The official AIDL archive URL is
`https://android.googlesource.com/platform/hardware/interfaces/+archive/refs/heads/android16-release/usb/gadget/aidl.tar.gz`
(download SHA256 `c4852c19d22812c442f420b363e1503a5a7a77cb883863de7c2bb402b46c921f`).

Boot keeps R4's `sys.usb.configfs=1`, platform-init ADB binding and ACM/NCM
fallback, independently of the gadget HAL. Init also creates FunctionFS MTP/PTP
mounts. Once the existing helper sees ADB descriptors and the UDC's host state
`configured`, it changes `sys.usb.configfs` to `2`, which starts the HAL.
The HAL adopts the existing ADB+ACM/NCM binding before registering its service,
without writing UDC or deleting links. It then handles framework requests,
endpoint readiness and daemon restart rebinding. Every
request includes ADB, including NONE/charging-only. Unsupported requests,
missing kernel functions, apply failure and a readiness/bind timeout restore
ADB-only. The descriptor wait is capped at two seconds, followed by an ADB
restore wait of at most two seconds; its monitor keeps retrying ADB if the
daemon's endpoints are still absent. Composition changes briefly disconnect
and enumerate again; this does not provide uninterrupted ADB transport.

The development USB helper keeps its original UDC discovery and early fallback.
ACM/NCM debug links f8/f9 survive boot and adoption; a subsequent MTP/PTP/network
composition switch removes them normally. No custom ownership property gates
early ADB. The failed first candidate switched to configfs=2 at boot, removed
the f8/f9 backup links and disabled the old fallback before ADB was working;
its replacement early bind also depended on the undeclared
`sys.usb.a9ml.hal` property. Build c did not enumerate; the exact runtime
failure stage was not captured. This corrected flow requires coordinator testing.
Android 16 `UsbService` constructs its device manager only when
`/sys/class/android_usb` exists. Without it, a valid MTP request throws
`IllegalStateException` before calling the gadget HAL; Settings reaches the
same missing-manager check. `a9-usb-compat.ko`, loaded at `post-fs-data` before
system_server, exposes this legacy class and `android0/state`. The existing
helper forwards actual UDC state samples to it; the module emits the standard
`USB_STATE` uevent. It performs no binding, power or other hardware control.
Suspended or unreadable UDC state leaves the last state unchanged.
If polling observes a direct DISCONNECTED-to-CONFIGURED jump, the module emits
CONNECTED before CONFIGURED. Android's CONNECTED update cancels a queued
disconnect; CONFIGURED alone leaves that delayed update pending. Omitting the
intermediate event can make the framework report disconnected after the kernel
is configured, stop a working MTP selection and fall back to ADB.
The two-second helper can also miss an entire disconnect/reconnect, seeing
CONFIGURED both before and after a function switch. Android arms a fresh
five-second enumeration timeout for that switch and needs a fresh event to
cancel it. Both helper and module therefore forward confirmed CONFIGURED
samples even when unchanged. Other duplicate states remain suppressed;
repeating DISCONNECTED would keep postponing Android's debounced disconnect.
This refresh reports the real UDC state and does not treat a HAL bind as host
enumeration. Unreadable, suspended and unconfigured states cannot generate a
CONFIGURED event.

This replaces the A9Usb resource overlay and its idmap dependency. The old APK
is removed when refreshing a base vendor, including older integrated images.
The module and helper use the legacy interface already understood by the GSI,
so UDC state tracking does not depend on a resource override. A fresh boot is
required: loading the module after UsbService construction cannot populate an
already-null device manager. No Settings or `cmd` route bypasses that check.

The integrated step overlays R4's actual USB init/helper files, retaining its
other boot/session customizations. R4's original USB port example HAL remains;
there is no new Type-C/role-swap implementation. RNDIS/NCM gadget composition
is provided, but end-to-end tethering still needs the Android tethering service
and a coordinator test. MIDI/accessory/audio-source/UVC are unsupported.
This is a permissive development POC; enforcing policy is separate B4 work.

Build only USB against the integrated R4 baseline:

```sh
bash scripts/mainline/build-integrated.sh --out "$HOME/A9-build/mainline/usb-20261020/images" \
  --without sensors --without vibration --without suspend --without battery \
  --without cameras --without video --without gnss --without audio
```

This preserves baseline R4 sensors/BT/Wi-Fi/GPU; the options omit the new feature
rebuild steps. Output images contain the baseline private modem seeds and must
stay local. They do not contain the private runtime-MAC POC boot image; use the
coordinator's existing runtime identity setup for Wi-Fi.

Host check (five cases, no phone):

```sh
nix-shell -p gcc --run 'c++ -std=c++17 -Wall -Wextra -Werror -pthread scripts/mainline/usb/gadget_core.cpp scripts/mainline/usb/test_core.cpp -o /tmp/a9-usb-test'
/tmp/a9-usb-test "$(mktemp -d /tmp/a9-usb-test.XXXXXX)"
```

Coordinator phone acceptance, using the normal slot-B image path:

The framework request accepts a data function, not the final gadget composition.
Use `mtp`, `ptp`, `rndis`, `ncm`, or `none`; do not append `,adb` or request
`adb` directly through `svc usb setFunctions`. Android rejects these ADB masks
with `IllegalArgumentException` before the HAL is called. Keep USB debugging
enabled: the framework adds ADB separately, and this development HAL also
retains ADB in every applied composition. See Android 16
[argument validation](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/android16-release/core/java/android/hardware/usb/UsbManager.java)
and [ADB application](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/android16-release/services/usb/java/com/android/server/usb/UsbDeviceManager.java).

1. Boot with the new vendor and R4-compatible boot. Confirm ADB connects before
   and after framework boot. At first enumeration, R4's ACM/NCM interfaces
   should still be present. The helper then changes configfs from 1 to 2 and
   starts the HAL without another disconnect. Keep USB debugging enabled.
   Confirm `/sys/class/android_usb/android0/state` exists and follows host
   configuration, and `adb shell dumpsys usb` includes its device manager.
2. Unlock the screen. Select Settings > USB preferences > File transfer, or run
   `adb shell svc usb setFunctions mtp`. A brief disconnect is expected;
   `adb wait-for-device` must return. `adb shell 'getprop sys.usb.configfs'`
   should return `2`. Check the gadget service with
   `adb shell pidof android.hardware.usb.gadget-service.a9`.
   `adb shell svc usb getFunctions` reports the framework request; the HAL's
   `adb shell dumpsys android.hardware.usb.gadget.IUsbGadget/default` should
   show `functions=0x5 applied=1 bound=1` for MTP+ADB. Check the host interfaces
   below as well; `sys.usb.state` alone is not proof of the applied AIDL mode.
3. Host interface classes only (avoid printing USB serial descriptors):
   `lsusb -v -d 18d1:4ee2 2>/dev/null | sed -n '/bInterfaceClass/p; /bInterfaceSubClass/p; /bInterfaceProtocol/p'`.
   Expect MTP class 6/subclass 1/protocol 1 and ADB class 255/subclass 66/protocol 1.
   Open the phone in the host's MTP file manager, confirm Internal shared storage,
   and copy a small test file both directions. Confirm ADB still works.
4. Repeat for `ptp` and Settings > No data transfer (ADB stays available).
   Test `rndis` through USB tethering Settings and `ncm` if wanted.
   Restore `adb shell svc usb setFunctions none` between cases. Keep USB
   debugging enabled throughout, so every applied composition retains ADB.
5. For an observed failure, retain the coordinator's private logcat tagged
   `android.hardware.usb.gadget-service.a9`, `UsbDeviceManager`, `MtpServer`,
   and the UDC state/configfs link readbacks. Report sanitized errors only.

Host checks/builds do not establish device acceptance or guarantee recovery
from kernel/UDC faults. No worker phone operations have been performed.

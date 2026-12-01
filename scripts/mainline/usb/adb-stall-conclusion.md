# Awake HS bulk-OUT stall: cap13 conclusion

Status, 2026-10-28: **GSBUSCFG1 experiment failed; investigation stopped at the
owner's requested boundary. No causal repair is supported by these captures.**
This is a record of saved evidence, not a request for another phone operation.
Detailed run history is `runs/mainline-adb-stall-20261027.md` in the assigned
worktree. Local evidence root `E` is
`/home/user/A9-build/mainline/adb-stall-20261027`; original captures are in the
sibling `dogfood-bugs-20261027/adbstall-cap*/` directories.

## Cap13: the requested register change really took effect

All four live configuration samples (before/after, IN/OUT endpoint views) show
GSBUSCFG1=7680, **0x00001e00**: bits11:8=14 and bit 12 remains set. GSBus0 remains
0x2222000e. GCTL=0x00102000 and `config_clock_gating_disabled=0`, restoring EVT's
normal clock policy rather than retaining the rejected cap12 clock experiment.
The other recorded configuration fields match cap12. DWC3 identifies as 3.30a.
The owner reports another 64 MiB timeout 124 and restoration of dev10 daily.

The complete 2796-line delayed capture has rc0. Both stall brackets have identical
event counters. OUT clean reclaims are 548 lifetime minus 38 at the latest
successful START = **510**, with no additional cancellation skips. There are
four dequeue wraps on the 127-data-slot ring; `(8+510)%127=10`. Cap12 had 512
lifetime minus 2 at START; cap11 had 510 lifetime. The fixed quantity is thus
completions since START, not a global 512-request allocation ceiling.

Eight started OUT requests occupy exactly the eight HWO+IOC TRBs from dequeue 10
to enqueue 18. There is no pending/cancelled queue, outside-window HWO or chained
TRB. Indices, head/request correspondence and Link target/type/HWO are valid.
The head remains HWO with 16384 residual bytes. All 578 UPDATEs were polled and
acknowledged successfully; no unconfirmed command, timeout or status error.
Hardware shows HS link ON, endpoint enabled, controller running, RX FIFO empty,
no command active and no pending event bytes. Full residual/HWO does not prove
that no packet or partial DMA happened before descriptor writeback.

Lifetime event bytes copied=acked=parsed=3480; there is no discarded/overflow
event, pending IRQ backlog or event-buffer wrap. Ring position 2728 differs from
lifetime bytes because three event-buffer setups reset position. From the
pre-delay sample, 438 OUT plus 22 IN completions account for 460 AIO completions
and 1840 parsed/acked bytes. The last history sequence is OUT event, unmap,
giveback, completed event batch, new map, successful UPDATE; the next observed
OUT hardware event/ownership transition never arrives.

Mappings 580 minus 572 unmaps leave exactly eight live requests/high-water 8;
IOVA byte balance is131072=8*16384. FunctionFS allocation/queue, USB callback,
worker, AIO completion and request-free counts balance. AIO submissions 715
minus 707 notified/completed/destroyed leave eight live. There is no recorded
map/allocation/queue/slot failure or SMMU/IOMMU fault. The sampled adbd USB worker
reads an eventfd and sync thread reads a socket. These are downstream waits
consistent with outstanding USB receives, not a sampled filesystem write block.

Touch probe/bind/input registration and live input all report 1; probe error 0.
HSYNC recovery calls/errors are 0: normal probe is demonstrated, recovery is not
exercised. The battery-module update is not needed to interpret these counters.

Reproducible saved-text arithmetic and balance assertions, sanitized summary,
input hashes and history are in `E/cap13-host/`. The failed GSBus images are
preserved and marked `E/test-kernel-20261028-gsbus/REJECTED.txt`.

## What the investigation excludes, and the limits of each exclusion

| Proposed explanation | Evidence against it; remaining limit |
|---|---|
| AP suspend/runtime sleep is necessary for the awake stall | Screen-on captures have advancing uptime/no suspend and controller/glue/PHY active. LPM-off trials reproduce with live link ON. The separate sleep/resume/EP0 failure branch remains separate. |
| Host application never submitted OUT data | Cap4 usbmon has 30 submitted OUT URBs,19 successful completions and 11 outstanding, zero capture drops. Pending OUT bytes total 4,194,376. This excludes no-submission, **not all host involvement**: usbmon does not observe wire DATA/ACK/NAK/STALL or prove correct xHCI/usbfs/physical-link interaction. Cap4 and device captures are separate runs. |
| Mainline lacks SuperSpeed that stock requires | The speed lead was retracted: both relevant paths are HS. Logical throughput with compression cannot establish wire speed or a count of 16 KiB wire transactions. Stock's successful 847 MB logical push is useful parity evidence, not the identical incompressible 64 MiB workload. |
| Sync/storage write backpressure is the sampled blocking point | Sync waits on a socket; the USB worker waits on eventfd, with receives still armed below it. No sampled filesystem write block. A destination never appearing does not establish where SEND/open stopped or negate host URB submission without a protocol trace. This does not exhaust every adbd race. |
| FunctionFS failed to queue reads or io_submit exhausted slots | Eight requests are started/mapped/armed; allocation, queue, completion and notification ledgers balance without sampled queue/slot failures. Earlier lifecycle errors are unchanged during the stall. Snapshots do not exclude every endpoint lifecycle race. |
| Missing OUT UPDATE acknowledgement is sufficient cause | The ACK experiment failed; later trials have status 0/polled UPDATEs with no CMDACT, timeout or unconfirmed command. A successful command acknowledgement does not guarantee subsequent autonomous descriptor fetch or event generation. |
| USB2 LPM/L1 is necessary | Cap8 observed L1; cap9 disabled LPM and live link ON still stopped at 510. Later ON/PHY sleep-bit0 samples reproduce. This does not exclude all PHY timing or power integration bugs. |
| Exactly the second ring wrap, malformed Link target, or cancellation accounting explains 510 | Reducing 255 data slots to 127 changes wraps from two to four without changing clean completions since START. The origin/skips are measured; live head/window/Link state is valid. This rejects that simple geometry explanation, not every fetch/prefetch or ring race. |
| Software acknowledges events it never parses, or a pending event-buffer/IRQ backlog stops progress | EVT copied/acked/parsed totals agree, with no recorded discard/overflow/wrap or pending bytes. Final event batch is processed before rearm. Loss/non-generation before the instrumented hardware-event boundary remains possible. |
| A simple 512-allocation ceiling or accumulating request/DMA leak in the measured path | Lifetimes exceed512; cap13 has 548 lifetime reclaims but 510 after START. Eight balanced live requests, eight-request high-water, 131072 live IOVA bytes, matching FFS frees/work and AIO notifications; no recorded allocation or IOMMU failures. API accounting cannot establish IOTLB/cache/coherent-fabric correctness. |
| Lost eventfd publication or queued FFS completion work explains the sampled wait | Completion/eventfd/destruction counts agree; worker enter/exit and callbacks agree. Eight unfinished USB requests remain. This rejects the observed backlog/notification-loss explanation, not every possible transient software race. |
| Obvious maxpacket-alignment mismatch | Static stock/mainline inspection finds aligned OUT handling/bounce tails; the live requests are 16 KiB, integral HS 512-byte packets. No alignment patch is supported by these observations. Short-packet/ZLP sequencing on the wire remains unmeasured. |
| GCTL.DSBLCLKGTNG alone repairs the stall | Cap12 read the bit set and still stopped at 510; owner also reported a long offline startup. The late EP0 warning does not prove the startup regression's precise cause. Trial rejected. |
| GSBUSCFG1 field 7 instead of stock-style 14 alone causes it | Cap13 reads 0x1e00 in all four samples, normal clock policy, and the same 510 stop. This experiment is negative, not an untested register-write theory. |
| Touch/battery or a demonstrated adbd/vendor defect supplies a fix | Touch probes normally; HSYNC recovery was not exercised. No captured evidence supports changing adbd or the separate battery module as the USB repair. Vendor revisions across trials are not a strict single-variable A/B of every component. |

The stock DT/disassembly investigation is in `stock-hs-out-comparison.md` and
`stock-usb-speed-audit.md`, with original file/offset/address provenance. It
identified static programming differences, not a synchronized stock runtime
MMIO control. Untried TX FIFO/park settings, QCOM wrapper/clock topology and
other integration differences are leads, not evidence for another register
bundle. The upstream/A6L survey and actual-C focused checks in the run history
also did not establish an applicable causal repair.

The earlier sleep/resume branch includes EP0 unqueued-request warnings,
HS-PHY not-in-L2 and QSCRATCH restoration. Resume-error propagation is a
correctness change; neither it nor those messages explain the awake 510 stop.
They may coexist with the awake bug and must not be collapsed into one cause.

## Best remaining hypotheses and stopping point

1. **DWC3/Qualcomm HS receive, descriptor fetching/prefetching, transfer-resource
   credit or hardware event generation.** The per-START 510 signature and armed
   queue locate an observed boundary here. They do not identify a particular
   undocumented counter, a proven 512-credit leak, or the failed internal stage.
2. **DMA/IOMMU/cache/IOVA reuse visibility.** Balanced API lifetimes and no fault
   logs cannot prove that hardware sees the same descriptors/data/translations
   as software. Coherent allocation and source barriers are not bus traces.
3. **Host-gadget HS packet/short-packet/ZLP/handshake interaction.** Submitted
   URBs do not distinguish device NAKs, missing host packets, retries or an
   xHCI/gadget interaction. The stock control lacks identical wire workload.
4. **A subtler mainline queue/restart/TRB race or controller integration
   difference outside these late snapshots.** Valid stable state cannot
   reconstruct every transition that produced it; static stock differences
   alone cannot select a safe causal patch.

The supported chain is: host submitted work; the device has armed OUT receives;
reclaim/giveback/unmap/FFS/AIO cycles work until the last event; the final rearm
succeeds; no subsequent observed OUT event or ownership progress occurs.
There is no evidence for choosing a kernel, adbd, vendor or host repair now.

Current late counters are exhausted **for selecting another justified fix**,
not for all possible investigation. If explicitly resumed, a hardware-free
next probe could replay the integrated actual-C queue/prepare/kick/reclaim/
giveback path for at least 4096 completions with eight 16 KiB requests, both ring
sizes, short/zero/cancel/restart cases. Existing isolated arithmetic/map tests
do not cover that full sequence. A failure could justify a software patch;
a pass cannot model DWC3 silicon, IOTLB behavior or HS wire traffic. Synchronized
wire/controller evidence would be needed to separate the remaining hardware
and host-interaction possibilities. Neither probe is started or requested now.

No new kernel build, rebuild recommendation, collector revision or phone
capture follows this result. Failed experiments remain unpromoted. Stop.

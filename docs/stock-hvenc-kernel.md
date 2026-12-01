# Stock HVENC kernel reference: Bengal / AR50LT

2026-10-25. Host-only analysis of the saved A9 stock 4.19 kernel and vendor
firmware, reconciled with agent's rooted-slot-A captures. No device commands
or firmware execution were performed for this work. Runtime observations below
come from `/home/user/A9-build/stock-hvenc-capture-20261025/FACTS-cap1.md`
and its named traces. The measured environment is **LOS 23.2 GSI with the stock
4.19.157-perf kernel and stock vendor**, using `OMX.qcom.video.encoder.avc`.

The strongest new discriminator is **protected encoder persist**, even for a
nonsecure encoding session. Heap mask `0x200` selects ION SYSTEM_SECURE heap
ID 9; SMEM flags `0x5` mean the allocator added its secure bit. The actual ION
flags are `0x80100000`, selecting **CP_NON_PIXEL VMID 11**, not heap/VMID 9.
Stock maps this buffer through the separate nonpixel SID `0x804/0xe0` into
`[0x01000000,0x25800000)`. Mainline's ordinary NS persist allocation does not
provide that ownership or translation contract. This is a concrete discrepancy,
not proof that it caused the reset.

Capture 3 encoded the tight 320×240 NV12 case successfully for all three OMX
colors (`21`, `0x7f420888`, `0x7fa30c04`): 30 inputs/30 outputs, 10 fps,
300 kbit/s, 115200 bytes queued in a 393216-byte input allocation, no C2D and
no reset. Stock accepted that filled length; the evidence does not establish
what internal pixel layout firmware read. Mainline's surface path, 147456-byte
linear path and padded 393216-byte path all reset at first input submission.
Input layout/heap is therefore a much weaker explanation than before.

The one next experiment is the opt-in **integ30 stock-internals variant** described
at the end: protected persist placement and table ownership, measured 320×240
internal allocation floors/page rounding, and a 384 MHz encoder clock. These
three changes form one diagnostic variant; a pass would not isolate which one
was decisive. Hardware success remains untested.

## Identity and evidence rules

All `0xffffff8008...` addresses below are original stock kernel virtual
addresses, not current-mainline addresses. Image SHA256:
`2f0edd65ddb2bfb743727560e740448ae931e0b31972ac4c4e0c063a88f3ceb1`;
reconstructed symbol ELF SHA256:
`258f157ce827c8997be7e358c06b91fdcb0032d423e978c248d7f5fc858291b5`.
The address-preserving VIDC RELA analysis carrier SHA256 is
`040492d327d6737b1d959fe39fb0f3c1a03d2c88e8c0050d9c9f1fc4a8eb17c0`;
code bytes are unchanged and saved relative relocation addends restore pointer
tables. The separate ION carrier SHA256 is
`38b2b9100475d63282140dcfede2a7af97cf130d0c2b234b041bf92855d18f27`.
These carriers are static-analysis artifacts, not runnable kernels.

Saved DTB SHA256 `95e54a3f14e1dcbb4a42b5c090f3b34fd48120000d4ed09e7bb58cff6d5a74df`
(327783 bytes, boot offset 16371712) binds `qcom,bengal-vidc` through match
`0xffffff8009745728` to `bengal_data@0xffffff800a0cdee8`, version 5, AR50LT.
Only whitelisted VIDC/ION/SMMU properties were extracted. A SID/mask is not a
measured context-bank number.

The OEM-signed joined `venus.mbn` is 1792012 bytes, SHA256
`44c39a0ff5a25433626ae4b21e3267b0713cdf4c5338cdf88763489d72a3da05`,
`VIDEO.VE.6.0-00039-PROD-1`; split inputs are pinned in
[`stock-firmware.lock.json`](../scripts/mainline/video/stock-firmware.lock.json).
ELF32 little-endian Xtensa (`e_machine=94`), entry `0x0f500000`; executable
segment file offset `0x10019c`, VA `0x1000`, PA `0x0f501000`, length 686976.
REA returned `unsupported_target` for this Xtensa image. Its contents were not
decompiled or executed; no firmware instruction address or inferred internal
scratch formula is presented as established evidence.

"Stock does" below means either a cited static branch or an explicitly named
measured capture. Static helper presence does not prove it emitted a packet;
compiled control defaults do not prove userspace left instance fields at those
values. A complete runtime HFI wire stream was not captured. The reference
covers the inspected startup chain and its conditional properties; unknown
1080p firmware requirements and unsupported firmware internals remain unknown.

## Critical correction: nonsecure encoder persist is protected

The earlier broad statement that all internal buffers of a nonsecure encoder use `venus_ns` was wrong. Ordinary scratch/input/output follow the NS path; HAL persist0x200 is explicitly promoted to a protected allocation for encoder session_type0. This was visible in the saved allocator evidence and is now corroborated by the working stock capture. A session-level secure flag is not sufficient to classify every buffer.

The user supplied `/home/user/A9-build/stock-hvenc-capture-20261025/FACTS-cap1.md` and authorized the exact cap3 trace. `cap3-21.trace` lines35..50 record scratch HAL0x40/0x80/0x100 sizes0x11f000/0x5e000/0x49000 on heap mask0x02000000, SMEM flags1; persist HAL0x200 is size0x5000, heap mask0x200, SMEM flags5, IOVA0x257f0000. Capture1's persist IOVA was0x257f8000. Both ranges end below0x25800000 and are within the saved secure nonpixel pool, not the secure pixel pool. These are measured allocations in the user's working stock4.19/vendor + LOS23 GSI path, not a mainline success.

Exact four-record extraction is retained in `cap3-internal-allocations.json`; all sizes/addresses below are hexadecimal:

| HAL type | Role | Heap mask | SMEM flags | Rounded size | Measured cap3 IOVA |
|---|---|---|---|---|---|
|0x40|scratch|0x02000000|1|0x11f000|0xdf800000|
|0x80|scratch1|0x02000000|1|0x5e000|0xdfa80000|
|0x100|scratch2|0x02000000|1|0x49000|0xdfa00000|
|0x200|persist|0x200|5|0x5000|0x257f0000|

Exact static chain:

1. `set_internal_buffers@0xffffff8008dc43a0` chooses initial SMEM flags1 for a nonsecure instance (5 for a secure instance) and calls `msm_comm_smem_alloc(inst,size,alignment1,flags,HALtype,map_kernel0,smem)`. Existing Evidence `ev_bb98bc6828da4b1335da4e6fa308d48f22858950ad743e5d59caa116b5ff5213`.
2. `msm_comm_smem_alloc@0xffffff8008dba430` forwards instance+0x58 as allocator argument7 (encoder0). Helper pseudocode is retained under prior stock-buffers-rea, Evidence `ev_31ce22a03187bcb76a23ebd0257d8fa621015ab12b29134fa1538c336f03c77f`. Its wrapper supplies the resource block at core+0x1490.
3. `msm_smem_alloc@0xffffff8008e21d28`: the branch `(HALtype==0x200 && session_type==0)` enters secure allocation even when incoming SMEM secure bit2 was clear. It selects ION domain flag0x100000, ORs0x80000000, and ORs bit2 into SMEM flags, yielding ION flags0x80100000 and SMEM flags5 from initial1. For the measured resource+0xf9==false route it selects heap mask0x200 and normal page rounding; the alternate resource route can select a different heap/1MiB rounding. Request16392 becomes20480, stored at smem+0x2c and registered as that rounded length. Exact existing allocator Evidence `ev_378626602f827f4838033227a3c76049279104f1ad53d9e62ac3e577af5af906`.
4. Heap mask0x200 selects heap ID9, not VMID9. A fresh whitelisted read of the saved DTB confirms `/soc/qcom,ion/qcom,ion-heap@9`, `reg=9`, `qcom,ion-heap-type="SYSTEM_SECURE"`. No label/name property exists on that node; an unobserved kernel display name is not invented. Saved `stock-ion-dt.json` records DTB SHA256 `95e54a3f14e1dcbb4a42b5c090f3b34fd48120000d4ed09e7bb58cff6d5a74df`, offset16371712,327783 bytes, with only ION properties emitted. Heap ID25 is SYSTEM; ID10 is HYP_CMA. `ion_system_secure_heap_allocate@0xffffff8008b36d68` accepts the protected flags and delegates allocation, Evidence `ev_231685e1b952ae3ce665d587b23ead19f7c45d0566bf9c3fb026c22a19a30bde`; `ion_alloc@0xffffff8008b2f798` selects the matching heap ID, Evidence `ev_5dd4c9a794c4ca107bbbf159cc1f92e60a95ee7a067b35d8aa5258c00ef2b876`.
5. `get_secure_vmid@0xffffff8008b373b0` tests ION bit20 and returns11. Evidence `ev_20f97b9a192a66ee6e28c6238ba0680de9dc0e55f4beb428b3fbd84a1359e0cb`. This is CP_NON_PIXEL (`include/dt-bindings/firmware/qcom,scm.h:18`), not CP_PIXEL10 or CP_BITSTREAM9. `ion_system_heap_allocate@0xffffff8008b34448` derives this VMID and, for newly obtained pages, calls `ion_hyp_assign_sg`; secure-pool reuse is another path. Evidence `ev_371dd01b0d76a094282e2c7c55bc32f3dc6b1c2ae8408167422fadbb0d4d5110`.
6. `ion_hyp_assign_sg@0xffffff8008b37670` passes source VMID3 and the destination list/permissions to `hyp_assign_table@0xffffff80085edbb8`. `ion_hyp_assign_sg_from_flags@0xffffff8008b378c0`/`ion_populate_vm_list@0xffffff8008b37448` can build that list from the same secure flag bits. Evidence `ev_3cc5083306017ac717b619a15361941a32ad6bd35419a616ca917ac534be2553`, `ev_ba6bb982e98b8402bdfb8418e43f3831ffdedccdde76c68282adcf048d615101`, `ev_5363e4105ace41ec13f91b9dab0c98823e436c4967b4a82d33364cea7de66e4d`. Permissions come from the downstream VMID-permission helper; this report does not invent their numeric value.
7. `msm_dma_get_device_address@0xffffff8008e204b8` passes secure=(SMEMflags>>2)&1 to `msm_smem_get_context_bank@0xffffff8008e23a10`. With flags5 this is1. The selector rewrites secure encoder HAL0x200 to0x400, then matches secure state and buffer mask. Secure_non_pixel has mask0x480, containing0x400; secure_pixel mask0x106 does not. Exact mapping Evidence `ev_11e1ebae5dd0d4599041c6a3d238ec36878ebd33bf46e6f404bc3939be7605fd`, selector `ev_6557aeb0833cc8b6869a5ee7e03e418e931857b2b35e060070f8fbc0c03bb626`.
8. Saved DT bank `venus_sec_non_pixel` has SID0x804/mask0xe0, `qcom,iommu-vmid=11`, IOVA pool `[0x01000000,0x25800000)`, secure flag and HAL mask0x480. The measured persist IOVAs agree with that selection. A SID/mask is not a measured hardware context-bank index. Ordinary scratch remains NS with SIDs0x860/0 and0x880/0. Mapping length20480 plus a low address alone does not prove protected backing or secure page-table setup.



The exact saved DT context-bank inventory is below. Pool ends are exclusive;
`qcom,iommu-dma-addr-pool` stores start and length, not start and end. The
phandle0x18 resolves to apps-SMMU. These are static bank policies, not observed
hardware CB indices; `stock-context-banks.json` retains the whitelisted fields.

| Label | SID / mask | VMID | IOVA interval | HAL buffer mask |
|---|---|---:|---|---|
|`venus_ns`|0x860/0,0x880/0|ordinary NS|[0x70800000,0xe0000000)|0xfff|
|`venus_sec_bitstream`|0x861/4|9 CP_BITSTREAM|[0x4b000000,0x70800000)|0x241|
|`venus_sec_pixel`|0x863/0|10 CP_PIXEL|[0x25800000,0x4b000000)|0x106|
|`venus_sec_non_pixel`|0x804/0xe0|11 CP_NON_PIXEL|[0x01000000,0x25800000)|0x480|

A protected encoder persist has HALtype0x200 at allocation, then the context
selector remaps it to0x400 to match the nonpixel0x480 mask. It consequently does
not select the bitstream bank despite that bank's0x241 mask containing0x200.

## Numbered open-to-first-output sequence

This is a partial order imposed by inspected host code. Firmware replies, EBD/FBD order, count of early outputs and concurrent calls are asynchronous. It is not a reconstructed wire trace. The newly supplied stock captures corroborate particular runs only.

1. Open the encoder node. `msm_vidc_open@0xffffff8008dd99b8` allocates/zeros the instance, obtains a session ID, sets session_type0, initializes mutexes/lists/completions/vb2 queues and installs smem map/unmap operations. It calls `msm_venc_inst_init@0xffffff8008dece78` and control registration. The selected version5 default has one primary memory plane on each queue. Open then requests state3 through `msm_comm_try_state@0xffffff8008db0cc8`.
2. If the shared core is not initialized, the state machine requests core initialization. `venus_hfi_core_init@0xffffff8008e43048` initializes packetization, powers/loads/boots the selected AR50LT firmware, creates command/message/debug queues, then queues SYS_INIT, image-version query and core defaults/debug/subcache configuration as applicable. The property/default details appear below. An already initialized/shared core can skip this bootstrap; a fresh file open does not imply another firmware boot.
3. SYS_INIT_DONE is parsed by `hfi_process_sys_init_done@0xffffff8008e58d28` into host response0. `handle_cmd_response@0xffffff8008da38f0` response0 completes core+0x1388; `msm_comm_check_core_init@0xffffff8008dae300` waits and advances the core state. Stock's traced gate follows SYS_INIT completion; image-version info is asynchronous. No mandated ordering between unrelated debug/version traffic is established here.
4. Configure raw/coded formats and controls. Coded CAPTURE S_FMT (`msm_venc_s_fmt@0xffffff8008ded7e8`) requests state5, causing SESSION_INIT if not already done. `venus_hfi_session_init@0xffffff8008e49328` allocates a HFI session record, associates its client instance, installs domain/codec/session ID and queues SESSION_INIT. Instance encoder0 maps to HAL domain2, then wire domain1. SESSION_INIT_DONE becomes host response10; the handler signals that session's receipt. Controls/S_FMT may reach this point before STREAMON; it is not necessarily emitted inside STREAMON.
5. REQBUFS uses `msm_vidc_reqbufs@0xffffff8008dd69e8`→vb2_reqbufs; queue_setup records plane sizeimages/counts. It does not issue user-buffer SET_BUFFERS/REGISTER_BUFFER. Ordinary encoder memory is imported by `msm_comm_get_vidc_buffer@0xffffff8008dcf3b0`→smem map callback `msm_smem_map_dma_buf@0xffffff8008e1fc38`→`msm_dma_get_device_address`. Raw primary HAL1 and capture primary HAL2 are ordinary NS; optional extradata gets separate HAL types. Protected persist's exception is above.
6. QBUF may arrive before full streaming. `msm_comm_qbuf@0xffffff8008dbb288` marks/defer buffers until session state9. QBUF cache work precedes firmware submission. Actual userspace order determines pending-list order; the static code imposes no universal ETB-before-FTB rule. The supplied successful stock capture queues four capture buffers first.
7. The first queue's STREAMON can wait for the complementary queue. Once both are ready, `msm_vidc_start_streaming@0xffffff8008ddd750` applies the full encoder property chain, selected workmode/core callbacks, support checks and buffer requirements. Version5 lacks the versions3/4 local internal-size callback, so requirements use firmware-query fallback (`msm_comm_try_get_bufreqs@0xffffff8008dbe420`). Requirements reply completes the waiting query; record type is translated, size/count words retained.
8. Encoder startup sends output-buffer size notification, then allocates/registers scratch and persist individually from requirement count_actual; zero/absent types skip. Allocation is page rounded and each registered object has count1. Persist is protected even in the ordinary NS session. Recon setup `msm_comm_set_recon_buffers@0xffffff8008dc5370` creates host tracking nodes, not another recon DMA allocation. Encoder does not take the decoder-only DPB/secondary-output allocation branch.
9. Stock can send SESSION_CONTINUE on the applicable resume/reconfiguration route before the load/start state transition; it is not proved universal for a fresh ordinary session. State progression to9 sends LOAD_RES at state6, waits its completion, then START at state8 and waits the start completion/state9. Deferred user buffers are not submitted before that success. Selected clock/bus votes and startup overrides appear below.
10. `msm_comm_qbufs` drains deferred buffers in existing list order. Type9 capture routes through HFI ops+0x88 FTB, type10 raw through ops+0x80 ETB. These are the outer driver-operation slots, distinct from packet-builder slots. `populate_frame_data@0xffffff8008dd4788` supplies mapped address, allocation length, input filled length/data offset, timestamp ns/1000, flags and tag. Optional extra plane adds extra address/size and flag0x40. One primary NV12 allocation contains Y and UV.
11. `venus_hfi_session_etb`→`__session_etb@0xffffff8008e51cc8` selects the generic encoder packet builder `0xffffff8008e60218`, 64 bytes; FTB builder is `0xffffff8008e60390`,44 bytes. Packet field layout/initialization is already documented in `../venus29-etb-analysis-20261025/stock-etb.md`, not reanalyzed here. Queue writer `__iface_cmdq_write_relaxed@0xffffff8008e34a30` copies packet words, barriers and publishes write_idx; selected AR50LT interrupt callback runs when required. Queueing success is not firmware completion.
12. Firmware messages reach the saved message dispatcher `hfi_process_msg_packet@0xffffff8008e56098`. It selects EBD parser for0x221007 and FBD parser for0x221008, which produce host callback kinds15 and16. The IRQ/work/session-ID-to-client-pointer plumbing between the wire parser result and `handle_cmd_response` was not fully retraced; no exact interrupt batching or callback timing is asserted.
13. EBD can retire a raw input independently of output production. The host handler first recognizes owned synthetic EOS backing by returned primary address; that path frees its smem/list node. Otherwise it finds the imported raw buffer by device address, clears queued state, updates returned offset/filled length and error flags, updates recon statistics, performs applicable cache work, drops its mapping reference and completes the vb2 buffer. This does not imply one EBD per FBD or an ordering guarantee.
14. Encoder FBD uses the76-byte compressed-output response. The host finds the capture buffer by returned device address, updates bytesused/offset and timestamp(us)*1000, records returned input tag metadata, translates selected HFI flags/picture type, marks configured extradata plane length, performs capture cache synchronization, drops its mapping reference and completes vb2. Codec configuration can be a separate short FBD before the first picture; the supplied capture2 reports28-byte SPS/PPS then1504-byte IDR. Those exact sizes/order are measured examples, not protocol requirements.
15. `msm_vidc_dqbuf@0xffffff8008dd7ef0` checks queue/plane count, locks the queue and calls vb2_dqbuf nonblocking; EAGAIN remains EAGAIN. It copies downstream plane fd/offset bookkeeping into reserved slots and, for capture, fetches the saved input tags into the returned primary plane metadata. It sends no HFI command. Userspace may dequeue either ready queue and requeue buffers for continued encoding.

Open/import/start evidence: `ev_d5c298716a983c314a6f7096054d3b73ff1477f4c4cbe0137fc157aa58c4d11f`, `ev_e472f76522d4798616450ad240cf1f9ac97b70eb7451cad330be1aa37c5881cd`, `ev_eeea79d7a14ae018c7c04bdc3f6c99b288d25323e59778b043285ba5c9567d12` (prior user-buffer bundle); `ev_12deb939d88dd1e5012b1f9db246a78151ebee51b849faa7b6f63e38a5f2399b`, `ev_378626602f827f4838033227a3c76049279104f1ad53d9e62ac3e577af5af906`, `ev_31ce22a03187bcb76a23ebd0257d8fa621015ab12b29134fa1538c336f03c77f` (prior buffer bundle). Bootstrap/core gate: prior power `ev_e6fe831e38d64a8b389e3ae3a4667cef207086fd2ca446b45a71f72d044b5532`, `ev_01bd7e64190816e64f28b9dce917bd8d84c5bf6e7336989317e624660e8cfa33`.

## Commands and responses on this lifecycle

All byte sizes include headers. Session packets start `[size,type,session]`; SYS packets have the8-byte size/type header. SET_PROPERTY payloads are listed below. Ordinary user import/REQBUFS/DQBUF are host operations, not HFI registration commands.

| Command | ID | Bytes / payload | Response ID and relevant format |
|---|---|---|---|
|SYS_PC_PREP, conditional|0x10002|8|Power-collapse readiness protocol below|
|SYS_SET_PROPERTY|0x10005|16+payload; count@8, property@12|No universal per-property reply required|
|SESSION_SET_PROPERTY|0x11001|20+payload; session@8,count@12,property@16|No universal per-property reply required|
|SYS_INIT|0x10001|12; architecture1|0x20001 SYS_INIT_DONE; stock accepts>=20; error@8, number-of-properties@12|
|SYS_GET_PROPERTY image version|0x10006|16; count1,property6|0x2000a SYS_PROPERTY_INFO; count@8,property@12,version bytes@16|
|SESSION_INIT|0x10007|20; domain@12=1 encoder,codec@16=2 AVC|0x20006; stock accepts>=24; session@8,error@12,number-of-properties@16,additional words@20|
|SESSION_SET_BUFFERS internals|0x11002|32+4N ordinary addresses;32+8N output pairs; here individual internal objects N1→36|No per-object startup acknowledgement is waited by the inspected allocation helper|
|SESSION_GET_BUFFER_REQUIREMENTS|0x211009|20; count1,property0x202001|0x221009; count@12,property@16,32-byte records@20|
|SESSION_CONTINUE, conditional|0x21100d|12|0x22100d is dispatched to ignore; no per-frame receipt required|
|SESSION_LOAD_RES|0x211001|12|0x221001 exactly16; session@8,error@12; host callback9|
|SESSION_START|0x211002|12|0x221002 exactly16; session@8,error@12; host callback13|
|Encoder EMPTY_BUFFER / ETB|0x211004|64; see the 16-word ETB table below|0x221007 EBD; stock requires>=80, fields below; host callback15|
|FILL_BUFFER / FTB|0x211005|44; stream@12,offset@16,alloc@20,filled@24,tag@28,primary@32,extra@36,data@40|0x221008 FBD; encoder exactly76, decoder exactly104; host callback16|
|Encoder STOP command (V4L2), EOS branch|same ETB0x211004|64 with EOS1, zero filled length, real mapped synthetic input backing|EBD/FBD asynchronous; this is distinct from HFI SESSION_STOP|
|SESSION_STOP, streamoff|0x211003|12|0x221003; stock dispatcher selects stop-done parser|
|SESSION_RELEASE_RES|0x21100c|12|0x22100a release-res-done|
|SESSION_RELEASE_BUFFERS, teardown|0x21100b|32+4N/32+8N; response-required@24|0x22100c; host callback22 signals release receipt|
|SESSION_END|0x10008|12|0x20007 session-end-done|
|SESSION_ABORT, error/control branch|0x210001|12|0x220004 session-abort-done|

LOAD/START exact sizes are new stock-parser observations. Teardown response IDs are stock-dispatch observations; their complete length-validation branches were outside this open-to-first-output pass and are not implied to have been retraced. Flush/sequence-header/register-buffer APIs exist but are not required by the inspected ordinary encoder open-to-first-output route. No register-buffer send is invented from its API's existence. SYS_PC_PREP is a conditional power-collapse transaction (see the power section below), not a required first-frame session command.

Packet-builder addresses/IDs are in prior `stock-packets-report.md`: SESSION_INIT0xffffff8008e5f5c8, generic command0xffffff8008e5f6e8, SET_BUFFERS0xffffff8008e5f8a0, GET_REQ0xffffff8008e60510, RELEASE_BUFFERS0xffffff8008e5fc18. Prior packet Evidence `ev_ec92085b535c55834efe7380249de2027193c668b7e3f8c150e6f487d50eb684` and `ev_ca7a6fcd7562fb100edca630691e35306e333a0fb343f5827be6901197a43014`. Supplemental direct GNU disassembly `stock-session-continue.asm` shows `venus_hfi_session_continue@0xffffff8008e4b738` constructing0x21100d; no new live target or execution.

## Returned buffer fields and callback treatment

Wire EBD0x221007, `hfi_process_session_etb_done@0xffffff8008e5a918`, minimum80 bytes. Core fields: session@8,error@12,offset@16,filled_len@20,input_tag@24,primary@28,extradata@32. The stock extension reads word@36 and reconstruction/statistics words@40..72; it copies seven words@44..68 and a word@72 into its host callback payload. Their complete semantic names were not recovered; they must not be replaced by the shorter generic mainline36-byte response declaration. Status is translated through hfi_map_err_status. Host callback15 matches normal raw buffers by returned primary/extradata device-plane addresses; input-tag metadata is not the sole ownership lookup.

Wire encoder FBD0x221008, `hfi_process_session_ftb_done@0xffffff8008e5adb0`, exactly76 bytes: session@8,ts_hi@12,ts_lo@16,error@20,flags@24,mark_target@28,mark_data@32,stats@36,offset@40,alloc_len@44,filled_len@48,input_tag@52,output_tag@56,picture_type@60,primary@64,extra@68,trailing data@72. The parser reads timestamp/error/flags/stats/offset/alloc/filled/input_tag/picture/addresses; it does not forward the marks/output_tag/trailing word in this compressed branch. It synthesizes stream0/HAL output2 in its normalized callback. Decoder104-byte response has stream/view/geometry/second-tag fields and is a different branch; do not confuse that response size with decoder ETB60 or encoder ETB64.

The reused `handle_cmd_response@0xffffff8008da38f0` inlines host EBD/FBD handlers. On encoder FBD, filled length is stored at host buffer+0x3d4, offset at+0x3e8, timestamp at+0x3b0. Flags bit29 can force filled length0. Mappings include HFI0x1→downstream flag0x02000000,0x80→0x00020000,0x20→8,0x8→0x00400000,0x400→0x80,0x200→0x04000000; picture P2/B4 add0x10/0x20. These are observed downstream numeric flags, not a claim that each equals the modern upstream V4L2 flag with a similar name. Optional configured extradata plane bytesused is set to its allocation length. First codec-config FBD versus picture FBD is represented by returned flags/bytes, not a separate mandatory command.

Cache sequence: `msm_comm_qbuf_cache_operations@0xffffff8008dcee78` performs applicable cached-input clean/sync before ETB and capture preparation before FTB. `msm_comm_dqbuf_cache_operations@0xffffff8008dcf148` skips ordinary encoder raw-input cache work on completion, but encoder capture primary synchronizes offset0 through returned filled_len+data_offset; configured extra planes follow their allocation-minus-offset range. It calls `msm_smem_cache_operations@0xffffff8008e23478`, which returns early for uncached buffers. Cached op1 uses begin_cpu_access_partial TO_DEVICE then end_cpu_access_partial FROM_DEVICE in this downstream implementation. Cache op errors are logged in the callback; the shown host handler still proceeds to put/buffer-done. Exact prior mapping Evidence `ev_52e46495bd49669bbe63f912d2d7e4f8ea692581fe5ea17caaecefcdfe9fb3b9`, `ev_72390593819dff2d61d0a95cb8e92982618864577503b6e4ba6d7e1ffab30dd6`, `ev_e708f95e92748c24959f806cfe1be9789c1847d86888f9ab107aca1c83a5fa3d`.

After cache work the host calls `msm_comm_put_vidc_buffer@0xffffff8008dd0210` then `msm_comm_vb2_buffer_done@0xffffff8008da3360`. Those helper bodies were not newly decompiled, so no stronger per-call detach/free claim is made. DQBUF returns already-completed vb2 metadata and saved capture input tags; it is not the firmware-completion event itself.


## What the worked sessions do and do not fix

The two cases fix raw and coded dimensions to320×240 or1920×1080, codec AVC/H264, and choose either linear NV12 or Q128/NV12_UBWC. They do **not** fix userspace bitrate/FPS/profile/level overrides, explicit QP flags, allocator counts, extradata enablement, or firmware-returned internal requirements. No unique real stock wire trace can be manufactured from dimensions and codec alone.

There are three different kinds of default. `msm_venc_inst_init@0xffffff8008dece78` establishes initial raw Q128 (`0x38323151`), coded H264 (`0x34363248`), both320×240, frame rate `0x1e0000`=30fps in Q16, and zero extradata mask. The `msm_venc_ctrls` table separately registers86 controls. Finally, `msm_venc_s_ctrl` translates selected controls into **separate instance fields** and marks explicit actions. Control registration is not proof that all those setters ran. In particular, the compiled bitrate control64000 does not independently prove `inst+0x1948=64000`; the setter reads that field. The compiled entropy control1 translates to HFI CABAC2 if S_CTRL applies it, but the wire setter reads `inst+0x1e58`, not that control directly. The level control19 similarly requires translation. OMX can explicitly set a visible default and thereby change flags that gate property presence.

In the tables, `C(CID)` means the control object's current value; `I+off` means an instance field; `A(x,a)=ceil(x/a)*a`; `P(x)=A(x,4096)`. Vectors contain little-endian32-bit wire words, except explicit byte blobs. Property payload length excludes the20-byte SET_PROPERTY wrapper. Valid instance/session/callback and successful preceding helpers are prerequisites throughout. A helper inventory row is not a claim that it emitted a packet.

## Worked raw and capture allocations

|Case|NV12 raw sizeimage|NV12 UV offset|Q128 raw sizeimage|Ordinary AVC capture sizeimage|
|---|---:|---:|---:|---:|
|320×240|393216 (`0x60000`)|262144 (`0x40000`)|163840 (`0x28000`)|245760 (`0x3c000`)|
|1920×1080|4718592 (`0x480000`)|3145728 (`0x300000`)|3219456 (`0x312000`)|1568768 (`0x17f000`)|

These are stock **host calculators/configured sizeimage** values under the stated dimensions and ordinary rate control, not observed firmware replies. Input and capture S_FMT order/control changes may recalculate the format values. Actual imported DMA-BUF backing may be larger. All numbers are independently reproduced in `worked-geometry.json` by `derive-property-values.py`.

Linear NV12 conversion is internal0, HFI wire color2. Exact prior REA assembly `ev_7b176b2b0df055967e8dba89152b090bc906d49f6e36e8c02695ec7efeeb6749` and `ev_d366f16ab075bf4b5753ae27ca4552f0629eaff85dcde613ac8c7d713be7c418` establish the separate namespaces. Reuse the already resolved `venus29-linear-analysis-20261025/stock-layout.md`: input calculator `msm_vidc_calculate_enc_input_frame_size@0xffffff8008e73840`, Evidence `ev_e627892fb5fa6014700add07686e169ef4ff304fd3c49d582e584decbbc86a33` and corroborating assembly `ev_3b9e2f318e92b68c1276f770c1a977237121912a101566cc95542495883a4484`.

```
NV12 stride S=A(W,512)
Y scanlines=A(H,512), UV scanlines=A(ceil(H/2),256)
Y bytes=S*Yscanlines, UV bytes=S*UVscanlines
UV offset=Y bytes; sizeimage=P(Y bytes+UV bytes)
```

At320×240 this is512×512 +512×256 =262144+131072. At1920×1080 it is2048×1536 +2048×768 =3145728+1572864. One V4L2 memory plane contains the two color planes. Neither a second UV DMA registration nor an extra metadata plane follows from NV12's two color planes.

Q128 converts to internal2 and HFI wire color `0x8002`. `msm_venc_s_fmt` reports stride `A(W,128)` and full-height scanlines `A(H,32)` (384/256 and1920/1088 in the two examples). Its **allocation** branch at `0xffffff8008e73b50..0xffffff8008e73bfc` contains an extra rule: when `W<=1920 && H<=1920 && W*H<=0x1fe0ff` (equivalently area `<0x1fe100`), compute a half-height unit and double it. Assembly compares width/height to `0x780` at `...3b78/3b80`; compares area to `0x1fe0ff` at `...3b8c..3b98`; halves height at `...3b9c..3ba0`; doubles the summed size at `...3dac`. Both examples take this branch.

```
S=A(W,128); H1=ceil(H/2); H2=ceil(H1/2)
metadata strides MSY=A(ceil(W/32),64), MSUV=A(ceil(ceil(W/2)/16),64)
Yunit=P(S*A(H1,32)); UVunit=P(S*A(H2,32))
Ymetaunit=P(MSY*A(ceil(H1/8),16))
UVmetaunit=P(MSUV*A(ceil(H2/8),16))
sizeimage=P(2*(Yunit+UVunit+Ymetaunit+UVmetaunit))
```

|Half-height sizing component|320×240|1920×1080|
|---|---:|---:|
|H1/H2|120/60|540/270|
|Y/UV aligned heights per unit|128/64|544/288|
|Y bytes per unit, page rounded|49152|1044480|
|UV bytes per unit, page rounded|24576|552960|
|Y/UV metadata stride|64/64|64/64|
|Y/UV metadata heights per unit|16/16|80/48|
|Y/UV metadata bytes per unit, page rounded|4096/4096|8192/4096|
|Sum per unit|81920|1609728|
|Doubled result|163840|3219456|

Outside that small-frame condition, the same branch uses full `H` for Y and `ceil(H/2)` for UV, with each pixel and metadata component separately page rounded; sum once. Exact metadata arithmetic is retained in the prior calculator C/assembly, and the internal2 jump-table target `...3b50` is corroborated against the original ELF in `stock-layout-direct-tables.json`. These arithmetic components establish **capacity**, not an observed interlaced session, metadata byte contents, compression ratio, or the firmware's exact in-memory plane order/offsets. This calculator returns only a total; a UV offset cannot be reconstructed uniquely for actual Q128 images from its sum. Do not use the NV12 UV offset for Q128 or present a standard progressive UBWC plane layout as stock runtime evidence.

Capture calculator `msm_vidc_calculate_enc_output_frame_size@0xffffff8008e73db8` is newly retained in `property-values-rea/`, Evidence `ev_b7471958b4d1503bb6f0e3f6da21b2f80b7db89154215494d065a64819e56ec8`. For AVC:

```
AW=A(coded_width,32); AH=A(coded_height,32); area=AW*AH; MB=area/256
if internal_RC==5 or MB<=1200: n=3*area
else if internal_RC==7: n=floor(9*area/4)
else: n=floor((3*area)/2^k) * (2 if internal_RC==6 else 1)
      k=2 when MB<=36864, otherwise3
capture sizeimage=P(n)
```

At320×240, `AW/AH=320/256`, MB320, every listed RC branch gives245760. At1920×1080, `AW/AH=1920/1088`, area2088960, MB8160: normal RC0..4 gives1568768; RC5 gives6266880; RC6 gives3133440; RC7 gives4702208. These RC5/7 branches are arithmetic possibilities, not an assertion that every such mode is valid for AVC. HEVC grid can force coded512×512; the separate non-version5 HEVC path adds25%; neither modifies the stated AVC examples. No bitrate/FPS/profile-dependent factor appears in this calculator. The configured result is later sent as `0x20100c [2,capture_sizeimage]`, and used for the capture FTB allocation field; do not replace it with a mainline2MiB value.

## Payload values in the startup property chain

The following covers every direct/nested property possibility in the47-helper startup inventory, plus selected workmode and output-size calls that occur afterward. `Same` means the property has no direct dimension term once its stated controls/fields are fixed. Changes in validation/capability can still reject or normalize controls. The complete original ordering/helper VA table and all86 compiled controls follow below.

|ID|Payload length and ordered words/bytes|Compiled-default behavior or exact derivation|320×240 versus1920×1080|
|---|---|---|---|
|`0x1001` FRAME_SIZE|12, `[buffer_type,width,height]`, twice|Input type1 takes raw `I+0xf8/fc`; output type2 takes coded `I+0x238/23c`. AVC has no HEVC-grid512 override.|`[1,320,240]`, `[2,320,240]`; versus `[1,1920,1080]`, `[2,1920,1080]`. Padding in sizeimage does not replace these visible dimensions.|
|`0x2001` FRAME_RATE|8, `[2,fps_Q16]`|`I+0x199c`; initialized1966080=`30<<16`, capability checked. User-supplied frame rate can replace it.|Same; no automatic resolution-derived FPS.|
|`0x1011` SECURE|4, `[C(0x992010)!=0]`|Compiled0 explicitly sends0. Secure1 only supported for selected A/H codecs.|Same.|
|`0x202002` REALTIME|4, `[C(0x992034)!=0]`|Compiled priority1 sends1. This is REALTIME, not the different PRIORITY ID0x202003.|Same.|
|`0x1003` COLOR_FORMAT|8, `[1,HFI_color]`|NV12=2; Q128=`0x8002`. Initial stock raw choice is Q128; choosing NV12 is an explicit case assumption.|Same per chosen format.|
|`0x201002` COLOR_FORMAT_CONSTRAINTS|40, `[1,2,512,16384,512,512,512,16384,256,256]` for NV12|Raw table NV12 row `[fourcc,2,16384,512,16384,256]`; builder converts internal0. Y/UV groups are stride_multiple,max_stride,height_multiple,alignment. **Q128 has no row and skips this property.**|Same constraint vector; actual NV12 stride/heights are512/512/256 versus2048/1536/768. Constraints are not actual-plane property0x1002.|
|`0x2006008` SEQ_HEADER_MODE|4, `[C(0x990b84)!=0]`|A/H, default0 sent explicitly.|Same.|
|`0x1005` PROFILE_LEVEL|8, `[I+0x1e50,I+0x1e54]`|Profile must be nonzero. S_FMT default-profile helper sets AVC HFI profile4 when unset. Level is a separate instance field. If AVC profile control4 and level control19 are explicitly applied, translation yields `[4,0x80000]`; that is **not** proof both setters ran. No automatic profile/level selection from the example dimensions is established.|Same field expression; do not invent a level for either resolution.|
|`0x2005025` TRANSFORM_8x8|4, `[C(0x990a63)]`|AVC only, wire profile4 or0x40 only. Compiled control1 sends1 when gate matches.|Same.|
|`0x2005002` ENTROPY|8, `[I+0x1e58,3]`|AVC only. Explicit control1 translates CABAC2, yielding `[2,3]`; control0→CAVLC1. `update_entropy_mode` coerces CABAC2→CAVLC1 at profiles1/0x20. CABAC model3 is literal.|Same once profile/entropy fixed.|
|`0x2005004` RATE_CONTROL|4, `[mapped_internal_RC]`|RC0→0x1000003,1→0x1000005,2→0x1000006,3→0x1000004,5→0x1000008,6/7→0x1000001. RC4 is normalized to2. RC0 plus latency1 normalizes to1; RC1/3 forces latency1. Compiled RC control0 alone is not all real stock sessions.|Same. Internal RC2 is a vendor ABI value; do not rename it using modern standard V4L2 CQ.|
|`0x200600d` VBV_DELAY|4, `[delay_ms]`|Only internal RC1/3 and non-VP8. Control0 triggers auto value:500 below1280×720,1000 otherwise. Explicit500/1000 honored inside640×480..1280×720; outside that range auto value is used.|For CBR1/3:500 versus1000. For unmodified RC0:absent in both.|
|`0x2005038` BITRATE_SAVINGS|4, `[enable]`|Compiled C(0x992083)=3→1. For AVC:control1→1,2→0,0→(internal_RC!=0),3→1. HEVC Main10 has special control1/2 behavior.|Same.|
|`0x2005027` TIMESTAMP_RC_DISABLE|4, `[C(0x99207b)!=0]`|Compiled0 sent explicitly.|Same.|
|`0x2006012` FRAME_QP|24 bytes; known words0/1/2=`[packed_QP,255,enable_mask]`, packed_QP=I_QP OR (P_QP<<8) OR (B_QP<<16); remaining12 bytes not fully established|Only explicit `I+0x1e68 &7` or RC6. Normal untouched flags0 skip despite QP controls10/10/10. RC6 requires explicit I flag, fills missing P/B from I, enables7 (VP8 masks to3). For normal RC enable mask=explicit flags&7. Do not synthesize unknown reserved bytes.|Same QP expression; no automatic dimension term.|
|`0x2005009` QP_RANGE|64 bytes; min packedQP at+0/layer255 at+4, max packedQP at+24/layer255 at+28; other bytes not fully established|Only explicit flags `I+0x1e68 &0x18`. Vendor packed-min/max controls compiled657930=`0x0a0a0a` do **not** cause this send on untouched fresh flags0. Both stock/mainline payload lengths64, wrapper84.|Same; no proven payload-length mismatch.|
|`0x2006014` FRAME_QUALITY|16 bytes; first word `C(0x992076)`; remaining12 bytes not established by retained pseudocode|Nested image properties only HEVC/internal RC5; compiled quality95. Not emitted for either AVC case.|Absent in both AVC examples.|
|`0x2006015` IMAGE_GRID|4, `[C(0x992075)!=0]`|Nested image properties only HEVC/internal RC5, grid control default0. Other positive-grid combinations rejected.|Absent in both AVC examples.|
|`0x2005016` AU_DELIMITER|4, `[C(0x99200e)!=0]`|A/H, compiled0 sent explicitly.|Same.|
|`0x200501e` VUI_TIMING|12, `[1,internal_RC<3,1000000000]`|Only C(0x992013)!=0; compiled0 **skips**, unlike unconditional enable assumptions.|Absent for default controls; same if enabled.|
|`0x2005036` HDR|48 bytes of instance HDR data|Only HEVC with profile-control2/Main10. Data assembled from HDR control subcommands.|Absent in both AVC examples.|
|`0x2005029` VPX_ERROR_RESILIENCE|4, `[C(0x992026)!=0]`|VP8 only; compiled0.|Absent in both AVC examples.|
|`0x100b` NAL_STREAM_FORMAT|4, `[wire_NAL_format]`|A/H; compiled C(0x990b7b)=0 maps1/startcode. Control3 can map0x10 subject to bitstream-restriction gate; use retained helper for nondefault normalization/rejection.|Same; default1.|
|`0x200500e` SLICE_CONTROL|8, `[mode,size]`|Compiled slice-mode0 gives `[1,0]`. Explicit mode1→HFI2/MB count from0x9909dc; mode2→HFI3/byte count from0x9909db. FPS<=60, internalRC∈{1,3,6}, AVC width>=192,height>=128 required before explicit controls are honored; otherwise normalized single. Capability minimum slice size can enlarge requested amount.|Default `[1,0]` in both. MBs300 versus8160 enter explicit-mode calculations; byte slicing depends on current bitrate/FPS/capability.|
|`0x2005003` LOOP_FILTER|12, `[translated_C(0x990a6a),C(alpha),C(beta)]`|Mode-control0/1/2→HFI3/1/2. Compiled mode0,alpha0,beta0 yields `[3,0,0]`. Alpha/beta are signed32-bit.|Same.|
|`0x200500d` INTRA_REFRESH|8, `[mode,mb_count]`|Only RC1/3. RandomR>0 yields count=ceil(frame_MBs/R), mode5; else cyclic count directly, mode5. Zero count normalizes `[1,0]`. Both controls compiled0.|For defaultRC0 absent; default controls withCBR `[1,0]`. Random count=ceil(300/R) versusceil(8160/R).|
|`0x200501c` LTR_MODE|12, `[1,C(0x99201b),1]`|A/H, RC∈{1,3,6}, positive count within capability. Count0 default skips.|Absent default; same when enabled.|
|`0x2005026` HIER_P_MAX_LAYERS or `0x200502f` HYBRID_HIER_P|4, `[derived_max_layers]`|A/H. Calls hybrid eligibility first. Max-layers default0 follows normal ID0x2005026 with0. Hybrid-enabled path uses0x200502f; do not send both unconditionally.|Same control expression; hybrid capability gates can depend on session.|
|`0x200600b` HIER_P_ENH_LAYERS|4, `[max(0,current_layers-1)]`|A/H, nonhybrid, current layers<=max. Both controls default0→0 is still sent.|Same.|
|`0x200600f` BASE_LAYER_PRIORITY|4, `[C(0x99202f)]`|Only max-layers>0; compiled max0 skips, compiled priority0.|Same.|
|`0x2006002` IDR_PERIOD|4, `[1]`|A/H, literal1 independent of compiled GOP control.|Same.|
|`0x2006003` INTRA_PERIOD|8, `[P_count,B_count]`|Controls default59/0; `msm_venc_decide_bframe` and `msm_venc_adjust_gop_size` may modify them based on RC/latency/hierarchy/all-intra features. Ordinary unchanged controls `[59,0]`; do not assert for overridden session.|Same if controls remain unchanged; no fixed resolution-derived GOP.|
|`0x2005037` ADAPTIVE_B_FRAMES|4, `[1]`|Nested only if resulting B_count!=0; defaultB0 skips.|Same gate.|
|`0x2005017` ASPECT_RATIO|8, `[C(SAR_width),C(SAR_height)]`|Both must be nonzero; compiled0/0 skips.|Same; visible dimensions do not imply SAR values.|
|`0x200501d` VIDEO_SIGNAL_INFO|28, `[present,video_format,full_range,color_description_present,primaries,transfer,matrix]`|Starts zeroed. If `I+0x1f58==-1 && C(colorspace)==0`, sends all zeros. Otherwise starts `[1,2,C(range),0,0,0,0]`; if colorspace!=0 sets description1 and copies colorspace/transfer/matrix. Compiled controls colorspace0,range0,transfer6,matrix5 do not by themselves establish the sentinel field.|No dimension term. With default color0, either zero-vector or `[1,2,0,0,0,0,0]` depending on separate field; don't assume BT709 just because1080p.|
|`0x2005031` VBR_FRACTION|4, `[0]` or `[1]`|No configured layer bitrate:0, then normal target. Configured hierarchy bitrate fractions:1 and per-layer targets. Compiled all layer percentages0 skip per-layer path.|Same control expression.|
|`0x2006001` TARGET_BITRATE|8, `[bitrate,layer_id]`|Normal `[I+0x1948,255]`; table bitrate64000 is only a control default; explicit setter stores it. AVC CABAC bitrate can be capped by capability before send. Per-layer path derives each rate from percentages and total bitrate, with layer indices. Never infer rate from resolution.|Same if rate fixed; unknown userspace override in both.|
|`0x3007002` VIDEO_CSC|80 bytes: first word C(CSC-enable), matrix/clamp/bias arrays copied from chosen constant/custom matrix; full chosen bytes require matrix selection|A/H; compiled CSC-enable0 skips. Custom-matrix control0 also default. Matrix/color restrictions in retained C; inactive here.|Absent for default controls; no invented1080p matrix.|
|`0x2005040` CHROMA_QP_OFFSET|8 bytes; retained pseudocode establishes initial zero word but not all sent bytes|Requires control-12, HEVC/RC0 and further instance/color/resolution gates; compiled control0 skips. No AVC send.|Absent in both AVC examples.|
|`0x2006010` BLUR_RESOLUTION|12, `[1,width,height]`|Default C(0x992039)=0→`[1,0,0]`. Control2 uses current raw input dimensions before running; other nonzero controls encode width=`(ctrl>>16)&0x7fff`, height=`ctrl&0xffff`, subject to restrictions.|Default same. Control2 uses320/240 versus1920/1080.|
|`0x2205003`, `0x2205006`, `0x2205008`, `0x220500a`, `0x220500b` EXTRADATA|8 each, `[enable,property_id]`|Mask0 explicitly disables0x2205003 and0x2205008; HEVC also0x220500a. Mask bit1 enables0x2205003/6; bit2 enables0x2205008; HEVC bit3 enables0x220500a; bit4 enables0x220500b unless hier-max>1 clears bit4 and disables it.|AVC mask0 sends `[0,0x2205003]`, `[0,0x2205008]` at both sizes. Optional extra-memory plane requires configured extra enable/plane count.|
|`0x201006` INDEX_EXTRADATA|8, `[value,index]`|Only CVP extradata mask bit4 via skip-ratio helper; capture/CVP frame-rate controls feed index/value computation. Numeric index and nested ratio semantics remain unresolved in the retained evidence; no exact enabled wire vector claimed.|Absent for mask0 in both.|
|`0x2003` OPERATING_RATE|4, `[I+0x1970]`|Only core CVP-internal flag!=0. Selected Bengal common-data `qcom,cvp-internal=0`, so skip. Instance starts30fpsQ16.|Absent selected path.|
|`0x201001` BUFFER_COUNT_ACTUAL|12, `[type,count_actual,count_min]`, input then output|Input `[1,I+0xe8,I+0xe0]`, output `[2,I+0x228,I+0x220]`; superframe control>0 multiplies actual count. Framework/vb2/requirements determine counts, **not** table count-control1.|No unique count determined from either dimension.|
|`0x3007001` ROTATION|8, `[rotation,flip]`|Rotation control0/90/180/270→HFI1/2/3/4; flip helper uses horizontal/vertical controls. Default0/0/0 yields identity `[1,1]`.|Same; overriding rotation can request VPE reallocation.|
|`0x2005039` LOSSLESS|4, `[1]`|Only internalRC7; otherwise absent. Compiled ordinaryRC0 skips.|Same gate.|
|`0x1015` WORK_MODE|4, `[mode]`|After property chain. Encoder mode1 when latency byte!=0, else internalRC∈{0,2,4,5}→2, other→1. Selected AR50LT callback at0xffffff8008e61c40. Workroute callback is null; no Iris route send inferred.|Same; ordinary unmodifiedRC0/latency0→2, CBR1/3→1.|
|`0x2005022` LOW_LATENCY|4, `[1]`|AR50 callback emits only for encoder workmode1. Do not add unconditional0 for mode2.|Same mode gate.|
|`0x20100c` OUTPUT_BUFFER_SIZE|8, `[2,capture_sizeimage]`|After requirements and before internal allocation/load/start; derives configured capture sizeimage above.|Ordinary `[2,245760]` versus `[2,1568768]`; RC-dependent variants above.|

The no-wire helpers are `update_entropy_mode`, `update_bitrate`, `decide_bframe`, and `handle_all_intra_restrictions`. Nested `enable_hybrid_hp` computes state without a direct property; `set_all_intra_preconditions` also updates controls. A nondefault HEVC image setup, HDR/CSC payload, chroma-offset case or enabled CVP ratio cannot be replaced by an all-zero blob based only on these dimensions. Their inactive gates are established; unproved active payload bytes are marked explicitly instead of being fabricated. Runtime keyframe/LTR-mark/LTR-use actions exist in S_CTRL but are not automatically called by this startup chain; their control defaults do not imply startup packets.

## New translation details

`msm_comm_v4l2_to_hfi@0xffffff8008d9ccf8`, new REA `ev_6e7432b1b72181ddbfb3e18eee65cf2b61302d7698c02a5e4bf36e2677e7afa5`, establishes AVC profile0→1,1→0x20,2→2,4→4,15→8,16→16,17→0x40 (other/default→4); entropy0→1,nonzero→2; and table-driven level/filter conversions. Direct constant reads of carrier and original ELF match byte-for-byte in `property-translation-tables.json`: H264 level indices0..19→`1<<index`, index20→0; loop-filter0/1/2→3/1/2. Thus control19→0x80000, not literal19; the max table value is not a proof of a live level selection. HEVC level0..12→`1<<index`,13→0, and its tier control's translated result is ORed into the level word at bit28 by S_CTRL.

`msm_venc_set_default_profile@0xffffff8008dee718`, new REA `ev_af43eee1a6a16605a97d96d11de587561586fe1fc0231ee27aeaabe90fae0e84`, writes only the profile field: AVC4, HEVC/VP8 1. It does not initialize an entropy/level/bitrate field from their control table. Its pseudocode has no reliable C return signature; the observed store is the bounded conclusion.

## Internal requirements, allocation, rounding and unknowns

Resource version5 does **not** install the local internal-size calculator used by versions3/4. `msm_vidc_init_buffer_size_calculators@0xffffff8008e71910` and `msm_comm_try_get_bufreqs@0xffffff8008dbe420` select firmware-query fallback. This is separate from the raw/capture S_FMT calculators above, which do run in the format path. Firmware returns per-type requirements; the 320×240 Capture 3 allocation list is measured above, while 1080p firmware requirements remain unmeasured and cannot be computed from a static local version3/4 formula.

|HAL type|HFI wire type|Meaning|Source of exact allocation requirement|
|---|---:|---|---|
|0x40|6|scratch|Firmware requirement size/count; absent or zero size skipped|
|0x80|7|scratch1|Firmware requirement size/count; absent or zero size skipped|
|0x100|8|scratch2|Firmware requirement size/count; absent or zero size skipped|
|0x200|4|persist|Firmware requirement size/count; absent or zero size skipped|
|0x400|5|persist1|Firmware requirement size/count; absent or zero size skipped|

`get_hfi_buffer@0xffffff8008e5f990` establishes these mappings. `set_internal_buffers@0xffffff8008dc43a0` allocates requirement word5(count_actual) objects from word1(size). `msm_smem_alloc@0xffffff8008e21d28` page-rounds ordinary nonsecure requested length and alignment; `set_internal_buf_on_fw@0xffffff8008dd4a50` registers each object separately with count1, device address=`smem+0x18`, buffer size=`smem+0x2c` (the rounded length). Existing scratch/persist retention/reuse can avoid fresh allocations. The nonsecure encoder persist exception is protected and page rounded on the measured resource route, as established above; other secure-resource routes can use larger alignment. Retained Evidence `ev_bb98bc6828da4b1335da4e6fa308d48f22858950ad743e5d59caa116b5ff5213`, `ev_378626602f827f4838033227a3c76049279104f1ad53d9e62ac3e577af5af906`, sizing-selection `ev_4c0157a174605e9883c2fb5cca76f07c458c244a35c5a78c8b27dda3aef079cf` / `ev_020f532319aa0a64271427e4bb54ef0745d62b84321751ce5930f85067eaf93b`.

For illustration **only**, applying the stock nonsecure rounding rule to the mainline integ29 reply6=1175296,7=366640,8=147712,4=16392 gives1175552,368640,151552,20480 respectively. Those are not recovered stock-session requirements and should never be used as a claimed stock320 or1080 internal allocation table. Type4=16392 describes one persist requirement, not the total internal allocation. Type5 remains firmware dependent too. Recon `msm_comm_set_recon_buffers@0xffffff8008dc5370` allocates32-byte host tracking nodes per output count, not separate encoder recon DMA memory or SET_BUFFERS.


## Full helper ordering, gates and original evidence addresses

This is the prior complete helper inventory, reused with the corrected NV12 conversion and the value qualifications above. Rows are helpers, not an assertion of 47 emitted packets. Four helpers make no direct send; conditional helpers can make zero or several sends.

|Helper / exact VA|Property ID(s), hex|Payload bytes|Condition and default evidence|
|---|---|---|---|
|update_entropy_mode `0xffffff8008e199e8`|none|0|AVC baseline/constrained-baseline and CABAC request coerces entropy field toCAVLC; no wire call.|
|update_bitrate `0xffffff8008df4a38`|none|0|AVC CABAC bitrate capped by capability; no wire call.|
|set_frame_size `0xffffff8008dfe3a0`|1001|12x2|Input type1 then output type2, width/height from formats. HEVC image-grid output can become512x512. Current formats, not fixed defaults.|
|set_frame_rate `0xffffff8008df56b0`|2001|8|Output type2,fpsQ16; validates capability. Instance initializes30fps.|
|set_secure_mode `0xffffff8008dff538`|1011|4|Sends bool(securectrl). Defaultctrl0=>explicit0; secure1 accepted onlyA/H.|
|set_priority `0xffffff8008dffe80`|202002|4|Sends bool(priorityctrl). Defaultctrl1=>1.|
|set_color_format `0xffffff8008dfee78`|1003 +201002|8 +40|Inputtype1,color enum always; constraints only if inputfourcc found in4-row table (QP10,Q512,NV12,NV21). DefaultQ128 UBWC absent constraints table; NV12 comparison requires constraints.|
|set_sequence_header_mode `0xffffff8008e0ed88`|2006008|4|A/H; prependSPS/PPS bool control, default0 stillsent.|
|set_profile_level `0xffffff8008e00620`|1005|8|profile field mustnonzero; sends profile,level. S_FMT defaultprofileAVC4,HEVC1; userspace mayoverride. Table defaultlevelsAVC19/HEVC12 are controls, not automatically wire enum values.|
|set_8x8_transform `0xffffff8008e14760`|2005025|4|AVConly andHFIprofile4/0x40. Control default1; profiles outside gate skip.|
|set_entropy_mode `0xffffff8008e0ab50`|2005002|8|AVConly, sends[instanceentropy,3CABACmodel]. Tabledefaultentropy1 translated byS_CTRL; baseline cancoerceCAVLC.|
|set_rate_control `0xffffff8008e03d48`|2005004|4|InstanceRC->wire mapping describedabove; RC1/3 forcelatency1. Defaultfield0=>VBR_CFR unlesschanged.|
|set_vbv_delay `0xffffff8008e04448`|200600d|4|OnlyinternalRC1/3,notVP8. ctrl500/1000 honored in640x480..1280x720; otherwise/default0 chooses500below1280x720,1000otherwise. Not a VBR defaultsend.|
|set_bitrate_savings_mode `0xffffff8008e0c710`|2005038|4|Sendsderivedenable; ctrl default3=>1. ctrl1/2 HEVCprofile2 exceptions, ctrl0 mayautoenable outsideRC0. Exactbranches inC; not simplyctrlboolforallvalues.|
|set_input_timestamp_rc `0xffffff8008e04cb0`|2005027|4|Sendsbool(timestampRCdisablectrl), default0=>0.|
|set_frame_qp `0xffffff8008e05450`|2006012|24|ExplicitI/P/Bflags&7 orRC6OFF. PacksQPs; layerID255,enablebits. Untouchedflags0 andnormalRC skip despitectrlQPdefault10. OFF requiresIflag andfillsmissingP/BfromI.|
|set_qp_range `0xffffff8008e063c0`|2005009|64|Explicitflags&0x18 only. packedmin@0,layer255@4,max@24,layer255@28. Defaultfreshflags0skip. Mainlinealso64B; no sizemismatch.|
|set_image_properties `0xffffff8008e07790`|nested|see below|EncoderHEVConly. CQinternalRC5 runsquality/grid andallintraconstraints; nonCQ positivegrid rejected; ordinaryHEVCgrid0skip.|
|set_au_delimiter_mode `0xffffff8008e0f550`|2005016|4|A/H,boolctrl; default0 explicitlysent.|
|set_vui_timing_info `0xffffff8008e15238`|200501e|12|A/H butonlyctrl0x992013!=0. Default0skip. Enabled payload[1,RC<3,1000000000].|
|set_hdr_info `0xffffff8008e185c0`|2005036|48|HEVConly,profilecontrol==2(Main10); ordinaryHEVCdefault0skip. PayloadinstanceHDRdata.|
|set_vpx_error_resilience `0xffffff8008e11240`|2005029|4|VP8only,boolctrl default0; skipA/H.|
|set_nal_stream_format `0xffffff8008e15a28`|100b|4|A/H; controldefault0->1(startcode). Control3 maymap0x10 absentbitstreamrestriction, othercontrolsnormalized/rejected asC shows.|
|set_slice_control_mode `0xffffff8008e0b040`|200500e|8|A/H. Defaults[1single,0] stillsent. ExplicitMB/byteslice onlywithinfps/resolution/RCcapability constraints; gatesoutside supportedmodes normalize single. RC1/3/6 are candidateallowedset.|
|set_loop_filter_mode `0xffffff8008e0e000`|2005003|12|A/H,[translatedmode,alpha,beta]; defaultsctrl[0,0,0], modeconvertedbyv4l2_to_hfi.|
|set_intra_refresh_mode `0xffffff8008e0bc40`|200500d|8|OnlyRC1/3. Random/cyclicMBcontrols default0=>[1NONE,0]. Nonzero randomconvertedviaframeMBcount,cycliccountdirect; noVBRsend.|
|set_ltr_mode `0xffffff8008e16510`|200501c|12|Countctrl>0, A/H,RCmask{1,3,6},countwithincap. Defaultcount0skip; enabled[1,count,1].|
|set_hp_max_layer `0xffffff8008e10778`|2005026 or200502f|4|A/H. Callsenable_hybrid_hp first; defaultmaxlayers0 emits0, normalbranchID2005026; hybridbranchID200502f. Notallhierhelpersrequirelayers>0.|
|set_hp_layer `0xffffff8008df7dd0`|200600b|4|A/H,nonhybridfield0; currentlayers<=maxlayers required. Payloadmax(0,currentlayers-1); default0emits0.|
|set_base_layer_priority_id `0xffffff8008df8ce8`|200600f|4|Onlymaxlayersctrl>0; defaultmax0skip. Basepriorityctrldefault0.|
|decide_bframe `0xffffff8008e01168`|none|0|UpdatesBframe/control state usingcapability,codec,RC,latency/otherfeatures; no directwireproperty. RequestedBdefault0; do notassumeallcontrolsunchanged.|
|set_idr_period `0xffffff8008e00c68`|2006002|4|A/H; literal1 sent. Mainline literal0 is a concretevaluedifference.|
|set_intra_period `0xffffff8008df3848`|2006003 +2005037|8 +4|P/Bcounts afterGOPadjustment. DefaultP59,B0 controls; maychangebyfeatures. AdaptiveBframes literal1 onlyifresultingBnonzero.|
|set_aspect_ratio `0xffffff8008e171c0`|2005017|8|A/H andbothSARwidth,heightnonzero. Defaults0,0skip.|
|set_video_signal_info `0xffffff8008e11a00`|200501d|28|A/H sendszeroedderivedsignalstruct. Colorctrl0=unspecified; rangeinstancefield-1+unspecifiedcolors sendsdisabled; otherwisepresent1,format2,rangefromctrl; color-descriptionsetonlynonzerocolorctrl. Not allfieldsfixeddefaults.|
|set_layer_bitrate `0xffffff8008df98d0`|2006001 +2005031|8 perlayer +4|Onlyconfiguredhierlayerbitrates; validateslayercounts andpercentages, setsinstanceenable. Defaultsallpercentages0 skip perlayer. EnabledVBRfraction1.|
|set_bitrate `0xffffff8008df4d90`|2005031 +2006001|4 +8|Ifperlayerbitrateinstancefield0: sendsVBRfraction0 then[targetbitrate,layer255]. Defaultbitratectrl64000; instancevaluecanbeoverridden/cappedearlier.|
|set_video_csc `0xffffff8008e13938`|3007002|80|A/H andCSCenablectrl!=0, thenchosenmatrix/color/gates. DefaultCSCenable0skip; custommatrixctrlalso0.|
|set_chroma_qp_offset `0xffffff8008e0d518`|2005040|8|OnlysentinrestrictedHEVC/RC0/color/instanceflags cases whenchromaoffsetctrl==-12. Defaultctrl0skip. Exactnestedprofile/resolution gatesinC, not assertedactive.|
|set_blur_resolution `0xffffff8008dfbfa8`|2006010|12|Sends[type1,width,height]; defaultctrl0=>[1,0,0]. Control2usesinputresolution exceptinvalidrunningstate; othernonzerocontrolscheckrestrictions.|
|set_extradata `0xffffff8008e18d80`|2205003/2205006/2205008/220500a/220500b|8each|Maskinitialized0=>explicitdisable2205003,2205008 (+220500aforHEVC). Bits1/2/3/4 enableselectedstats/extra;220500b mayclearbit4whenhiermax>1. Payload[enable,propertyID].|
|set_cvp_skipratio `0xffffff8008dfd338`|nested201006|8|Onlyextradatamaskbit4, defaultmask0skip. Wrapperusescapture/CVPfps tobuildindexextra; genericindexhelperID201006. Numericindexsemanticsnotfullyrecovered.|
|set_operating_rate `0xffffff8008df7268`|2003|4|OnlycoreCVP-internalflag!=0; selectedBengalcommon-dataqcom,cvp-internalvalue0, so skip selecteddefault. Instanceinitial30fpsQ16.|
|set_buffer_counts `0xffffff8008dff098`|201001|12x2|Input1 thenoutput2:[type,countactual,countmin]. Countsderivedfromvb2/framework/capabilities, notctrlcountdefaults1; superframecanmultiplyactualcount.|
|set_rotation `0xffffff8008e12aa0`|3007001|8|Sendsrotationenum1/2/3/4 for0/90/180/270 plusHFIflip. Defaultrotation0,flips0 =>identity enums[1,1]; maysetinstanceVPEreallocflagbeforestart.|
|set_lossless `0xffffff8008e19658`|2005039|4|OnlyinternalRC7=>literal1. NormalRCskip.|


Exact source-path index: `venus-causality-20261024/stock-properties/inventory-index.json`; nested helpers and registration/S_CTRL are in the same directory. The original table’s unresolved NV12 enum/constraints gap is superseded by the geometry section of this report. Table level19 and bitrate64000 are control defaults; they are not proof of instance wire fields.


## All 86 compiled encoder controls

Direct constant table `msm_venc_ctrls@0xffffff800a0d60f0`, 120 bytes per row; raw records and flags/skipmasks are in the retained `control-defaults.json`. Addresses below permit byte-for-byte reproduction. Menu values use the stock ABI. The registration code creates V4L2 controls without proving S_CTRL applied their defaults to every separate instance field. Setting the same visible default explicitly can therefore have a different send gate (especially QP flags).

|CID|Name|Compiled default|Min..max; step|Record VA|
|---|---|---:|---|---|
|`0x992fff`|Invalid control|0|0..0; 1|`0xffffff800a0d60f0`|
|`0x9909cb`|Intra Period for P frames|59|0..268435455; 1|`0xffffff800a0d6168`|
|`0x990b5a`|HEVC I Frame Quantization|10|0..127; 1|`0xffffff800a0d61e0`|
|`0x990b5b`|HEVC P Frame Quantization|10|0..127; 1|`0xffffff800a0d6258`|
|`0x990b5c`|HEVC B Frame Quantization|10|0..127; 1|`0xffffff800a0d62d0`|
|`0x990b58`|HEVC Quantization Range Minimum|657930 (`0xa0a0a`)|0..8355711; 1|`0xffffff800a0d6348`|
|`0x990b59`|HEVC Quantization Range Maximum|657930 (`0xa0a0a`)|0..8355711; 1|`0xffffff800a0d63c0`|
|`0x9909ca`|Intra Period for B frames|0|0..1; 1|`0xffffff800a0d6438`|
|`0x980927`|CAPTURE Count|1|1..64; 1|`0xffffff800a0d64b0`|
|`0x980928`|OUTPUT Count|1|1..64; 1|`0xffffff800a0d6528`|
|`0x9909e5`|Request I Frame|0|0..0; 0|`0xffffff800a0d65a0`|
|`0x9909ce`|Video Bitrate Control|0|0..5; 0|`0xffffff800a0d6618`|
|`0x992076`|Compression quality|95|0..100; 1|`0xffffff800a0d6690`|
|`0x992075`|Image grid size|0|0..512; 1|`0xffffff800a0d6708`|
|`0x992077`|Frame Rate|1966080 (`0x1e0000`)|65536..62914560; 1|`0xffffff800a0d6780`|
|`0x9909cf`|Bit Rate|64000|32000..1200000000; 1|`0xffffff800a0d67f8`|
|`0x990a65`|Entropy Mode|1|0..1; 0|`0xffffff800a0d6870`|
|`0x990a6b`|H264 Profile|4|0..17; 0|`0xffffff800a0d68e8`|
|`0x990a67`|H264 Level|19|0..19; 0|`0xffffff800a0d6960`|
|`0x990aff`|VP8 Profile|0|0..0; 0|`0xffffff800a0d69d8`|
|`0x992014`|VP8 Profile Level|4|0..4; 0|`0xffffff800a0d6a50`|
|`0x990b67`|HEVC Profile|0|0..2; 0|`0xffffff800a0d6ac8`|
|`0x990b68`|HEVC Level|12|0..12; 0|`0xffffff800a0d6b40`|
|`0x990b6a`|HEVC Tier|1|0..1; 0|`0xffffff800a0d6bb8`|
|`0x980922`|Rotation|0|0..270; 90|`0xffffff800a0d6c30`|
|`0x9909dd`|Slice Mode|0|0..2; 0|`0xffffff800a0d6ca8`|
|`0x9909db`|Slice Byte Size|512|512..150000000; 1|`0xffffff800a0d6d20`|
|`0x9909dc`|Slice MB Size|1|1..36864; 1|`0xffffff800a0d6d98`|
|`0x99200d`|Random Intra Refresh MBs|0|0..129600; 1|`0xffffff800a0d6e10`|
|`0x9909d6`|Cyclic Intra Refresh MBs|0|0..129600; 1|`0xffffff800a0d6e88`|
|`0x990a68`|H.264 Loop Filter Alpha Offset|0|-6..6; 1|`0xffffff800a0d6f00`|
|`0x990a69`|H.264 Loop Filter Beta Offset|0|-6..6; 1|`0xffffff800a0d6f78`|
|`0x990a6a`|H.264 Loop Filter Mode|0|0..2; 0|`0xffffff800a0d6ff0`|
|`0x990b84`|Prepend SPS/PPS to IDR|0|0..1; 1|`0xffffff800a0d7068`|
|`0x992010`|Secure mode|0|0..1; 1|`0xffffff800a0d70e0`|
|`0x992011`|Extradata Type|0|0..30; 0|`0xffffff800a0d7158`|
|`0x992013`|H264 VUI Timing Info|0|0..1; 1|`0xffffff800a0d71d0`|
|`0x99200e`|AU Delimiter|0|0..1; 1|`0xffffff800a0d7248`|
|`0x99201c`|H264 Use LTR|0|0..1023; 1|`0xffffff800a0d72c0`|
|`0x99201b`|Ltr Count|0|0..10; 1|`0xffffff800a0d7338`|
|`0x99201d`|H264 Mark LTR|0|0..9; 1|`0xffffff800a0d73b0`|
|`0x990b5f`|Set Hier layers|0|0..6; 1|`0xffffff800a0d7428`|
|`0x992078`|Set Hier max layers|0|0..6; 1|`0xffffff800a0d74a0`|
|`0x990b5e`|Set Hier coding type|1|1..1; 0|`0xffffff800a0d7518`|
|`0x990b60`|Set layer0 QP|51|0..51; 1|`0xffffff800a0d7590`|
|`0x990b61`|Set layer1 QP|51|0..51; 1|`0xffffff800a0d7608`|
|`0x990b62`|Set layer2 QP|51|0..51; 1|`0xffffff800a0d7680`|
|`0x990b63`|Set layer3 QP|51|0..51; 1|`0xffffff800a0d76f8`|
|`0x990b64`|Set layer4 QP|51|0..51; 1|`0xffffff800a0d7770`|
|`0x990b65`|Set layer5 QP|51|0..51; 1|`0xffffff800a0d77e8`|
|`0x990b7c`|Set layer0 BR|0|0..100; 1|`0xffffff800a0d7860`|
|`0x990b7d`|Set layer1 BR|0|0..100; 1|`0xffffff800a0d78d8`|
|`0x990b7e`|Set layer2 BR|0|0..100; 1|`0xffffff800a0d7950`|
|`0x990b7f`|Set layer3 BR|0|0..100; 1|`0xffffff800a0d79c8`|
|`0x990b80`|Set layer4 BR|0|0..100; 1|`0xffffff800a0d7a40`|
|`0x990b81`|Set layer5 BR|0|0..100; 1|`0xffffff800a0d7ab8`|
|`0x992026`|VP8 Error Resilience mode|0|0..1; 1|`0xffffff800a0d7b30`|
|`0x99202f`|Set Base Layer Priority ID for Hier-P|0|0..63; 1|`0xffffff800a0d7ba8`|
|`0x990a6d`|SAR Width|0|0..7680; 1|`0xffffff800a0d7c20`|
|`0x990a6c`|SAR Height|0|0..7680; 1|`0xffffff800a0d7c98`|
|`0x992034`|Session Priority|1|0..1; 1|`0xffffff800a0d7d10`|
|`0x992035`|Encoder Operating rate|1966080 (`0x1e0000`)|1966080..2147483647; 1|`0xffffff800a0d7d88`|
|`0x992037`|Set VPE Color space conversion coefficients|0|0..1; 1|`0xffffff800a0d7e00`|
|`0x992038`|Low Latency Mode|0|0..1; 1|`0xffffff800a0d7e78`|
|`0x992039`|Set Blur width/height|0|0..2147483647; 1|`0xffffff800a0d7ef0`|
|`0x990a63`|Transform 8x8|1|0..1; 1|`0xffffff800a0d7f68`|
|`0x99203c`|Set Color space|0|0..9; 1|`0xffffff800a0d7fe0`|
|`0x99203d`|Set Color space range|0|0..1; 1|`0xffffff800a0d8058`|
|`0x99203e`|Set Color space transfer characterstics|6|1..18; 1|`0xffffff800a0d80d0`|
|`0x99203f`|Set Color space matrix coefficients|5|1..10; 1|`0xffffff800a0d8148`|
|`0x9909d7`|Frame Rate based Rate Control|1|0..1; 1|`0xffffff800a0d81c0`|
|`0x99207b`|RC Timestamp disable|0|0..1; 1|`0xffffff800a0d8238`|
|`0x992072`|Enable/Disable CSC Custom Matrix|0|0..1; 1|`0xffffff800a0d82b0`|
|`0x980914`|Enable/Disable Horizontal Flip|0|0..1; 1|`0xffffff800a0d8328`|
|`0x980915`|Enable/Disable Vertical Flip|0|0..1; 1|`0xffffff800a0d83a0`|
|`0x992074`|HDR PQ information|0|-2147483648..2147483647; 1|`0xffffff800a0d8418`|
|`0x990b7b`|NAL Format|0|0..3; 0|`0xffffff800a0d8490`|
|`0x992079`|CVP Disable|0|0..1; 1|`0xffffff800a0d8508`|
|`0x99207a`|Enable/Disable Native Recorder|0|0..1; 1|`0xffffff800a0d8580`|
|`0x992083`|Enable/Disable bitrate savings|3|0..3; 1|`0xffffff800a0d85f8`|
|`0x990a80`|Chroma QP Index Offset|0|-12..0; 1|`0xffffff800a0d8670`|
|`0x9909e1`|Set Vbv Delay|0|0..1000; 500|`0xffffff800a0d86e8`|
|`0x99207c`|Superframe|0|0..32; 1|`0xffffff800a0d8760`|
|`0x99207d`|Capture Frame Rate|1966080 (`0x1e0000`)|65536..62914560; 1|`0xffffff800a0d87d8`|
|`0x99207e`|CVP Frame Rate|1966080 (`0x1e0000`)|65536..62914560; 1|`0xffffff800a0d8850`|
|`0x99207f`|ROI Type|0|0..2; 0|`0xffffff800a0d88c8`|

## Selected resources and clock calculation

`core_ops_ar50lt@0xffffff800a0d9c58` contains `msm_vidc_calc_freq_ar50@0xffffff8008e61640`, null work-route callback, work-mode callback `0xffffff8008e61c40`, core-power callback `msm_vidc_decide_core_and_power_mode_ar50lt@0xffffff8008e62058`, and `calc_bw_ar50lt@0xffffff8008e6bbb8`. The core-power callback merely stores core ID 1; it does not emit an encoder performance-mode property. These are selected callbacks, not similarly named functions from another VPU generation. (power Evidence `ev_e6fe831e`, `ev_fe33a13e`, `ev_f36bb963`)

The saved stock DT supplies allowed rates `[133330000,240000000,300000000,384000000]` Hz. `read_platform_resources_from_dt@0xffffff8008e28660` loads this table then calls `sort@0xffffff800854f6a0` with `cmp@0xffffff8008e2f618`; the comparator returns `*b-*a`, establishing descending order. `msm_vidc_max_freq@0xffffff8008e692d0` reads the first entry, hence 384 MHz. Clock names are `core_clk,iface_clk,bus_clk,core0_clk,core0_bus_clk,throttle_clk`; clock-config values `[1,0,0,1,0,0]` identify core/core0 as rate-scaled clocks. `__venus_power_on@0xffffff8008e37298` enables the clock set and uses current selected frequency or the first allowed rate when zero. Mainline names the corresponding six clocks across core/vcodec resources and has OPPs 133333333, 240000000, 300000000 and 384000000 Hz in `a9-video.dtso`. This is a close rate-table match, not independent proof of identical provider programming. [E3,E10,E11,DT; V/core.c:1182]

Stock `msm_clock_data_reset@0xffffff8008e6a888` resets `inst+0x1930` and invokes scaling. The previously traced start path calls it after START succeeds and before queueing initial mapped buffers. `msm_comm_scale_clocks@0xffffff8008e689d8` finds a mapped input primary address and maximum filled length; absent either, it exits. When the startup counter is below 16, or selected performance/buffer conditions apply, it requests `msm_vidc_max_freq` and clears DCVS flags. Otherwise it invokes the selected frequency calculator. The counter's exact increment semantics were not traced here: “first 16 frames” would be stronger than the evidence. [E1,E3; prior stock-buffers report]

Selected stock codec rows are H264/HEVC encoder `(VPP=675,VSP=0,low-power=320)` and H264/HEVC/VP9 decoder `(440,0,440)`. The common table supplies firmware cycles 733003 and firmware VPP cycles 225975. `read_platform_resources_from_drv_data@0xffffff8008e27af0` binds the fixed 132-byte common records and 20-byte codec records; their exact raw values/addresses are retained in `stock-platform-clock-data.json` from saved `vmlinux.elf` SHA256 `258f157ce827c8997be7e358c06b91fdcb0032d423e978c248d7f5fc858291b5`. This direct-byte table extraction is provenance-backed, not a separate REA read of unmapped carrier pages. [E1,E5,T1]

For stock encoder steady state, with load `M` macroblocks/second and effective integer fps `F`, the inspected computation is:

```
VPP = M * (low_power ? 320 : 675)
VPP_with_overhead = VPP + max(VPP/20, F*225975)
VSP = M*0 + bitrate*10/7
requested = max(VPP_with_overhead, VSP, F*733003)
```

The effective fps is derived from the frame/operating-rate fields; the load helper and full operating-rate policy are outside this report's arithmetic bound. No direct workmode argument is used in this selected clock calculator. Mainline `V/pm_helpers.c:1204` uses `max(VPP*21/20, M*VSP_cycles+bitrate*10/7)`, without these two firmware floors; its lite encoder low-power entry is also 675, not stock's 320 (`V/hfi_platform_v4.c:406`). `load_scale_v4` sums frequencies per selected core, chooses the larger core sum and rounds up to an OPP, capped at maximum (`V/pm_helpers.c:1239`). It does not contain stock's startup-counter override. Input submission calls load scaling (`V/helpers.c:526`); an ordinary FTB does not independently perform the same input-load calculation.

For the bounded 320x240, 30 fps, normal-power example, `M=300*30=9000`; mainline VPP request is 6,378,750 Hz. Stock VPP request is 12,854,250 Hz and its firmware floor is 21,990,090 Hz. Provided bitrate does not demand a higher OPP, both round to their lowest roughly 133 MHz rate after startup. Thus stock's additional floors do not establish steady underclocking for this example. Actual selected operating rate, low-power flag, clock rounding/provider result and startup vote in the failed run remain unknown.

## Bus votes and aggregation

Stock selected DT paths are `venus-ddr` range 1000..2128000 kB/s, and `cnoc`/`venus-arm9-ddr` fixed 1000 kB/s performance paths. `msm_comm_vote_bus@0xffffff8008e673f8` marks startup-counter<16 as vote mode 2. `msm_comm_set_buses@0xffffff8008e66d20` aggregates sessions and, if any is in that mode, passes INT_MAX DDR/LLCC votes. `__vote_buses@0xffffff8008e3aff0` clamps each selected path to its configured range. `__venus_power_on` also initially requests INT_MAX. `__vote_bandwidth@0xffffff8008e31c08` converts the kB/s vote to bytes/s for `msm_bus_scale_update_bw`; provider handles and delivered bandwidth were not measured. This establishes startup DDR request 2128000 kB/s when that path is voted, not an unconstrained infinite vote. [E1,E2,E3,DT]

Steady stock `calc_bw_ar50lt` uses at least 1280x720 geometry and a formula including bitrate/reference/compression inputs. Mainline selects QCM2290 encoder rows `(MB/s,avg kB/s,peak)` of `(352800,396000,0),(244800,275000,0),(216000,242000,0),(108000,121000,0)` (`V/core.c:1131,1182`). At low positive load it uses 121000 kB/s. These exact values correct any earlier shorthand with an extra zero. There is no selected 600000 kB/s minimum in this source. [E4]

Mainline `load_scale_bw` sums all encoder/decoder instances into the shared core `video_path`; idle fallback is 1000 kB/s (`V/pm_helpers.c:194,232`). Runtime resume initially requests video 20000 and CPU configuration 1000 kB/s; successful runtime suspend drops both to zero (`V/core.c:581,636`). Stock has a separate ARM9 DDR performance path and a different bus framework. Similar labels/formulas do not prove the physical path votes are equivalent. Startup max-vote versus table-vote is concrete; a sufficient/insufficient-bandwidth conclusion requires runtime evidence.

## Runtime PM, idle and power collapse

Stock selected common data sets `sw-power-collapse=1`, `never-unload-fw=1`, `dcvs=1`, power-collapse delay 1500 ms and hardware-response timeout 1000 ms. Never unloading firmware is not the same as holding the core powered. On a successful command write, `__iface_cmdq_write_relaxed@0xffffff8008e34a30` cancels/requeues delayed PM work using this delay. `venus_hfi_pm_handler@0xffffff8008e3cf40` calls `__power_collapse@0xffffff8008e3d790`; EBUSY/EAGAIN cause bounded retry handling, and repeated failures can produce error response 7. This does not show those errors occurred. [E5,E8,E9,T1]

Selected `__prepare_pc_ar50_lt@0xffffff8008e52720` returns success immediately if PC_READY bit 8 is already set. Otherwise it requires video idle bit 30 in control status and CPU WFI bit 0, sends `__prepare_pc@0xffffff8008e31f98` (SYS_PC_PREP), and polls WFI+PC_READY for 10 iterations at 150..250 us. Failure returns EAGAIN; the full assembly dossier confirms success/failure returns, avoiding ambiguity from the decompiler. Only successful preparation permits secure-video state change and selected power-off operations. [E7,E8,D1]

Exact mainline `venc_probe` uses **2000 ms**, not 100 ms (`V/venc.c:1681`). PM get/put paths resume-and-get the encoder child and use autosuspend, and completions/events mark it busy (`V/venc.c:660`). The parent core runtime-suspend first calls `hfi_core_suspend`; physical core power and ICC votes are dropped only after success (`V/core.c:581`). HFI4 selects `venus_suspend_3xx` (`V/hfi_venus.c:1582`): PC_READY allows direct poweroff; otherwise it waits for WFI+video idle, sends SYS_PC_PREP, then waits WFI+PC_READY. Each polling stage has a 150 ms bound. It polls registers rather than waiting for the PC-prep message completion on this path. Mainline therefore shares the readiness protocol while using a different PM/retry framework and longer polls.

Mainline idle-indicator HFI property is explicitly restricted to HFI1 (`V/hfi_venus.c:946`); HFI4 skips it. No idle-indicator send was observed in the inspected selected stock core-init path. Register idle bits and the optional HFI idle-indicator message are distinct. No static evidence establishes that either driver powers down a genuinely busy first-buffer transaction. Actual hardware idle/WFI/PC_READY values, PM transitions and outstanding command states remain runtime unknowns.

## Firmware bootstrap and host handshake

The selected stock `ar50_lite_ops@0xffffff800a0d99b8` points to AR50LT memory-map, power-off, prepare-PC and boot functions. `__setup_ucregion_memory_map_ar50_lt@0xffffff8008e523c8` writes queue DA to `0xa0064` and `0xa0054`, region size `0x300000` to `0xa0068`, and enable 1 to `0xa0050`; conditional SFR/QDSS addresses use `0xa005c/0xa0060`. Mainline AR50LT CPU_CS base 0xa0000 uses the same relative fields; its shared-region calculation rounds to 3 MiB (`V/hfi_venus.c:79,466`). Queue-table header layouts need not be byte-identical; no resulting negotiated-offset defect is established. [E4,T3]

Stock `__boot_firmware_ar50_lt@0xffffff8008e530c0` starts at `0xa0048`, polls control `0xa004c` for ready/error (including invalid-UC-region bit 2), then enables host interrupt at `0xa0148`. Mainline `venus_boot_core` uses the corresponding offsets and checks. Stock nominal polling is 1000 iterations at 50..100 us; mainline 100 at 500..1000 us, similar nominal 50..100 ms envelopes. These are exact register/protocol matches, not proof that every power-domain transition or firmware loader action is identical. The existing HW_CTRL_TRIGGER patch is part of the supplied mainline baseline; no independent provider/register parity audit was added. [E2; V/hfi_venus.c:466]

Stock `venus_hfi_core_init@0xffffff8008e43048` powers resources, obtains saved firmware through the subsystem path, creates queues, maps/boots the selected VPU and queues SYS_INIT, image-version query, debug setup and subcache handling. `create_pkt_cmd_sys_init@0xffffff8008e5e960` emits 12-byte command `0x10001`, architecture 1. Image-version builder `0xffffff8008e60c48` emits 16-byte GET_PROPERTY `0x10006`, count 1, property 6. Mainline follows SYS_INIT architecture OX=1 then image version then defaults (`V/hfi_venus.c:1170`): those wire constants match. [E1,E5]

Stock `hfi_process_sys_init_done@0xffffff8008e58d28` delivers response 0; `handle_cmd_response@0xffffff8008da38f0` completes core+0x1388 for that response, and `msm_comm_check_core_init@0xffffff8008dae300` waits with selected 1000 ms timeout then changes core state. Stock image-version handler `hfi_process_sys_property_info@0xffffff8008e59448` validates property 6/version payload and copies 128 bytes into the SMEM image-version table; no semantic major/minor/revision check was found in that handler. This is a bounded path claim, not a global proof that no other stock code checks version. [E1,E4,E5,E6]

Mainline defers SYS_INIT completion when `min_fw` is set, parses the image-version response, then completes (`V/hfi_msgs.c:253,289`). Selected SM6115 minimum is specifically **6.0.39**, despite another resource's generic 6.0.55 constant (`V/core.c:1178,1211`). Probe checks firmware before continuing to video-device registration (`V/core.c:480`). This is a real host handshake distinction, but a successfully initialized encoder session has already crossed it; it is a weak first-ETB-specific explanation.

Stock calls `__sys_set_debug@0xffffff8008e39b60` with 0x18; builder `0xffffff8008e5e9b8` sets SYS debug property 1 with mask 0x18 and mode 1. Mainline default ERROR|FATAL mask is also 0x18. Mainline additionally sends SYS_CODEC_POWER_PLANE_CTRL property 5, enable 1 by default (`V/hfi_venus.c:133,946`). Stock's exact builder `create_pkt_cmd_sys_power_control@0xffffff8008e5f710` exists, but no invocation was observed in the inspected core-init/resume/command-write paths. `__enable_hw_power_collapse@0xffffff8008e394e8` instead changes regulator mode; that is not proof of an equivalent property-5 packet. Indirect packet-ops callers are not exhausted by incoming direct references, so the send/omission question remains unresolved. No power flag is recommended on this evidence. [E4,E7]

### Power evidence index

`evidence-final.json` contains 15 REA records, 1107851 bytes, SHA256 `b9de17193e3ca4d67bd9d9507245dd17bf7a26c8c6ccf06f058f837c914d32f2`. Short IDs below uniquely identify full IDs in that file:

| ID | REA evidence ID prefix / contents |
|---|---|
| E1 | `ev_e6fe831e` — selected clock ops, calc_freq, clock/bus scale, core-init, SYS_INIT_DONE |
| E2 | `ev_4d7a4242` — set clocks/buses, bus clamp, boot AR50LT/common |
| E3 | `ev_bc3f1199` — startup reset/init, max_freq, vote units, power-on |
| E4 | `ev_fe33a13e` — calc_bw, corepower, image-version response, debug, UC-region map |
| E5 | `ev_01bd7e64` — platform-data loader, core-init wait, SYS_INIT/image builders |
| E6 | `ev_ebf87dea` — core response dispatcher |
| E7 | `ev_d0aecc0c` — regulator PC enable, SYS power/debug builders, AR50LT prepare/off |
| E8 | `ev_e5d0981c` — power collapse, PC-prep, suspend, command PM rearm |
| E9 | `ev_158e6f7f` — PM delayed handler |
| E10 | `ev_a589a0a0` — exact descending comparator |
| T1 | `ev_d082348b` — relocated bengal_data pointers/counts/version |
| T2 | `ev_f36bb963` — selected AR50LT core ops pointers |
| T3 | `ev_f3767771` — selected AR50LT VPU ops pointers |
| D1 | `ev_ba287aac` — full AR50LT PC-preparation assembly/body dossier |

`evidence-clock-sort.json` separately retains `ev_476118a1a02d2f292778beb8b36b1708643b8dec4536340dbb219325fb696f71`, binding allowed-rate load to comparator through the exact kernel sort call. The failed helper-name items in batch records remain explicit; none supports an absence claim. The extra direct-reference record has incomplete indirect-call coverage and is not evidence that the SYS power builder is unused.


## What root can expose

The selected kernel has `# CONFIG_DEBUG_FS is not set`, `# CONFIG_DYNAMIC_DEBUG is not set`, `# CONFIG_KPROBES is not set`, and `# CONFIG_FUNCTION_TRACER is not set`. It has `CONFIG_TRACEPOINTS=y`, `CONFIG_EVENT_TRACING=y`, `CONFIG_TRACING=y`, and `CONFIG_FTRACE=y`. These are the embedded configuration, not a modern mainline configuration. The embedded-configuration extraction produced `stock-kernel.config`, SHA256 `44d3d0a762913c6a9e3fb371ac0dae6e0ff236257875e43078aefdc2041ed68c`.

`msm_vidc_debugfs_init_drv()` at `0xffffff8008e25438` returns zero. Its symbol surviving in kallsyms does not mean debugfs exists. The core/instance helpers also return zero, retaining error handling around the compiled-out operations. The supplied CAP1 fact sheet records the corresponding boot message, `Failed to create debugfs for msm_vidc`.

Consequently there are **no usable stock VIDC debugfs filenames or paths** for `fw_level`, `fw_debug_mode`, host masks, or an HFI packet switch on this build. Root does not add those compiled-out interfaces. The full kernel parameter table (`__start___param=0xffffff8009c3bf38`, `__stop___param=0xffffff8009c40128`, 422 entries of 40 bytes) contains no name matching VIDC/Venus/HFI and no argument pointing at either debug global below. This also rules out simply substituting `/sys/module/msm_vidc/parameters/...` for the missing debugfs controls in this image. Full-symbol and literal-string searches agree; no filename is inferred from generic Qualcomm guides.

The supported kernel capture interface is **tracefs**, normally `/sys/kernel/tracing`. A separate `tracefs` mount works without debugfs; `/sys/kernel/debug/tracing` is not an appropriate dependency for this kernel. Built-in trace events are independent of dynamic function tracing. `available_tracers`, `available_events`, and each event's actual `format` file are the runtime readbacks to retain; do not assume that `CONFIG_FTRACE=y` supplies the `function` or `function_graph` tracer. No function/kprobe tracing recipe is supported here.

## Compiled values and exact masks

These are binary-derived globals and conditions, **not writable shell knobs**. The image's initial values are not a live readback from the user's current boot.

| Item | Exact binary evidence | Default / condition |
|---|---|---|
| Combined mask `msm_vidc_debug` | VA `0xffffff800a0d9900`, Image.raw offset `0x2059900`, bytes `01 10 18 20` | `0x20181001` |
| Firmware level | `venus_hfi_core_work_handler` `0xffffff8008e40b38` calls `__sys_set_debug(...,(msm_vidc_debug >> 16) & 0xfff,...)`; saved core-init export yields the initial `0x18` | 12 extracted bits, numeric zero through `0xfff`; initial `0x18`. The audited packet builder copies this level without a separate clamp. Semantic firmware severity names for every bit were not recovered. |
| Firmware mode `msm_vidc_fw_debug_mode` | VA `0xffffff800a0d9904`, raw offset `0x2059904`, initial bytes `01 00 00 00`; builder `create_pkt_cmd_sys_debug_config` `0xffffff8008e5e9b8` | Initial `1`; written to packet `+0x14`. The compiled signed comparison keeps values below 4 and substitutes 1 otherwise; it has no separate nonnegative check. Do not interpret this as a validated user input range or assign meanings to all modes. |
| Host error category | Tested as `mask & 1`, label string `err ` at `0xffffff8009b74bfc` | Enabled initially |
| Host printk sink | Bit 12, `0x00001000` | Enabled initially; category bits still gate individual messages |
| Host `msm_vidc_printf` sink | Bit 13, `0x00002000` | Disabled initially; enabling the trace event does not bypass this category/sink condition |
| Packet category / switch | Bit 4, `0x00000010`; `__iface_cmdq_write_relaxed` `0xffffff8008e34a30`, `__read_queue` `0xffffff8008e3efc0`, `__dump_packet` `0xffffff8008e3cbd0`; label `pkt ` at `0xffffff8009b787a7` | Disabled initially. Emission also needs a host sink and, for valid session IDs, passes the `0xf00` session-category filter when that filter is nonzero. |
| Firmware printk sink | Bit 28, `0x10000000`, in `__flush_debug_queue` `0xffffff8008e3e4c8` | Disabled initially for ordinary supplied-buffer drains; explicit NULL-buffer flush locally ORs this bit while draining, without rewriting the global |
| Firmware `msm_vidc_printf` sink | Bit 29, `0x20000000`, same drain | Enabled initially; requires the actual event to be enabled for trace storage |

For interpreting other builds only: minimal category/sink combinations observed here are host error-to-printk `0x1001`, host error-to-trace `0x2001`, packet-to-printk `0x1010`, and packet-to-trace `0x2010`, with the session-filter caveat above. Firmware trace uses `0x20000000` plus a nonzero requested firmware level. These numbers do not authorize or provide a write interface on this stock image. A blanket `0xff` is not the combined kernel mask: it omits the sink and firmware-level fields. The user's `vendor.vidc.debug.level=0xff` is a **vendor userspace property**, a different control.

Packet hex formatting is in chunks of at most 32 bytes, with 4-byte grouping and a 96-byte formatting buffer. Its log format is `msm_vidc: %6s: %08x: %5s: %s\n`. Setting only the built-in event enable cannot turn the disabled packet-category bit on. Thus these traces can show ETB/FTB metadata and firmware logs without exposing every raw HFI packet word.

## Firmware debug drain and what the logs mean

The normal deferred `venus_hfi_core_work_handler` reaches `__flush_debug_queue(device, scratch_buffer)` after processing responses. The drain reads debug queue state at device `+0x438` (`+0x448` checks its backing address), repeatedly calls `__read_queue`, and stops when that reader returns nonzero. If dequeue reports a firmware notification requirement, the selected VPU interrupt callback at ops `+0x30` is invoked. This is a host queue drain in a kernel work handler, not a userspace read of a debugfs file.

For message type `0x20004`, it checks packet size at least 28 bytes, message length greater than 2, and length no larger than packet size minus 27. It terminates the string and formats text starting at packet `+0x19` as **`msm_vidc: %6s: %s`**, with category `fw`. Firmware tracing tests bit 29; firmware printk tests bit 28. The static trace record's `dummy` field is `char[128]`, so long text may truncate. Message `0x20009` is handled separately as firmware coverage data and emits a diagnostic instead of treating it as a normal firmware text line.

The exported wrapper `venus_hfi_flush_debug_queue()` at `0xffffff8008e4fff0` takes the device mutex, checks powered state, then calls the drain with a NULL scratch buffer. That path allocates `0x3000` bytes and locally enables firmware printk in addition to any configured firmware trace sink; the temporary buffer is freed on the normal exit. There is no shell interface to invoke this wrapper established by this audit.

The user's CAP1 already observed `VFW_E` rate-control text through `msm_vidc_printf` without debugfs. That matches initial bit 29 being enabled. Firmware-originated text is supplied by the firmware; the kernel binary proves its wrapper and gating, not every firmware message body or that a missing message proves a particular firmware path was never reached.

## Built-in VIDC event definitions

All 18 entries below have system **`msm_vidc_events`**. Direct original RELA records connect all nine event-class system pointers to string `0xffffff80097468cc` (`msm_vidc_events`). In the following table, offsets include the common trace header; the first event-specific field begins at byte 8. The event's runtime `format` file remains the authoritative captured ABI, including common fields and IDs.

| Event(s) under `events/msm_vidc_events/` | Event-specific fields: type, name, offset |
|---|---|
| `msm_v4l2_vidc_open_start`, `msm_v4l2_vidc_open_end`, `msm_v4l2_vidc_close_start`, `msm_v4l2_vidc_close_end`, `msm_v4l2_vidc_fw_load_start`, `msm_v4l2_vidc_fw_load_end` | `char * dummy @8` |
| `msm_vidc_common_state_change` | `void * instp @8`, `int old_state @16`, `int new_state @20` |
| `venus_hfi_var_done` | `u32 cp_start @8`, `u32 cp_size @12`, `u32 cp_nonpixel_start @16`, `u32 cp_nonpixel_size @20` |
| `msm_v4l2_vidc_buffer_counter` | `char * event_type @8`, `u32 etb @16`, `u32 ebd @20`, `u32 ftb @24`, `u32 fbd @28` |
| `msm_v4l2_vidc_buffer_event_start`, `msm_v4l2_vidc_buffer_event_end` | `char * event_type @8`, `u32 device_addr @16`, `int64_t timestamp @24`, `u32 alloc_len @32`, `u32 filled_len @36`, `u32 offset @40` |
| `msm_smem_buffer_dma_op_start`, `msm_smem_buffer_dma_op_end` | `char * buffer_op @8`, `u32 buffer_type @16`, `u32 heap_mask @20`, `u32 size @24`, `u32 align @28`, `u32 flags @32`, `int map_kernel @36` |
| `msm_smem_buffer_iommu_op_start`, `msm_smem_buffer_iommu_op_end` | `char * buffer_op @8`, `int domain_num @16`, `int partition_num @20`, `unsigned long align @24`, `unsigned long iova @32`, `unsigned long buffer_size @40` |
| `msm_vidc_perf_clock_scale`, `msm_vidc_perf_bus_vote` | `const char * name @8`, `unsigned long value @16` |
| `msm_vidc_printf` | `char[128] dummy @8`, `int length @136` |

Exact tracepoint objects run from `__tracepoint_msm_v4l2_vidc_open_start=0xffffff800a130998` through `__tracepoint_msm_vidc_printf=0xffffff800a130c40`, in table order with 40-byte spacing. The metadata and complete addresses are retained in `capture-knobs-rea/direct-tables.json`. Field-definition procedures are `0xffffff8009cb4068`, `409c`, `4134`, `41f8`, `42e8`, `4404`, `454c`, `4668`, `46d4` respectively (all use the same `0xffffff8009cb` prefix); see the Evidence index below.

Actual print formats, recovered from the original data tables, include:

```text
msm_vidc_common_state_change: Moved inst: %p from 0x%x to 0x%x
venus_hfi_var_done: TZBSP_MEM_PROTECT_VIDEO_VAR done, cp_start : 0x%x, cp_size : 0x%x, cp_nonpixel_start : 0x%x, cp_nonpixel_size : 0x%x
msm_v4l2_vidc_buffer_counter: %s, ETB %u EBD %u FTB %u FBD %u
msm_v4l2_vidc_buffer_event_start/end: %s, device_addr : 0x%x, timestamp : %lld, alloc_len : 0x%x, filled_len : 0x%x, offset : 0x%x
msm_smem_buffer_dma_op_start/end: %s, buffer_type : 0x%x, heap_mask : 0x%x, size : 0x%x, align : 0x%x, flags : 0x%x, map_kernel : %d
msm_smem_buffer_iommu_op_start/end: %s, domain : %d, partition : %d, align : %lx, iova : 0x%lx, buffer_size=%lx
msm_vidc_perf_clock_scale/bus_vote: %s %lu
msm_vidc_printf: %s
```

These are templates, not invented observations. The user/agent's CAP1–3 fact sheet records real DMA allocation/IOVA events, 384 MHz core-clock events, completed output frames, and firmware text. In particular, successful 320×240 screenrecord produced 29 frames; later byte-buffer runs produced 30 input and 30 output frames with EOS. Trace begin/end pairs do not by themselves mean firmware completion; use EBD/FBD/buffer counters and the userspace encoder result together.

The generic video trace classes add these ten events. The exact videobuf2 system name in this binary is **`vb2`**, not `videobuf2`; the latter is a subsystem description in the sanitized capture notes. Original RELA system pointers prove `v4l2` at string `0xffffff80096f8b10` and `vb2` at `0xffffff80096ff004`.

| Exact system:event names | Event-specific fields: type, name, decimal offset |
|---|---|
| `v4l2:v4l2_qbuf`, `v4l2:v4l2_dqbuf` | `int minor @8`; `u32 index @12`, `type @16`, `bytesused @20`, `flags @24`, `field @28`; `s64 timestamp @32`; `u32 timecode_type @40`, `timecode_flags @44`; `u8 timecode_frames @48`, `timecode_seconds @49`, `timecode_minutes @50`, `timecode_hours @51`, `timecode_userbits0..3 @52..55`; `u32 sequence @56` |
| `v4l2:vb2_v4l2_buf_done`, `v4l2:vb2_v4l2_buf_queue`, `v4l2:vb2_v4l2_dqbuf`, `v4l2:vb2_v4l2_qbuf` | `int minor @8`; `u32 flags @12`, `field @16`; `u64 timestamp @24`; `u32 timecode_type @32`, `timecode_flags @36`; `u8 timecode_frames @40`, `timecode_seconds @41`, `timecode_minutes @42`, `timecode_hours @43`, `timecode_userbits0..3 @44..47`; `u32 sequence @48` |
| `vb2:vb2_buf_done`, `vb2:vb2_buf_queue`, `vb2:vb2_dqbuf`, `vb2:vb2_qbuf` | `void * owner @8`; `u32 queued_count @16`; `int owned_by_drv_count @20`; `u32 index @24`, `type @28`, `bytesused @32`; `u64 timestamp @40` |

Generic tracepoint objects are `0xffffff800a12f3b8` through `0xffffff800a12f520`, in original symbol order retained in `direct-tables.json`. Their three definition procedures are `0xffffff8009ca4950`, `0xffffff8009ca4c7c`, `0xffffff8009ca5010`. These are compiled events; this does not establish every call site is exercised by every encoding path.

## Bounded rooted capture recipe

The following is a **documented recipe for the user's already-rooted stock-kernel shell**, not an executed script. The user supplies/root-boots slot A themselves. This recipe does not change slots, kernel globals, firmware settings, SELinux policy, or the global trace instance. Start with the same short 320×240 recording that already succeeded; no new boot or image change is needed to gather another sample.

Use a private trace instance so other tracing users retain their settings. Save all knob values before their first change, and restore those values on every shell exit. The trace ring is 1024 KiB per CPU; only a final bounded ring snapshot is saved. There is no background `trace_pipe` writer. A 20-second window is intended to contain the three-second encode and teardown. The output holds addresses and log text; keep the raw files private with the existing capture evidence.

```sh
# Run in the root shell. Commands are provided for the user; none ran here.
umask 077
T=/sys/kernel/tracing
OUT=/data/local/tmp/stock-vidc-capture-$$
mkdir "$OUT" || exit 1
mounted_here=0
I=
cleanup() {
    rc=$?
    set +e
    trap - EXIT HUP INT TERM
    if [ -n "$I" ]; then
        printf '0\n' > "$I/tracing_on"
        if [ -f "$OUT/event-originals" ]; then
            while read -r rel value; do
                printf '%s\n' "$value" > "$I/$rel"
            done < "$OUT/event-originals"
        fi
        if [ -f "$OUT/buffer_size_kb.restore" ]; then
            cat "$OUT/buffer_size_kb.restore" > "$I/buffer_size_kb"
        fi
        if [ -f "$OUT/tracing_on.original" ]; then
            cat "$OUT/tracing_on.original" > "$I/tracing_on"
        fi
        rmdir "$I"
    fi
    [ "$mounted_here" = 0 ] || umount "$T"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
set -e
if [ ! -r "$T/available_events" ]; then
    mount -t tracefs tracefs "$T"
    mounted_here=1
fi
cat "$T/available_tracers" > "$OUT/available_tracers"
cat "$T/available_events" > "$OUT/available_events"
# Kernel parameters are inventory only; no guessed parameter writes.
ls -ld /sys/module/msm_vidc/parameters > "$OUT/vidc-parameters" 2>&1 || :
mkdir "$T/instances/a9_vidc_$$"
I=$T/instances/a9_vidc_$$
cat "$I/tracing_on" > "$OUT/tracing_on.original"
cat "$I/buffer_size_kb" > "$OUT/buffer_size_kb.original"
# Some kernels append an '(expanded: ...)' annotation to this readback.
read -r original_kb annotation < "$OUT/buffer_size_kb.original"
case "$original_kb" in ''|*[!0-9]*) exit 1 ;; esac
printf '%s\n' "$original_kb" > "$OUT/buffer_size_kb.restore"
[ -d "$I/events/msm_vidc_events" ]
: > "$OUT/event-originals"
for group in msm_vidc_events v4l2 vb2; do
    [ -d "$I/events/$group" ] || continue
    for ef in "$I/events/$group"/*/enable; do
        [ -f "$ef" ] || continue
        rel=${ef#"$I/"}
        value=$(cat "$ef")
        printf '%s %s\n' "$rel" "$value" >> "$OUT/event-originals"
        ev=${rel%/enable}
        name=${ev#events/}
        name=$(printf '%s' "$name" | tr / _)
        cat "$I/$ev/format" > "$OUT/$name.format"
    done
done
printf '0\n' > "$I/tracing_on"
printf '1024\n' > "$I/buffer_size_kb"
while read -r rel value; do
    printf '1\n' > "$I/$rel"
done < "$OUT/event-originals"
dmesg > "$OUT/dmesg.before"
printf '1\n' > "$I/tracing_on"
printf 'Capture window open: run the known three-second encoder sample now.\n'
sleep 20
printf '0\n' > "$I/tracing_on"
cat "$I/trace" > "$OUT/trace.txt"
for stats in "$I"/per_cpu/cpu*/stats; do
    cpu=${stats%/stats}; cpu=${cpu##*/}
    cat "$stats" > "$OUT/$cpu.stats"
done
dmesg > "$OUT/dmesg.after"
printf 'Saved %s\n' "$OUT"
# EXIT restores instance values, removes only this instance, and unmounts
# tracefs only if this shell mounted it. The saved capture directory remains.
```

In a second shell, within that window, the already measured workload was:

```sh
screenrecord --size 320x240 --bit-rate 1000000 --time-limit 3 \
    /data/local/tmp/stock-vidc-three-seconds.mp4
```

Keep its stderr/exit status with the trace and use a fresh output filename for each run. Start the capture before creating the encoder so allocation, firmware-load and first-buffer ordering are included. V4L2/videobuf2 events were used in the user's actual CAP1; the loop uses the exact binary-derived group names, enables only real directories and saves their real formats. If the instance or tracefs mount is refused, preserve that exact error and stop the recipe; it does not justify enabling function tracing, changing security policy, or writing kernel memory.

For a separate userspace-logging capture, the following saves the current value before setting the user's measured `0xff`, creates a fresh encoder instance, saves bounded logcat output, and restores the saved value on exit. The original property value was not included in the sanitized fact sheet, so no stock default is asserted. Restoring an originally empty readback means setting the value empty, not asserting that the Android property entry was deleted. No service restart is needed in this recipe.

```sh
# Run as its own root-shell script, optionally within the trace window.
umask 077
OUT=/data/local/tmp/stock-vidc-userspace-$$
mkdir "$OUT" || exit 1
PROP=vendor.vidc.debug.level
old_value=$(getprop "$PROP")
printf '%s\n' "$old_value" > "$OUT/vidc-debug-level.original"
trap 'rc=$?; trap - EXIT; setprop "$PROP" "$old_value"; exit "$rc"' EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
setprop "$PROP" 0xff || exit 1
screenrecord --size 320x240 --bit-rate 1000000 --time-limit 3 \
    "$OUT/screenrecord.mp4" > "$OUT/screenrecord.log" 2>&1
encode_rc=$?
printf '%s\n' "$encode_rc" > "$OUT/screenrecord.rc"
logcat -d -v threadtime -t 2000 > "$OUT/logcat.txt"
exit "$encode_rc"
```

The abbreviated `enc.log.in/out` references in the sanitized fact sheet are not sufficient to establish exact property names or dump destinations; no inferred raw-input/output dump commands are supplied here.


## Exact encoder ETB packet

### All 16 encoder words

Offsets are bytes, values little-endian u32. Stock builder Evidence `ev_1b2aa13d186afc72674fcf92dc82c7c626dc8c57b7e8a38c613b093d650217d1` in prior `stock-packets-rea/evidence-original-carrier.json`; exact stores `0xffffff8008e60238..029c`. Matching mainline sources are under `integ29-host/encoder-trace-build/module/drivers/media/platform/qcom/venus/`, `hfi_cmds.c:287`, `hfi_cmds.h:157`, `helpers.c:500`.

| Offset / word | Meaning | Stock builder input/value | Integ29 mainline |
|---|---|---|---|
|00 /0|size|64|64|
|04 /1|command|0x211004|0x211004|
|08 /2|session ID|caller's u32; session+0x28|hash32_ptr(inst), as in its other session commands|
|0c /3|view ID|0|0|
|10 /4|timestamp high|stock frame+0x14|upper32(timestamp)|
|14 /5|timestamp low|stock frame+0x10 low32|lower32(timestamp)|
|18 /6|flags|frame+0x18|in_frame.flags|
|1c /7|mark target|unwritten|0 from cleared descriptor/packet|
|20 /8|mark data|unwritten|0 from cleared descriptor/packet|
|24 /9|allocation length|frame+0x20|in_frame.alloc_len|
|28 /10|filled length|frame+0x24|in_frame.filled_len|
|2c /11|data offset|frame+0x1c|in_frame.offset|
|30 /12|input tag|frame+0x28|in_frame.clnt_data, ordinary vb2 index|
|34 /13|primary DMA address|frame+4, nonzero required|in_frame.device_addr, nonzero required|
|38 /14|extradata address|frame+8|in_frame.extradata_addr, zero on ordinary cleared descriptor|
|3c /15|trailing data|unwritten|zero from compiled packet clear|

Stock `populate_frame_data@0xffffff8008dd4788` and mainline `session_process_buf` both convert timestamps from ns to us before serialization. Stock input tag comes from its tag bookkeeping; mainline uses its vb2 index. These session/tag choices are driver-owned tokens, not an established ABI mismatch. Both transmit actual alloc/filled/offset independently; neither encodes buffer type at0x0c, which is view_id. Optional extradata is separate from NV12 UV.

Stock decoder builder literal size0x3c at `0xffffff8008e600c8..00dc` proves60 bytes. Its lack of view_id shifts timestamp/flags/marks one word earlier; offset is0x20, allocation0x24, filled0x28, tag0x2c, primary0x30, extra0x34, data0x38. New Evidence `ev_5e47e527d793a803168229aac08a34d733061e4ec385e8cddeaa4271c7c06f08`. Mainline decoder struct is also15 words/60 bytes. A decoder layout must not be applied to encoder64.

### Initialization resolved in assembly

New `__session_etb` assembly Evidence `ev_0e4b2fcb0d551ac1277786ffb209b0b7fc32867d48a8889adca38b3fde58469b` covers the complete caller. Its packet starts sp+8. Before encoder callback `0xffffff8008e51eac..1eb4`, there is no memset or store into that64-byte packet region. The prologue writes saved registers and a stack canary outside it; the earlier session-validation call receives no pointer to the packet. The later `strb wzr,[sp,#0x48]` at `0xffffff8008e52094` clears a separate receive-request variable immediately after the packet. Thus it does not clear any packet word. The builder's omitted fields retain prior stack contents on this static path; this establishes unspecified initialization, not any actual nonzero runtime word. Cleared upstream frame descriptors do not clear the distinct packet buffer.

In mainline `venus_session_etb`, C declares a local packet without an initializer, but `.hfi_venus.o.cmd` includes `-ftrivial-auto-var-init=zero`. Matching compiled `hfi_venus.o` SHA256 `83dcc1f902626c655e1e72a4f5b8c8c666804dca38668f9cd414fa37b0300d0a` proves the result: object offsets0x840..084c set length64,value0,destinationsp+8 and call memset; encoder builder follows at0x85c. Decoder offsets0x898..08a4 clear60 bytes before its builder. Saved GNU AArch64 disassembly `mainline-etb.asm`; these are relocatable-object offsets, not kernel VAs. This resolves the source-only concern about data@0x3c. Existing source's explicit frame memset also gives marks/extradata zero. Firmware use or disregard of trailing data/mark words remains unknown.


The encoder command has no uncompressed Y/UV plane-offset array and no separate
extradata-size word. `offset@0x2c` addresses data within the primary allocation;
`extra@0x38` is optional extradata, not the UV plane. The final `data@0x3c`
word's firmware semantics are unknown; do not rename it extradata size. Capture 2
reports input extradata disabled and flags EOF0x10; mainline's probe flags0 are
a separate observed difference, not changed by the internals variant.

For a later exact-wire comparison, log all 16 words at `pr_emerg` severity and
wait200ms **before** `venus_write_queue` copies or publishes write_idx, inside
`venus_iface_cmdq_write_nolock`. Waiting only before the doorbell is insufficient
because firmware can poll a published ring. This remains a diagnostic design;
the integ30 variant below targets protected internals instead.

## Protected-domain implementation boundary

The saved apps-SMMU DT node is `qcom,qsmmu-v500`, with skip-init and three-level
tables. It has neither the static-CB nor slave-side-secure selector. This agrees
with a master-side secure-VMID domain, which uses ordinary ARM LPAE translation
while sharing page-table memory. The matching downstream design shares tables
with HLOS read/write and the secure VMID read permission, then reclaims them
outside atomic paths; slave-side secure mapping is a different backend.
[Downstream ARM SMMU source, revision eb0c0ec](https://android.googlesource.com/kernel/msm.git/+/eb0c0ec639f5465ad5547a4d9445105a92b92375/drivers/iommu/arm-smmu.c).
This source corroborates the architecture; it is not asserted to be the exact
source revision of the A9 binary.

The selected mainline arm-smmu driver previously had no secure-VMID equivalent.
The separate legacy `qcom_iommu.c` secure-page-table API is not a drop-in API for
this driver. The new narrow backend applies only to the new SM6115 nonpixel
client, VMID11, SID0x804/mask0xe0, ARM64 stage1. It shares every table allocation
as HLOS RW + CP11 R **before publication**. Allocation rejects nonblocking GFP;
free queues preallocated retirement work so sleeping SCM calls never run from
atomic table-free paths. Assignment/reclaim uncertainty retains pages and pins
rather than returning memory to the normal allocator. Root-table ownership is
checked by the exported capability query before Venus assigns persist backing.

Persist **data** differs from its page tables: zero/cache-prepare while HLOS owns
it, then assign exclusively to CP11 RW and map the physical pages through the
separate domain. The new private allocator uses physically contiguous pages;
stock ION may use secure pool/SG backing. This matches the relevant ownership,
SID and IOVA-window contract, not stock ION implementation details or its exact
physical address. Stock's exact dynamic CB index is not known and is not forced.
After successful firmware unregister, full unmap/TLB synchronization precedes
CP11→HLOS reclaim and free. Any uncertain unregister/unmap/SCM outcome quarantines
pages, domain, IOVA and lifetime references until reboot. There is no NS fallback.

## One next experiment: integ30 stock internals

Build **one combined kernel variant** and repeat the same linear probe. Keep
userspace, firmware, input layout, frame controls and existing parameter choices
from the prior failed attempt. The source changes are:

- [`sm6115-secure-nonpixel-iommu.patch`](../scripts/mainline/video/sm6115-secure-nonpixel-iommu.patch):
  kernel `drivers/iommu/arm/arm-smmu/arm-smmu.c`, `arm-smmu-qcom.c`,
  `arm-smmu-qcom.h` and new `include/linux/arm-smmu-qcom-nonpixel.h`.
- [`sm6115-stock-encoder-buffers.patch`](../scripts/mainline/video/sm6115-stock-encoder-buffers.patch):
  kernel Venus `helpers.c`, `pm_helpers.c` and new private `a9-stock-hvenc.h`.
  Ordinary scratch remains NS, allocations are page rounded, and 320×240 floors
  are1175552/385024/299008/20480 bytes for HFI6/7/8/4, preserving firmware counts.
  Persist is protected and registered with its rounded allocation length.
  Existing firmware requests are floors too; no requirement is reduced.
- [`a9-stock-hvenc.dtsi`](../scripts/mainline/video/a9-stock-hvenc.dtsi):
  the opt-in bool and separate nonpixel client. The integrated packaging recipe
  applies its minimal overlay to the retained DTB; the ordinary full video overlay
  includes the same fragment. Omit this fragment for normal behavior. The alternative
  is read-only load-time `venus_core.a9_stock_hvenc=1` (an insmod argument); sysfs
  writes cannot enable it after loading. All gates additionally require SM6115,
  encoder, HFI4, AR50_LITE and firmware6.0.39.
- [`build14-kernel.py`](../scripts/mainline/reboot/build14-kernel.py) recompiles
  both ARM SMMU objects. All old export CRCs/config remain fixed; exactly one new
  GPL export `qcom_smmu_nonpixel_domain_ready` is permitted.
  [`build-stock-internals.py`](../scripts/mainline/video/build-stock-internals.py)
  rebuilds only the three Venus modules against that kernel's export table.
  [`build14.py`](../scripts/mainline/reboot/build14.py) verifies the backend patch
  hash and installs the DT fragment; the existing encoder-stage verifier checks
  final module imports. A new kernel image **and** new Venus modules **and** DT
  fragment are required together.

The 384MHz floor is active while a protected encoder persist allocation exists;
this deliberately holds the startup clock throughout this short diagnostic
session rather than reproducing stock's later DCVS transition. Selected startup
and input submission propagate clock-scaling failure before LOAD/START/ETB.
The stock startup bus maximum is documented above but is **not** changed in this
variant. Scratch2 differences may partly reflect stock's P-frame GOP versus the
mainline probe's all-intra controls; these floors are diagnostic capacity parity,
not proof that a firmware-requested smaller buffer was itself invalid.

Host build entry points (run from the repository; output directories must be new):

```sh
python3 -B scripts/mainline/reboot/build14-kernel.py \
  --base /home/user/A9-build/mainline/integ-20261024-29 \
  --reuse-completed /home/user/A9-build/mainline/stock-hvenc-kernel-20261025/kernel \
  --out /home/user/A9-build/mainline/integ30-host/kernel
python3 -B scripts/mainline/video/build-stock-internals.py \
  --kernel /home/user/A9-build/mainline/integ30-host/kernel \
  --out /home/user/A9-build/mainline/integ30-host/encoder-trace-build
```

Then stage the modules with the retained, current Codec2 build:

```sh
python3 -B scripts/mainline/video/stage-encoder-trace.py \
  --out /home/user/A9-build/mainline/integ30-host/encoder-stage \
  --trace-build /home/user/A9-build/mainline/integ30-host/encoder-trace-build \
  --codec-build /home/user/A9-build/mainline/agent-hvenc-realpath-20261025/c2-trace \
  --exports /home/user/A9-build/mainline/integ30-host/kernel/Module.symvers \
  --vendor-image /home/user/A9-build/mainline/integ-20261024-29/vendor.img
```

Use `--kernel /home/user/A9-build/mainline/integ30-host/kernel` and
`--encoder-stage /home/user/A9-build/mainline/integ30-host/encoder-stage` in
the normal integ30 integrated packaging command. Existing Codec2 libraries remain the retained inputs. The native kernel linked
successfully before host cleanup removed its old incremental object cache at
`plain-wrapped-unicode-fix11-20261023/scratch/{kernel,obj}`. The explicit
`--reuse-completed` mode above retains that actual link's `source_commit`,
records a separate `validated_source_commit`, verifies all recorded private
source hashes, replays the current SMMU patch against clean sources and compares
it with the compiled inputs, checks native completion receipts, embedded config,
image and export table, and rejects changed pre-existing native source inputs.
It copies the completed image/export/header bundle to a new directory and never
claims a fresh link. Omitting this option requires restoring the old object
cache before the native incremental recipe can run. The
minimal DT overlay is applied by integrated `boot_diag`; a manually packaged
kernel must apply `a9-stock-hvenc.dtso` too. No flashing, rooting or on-phone
command was executed here.

Expected pre-input evidence: `stock HVENC enabled: CP11 persist, NS scratch,
384 MHz floor`; internal HFI registrations6/7/8/4 with at least the sizes above;
persist IOVA within`[0x01000000,0x25800000)`; the protected-domain capability
query and both SCM assignments succeeded; core clock request384MHz before ETB.
The fresh pool allocates from the top of the same window, so its first20KiB
mapping normally starts0x257fb000. Exact IOVA equality with stock's0x257f0000 is
not required: stock's pool also includes other reservations/allocations. Refusal
before session start is an allocator/backend failure to investigate, not encoder
success. A reset after successful setup still leaves bus/protocol/power/firmware
causes open. Require actual EBD/FBD/encoded output to claim progress.

## Retained evidence and remaining gaps

Research root: `/home/user/A9-build/mainline/stock-hvenc-kernel-20261025/`.
The full REA exports were retained and their owned sessions closed. No phone
job, admission or cleanup belongs to this worker. The following small reports
and indexes bind original addresses and the findings above:

| Artifact | Contents / exact digest where applicable |
|---|---|
|`session-sequence-rea/evidence.json`|7 parser/dispatcher/DQBUF records; SHA256 `9ee8aba0cd7556141df937fb6a1daf395dbb36defb5af41301373e16f809c288`|
|`property-values-rea/evidence.json`|3 output-size/default-profile/translation records; SHA256 `27404f5c63e36d1f4ed7ddcbc0fc00f7b87d131a4863b024223bef605fe38e0e`|
|`property-values-hashes.json`, `worked-geometry.json`|86-control/47-helper source inventory and reproduced sizing arithmetic|
|`stock-ion-dt.json`, `stock-smmu-dt.json`|Whitelisted exact saved DT properties, including SYSTEM_SECURE heap9 and master-side apps-SMMU selection|
|`cap3-internal-allocations.json`|Four exact internal allocation/IOVA records from cap3-21.trace|
|`capture-knobs-rea/`, `capture-knobs-checks.json`|Embedded config, globals, parameter-table exclusion,18 VIDC and10 generic event definitions|
|`secure-domain-port.md`, `secure-domain-port-input-hashes.json`|Downstream master-side ownership source and selected current LPAE/SCM contract|
|`kernel-review.md`|One independent review of the concrete new ownership/clock paths, including resolved findings|

Earlier roots under `/home/user/A9-build/mainline/` are
`venus-hfi-host-20261024/{stock-packets-rea,stock-buffers-rea}`,
`venus-causality-20261024/{stock-properties,power-firmware}`,
`venus29-linear-analysis-20261025` and `venus29-etb-analysis-20261025`.
REA IDs cited in the tables resolve in those original exports; hash manifests
retain input identity. Decompiler warnings and incomplete indirect-call coverage
remain in the full records.

Unresolved: actual firmware instruction semantics, actual stock1080p internal
requirements and UBWC plane contents/offsets, complete runtime HFI wire values,
exact CB indices and delivered interconnect votes, selected SYS property5
invocation, and the reset's faulting access/SID. The reference does not invent
these facts. The new protected-memory mechanism is host compiled/tested; only
the user's subsequent integ30 run can establish hardware acceptance or encoding.

## Host validation of this revision

The native link completed before cache cleanup; both modified ARM SMMU objects
compiled, all existing13197 kernel export CRCs match integ29 and the one new
capability export is present. Native config is byte-identical. The final three
Venus modules compiled against that export table, all existing Venus export
CRCs match, and every import resolves with the expected CRC. The new IOMMU
header remains visible to normal C compilation; an `__GENKSYMS__` include guard
keeps formerly opaque pointer types opaque in version hashing. Complete old/new
reachable symbol-type records are byte-identical after the guard, establishing
that this does not conceal a changed public Venus layout.

Focused production-function tests pass4 SMMU groups and7 Venus groups: ownership
publication/retirement, sleeping versus atomic paths, failure quarantine, complete
buffer allocation loops including absent optional PERSIST_1, required persist,
and clock failure before LOAD/START/ETB. A minimal DT overlay was compiled and
applied to the actual integ29 DTB: only the opt-in bool and nonpixel client are
added; every existing node property is unchanged. Final module/source replay and
packaging use the retained current Codec2 build, with no Codec2 source change.
Evidence resides in `kernel/abi.json`, `venus-verified/kernel-trace-checks.json`,
`venus-genksyms/result.json`, `dt-check/checks.json` and `host-checks.json` under
the research root. These are host results; the diagnostic still needs integ30
encoding on hardware.

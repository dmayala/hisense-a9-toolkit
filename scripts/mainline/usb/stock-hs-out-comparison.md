# Stock HS OUT comparison and clock-gating trial

**Cap12 outcome (2026-10-28): rejected.** The owner reports prolonged USB
ADB-offline startup followed by another failed64MiB transfer. Cap12 confirms
GCTL bit0 remained set but OUT again stopped at510 completions since START
(lifetime512 minus2 already present at START). Do not promote the stockcfg
images or treat the clock-gating patch as a repair. See
`E/cap12-host/README.txt` and the run report for exact counter arithmetic,
configuration values and the bounded next experiment. Historical static
comparison and build provenance below remain valid.


The first supported stock-configuration trial changes **GCTL.DSBLCLKGTNG** only.
The stock board requests disabled controller clock gating; its kernel honors
that request. The mainline gadget path normally clears this bit and does not
parse the downstream property. This is a demonstrated policy difference, not
proof that clock gating causes the fixed510 stall. Keep the touch patch and EVT
diagnostics; rebuild the boot kernel, with **no DTB, adbd or vendor change**.

The opt-in `dwc3-sm6115-stock-clock-gating-trial.patch` applies after EVT and
forces GCTL bit0 only for the SM6115 parent in peripheral mode. It runs before
the existing GCTL write on core initialization, including reinitialization.
It preserves other bits and leaves other parents/roles alone. It neither
resets an endpoint nor changes TRB, DMA/AIO, FIFO or recovery policy. Disabling
controller clock gating may increase power consumption; this is a trial, not
a daily promotion. The existing LPM-disable trial remains applied independently.

## Artifact provenance and address interpretation

Evidence root `E=/home/user/A9-build/mainline/adb-stall-20261027/stockcfg-rea`.
Stock package `HLTE556N/boot.img` kernel component SHA256
`bf6f954e1212fbfa2d744ad840b2e1e80ceffdb9ae4390a031b3fd63a6b14e0a`;
expanded Image SHA256
`216ee2b40400e870f689e02cf6cd8771a2f8077f20aed01225738fcbbba9766d`.
Cached `$A9_DATA/recovery/twrp-HLTE556N-31434216263.img` kernel
component SHA256 `b1ac57e388353f045d796c280386819072e3ca80819aa9ed8eb4caed7b3fedc5`,
expanded Image SHA256
`2f0edd65ddb2bfb743727560e740448ae931e0b31972ac4c4e0c063a88f3ceb1`.
The component starts at original image file offset `0x1000`. These kernels
are different; neither is silently substituted for the other.

The cached TWRP kernel was symbolized with the installed vmlinux-to-elf tool:
112033 kallsyms entries; 78370 relocations applied. A read-only, address-preserving
USB excerpt was made from its reconstructed ELF. Ghidra12.1.4 REA carrier SHA256
`e35d254e6b5f099361855607cfc2e681f1a1ad2ecc6028d59276eebfd967a61b`.
Kernel addresses below are linked VAs, not live/KASLR observations. For code,
subtract `0xffffff8008080000` to obtain the expanded Image offset; this is
**not** an offset in the compressed original boot image. Symbols have no source
types. Pseudocode is provider output; instruction-level checks support the
selected clock-gating change. Full inline Evidence and limitations are retained
in `E/twrp-evidence.json` and individual JSON files; both REA sessions closed.
Exact identity of this cached image to the owner's recent TWRP run is unobserved.

## Stock versus current mainline

| Area | Stock binary evidence / mainline comparison |
| --- | --- |
| Clock gating | TWRP `dwc3_probe` at `0xffffff80088f12c8`: property read at `0xffffff80088f1aa4` stores flag35. `dwc3_core_init` at `0xffffff80088edd70`: `ubfx ...,#35,#1` at `0xffffff80088ef840`, OR at `...f844`, GCTL store at `...f85c`. Mainline `dwc3_core_setup_global_control` clears DSBLCLKGTNG for normal gadget setup and lacks the property parser. **Selected trial.** |
| OUT TRBs | `__dwc3_prepare_one_trb` at `0xffffff80088fd510`: 24-bit length, NORMAL type, CSP on non-stream OUT, IOC unless suppressed/chained, CHN for chains, barrier then HWO. It wraps the data ring after slot254, with slot255 reserved for Link. Mainline retains the same basic ownership/flag rule; EVT changes only OUT data capacity to127. No stock fixed510 software cap is observed. |
| Length alignment | `__dwc3_gadget_kick_transfer` at `0xffffff80088fc7c8` and SG helper at `0xffffff80088fd0e8` calculate length modulo maxpacket and append a bounce TRB for an unaligned OUT tail. They do not silently round an arbitrary DMA buffer beyond its allocation. Mainline has the equivalent extra-TRB path; FunctionFS `ffs_epfile_io` calls `usb_ep_align_maybe` for reads. Cap11's 16384-byte queued OUT requests already align to HS512, so no alignment patch is selected. |
| Endpoint setup | `__dwc3_gadget_ep_enable` at `0xffffff80088fe590`: DEPCFG packs endpoint type and maxpacket, physical endpoint number and transfer events; burst applies at SS speeds. One transfer resource is configured per endpoint through the existing setup. Mainline likewise sets bulk/maxpacket and transfer events. No demonstrated resource-count leak or missing IOC difference. |
| Ordinary versus MSM accelerated queue | Stock `dwc3_gadget_ep_queue` at `0xffffff80088fff20` uses the ordinary pending list/map/TRB path. `dwc3_msm_ep_queue` at `0xffffff8008906a58` is a separate SPS/DBM accelerated path requiring its private mode flag and minimum8KiB. Its existence does not prove that FunctionFS/adbd uses it. No DBM/GSI transplant is selected. |
| TX FIFO | `dwc3_gadget_resize_tx_fifos` at `0xffffff80088f5de8` gates on resize policy and operates on IN endpoints, with depth based on MDWIDTH and bulk/iso multiplier. Wrapper post-reset copies a21288-byte TX budget into the core. Stock DT enables resize; current mainline DT does not. Modern mainline has its own IN-only resize implementation; this is a separate difference, not an OUT-ring fix. |
| RX FIFO | No GRXFIFOSIZ rewrite is observed in the inspected stock core/gadget setup functions. TX resizing does not establish RX resizing. Mainline derives OUT capacity from RX FIFO hardware geometry. This is scoped static coverage, not a measurement of stock runtime FIFO values. |
| GRXTHRCFG | `__dwc3_gadget_start` at `0xffffff80088fbba0` clears PKTCNTSEL (bit29 for DWC3, bit26 for DWC31). Mainline gadget start likewise clears it. Host-only threshold branches in core init are not an HS gadget workaround. |
| GSBUSCFG1 | Stock gadget start instructions `0xffffff80088fc0ec`–`...c0f4` replace bits11:8 with14 for revision >=2.70a. Current mainline gadget start has no corresponding write. Runtime reset/bootloader value in cap11 was not captured; do not claim a measured register mismatch. Deferred as a separate controlled candidate. |
| GSBUSCFG0 | Stock core init reads `snps,incr-burst-type-adjustment` and rewrites the burst mask only when that array is present/valid. Mainline has the corresponding property-driven burst setup plus REQINFO support. Neither inspected board DT has that adjustment property; no forced burst-value difference is established. The original decompilation retains this path even though its read/write pointer is the global-register base without an added offset. New capture reports the actual mainline value. |
| GUCTL / GUCTL1 | Stock core sets GUCTL bit14 in host/OTG-related modes; this is host IN auto retry, not gadget OUT. For its DWC3 revision path it ORs GUCTL1 with0x38000 (`0xffffff80088effc4`), disabling park modes; the branch is revision-dependent. Mainline already has the board SS park-disable quirk, but not the HS counterpart. Do not transfer revision-gated vendor values blindly. Deferred for separate testing. |

Nine queried stock package and TWRP functions yielded identical Ghidra
pseudocode, including core init, TRB setup, queue, endpoint/FIFO setup and
wrapper notify. This is not whole-kernel or instruction-byte equivalence.
Cached-image code/data differences remain recorded in the provenance.

## DT property evidence

Offsets are original-file **property tokens** unless marked value. No USB
overlay fragment removes these base-node properties; the board speed/PHY
overrides are documented in `stock-usb-speed-audit.md`.

| Property | package `HLTE556N/boot.img` | cached TWRP image | actual `integ.dtb` |
| --- | --- | --- | --- |
| `tx-fifo-resize` | `0xf8ac20` | `0x2754c20` | absent |
| `snps,disable-clk-gating` | `0xf8ac38` | `0x2754c38` | absent |
| `snps,dis_u2_susphy_quirk` | `0xf8ac44` | `0x2754c44` | `0xbbdc` |
| `snps,dis_enblslpm_quirk` | `0xf8ac50` | `0x2754c50` | `0xbbe8` |
| `snps,has-lpm-erratum` | `0xf8ac5c` | `0x2754c5c` | `0xbbf4` |
| `snps,hird-threshold`, byte0x10 | value `0xf8ac74` | value `0x2754c74` | value `0xbc0c` |
| `snps,usb3_lpm_capable` | `0xf8ac78` | `0x2754c78` | `0xbc10` |
| `snps,parkmode-disable-ss-quirk` | absent | absent | `0xbc1c` |

The wrapper budget `qcom,dwc-usb3-msm-tx-fifo-size=21288` is at package value
offset `0xf8aa84`; corresponding cached TWRP value offset `0x2754a84`.
Stock LPM property presence does not cancel the previously tested mainline
advertisement-disable patch. Keep it fixed to isolate the clock policy.

## Trial interpretation

The hardware snapshot is extended to version2 with numeric GSNPSID, GCTL,
GUCTL/1/2, GSBUSCFG0/1, GRXTHRCFG and FIFO-size registers. It uses the same
existing active/in-use PM pin, endpoint gate and spinlock, with no resume or
MMIO write. Only `--registers` reads it. The collector allowlist includes the
new fields; there are no payloads, DMA addresses or unique identifiers.

Use the existing delayed local collector with `--registers` and mounted
debugfs. Verify `config_clock_gating_disabled=1`; then compare OUT completions
against510. A successful large push is evidence for this candidate, not proof
of the exact silicon mechanism. If it still stalls with the bit set, the
clock-gating hypothesis is weakened and the newly captured bus/park/FIFO
configuration supports the next single-variable comparison. Existing EVT,
DMA/FFS/AIO and touch probe/HSYNC counters remain present.

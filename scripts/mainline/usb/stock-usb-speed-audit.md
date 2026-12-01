# Stock USB speed audit — 2026-10-28

The archived **board policy is High Speed**, including the cached TWRP image.
The generic stock SoC DT describes SuperSpeed hardware, but its board overlay
sets DWC3 to High Speed, substitutes a NOP USB3 PHY, and disables the QMP PHY.
The observed mainline HS enumeration therefore does not yet establish a stock
parity gap. This is static image evidence, not an observation of the TWRP
session reported by the owner. The exact image used in that session remains
unconfirmed.

The reported 113.8 MB/s `adb push` rate alone cannot establish SuperSpeed.
Current AOSP defaults push compression to `Any`; its v2 send path accounts
input bytes before compression, while the reported rate uses that logical byte
ledger. A compressible image can therefore report a rate above the HS wire
limit. Compression negotiation in the owner's particular run is **unknown**.
Primary sources: [commandline.cpp](https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/client/commandline.cpp)
(`CompressionType::Any`, inspected blob `5cd3ab66dd0a7ba0173b01f954fbe76c21269483`),
[file_sync_client.cpp](https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main-16k/client/file_sync_client.cpp)
(`TransferRate`, `SendLargeFile`, inspected blob
`4c8fd0425a165662b7aed3550f16ede2b8d7cd94`). Neither source identifies the
host binary or negotiated features used in that run.

## Method and input identity

`E=/home/user/A9-build/mainline/adb-stall-20261027`.
Format-aware host Python parsing follows Android v2 component offsets,
DT-table entries, FDT tokens, phandles, symbols and overlay fixups. Every offset
below is **zero-based hexadecimal in the original file**, pointing at the
property **value**, not its token or string-table name. Token offsets and full
allowlisted properties are in `E/ss-audit-20261028/usb-ss-dt-evidence.json`;
the reader is `E/inspect-ss-dt.py`. No firmware was modified or committed.
The REA skill's static-evidence workflow was used; no REA engine/runtime or
target process was run, and no REA Evidence ID is claimed.

| File | SHA256 |
| --- | --- |
| `$A9_DATA/HLTE556N/boot.img` | `03ae17607233034a8ee11eaa92deebef32b289d3921a7080fc7fc220044830bd` |
| `$A9_DATA/HLTE556N/recovery.img` | `5ebfef3f08c6e66876983fdd1ebdb06d9584b445b78f829b620e86cfc637ea8f` |
| `$A9_DATA/HLTE556N/dtbo.img` | `a0cee484926103c5ecbd6fd40ae629354d8ba53b89827d2b25fa0858b74761f4` |
| `$A9_DATA/recovery/twrp-HLTE556N-31434216263.img` | `077cac638345071cc6cb31b65ea50715440a98c642437368d2189ac9a38e061b` |
| `/home/user/A9-build/mainline/integ-20261027-43/integ.dtb` | `bd90c66ba5b44e3f6d4209d65f56ff8f01f98f63322d2e2513bdd15d404be9ec` |

The first base FDT is identical across stock boot, stock recovery and cached
TWRP: 327783 bytes, SHA256
`95e54a3f14e1dcbb4a42b5c090f3b34fd48120000d4ed09e7bb58cff6d5a74df`.
It begins at `0xf75000`, `0x1914000` and `0x273f000` respectively.
Their additional small FDT is outside this identity claim.

## Generic stock SoC description

These rows refer to `HLTE556N/boot.img`. The later board overrides matter.

| Node / property | Value | File offset |
| --- | --- | --- |
| `/soc/ssusb@4e00000` compatible | `qcom,dwc-usb3-msm` | `0xf8a84c` |
| wrapper clocks / clock-names | core, iface, bus_aggr, xo, sleep, utmi | `0xf8a964` / `0xf8a9a0` |
| wrapper `qcom,core-clk-rate` / `-hs` | 133333333 / 66666667 Hz | `0xf8aa30` / `0xf8aa40` |
| wrapper `qcom,num-gsi-evt-buffs` | 3 | `0xf8aa50` |
| wrapper `qcom,dwc-usb3-msm-tx-fifo-size` | 21288 | `0xf8aa84` |
| wrapper `qcom,gsi-disable-io-coherency` | present | token `0xf8aa88` |
| child `dwc3@4e00000` `usb-phy` | phandles 138,139 = QUSB2,QMP | `0xf8ac18` |
| child `maximum-speed` / `dr_mode` | `super-speed` / `otg` | `0xf8aca0` / `0xf8acb8` |
| child `snps,disable-clk-gating`, `dis_u2_susphy_quirk`, `dis_enblslpm_quirk`, `has-lpm-erratum`, `usb3_lpm_capable` | present | tokens `0xf8ac38`, `0xf8ac44`, `0xf8ac50`, `0xf8ac5c`, `0xf8ac78` |
| `/soc/ssphy@1615000` compatible | `qcom,usb-ssphy-qmp-usb3-or-dp` | `0xf8b0d8` |
| QMP `reg` / `reg-names` | `0x1615000,0x1000; 0x3cb244,4`; qmp_phy_base,vls_clamp_reg | `0xf8b104` / `0xf8b120` |
| QMP `vdd-supply` / `core-supply` | 140=PM6125 L4 / 141=L12 | `0xf8b148` / `0xf8b158` |
| QMP `qcom,vdd-voltage-level` | 0,925000,970000 | `0xf8b168` |
| QMP `qcom,core-voltage-level` | 0,1800000,1800000 | `0xf8b180` |
| QMP `qcom,qmp-phy-init-seq` | 1248-byte legacy sequence | `0xf8b198` |
| QMP clocks / clock-names | aux,pipe,ref_clk_src,ref,cfg_ahb | `0xf8b6ac` / `0xf8b6e0` |
| QMP resets / reset-names | phy_reset,phy_phy_reset | `0xf8b720` / `0xf8b73c` |
| `/soc/usb_nop_phy` compatible / phandle | `usb-nop-xceiv` / 590 | `0xf8b784` / `0xf8b7a0` |

The base QMP node has no explicit `status` property; the board overlay below
disables it. These legacy wrapper/PHY properties are not a drop-in mainline
binding. Full wrapper IOMMU/bus-vector fields and offsets remain in the JSON.

## Board overrides: stock and TWRP both select HS

The packaged `dtbo.img` contains one overlay at `0x40`, 88642 bytes. Its
SHA256 `3cdff3d0c8437b2d778f6305319afff78fc8573be6e619de90d0e9dd44708bd2`
also matches the stock recovery embedded overlay at `0x18fe040`.
The cached TWRP embedded overlay begins at `0x2729040`, 88658 bytes, SHA256
`74138d6535db5897db0c80ae093dc5840e8c51cf578b5d395499ded185069931`.
Its relevant USB overrides are the same despite a different whole-overlay hash.

| Property / fixup | `HLTE556N/dtbo.img` | `HLTE556N/recovery.img` | cached TWRP image |
| --- | --- | --- | --- |
| fragment26 `maximum-speed="high-speed"` | `0xc880` | `0x190a880` | `0x2735890` |
| fragment26 `usb-phy` two cells | `0xc86c` | `0x190a86c` | `0x273587c` |
| `usb_dwc3` target fixup for fragment26 | `0x11c40` | `0x190fc40` | `0x273ac50` |
| `usb_nop_phy` fixup: second PHY cell, byte offset4 | `0x11c64` | `0x190fc64` | `0x273ac74` |
| `usb_qmp_phy` target fixup for fragment27 | `0x11c94` | `0x190fc94` | `0x273aca4` |
| fragment27 `status="disabled"` | `0xc8d0` | `0x190a8d0` | `0x27358e0` |

The first PHY cell resolves through `qusb_phy0`; the second through
`usb_nop_phy`, **not** `usb_qmp_phy`. In stock boot's symbol table, those label
targets are `/soc/qusb@1613000` at `0xfb31d0`, `/soc/usb_nop_phy` at `0xfb3210`,
and `/soc/ssphy@1615000` at `0xfb31f0`; `usb_dwc3` is the child at `0xfb31a4`.
This proves the intended overlay targets without mistaking raw `ffffffff`
external-fixup placeholders for resolved PHY phandles. The presence of embedded
overlays alone does not prove how a particular unobserved bootloader session
applied them.

## Actual mainline inputs and boot placement

| Compiled `integ.dtb` property | Value | File offset |
| --- | --- | --- |
| `/soc@0/usb@4ef8800` `qcom,select-utmi-as-pipe-clk` | present | token `0xbb10` |
| child `/usb@4e00000` `maximum-speed` | `high-speed` | `0xbc34` |
| child `phys` / `phy-names` | HS phandle103 only / `usb2-phy` | `0xbba8` / `0xbbb8` |
| `/soc@0/phy@1615000` compatible | `qcom,sm6115-qmp-usb3-phy` | `0x6810` |
| QMP `status` | `disabled` | `0x6940` |

Source agrees: `sm6115-hisense-hlte556n.dts` lines383–405 override the SoC's
two-PHY default. `sm6115.dtsi` lines891–940 describe the disabled QMP and its
clocks/resets/TCSR/orientation graph; the board provides no QMP supplies.
These source files are external shared inputs; they were not edited.

The delivered EVT trial's v2 **boot DTB component** starts at `0xd9d000` and
is byte-identical to `integ.dtb` above (104310 bytes). Its 391-byte
`recovery_dtbo` DT-table component contains a327-byte minimal TLMM overlay,
with no USB property or USB fixup. Mainline USB board changes would therefore
belong in the **boot DTB**, not that minimal DTBO. Any future repack would have
to permit both kernel and DTB differences while retaining the original Magisk
ramdisk, trial/daily cmdline and other components.

The matching upstream driver is **`phy-qcom-qmp-usbc.c`**, selected through
`CONFIG_PHY_QCOM_QMP_COMBO`, with SM6115 using `qcm2290_usb3phy_cfg`.
It requests `vdda-phy` and `vdda-pll`; generic-stock `vdd`/`core` property names
cannot simply be copied. INTEG43 sets QMP_COMBO and TYPEC to modules. No QMP or
Type-C entry occurs in the audited INTEG43 vendor `modules.dep`, `.alias` or
`.load`; the driver is not supplied by a DT edit. That audit does not certify
every later vendor image. A usable boot-only experiment would require kernel
config/provider changes in addition to DT wiring, supply translation, clock
selection and orientation handling. Board SS lane routing remains unverified.

## Build decision and next discriminator

No `test-kernel-20261028-ss` boot images were built: these inputs provide no
stock-equivalent SS board configuration to reproduce. No new ABL/image-identity
PASS or kernel fix is claimed. Existing touch+EVT boot images and HS path are
unchanged. The audit README is in the requested output directory.

The next single discriminator is **host negotiated speed while TWRP is
actually running**. At the owner's next authorized TWRP session, read only
the already-established USB device's host sysfs `speed` attribute. For the
same topology path provided by the owner, the command is:

```sh
cat /sys/bus/usb/devices/5-4/speed
```

The owner should verify that this still names the phone's port after
re-enumeration and return only `480` or `5000` (or the actual numeric value).
No descriptor/serial dump or new push is needed. This worker did not execute
that command or touch the phone. A measured5000 would justify reconciling the
exact recovery/overlay in that run before a clearly labelled SS experiment;
480 would retain the HS stall as a meaningful stock/mainline comparison.

Validation: complete FDT structures parsed; five independent direct-file byte
checks confirmed stock/TWRP HS and QMP-disable strings plus mainline HS. Free
disk remained above15 GiB; no archive/deletion was needed. No device operation,
sudo, push, raw firmware export or unique device identifier was used.

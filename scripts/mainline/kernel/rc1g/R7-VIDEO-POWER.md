# Release r7: restore the shipped VCODEC0 hardware-mode trigger

Coordinator hardware testing of release r6 passed boot, Bluetooth, sensors,
USB, audio/ADSP and Venus node registration, but a three-second 320x240 AVC
screen recording produced zero bytes. The same r7 baseline system/userspace
with the historical kernel/modules produced 5336 bytes. The r6 trace reaches
successful HFI session/property/buffer-requirement replies and venc_pm_get,
then venus_pm_acquire_core returns -110. The phone was reverted by its owner;
this investigation performs no device operation.

## Confirmed difference

The missing input is in the **built-in clock provider**, not a different Venus
module default. The historical R7 object is identified by the native member
index: gcc-sm6115.o SHA256
2f64aae08db97b60a2623415e5d1450e6e81bb0fe7f76cb6a034e6e34a8a2bba.
Its gcc_vcodec0_gdsc object is 1504 bytes, exactly as in r6. All object bytes
agree except byte1443: R7 has 2, r6 has 0. For the pinned ARM64 layout this is
the high byte of the u16 flags field at offset1442:

| Input | Historical R7 | Release r6 |
|---|---|---|
| gcc_vcodec0_gdsc.flags | 0x200 (HW_CTRL_TRIGGER) | 0 |
| a9_stock_hvenc module default | false | false |
| a9_mapped_eos default | false | false |
| a9_stock_work_mode default | false | false |
| a9_output_size default | false | false |
| a9_bidir_buffers default | false | false |
| qcom,a9-stock-hvenc DT property | present | present |

The five Boolean module defaults are read from ELF NOBITS/BSS, not inferred
from modinfo descriptions. The DT property enables the stock internal-buffer
path in both tuples despite the false module default. All DT property bytes,
including Venus clocks, power domains, interconnects and stock options, match.
The R7 vendor loader uses plain insmod without Venus arguments. A complete
vendor text-file scan, boot arguments and ramdisk scan finds no Venus parameter
overrides; r6 preserves those loader files.

Native byte comparisons also match vcodec_control_v4 (376 bytes),
venc_power_v4 (192), load_scale_v4 (888), sm6115_res (312),
venc_start_streaming (2452) and venc_set_properties (2020). Inlined core
acquisition helpers do not have separate exact-name symbols. These comparisons
are static evidence, not a claim that equal aliases alone imply equal behavior.

The original R7 linked vmlinux and exact raw Image independently confirm the
provider word is 512. Raw Image SHA256 is
85c4f1ba155ed02b273660568565938afc0721efdebba8143a0b245c60056694;
the word is at Image offset30255578. The same ELF/Image check rejects r6's zero.

## Why this causes the failure

In drivers/clk/qcom/gdsc.c, only HW_CTRL_TRIGGER installs the generic domain's
set_hwmode_dev/get_hwmode_dev callbacks. The missing bit therefore makes
Venus's dev_pm_genpd_set_hwmode call return -EOPNOTSUPP. vcodec_control_v4 then
uses its legacy wrapper-register polling with a 100-microsecond timeout. The
captured acquisition failure is consistent with that path. The filtered trace
does not distinguish the power-on and power-off sub-polls.

REA/Ghidra analysis of the exact shipped venus-core module confirms that call,
the -95 fallback and the 100us/-110 paths: Evidence
`ev_78901c4f325a904f3abf883b2701549b85c5c90dd07c195a367fb2a18d989ca8`.
Pseudocode is decompiler output; it is not substituted for original source.
The preexisting public video/sm6115-vcodec-hw-trigger.patch supplies the exact
one-line correction and upstream attribution. The video README already
explains the same provider failure. The prior source audit left GCC as a stale
source-path exception; its alias/object-name checks missed this data-field
regression.

## Fix and regression test

The cumulative source correction now adds `.flags = HW_CTRL_TRIGGER` to
**gcc_vcodec0_gdsc only**. It changes no Venus module code/defaults, clock/ICC
votes, timeout, DT property or functional config. All earlier corrections,
compiled trial deadline0, ordinary QCOM watchdog, tuple checks and two-build
reproducibility requirements remain.

There are now 18 explicitly corrected source files and 94964 unchanged files
in the source alias preflight contract. After each native build, the verifier
reads the actual gcc_vcodec0_gdsc symbol and checks the word in both vmlinux and
raw Image. The version-specific field offset is bound to the pinned ARM64
headers/config/source digest and exact 1504-byte symbol size; an unexpected
layout refuses. `functional-parity.json` carries the Image-bound proof and
both runs must attest video_power_policy_pass=true before a tuple consumer
accepts them.

The regression test reproduces the zero flag, accepts 512, and rejects a
changed layout or mismatched ELF/Image bytes. Separate read-only artifact checks
reject the actual completed r6 Image and accept the exact original R7 Image. No timeout is
extended and no metadata check is weakened. Fresh release r7 native builds,
swap/ABL, and another owner-run hardware encode remain unproved until run.

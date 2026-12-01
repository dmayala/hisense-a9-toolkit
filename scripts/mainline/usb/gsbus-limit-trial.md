# SM6115 GSBUSCFG1 experiment

**2026-10-28 result: FAILED in cap13.** All four live samples read 0x1e00,
field 11:8=14, with normal EVT clock policy. The 64 MiB push timed out 124 again;
clean OUT completions remain 548-38=510 since START. This register field alone
does not repair the stall. Images are preserved with a REJECTED.txt marker.
See [the closing evidence summary](adb-stall-conclusion.md). The instructions
below document the consumed experiment; no further trial is requested.

Start from EVT (`882d07a`), including touch `c064fa5`, with EVT's normal clock
policy. **Do not apply the rejected stock clock-gating patch.**

`dwc3-sm6115-gsbus-limit-trial.patch` replaces only GSBUSCFG1 bits11:8 with14
at gadget startup, after GRXTHRCFG setup and before NUMP setup. It reads the
register first and preserves every bit outside mask0x0f00, including bit12.
For the cap12 value0x1700, the result is0x1e00. Other original values retain
their own unrelated bits; bit12 is preserved, not forced on.

The helper is restricted to the SM6115 parent, peripheral mode and DWC3 IP
revision>=2.70a. Cap12 identified DWC3v3.30a. It is called again on gadget
startup/reinitialization. No GSBUSCFG0, GCTL, park-mode, FIFO, TRB, DMA/AIO,
interrupt or recovery policy is changed by this experiment.

Evidence: cached TWRP `__dwc3_gadget_start` instructions
`0xffffff80088fc0ec`–`0xffffff80088fc0f4` mask the field and OR0x0e00;
cap12 observed field7. See `stock-hs-out-comparison.md` and
`E/cap12-host/README.txt` (`E=/home/user/A9-build/mainline/adb-stall-20261027`).
This establishes a configuration experiment, not a cause or repair of the
fixed510 completion stop. Actual stock runtime register readback remains
unmeasured.

`dwc3-live-config-registers.patch` is the independent read-only debugfs portion
of the previous diagnostic. It contains no clock-gating change. Hardware
snapshot version2 reports live numeric `config_gsbuscfg0`, `config_gsbuscfg1`
and the existing clock-policy indicator, alongside the earlier endpoint,
event, link, FIFO and configuration fields. The current collector already
allowlists these values. Reads require `--registers` and retain the existing
active/in-use PM pin, endpoint gate and lock; they cannot resume the controller
or write registers. Default collection remains software-only.

Build the boot kernel only: fresh gadget/debugfs objects on the exact frozen
EVT/INTEG43 native inputs, retaining normal EVT core.o and touch/DMA/FFS/AIO
diagnostics. DTB, Magisk ramdisk, cmdline, adbd, vendor and the separate battery
module need no change. The trial and daily layouts retain their original
dev10 components and headers except kernel and required kernel metadata.

Focused checks: `test-gsbus-limit.py --kernel-source <patched-private-source>`
uses the actual helper to verify masking/idempotence and scope, and the actual
snapshot/parser to verify numeric bus values and unchanged read-only guards.
Full ARM64 compile/link, config/ABI, component identity and ABL checks remain
required for the delivered images. Passing host checks is not hardware proof.

For the owner, stage all three collector scripts together in
`/data/local/tmp/adb-out-diag/` and use the existing delayed local wrapper:

```sh
/system/bin/toybox nohup /system/bin/sh /data/local/tmp/adb-out-diag/collect-adb-out-delayed.sh 45 --registers </dev/null >/dev/null 2>&1 &
```

With debugfs mounted, expect `config_gsbuscfg1=7680` (0x1e00) if other bits
match cap12, field11:8=14, and normal clock policy
`config_clock_gating_disabled=0`. `config_gsbuscfg0` is observed, never forced.
The wrapper writes the local0600 output without needing an ADB shell during
the stall; missing debugfs remains explicit. Then compare the owner's bounded
64MiB test and completions since the latest successful START against510.

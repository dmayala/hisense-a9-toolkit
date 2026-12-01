# R130 watchdog and USBOV IRQ correction

R128 hardware showed ~16 wdog-snarl IRQs/second with `0x1653=0x83`.
Bits 6:4 were left inherited by mask `0x8f`: selector zero means 62.5 ms.
Stock Hisense `smb5_probe` at `0xffffff8008a27cc4..0xffffff8008a27cf0`
defaults `qcom,wd-snarl-time-config` to selector 7 (8 seconds); its write
at `0xffffff8008a289e8..0xffffff8008a28a2c` includes those selector bits.
R130 writes `0xf3`, changing only the snarl timeout from R128's measured
value. The existing 16-second bark, 8-second bite, charge-disable-on-bite
and bark/plugin enables remain. Stock's default bark is a separate value;
R130 retains R127's shorter bark and five-second attached RTC fallback.

Stock's table at `0xffffff800a069a00` and request path at
`0xffffff8008a292f0..0xffffff8008a29314` register snarl as a wake IRQ.
The stock PMI632 variant flags (`0xffffff8008a27720..0xffffff8008a27740`)
exclude SW_THERM_REGULATION_WA, so the thermal-work branch at
`0xffffff8008a36950..0xffffff8008a36994` does not apply. The remainder
of its snarl handler reads SOC/health/status and publishes changes. It
does not invalidate input-current programming or pet the watchdog.
Our ordinary sample/notice path already reports those changes; R130's
snarl callback returns without I/O, policy work or an extra two-second
wake vote. The hardware wake IRQ remains enabled. Bark still requests
immediate policy work and a healthy-policy pet. Faults retain charge stop.

Stock USBOV (`0xffffff8008a36c50`) reads `0x1310` bit 3 and handles
assert/deassert separately with delayed status debounce. Qualcomm's
reference explicitly describes short spurious OV pulses on some PMICs.
An IRQ count on a nominal 5 V supply alone does not establish sustained
overvoltage or identify its electrical cause. R130 samples that comparator
in the threaded IRQ and ignores stale/duplicate state; actual transitions
still request policy, and read failure requests a fresh policy sample.
USBOV no longer forces ICL reprogramming. Existing hardware protection,
sample-based fault decisions and real-edge wake behavior stay in force.
This is an edge filter, not a claim to implement stock's full debounce.

`USB source` logs compare the last successfully applied `(source, uA, mode)`
tuple, independently of a forced ICL refresh on resume or another IRQ.
Source changes with equal ICL/mode are still reported.

`test-snarl-storm.py` executes production functions on the existing fake
regmap: inherited selector correction, repeated snarl and USBOV events,
real OV stop/recovery, change-only logs and PM/bark watchdog pets. Its
7-second maximum pet gap is a host scheduling model, not a hardware
latency guarantee. `test-suspend-charge.py` retains PM/thermal/QG coverage.
No boot or DT change is needed beyond R128's installed 13 IRQ specifiers.

Static evidence, source reference URLs, exact build/ABI checks and image
diff are in `runs/los24/r130-snarl.md` and `A9-build/los24-r130/`.
No hardware testing is performed by this worker.

# R131 gadget VBUS notification

The selected R128 boot DT has `qcom,sm6115-dwc3`, `qcom,dwc3` at
`/soc@0/usb@4ef8800` and a peripheral `snps,dwc3` child. It uses
**dwc3-qcom-legacy.c**, not the newer `qcom,snps-dwc3` glue. Legacy glue
already consumes EXTCON_USB and toggles QSCRATCH VBUS_VALID, but the board
has no extcon property/provider. Its unconditional probe override leaves the
UDC configured after a host is replaced with a wall charger.

The battery driver now provides EXTCON_USB plus permanently-false USB_HOST
(the legacy glue registers both). It reports data only when VBUS is present
and APSD identifies SDP, CDP or FLOAT. This matches stock smb5's device-mode
notification eligibility; OCP/DCP/QC remain charger-only. Input limits,
charging/thermal policy, wake IRQs, watchdog and RTC are unchanged. Failed
telemetry retains the last data state; valid presence/source still publishes
after an unrelated charge-policy fault.

`usb-extcon-dt.py` adds only the charger phandle (if absent) and the parent
USB glue's `extcon` link. The child stays peripheral: no USB_HOST/OTG supply,
Type-C/PD controller or role switch is enabled. Module and DT must be
installed together. A deferred USB probe waits for the module's provider;
no kernel Image rebuild or UDC/configfs userspace changes are needed.

The awake 1Hz freezable battery worker calls `extcon_set_state_sync` after a
fresh sample. Repeated synchronization is deliberate: the selected legacy
consumer initially forces VBUS true when both cables are false, even if the
provider was already false before deferred probe, and rebind repeats that
initialization. A subsequent existing worker iteration corrects it without
a new timer, wake vote or hardware poll. extcon emits a status notification
per successful awake iteration; this is not a claim of lower awake CPU use.

The legacy notifier directly touches QSCRATCH without a runtime PM get. Its
probe forbids runtime PM; the freezable worker is stopped before system
suspend and thawed after all device resume callbacks. Publication is kept
out of `refresh_locked` and the battery's suspend/resume callbacks, so it
cannot write consumer MMIO while its system-suspend clocks are off. The
first resumed worker iteration publishes the new cable state. Existing
physical plug/source IRQs and attached-only five-second policy alarm remain
the wake path.

The expected kernel chain is PMI632 sample -> EXTCON_USB=false -> QCOM
legacy VBUS override clear -> DWC3 disconnect interrupt -> UDC `not attached`
-> existing R124 observer DISCONNECTED -> android0 wake vote release. The
reverse eligibility edge asserts VBUS and permits the still-bound gadget to
enumerate. Tests cover source decisions, fresh/error samples, unchanged
initial-false reassertion, source changes and PM publication ordering.
Hardware disconnect/re-enumeration and suspend/charging need coordinator
qualification; no on-phone success is claimed by this source change.

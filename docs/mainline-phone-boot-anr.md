# Phone boot ANR: endpoint tracing and console latency repair

Follow-up: [integ38 Power HAL ordering and attribution gap](mainline-integ38-boot-anr.md).
Its Phone stack is receiver registration, and the retained bootstrap dump
leads to the separate Power HAL; the Phone RPC's remote owner remains missing.

Host-only investigation, 2026-10-26. Started at main16de68d; rebased onto
main3c6fa17 before delivery. No phone access or push. The exact remote cause
of the phone ANR remains **unproved**. The change below fixes an ineffective
console configuration; it is a startup latency mitigation, not a measured
zero-ANR result or proof of a missing satellite service.

## What the retained incident establishes

Integ33 has **one confirmed `com.android.phone` ANR**, the Safety Center
`REFRESH_SAFETY_SOURCES` broadcast timeout (cause2), rather than two events.
The two retained ANR files include a system_server bootstrap dump; that file
is not a second confirmed ANR. See
[the sweep findings](mainline-integ33-sweep-findings.md).

Its 67,294-byte phone trace places the main thread in
`IActivityManager.checkPermissionForDevice` through permission enforcement,
`PhoneInterfaceManager.registerMmTelFeatureCallback` and IMS initialization
on the main Looper. This is consistent with the main thread being unable to
dispatch/finish the Safety Center broadcast while waiting on a framework RPC.
The trace does not show the receiver running or retain the remote thread/lock;
it cannot identify which operation in system_server delayed the reply.

Integ31 is different: its 63,397-byte trace enters `SatelliteManager` during
`PhoneGlobals.onCreate`, then service-manager lookup. Its two real events
include the Safety Center timeout and a startup timeout. These observations
must not be collapsed into the same measured stack.

## Stock first: what service is queried

The actual integ33 `framework.jar` SHA256 is
`9a3161e1879aadf8b9f8ceef162c68d0f0f6ce1ce4825c7161a3b5a19392eb94`.
Original DEX instruction inspection resolves this chain:

```
SatelliteManager.getITelephony
 -> TelephonyServiceManager.getTelephonyServiceRegisterer [literal "phone"]
 -> ServiceRegisterer.get -> ServiceManager.getService -> rawGetService
 -> ServiceManagerProxy.getService2 -> checkService2
```

The endpoint is ordinary **`phone` / `ITelephony`**, published inside
`com.android.phone` by `PhoneInterfaceManager`. It is not a satellite HAL.
The installed TeleService APK SHA256 is
`74973495f61d48cf75c466491f50f1c14889a74874c74d7215a5c0e12f4ac340`;
REA static inspection confirms phone construction precedes publication.
[AOSP Android11](https://android.googlesource.com/platform/packages/services/Telephony/+/refs/heads/android11-release/src/com/android/phone/PhoneGlobals.java)
uses the same application-owned endpoint and construction-before-publication
order. That Java comparison is source-only: the OEM Android11 TeleService APK
was not inspected. Actual stock native eager QCRIL1/2 behavior and its existing
mainline repair are documented in
[STARTUP.md](../scripts/mainline/cellular/stock/STARTUP.md).

The installed proxy delegates to `checkService2` without a publication loop.
[AOSP16 native ServiceManager](https://android.googlesource.com/platform/frameworks/native/+/refs/heads/android16-release/cmds/servicemanager/ServiceManager.cpp)
implements this as `tryGetService(name, false)`: it checks access and returns
null if absent. Thus missing `phone` alone does not account for a long wait
in this stack, and supplying a satellite stub would not repair it. Integ33's
`activity` endpoint was necessarily already reachable for its permission RPC.

## Confirmed image configuration defect

The mainline board selects `serial0:115200n8`; saved integ33 kernel.log records
the legacy `ttyMSM0` console enabled at0.999718s (line704). Both the saved
stock and integ33 kernels initialize `console_printk` to `[7,4,1,7]`.
The package stock base DTB has no chosen stdout property; this bounded static
comparison does not prove the final stock console after bootloader fixups.

Mainline's attempted mitigation was a vendor-init write of1 to
`/proc/sys/kernel/printk` **after boot completion**. It misses the startup
interval and the effective enforcing policy denies it: longest-prefix genfs
label is `proc`; actual compiled-policy queries give vendor_init
`proc:file open=1, write=0`. Adding that write at early-init would still fail.

The kernel's GENI console writer polls for TX completion while holding its
UART lock with local IRQs disabled. Android logd also synchronously forwards
audit records to kmsg. Integ33 actually exceeds audit backlog64 at87.261s
and156.247s on boot152, and67.384s on boot153; this is real logging pressure,
not proof of the phone RPC's exact blocking instruction. Stock also has
backlog64 and a60s wait initializer, while its audit receive path lacks the
newer explicit receive penalty sleep. Neither observation proves a direct
service-manager audit wait: Android16's
[SELinux logging callback](https://android.googlesource.com/platform/external/selinux/+/refs/heads/android16-release/libselinux/src/android/android.c)
uses liblog, not a direct USER_AVC netlink send.

The repair sets the Android kernel's compiled console default to1 and the
normal Android ramdisk's explicit default `loglevel=1`. The ineffective
vendor-init write is removed. This avoids relying on the boot header overflow
field: ABL ignores it, and integ33's510-byte primary field has no room to append
another argument. `/dev/kmsg` records, the boot logger, SELinux enforcement,
audit settings and panic kmsg_dump remain; normal console forwarding changes.

The incremental kernel recipe updates generated headers and embedded config,
recompiles **printk and sysrq**, and requires their compile results when reusing
a completed kernel. Image assembly checks the exact allowed config delta and
refreshes the changed debug RC. An old kernel/vendor reuse is insufficient;
rebuild the kernel before the next image. No frozen image was modified.

## Host validation and remaining root-cause gap

Evidence: `A9-build/mainline/integ33-phone-boot-anr-host/`. Three focused groups
passed: the exact configuration delta/idempotence/refusal cases; actual ARM64
compilation of printk and sysrq with old/new headers and ELF inspection of
`console_printk` (`[7,4,1,7]` versus `[1,4,1,1]`); compiled enforcing-policy
queries, complete vendor init verification and both production payload paths.
Python/shell syntax and diff whitespace checks pass. No full kernel link,
new bootable image or hardware ANR qualification was performed.

`stock-evidence/integ33-phone-stock-report.md` retains the original DEX offsets,
source references, stock kernel addresses, input hashes and REA evidence IDs.
No raw runtime identifiers or firmware are committed.

To finish the original ANR task, a contemporaneous remote system_server Java
trace and Binder transaction owner are still needed during the confirmed phone
broadcast timeout. The retained bootstrap dump is not that trace. Host evidence
does not establish a missing service, an exact deadlock, or that the console
repair eliminates the ANR; keep A_stability failed until measured otherwise.

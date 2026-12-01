# RC1-M boot8-r4 AVC cleanup

This is a source-only follow-up to hardware-accepted boot8-r3 vendor
65f4097e6c86492f277b985f72dbc2c247cfd3222d8e7fd0f704ab354da4e35c,
source d083c71efbcbd7fa44dbc4da53c4a622eb61074c. The coordinator confirms
that the MPSS create AVC is gone, hotspot works and station Wi-Fi reconnects.
No worker policy/native/image build or device operation was performed.

[The complete per-row disposition](BOOT8-R4-AVC-TRIAGE.json) covers 71 input
rows: 70 complete and one truncated. There are 38 expected/security/optional
rows, 23 rows needing minimal access, and 10 initiating source accesses removed
or corrected. Five generic sysfs uevent rows need a resolved leaf path before
an exact label can be written; they remain denied. The malformed last row is
unclassifiable and never a basis for policy. The human-readable table lives in
runs/los24/kenpachi-boot8-r4-avc.md and the local artifact directory below.

Mesa's Android option reader tries debug.mesa.*, vendor.mesa.* and mesa.*.
These public graphics configuration namespaces currently fall into default_prop.
Add dedicated read-only system/public and vendor/public types, preserving the
more-specific existing HUD label. Readers are the existing Mesa/DRM metadata
client set plus GPU probe and boot animation. No default_prop access or property
setter is added. Attribution of the area-only denial to this source path is an
inference; the input does not contain a per-property runtime trace.

Other narrowly scoped policy changes allow boot animation to read the existing
EInk uevent label, system_app/bootanim to stat graphics nodes (getattr only), and
SystemSuspend to read USB wakeup statistics. Four expected init noatsecure probes
use exact dontaudit rules; AT_SECURE stays enabled. There is no generic app
sysfs read, raw device open, network capability or ptrace permission.

The source cleanup removes vendor attempts to set core user security properties,
legacy rild.libpath and the system-owned Bluetooth audio selector; removes a
redundant PHH codec trigger while keeping unconditional HIDL selection; replaces
a camera diagnostic ls against /dev/kmsg with shell output; and lets the EInk
setup service use the existing readproc group rather than probing ptrace. Vendor
fingerprint init stops writing the /data/vendor_de parent. Vold owns user roots
and the framework creates/restores fpdata before the legacy HAL's activation.
The module, service, fingerprint dump-write denial and owned fpdata setup remain.

The baseline vendor manifest has no optional Lineage touch/livedisplay/health or
secure-element HALs. Granting service lookup would not implement them. The stock
radio's HIDL SystemSuspend lookup is also incompatible with the selected
AIDL-only service; no cosmetic allow is added. A call/suspend failure would need
a separate compatibility implementation. A crash_dump attempt against vold must
be correlated with existing crash evidence; encryption-process ptrace remains
denied. These observations are not assertions that every feature is qualified.

The single later coordinator command is
/home/user/A9-build/los24-rc1/kenpachi/rc1m-g9-boot8-r4-avc/run.sh.
It freezes the exact staged source, compiles policies for the existing img49/r5
platform models, checks positive and negative access expectations, prepares once,
then builds one release vendor and its diagnostic twin. Existing native/module/
firmware cohorts are reused; no native rebuild is requested. The coordinator's
accepted count-only inherited neverallow comparison from r3 is preserved; new
categories or changed rule text still refuse. The runtime -N compilation is not
a claim that inherited neverallow violations are fixed.

The final image comparison requires exactly the seven changed integration
payloads plus generated build.prop. Both accepted battery and Wi-Fi controller/
hotspot bytes are preserved. Existing disk budgets apply without cleanup or
reserve relaxation. Pending generic uevent paths do not authorize a blanket
sysfs exception. All build/hardware acceptance and cleanup belong to Claude.

# RC1-M boot8-r3

Boot8-r3 consumes the existing completed RC1-G r9 Image/module cohort, with one
explicit module-only replacement. It does not modify an already assembled image
or claim that the original reproducible kernel build produced the new module.

The profile's `kernel.battery_module` names a SHA256-pinned JSON specification.
Its `module`, `receipt` and `inputs` entries each contain `path` and `sha256`;
`source_root` and `source_commit` bind the module's corresponding source. The
selected producer is byakuya/battery-transient-r9 commit
70722812e36b223abce02855cc3644cd93dfc329, module SHA256
8ffd1de14d61757a050f6d705c29f213b6de5c37e10f620617430245c73958f8.

`battery_module.py` checks the original package and prepared ABI inputs, the
committed canonical sources and materialized candidate sources, native receipt,
actual imported CRCs and complete loader contract. `kernel_bundle.py` selects
that module before building the normal 103-module bundle and dependency graph.
Its receipt records the original paired Image and the separate replacement
producer. The original two-pass package remains untouched. This module was built
externally and lacks `intree=Y`; its existing external-module taint remains.

The boot AVC `a9_wifi_radio add_name name=recovery` originates in the daily
controller's `prepare` operation. Shell `>` uses O_CREAT; r9 fs/namei.c
`lookup_open()` can call `may_o_create()` before finding a cold positive sysfs
attribute. The existing recovery attribute is defined by remoteproc_sysfs.c.
Use `echo disabled | dd of="$m/recovery" conv=nocreat,notrunc status=none`.
Toybox removes O_CREAT for nocreat. The required write and disabled readback
remain; no SELinux permissions are added. Both the source transform and the
committed integration payload are updated, including dependent source hashes.

Coordinator command and evidence:
`/home/user/A9-build/los24-rc1/kenpachi/rc1m-g9-boot8-r3/`.
`coordinator-run.py --check` performs read-only intake, including actual repo
source resolution and the native battery producer check. Without `--check` the
coordinator prepares inputs once, assembles one fresh release vendor, then makes
the existing diagnostic twin. No native component rebuild, LOS lock, network or
device operation is involved. Existing disk reserves apply; source readiness
is separate from available assembly space. Existing native/component receipts are reused. The hotspot add-on below also changes
vendor CIL, so the coordinator runs the real img49/r5 policy compilation and
queries before vendor assembly. Existing strict neverallow findings are compared
to boot8-r2 and are not claimed fixed here. Hardware qualification of this
combined vendor remains with the coordinator.


The 2026-11-17 hotspot add-on removes the obsolete AP property gate from both
the canonical Android Wi-Fi init/wrapper and this release integration payload.
`hostapd` remains disabled/oneshot with its AIDL interface declaration. Init
starts it on servicemanager's lazy request; the wrapper still requires the build
flag, `ready=1` and wlan0 phy. `ready=0` still stops it. No AP starts just because
the radio becomes ready and no default network identity/credential is added.

The paired r9 ath10k source advertises NL80211_IFTYPE_AP (mac.c:10055), maps
AP interfaces to WMI_VDEV_TYPE_AP (mac.c:5639), and implements AP-compatible TLV
interface limits (mac.c:9694) and WMI vdev creation (wmi-tlv.c:2137). SNOC uses
WCN3990 (snoc.c:68). This supports exposing AP mode through the existing driver;
actual beaconing/association/tethering with the release firmware remains
unqualified. Historical first-run documents qualified STA only, rather than
finding AP unsupported.

The compiled boot8-r2 r5 policy already permits hostapd's AIDL registration,
shell/toolbox entry and hostapd data access. Effective queries show two missing
wrapper requirements: same-domain execution of hostapd's own labelled binary,
and parent `/data/vendor/wifi` traversal. Add exactly those permissions, mirrored
in source-round10.cil. Do not grant parent directory read/write, generic vendor
execution or credential access outside the existing hostapd subtree.
`compile-policy.py` checks both platform models and reuses a completed exact
compile on subsequent entry; the worker has only prepared this command because
the coordinator runs builds.

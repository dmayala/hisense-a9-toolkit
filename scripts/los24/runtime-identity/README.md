# RC1-A runtime owner inputs

`delta.py` defines the complete R131 boot/vendor assembly delta. `assemble.py`
is an offline coordinator command, pinned to R131 and a frozen source commit;
it writes only under `/home/user/A9-build/los24-rc1/byakuya`. It builds the
Bluetooth gate, verifies the seven host and Android shell groups, compiles the
paired split policy, applies the delta, scrubs free ext4 blocks and scans the
raw/unpacked outputs. It never installs, publishes or accesses a phone.

R7 startup corrections: Bluetooth setup tests `vendor.a9.bt.inputs.ready=1`
and its published `/vendor/etc/bluetooth/local-bd-address` bind. It no longer
traverses `/mnt/vendor/a9-identity/bluetooth`: that private path's parent is
not searchable by a9ml_bt on the installed enforcing build. The producer
publishes readiness only after its read-only bind; native configured-HCI and
HAL identity equality checks remain. No SELinux permission is added.

Sensor owner acquisition and setup start at `early-boot`, after post-fs-data
and persistent properties. Stock requests boot_slpi at early-boot; R131 began
our setup at post-fs-data. RC1's later boot acquisition consumed the HAL's
20-second readiness wait, causing it to register an empty list before ADSP
was ready. The generated sensors HAL rc now has `disabled` and starts on
`vendor.a9.sensors.ready=1` (ADSP running, listener ready, SNS advertised).
It has no init `interface` declaration that could bypass the gate. The existing
VINTF declaration makes SensorService wait for registration. Failure is still
terminal: once setup has a nonempty state and exits, start the unchanged HAL
to report its existing empty list; disabled/unset kill switch also starts the
empty HAL at boot. The initial stopped setup property cannot open this path.
There is no added sleep, longer timeout, HAL rebuild, DSP restart or partition
write. Early acquisition replaces the same synchronous acquisition at boot;
ADSP startup can overlap later boot work. Host regressions and Android's init
parser validate the new ordering; actual sensor count/boot cost await install.

Stock Bluetooth behavior is established by retained REA in toolkit
`runs/sol-bt.md:223-266`: libbtnv SHA256
`cefcb301b8efdf3989949d210c430788c14355c46a68b6e792f2f7090e4c4a2f`,
`bt_nv_read` ELF 0x1294 and `bt_nv_cmd` 0x14c0; QTI HAL SHA256
`71ec5fa91120aae625fe3bc119b232338d35b8da64dbc7a4e6f32e71693514d8`,
`BluetoothAddress::GetLocalAddress` body 0x3daec and QMI DMS body 0x3d78c.
The stock chain includes persist `/bluetooth/.bt_nv.bin` item 1, configured
paths/properties, optional modem DMS, and generated fallback. This implementation
reads that NV file through a private `ro,noload` mount, then reads the owner's
boot/persistent BT properties, then uses a **stock-style generated public BD
address**, with the local/unicast bits set. The generated fallback is boot-local;
it does not persist the value as stock does. It is not a BLE static-random
address. A new address may result on each boot without valid factory/property
input. It never starts MPSS/DMS just to acquire Bluetooth identity. The known
backup's empty NV directory is negative evidence only, not a factory value.
Configured arbitrary `ro.vendor.bt.bdaddr_path` is deliberately not opened.

The owner-local six-byte LE address is a RAM bind over a zero-length vendor
mount-point file. The retained HAL binary still verifies that path against the
live controller before and after HCI_USER binding. The changed root gate adds
MGMT SET_PUBLIC_ADDRESS, following the retained Linux 7.2 implementation in
`net/bluetooth/mgmt.c:set_public_address` and
`net/bluetooth/hci_sync.c:hci_dev_init_sync`. Linux performs its normal queued
HCI_CONFIG sequence; READ_INDEX_LIST and exact HCIGETDEVINFO equality must pass
before admission. The old DT-comparison CLI remains usable by older builds.
Actual first setup without a DT address still requires coordinator qualification.

VCOM is removed from the DT. R131's FP9929A driver already reads ABL's
`androidboot.eink_vcom` first, and refuses power without valid calibration once
the fixed DT fallback is removed. No new default, freeze latch, regulator,
deadline, panel or power code is introduced. The packaged header/DT bootargs
must contain no fixed VCOM. ABL supplies its own phone-local runtime value.

Wi-Fi snapshots this phone's four **read-only** modem partitions into private
RAM. The exact expected partition sizes are retained; snapshots are mounted
read-only at the existing sandbox seed paths and their dynamic manifest overlays
the static immutable manifest. The sandbox, RMTFS capability setup, confined
children and writable RAM copies are unchanged. No modem/persist write occurs.
The WLAN MAC is read from this phone's persist `wlan_mac.bin` Intf0 record.
Acquisition failure keeps the service unavailable, with no donor fallback.

Sensors receive this phone's persist sensors tree as a bounded regular-file
RAM copy, with fresh registry/archive checksums. The six soc0 fields come from
live sysfs; when mainline lacks downstream fields, the helper uses live
SMEM-derived `qcom_socinfo` debugfs attributes. Numeric platform enum translation
is code, not a copied donor value. Missing/unknown data leaves sensors off.
The optional debugfs route must be qualified with the final user build/policy;
RC-B may instead expose the same SMEM fields through production sysfs. The
listener remains confined to its existing private RAM root and never gains
physical-persist access.

`owner-inputs.cil` adds read-only physical-input and consumer RAM access plus
RAM relabel/bind support. No permissive declaration or physical block write is
added. Full user neverallow/security qualification belongs to RC-B's final
SYSTEM/vendor tuple, not the structural `secilc -N` compatibility check here.
Init `exec_start` serializes preparation and completes it before each consumer.
Failed acquisition has no ready marker; the consumer fails closed. Partial
preparation directories are retained for diagnosis until reboot; no acquisition
retry or destructive cleanup of another owner's mount is attempted.

A final image scan uses `scripts/release/pii_scan.py`'s local denylist/device
registry loader, selected textual forms, normal/reversed six-byte MAC forms and
decoded boot gzip. It prints categories/counts only and includes silent positive
controls. It is not a packed-NV decoder or a complete APK/APEX audit. RC-B must
rerun it on the actual assembled release tuple. Firmware/blob redistribution,
ADB authorization removal, signing and complete source closure remain RC-B/C.

Failed offline attempts retain their logs and partial files in
`assembly-<commit>/attempts/attempt-*`. Matching owner metadata is reused on
retry; a persistent lock-file path is harmless once its kernel flock has been
released. The coordinator wrapper still refuses a live lock. A completed
`result.json` and `SHA256SUMS` at the assembly root name the successful attempt's
artifacts by relative path; later calls verify those hashes and return.
Android rehearsal executes private copies of the extracted shell, linker,
Toybox and awk, with executable modes. Original archive files stay unchanged.

R4 boot corrections: prepare Wi-Fi in BOTH inherited init start paths and in
its actual restartable session entrypoint. Delay Bluetooth/sensor preparation
and their consumers to `on boot` after post-fs-data. Missing initial inputs no
longer strand an unpublished role: a kernel flock serializes preparations and
retries release only matching fixed binds / this helper's read-only persist
mount, refuse any remaining descendant mount, and rebuild owned tmpfs files.
Ready data is reused without touching a running consumer's snapshots. mksh's
extra descriptors are close-on-exec, so the lock call passes `9>&9` explicitly.

The new source-built `a9-owner-mount` uses MS_BIND on BOTH the bind and its
MS_REMOUNT|MS_RDONLY syscall. The selected Toybox source's `flag_opts` maps
`bind` to its autodetection toggle (MS_REC), not MS_BIND. Its remount path uses
the recorded filesystem type, skipping bind autodetection and remounting the
backing superblock. This explains the reported read-only shared-RAM failure.
A native self-test checks exact flags and both syscall failure paths without
performing a mount. The tool accepts only the three fixed RAM publication
pairs and the three fixed persist mount points, verifies source/target inode
identity before an unbind, and confirms the read-only result. It never opens
any partition for writing. Generic Toybox bind/remount commands are gone.

Every preparation logs role/step/state/status to logcat and kmsg, with only
fixed labels and numeric statuses. xtrace is disabled before identity reads.
Failures identify commands/fields (for example, soc0-revision) without input
values. Full-script fixtures now exercise failed partial publications, persist
unavailability, missing socinfo, same-boot retry, ready reuse and actual daily
Wi-Fi init ordering under host Bash and Android mksh/awk/Toybox. These fixtures
mock only mounts/block inputs; no device access or privileged mount occurs.
The original BT/sensor boot failures had no per-step log, so their exact first
failure cannot be asserted from a later stale-directory refusal. The next
phone run must use the new step logs to establish each actual result.

R5 policy/diagnostic corrections: the seed directory and immutable manifest
mount points are labeled `a9_wifi_private_file`, so publication needs mounton
on that type's dir AND file. After binding, the visible RAM objects use
`vendor_configs_file`; their mounton rules already existed, including the BT
address file. Linux's SELinux mount hook separately checks filesystem remount
for MS_REMOUNT|MS_BIND, so tmpfs remount is explicitly allowed for this owner.
No physical block write or permissive domain is added. Host queries on the
exact compiled R4/R5 policies check every publication/persist/RAM target and
all relevant tmpfs mount/remount/unmount permissions.

Preparers have no Wi-Fi session-ready/association property gate. The shared
firmware bridge checks a build flag and firmware links, not connected Wi-Fi.
Locks are now per-role so a Wi-Fi retry cannot hold BT/sensors behind its
transaction. The EXIT/signal handlers are installed before sourcing/redirection
and always log an exited status, including early special-builtin/set-u errors.
Normal oneshot services become stopped after success; use ready/terminal
markers and init exit status to distinguish that from failure. The whole-script
fixture includes an early missing-library failure and confirms its terminal
fixed-label marker. Exact BT/sensor failure attribution still requires their
latest last-step/init status; begin lines alone do not establish it.

R6 sensor provider: prefer live socinfo when present. On the retained kernel
there is no registered soc0 device, so use a guarded **platform compatibility
profile** from the live DT: root compatible must include hisense,hlte556n and
qcom,sm6115; board-id must be <0x1000b 0>; msm-id must include the 444/1.0 tuple
(the selected DT also advertises 417/1.0). QRD/444 select the same A9 defaults
as R131. Do not choose the first alias, 417: it omits two Bengal default
configuration files selected by 444. The profile's revision is the DT's
compatible 1.0 entry, not a measurement of a unit's fused silicon revision.
Platform version/subtype are the board tuple's 1.0/0 (Unknown). Sensor JSON
selectors read only hw_platform/soc_id; all six compatibility files are needed
by sns_reg_config. These are public board/SoC scalars, not donor identity or
calibration. Factory registry/calibration still comes from the owner's persist
RAM copy. Missing/wrong DT refuses the profile. No kernel/debugfs fix or new
physical access is needed. See sensors/s1-soc0/PROVENANCE.txt and the selected
DT/source facts recorded in the RC1-A report.

R6 Bluetooth: retained R128 and R131 setup, gate, HAL, init files, firmware
manifest, module list and hci_uart bytes match. The coordinator confirmed R5
setup passes when run after the QCA firmware farm is staged; the HAL starts
and Bluetooth reaches ON. At boot setup exited before that producer completed.
The firmware helper now publishes a boot-local firmware-ready property only
after successfully constructing its verified link farm. Owner preparation
publishes a separate inputs-ready property after the address bind is ready
(and on ready reuse). Init starts setup only when both properties are 1,
regardless of completion order. This does not wait for a Wi-Fi connection.
The original HAL init and configured-HCI / exact owner-address gates remain.
Setup logs fixed phases, failure reasons and terminal status. Native diagnostics
contain numeric stages and ready/type/flag/equality booleans, never addresses.
No claim of R128/R131 LOS24 hardware qualification follows from the older
October mainline demonstration. The two incidental rootsh/Parts policy denials
are outside this change. R6 sensor behavior and automatic BT startup still
need coordinator installation and validation.

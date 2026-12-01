# Source-vendor boot diagnosis

The g9 source vendor failed hardware qualification. Host assembly success does
not establish a usable boot. Keep the failed image and its evidence.

The complete comparison of 44 source-vendor versus 47 reference-vendor init
scripts found no removed product USB, APEX, encryption, zygote, boot-completion
or shutdown action. The apparent missing USB handlers only wrote log messages.
The imported vendor USB script and platform `init.usb.configfs.rc` retain function
selection, FunctionFS setup, adbd startup, controller binding and state updates.
Release USB settings remain under framework control. Forcing ADB, injecting a
host key and restarting adbd at zygote startup are development functions.

The actual source-service dependency audit found three absent libraries:
allocator V3 NDK, Bluetooth V1 NDK and the HIDL Codec2 plugin. The catalog now
includes those exact public LOS outputs, with source and native-log provenance.
The old successful supplemental build did not seal them individually: the new
startup descriptor explicitly records a current seal and historical build log,
without claiming original per-output coverage. AOSP resolves their NOTICE text.
No native service executable or kernel module changes are needed for this fix.
Static dependency/symbol closure passes for these three roots after additions;
actual startup, namespace, SELinux and hardware behavior still need device logs.

No installed vendor service has the crash-fatal `critical` option. `shutdown
critical` is a separate lifetime policy. System critical services and explicit
`reboot_on_failure` remain possible fatal paths. The prior boot's exact fatal
reason is unknown. Other audio/closed-blob findings in the informational ABI
report require runtime context; the Wi-Fi launcher's private library paths must
be included before treating its model misses as real missing files.

## Diagnostic image

`diagnostic_twin.py` clones a completed release image. It adds exactly the
private reference early-adbd executable and its 20 private libraries, their
directory, one development rc and one capture script. The diagnostic descriptor
seals the extracted reference bytes and inode metadata. These private diagnostic
inputs never enter the release catalog or public-source native provenance.

The tool inventories the clone and compares every existing logical inode,
content hash, mode, owner, xattr, symlink and hardlink against the release plan.
Only the declared diagnostic additions are allowed. Allocation and parent
directory timestamps can change as a consequence of adding files. The original
release image is hash-checked again after cloning and never opened for writing.

The development rc selects ADB and starts the pre-APEX daemon, while retaining
release authentication and security properties. It embeds no host authorization
key. The already authorized key under real Data is needed; pre-Data authenticated
access and root ADB are not promised. Normal APEX adbd may replace the early
service after activation.

The capture service starts at post-fs-data in the existing `a9ml_rootsh` domain.
Each boot gets a private directory under `/data/vendor/rc1m-boot-diagnostic`.
It records all logcat buffers, the kernel ring through `/dev/kmsg`, selected
service/boot state transitions, reader exit codes and stderr. Logcat is limited
to four 8 MiB files; kmsg to 64 MiB; capture ends after 20 minutes. Files use
umask 077 and are synchronized every two seconds. No old evidence is deleted.
Capture failure cannot become a critical-service failure. Actual runtime
permissions and successful capture must be confirmed on the diagnostic boot.

The coordinator builds both artifacts and tests the diagnostic twin first,
paired with the already qualified kernel boot image. The release artifact has
no early daemon, forced debug configuration or persistent capture service.
Retrieve the private capture directory after the attempt or from recovery;
look for the first init fatal, critical-process crash, `CANNOT LINK`, `dlopen
failed`, linker namespace error and SELinux denial before the reboot. Do not
publish raw logs without privacy review.

## Policy-load failure found after the first diagnostic boot

The first diagnostic image still mixed a public vendor policy targeting API
202504 with generic 202604 version markers and a Microdroid public CIL. The
actual selected platform cannot compile that tuple. Publish the matching AOSP
202504 public attribute source beside the vendor CIL and select its matching
platform compatibility mapping and genfs labels. These are public policy source
files, not retained native binaries. No new allow rule or permissive domain is
introduced by this repair.

The old offline validator exited before its checks because the default Python
loaded an incompatible glibc for libselinux. Invoke it through the already pinned
host Python runtime. Its reports remain informational under hardware policy.

The diagnostic rc now emits kmsg markers at early-init and post-fs-data, runs a
finite ten-second startup smoke, and then starts the long capture. The script
creates its own private directory in the explicitly selected a9ml_rootsh domain.
The smoke writes probe.txt and the observed process context before synchronization.
This distinguishes policy/init-startup failure from a logcat reader failure.
Offline compilation and permission queries establish policy access; successful
phone execution still requires observing the markers and private file on the
coordinator's next boot.

The vendor main VINTF manifest was also incorrectly sourced from Microdroid as
`type=framework`. Device fragments cannot merge into that root. The A9 source
now declares a device manifest, target FCM7 and SELinux202504, matching the working
r9 contract. All five Microdroid misselections are replaced: manifest, public
policy, cgroups and passwd/group. The latter declarations restore the A9 CPU,
cpuset and blkio controllers and its existing vendor diagnostic account. These
are product configuration facts, not new HALs or copied stock prose.

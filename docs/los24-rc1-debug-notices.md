# RC1-H debug and notice decisions

This policy applies to the new secure/user continuation; it does not change
r4's frozen input trees or claim final hardware/CPU/drain results. Full machine
inventories are produced from the final assembled images by final_check.py.
The present host preview uses the retained accepted r7 vendor tree and a pure
plain-boot transform. Final SYSTEM and APEX inventories await the running build.

## Diagnostic removals

| Facility | Release decision |
| --- | --- |
| RPMB diagnostic collector | Remove init.a9-rpmb-diag.rc and a9-rpmb-diag; functional RPMB driver/crypto services unchanged. |
| Custom audit override | Remove init.a9ml-audit.rc and a9ml-audit; retain normal Android logd-auditctl. |
| Audio capture experiments | Remove a9-audio-fe-trace.sh and a9-audio-startlog.sh, including dormant ftrace/kprobe and logcat-clear/capture entry points. |
| Boot DRM tracing | Remove DRM debug0x10/start trigger, a9ml_drmdebug_off service and drmdebug-off command. Keep the existing quiet DRM readback before panel admission. |
| E Ink diagnostic observer | Remove a9ml_eink_watch trigger/service/command, read-only fault snapshot helpers and MSM slow-insertion sidecar. Open/close drive/fault/readback code remains byte-identical except the removed observer request. Kernel recovery remains unchanged. |
| Startup status tracing | Remove vendor.a9.trace init markers and /dev/kmsg init spam, including Keymaster/time markers; preserve actual service starts and mounts. |
| Drain experiment | Remove vendor.a9ml.drain.suspend test triggers. |
| Boot logger/Magisk | Existing plain transform removes logger/bootstrap/Magisk/backup/debug ramdisk. No kdebuginfo writer remains in the ramdisk. |
| USB trial deadline/PON beacon | Keep explicit primary zeroes to disable compiled trial defaults; remove obsolete androidboot.a9_deadline marker and diagnostic console/tracing parameters. Normal kernel watchdog and quiet crash ring stay. |

## Kept with a reason

- Platform logd, tombstoned, statsd, incidentd and standard explicit user bug
  reports preserve normal Android crash/health reporting. Vendor logd fallback
  starts only when the platform daemon stops.
- Standard traced/traced_probes/traced_relay are idle session brokers, not a
  started recording session. Heap/perf/boot/logpersist profilers must remain
  disabled and may be launched only by their explicit request properties.
  Persistent SystemUI tracing and the shell-UID console are ineligible with
  ro.debuggable=0. The exact allowed service/executable pairs are in the policy;
  an altered executable or root console fails. Unknown profiling services fail.
- BoringSSL self-tests are bounded standard cryptographic integrity checks.
- The existing bounded per-boot GPU qualification and its75s failure cap remain
  because Mesa/ANGLE admission/failure fallback depends on their actual result.
  No background GPU diagnostic task or test APK is added. Removing that cap or
  forcing a fabricated PASS would change the functional startup contract.
- Sensor5s liveness checks, time persistence, USB event waits and confined radio
  lifetime/fault/cleanup monitors are functional owners. The Wi-Fi manifest must
  retain syscall_tracing=false, trial_lifetime=false and
  post_run_full_trace_audit=false. Native PTRACE_O_EXITKILL ownership is not syscall
  stop/log collection; its guards and credential/storage paths are unchanged.
- FBE error-only numeric context and bounded startup/module/readiness probes are
  kept; they do not run as diagnostic capture loops during normal use.

All shell helpers with loops/hooks in the present rendered vendor snapshot:

| Helper | Loop/sleep sites | Reason |
| --- | --- | --- |
| `a9-audio-load.sh` | 2 | bounded ADSP readiness before functional audio module load |
| `a9-camera-load` | 1 | bounded camera module readiness |
| `a9-owner-inputs.sh` | 1 | bounded owner-input acquisition, hash loops over finite file lists |
| `a9-sensors.sh` | 10 | ADSP/listener liveness supervision every5s; required for hardware ready state/failure handling |
| `a9-video-start` | 2 | bounded module/codec readiness |
| `a9ml-audio.sh` | 1 | finite module list and audio controls |
| `a9ml-bluetooth.sh` | 4 | bounded firmware/HCI readiness, not a steady diagnostic task |
| `a9ml-eink.sh` | 6 | bounded setup/open/close; diagnostic watch and DRM timer removed; fault logic unchanged |
| `a9ml-gpu.sh` | 4 | bounded per-boot graphics admission and failure fallback, not a background diagnostic loop |
| `a9ml-key-aod.sh` | 2 | explicit key event handling; short input sequencing sleeps only |
| `a9ml-module-load.sh` | 2 | bounded module-init readiness |
| `a9ml-stock-radio-prepare.sh` | 1 | finite hash/configuration checks for confined radio startup |
| `a9ml-usb.sh` | 4 | bounded UDC discovery then blocking event observer; no polling after fallback removal |
| `a9ml-wifi-android-start.sh` | 2 | functional Wi-Fi readiness before HAL/supplicant exec |
| `a9ml-wifi-modules.sh` | 1 | finite installed module list |
| `a9ml-wifi-session.sh` | 6 | functional radio owner/recovery; no syscall trace collection |
| `a9ml-wrapped-start.sh` | 1 | bounded storage startup and error-only numeric FBE report; no persistent logger |
| `checkpoint_gc` | 2 | standard filesystem checkpoint garbage collection, functional storage maintenance |
| `coordinator-target.sh` | 34 | confined radio lifetime ownership and bounded cleanup/fault monitors; no syscall logging |

The preview covers65 services,88 init actions and19 helper loop/hook files.
This is a static inventory of definitions and code sites, including dormant
branches, not a runtime process count. The final checker additionally inventories
all completed SYSTEM init definitions, APEX-installed rc files present in SYSTEM,
boot command line and Magisk-free ramdisk. No automatic runtime trace session,
CPU-percent or power-drain result is claimed.

## Notice collection and completeness

The committed catalog contains47 full licence texts with file hashes and source
references:23 Linux v7.2.10 licence/exception texts from RC1-E, two font OFLs,
Apache/MIT integration texts and20 Mesa/libcamera source texts. All20
source snapshots were compared with their recorded Git objects; two libcamera
licence aliases record their symlink and resolved Git-object paths. The23 Linux
texts match RC1-E's upstream-pinned digest catalog. Text presence does not assign
a licence to an unrelated binary.

Vendor's inherited NOTICE is kept byte-for-byte both separately and inside the
supplement archive. Its five invalid form-feed XML characters, and the full GPL
text's five page separators, become line breaks only in the effective XML
presentation. All original bytes remain available and repair counts are recorded.
The inherited Apache-only /vendor/lib/modules parent entry is removed rather
than used as a licence for GPL modules. The supplement and exact coverage worklist
travel in vendor; target-files retains the coverage JSON too.

The current preview has1389 vendor regular-file rows and9 boot/kernel/DT/ramdisk
content rows requiring exact mapping; these1398 rows are a conservative evidence
worklist, **not** a count of unlicensed components. Exact inherited notice paths
are recorded but cannot alone prove source/copyright correspondence. Complete
full-text mappings, dependency terms and copyright evidence remain unresolved for
owner firmware/HAL/waveform assets, separately built userspace/compatibility
libraries, static strace/iw dependencies and retained boot inputs. The recorded
strace source archive is no longer present at its referenced Nix store path;
iw's source/dependency attribution is incomplete. RC1-G remains the kernel
source/build lane. No licence or redistribution permission is inferred from
owner extraction or an installed-file path.

The live r4 Ninja graph contains generation targets for system, system_ext and
product NOTICE.xml.gz. AOSP's default generation condition is enabled. The future
user product now rejects DISABLE_NOTICE_XML_GENERATION, and Parts has an explicit
full Apache licence input preserving its existing choice. Those source changes
are metadata only and do not modify/restart r4. The final checker requires the
actual three generated XMLs, native target-files equality, both exact installed
font licences and every installed APEX/CAPEX's payload notice through the selected
r4 deapexer/debugfs/EROFS tools. It does not substitute staging directories for
finished images. The earlier daily SYSTEM XML has65 form-feeds; that warns of a
possible final input issue but does not establish an r4 failure. Final malformed
or absent notices must fail; no live source or signed package is silently changed.

R15 remains INCOMPLETE until exact mappings and final native outputs are supplied.
The gate deliberately prevents a full OTA with these gaps. A prior validation
PASS lacking the new debug/notice results cannot package. Source/release-script
fingerprints prevent silently reusing an older tuple after a notice/policy change.

One new public upstream copyright email in the verbatim Mesa licence required an
exact path/value/file-hash exception, checked against its pinned Git object.
No broad PII exception, copyright removal or text normalization was used. The47
collected-text export delta passes the existing PII/blob gate; a full fresh
Copybara export is a separate coordinator-run step.

# INTEG34 row 29: lost evidence and durable replacement

Status, 2026-10-26: **the zero log counts do not mean wrapped crypto was
off. Evidence loss is confirmed.** Both pulled boots explicitly selected ICE
wrapped keys, but their saved streams end before userdata setup. Successful
native wrapped file-key setup cannot be retrospectively proved from this pull.
The historical `29_wrapped_fbe` result stays **FAIL / unqualified**.

A host-tested replacement now queries read-only kernel state independently of
printk, console level, logger identity, ring size and file rotation. It requires
a rebuilt kernel and runtime/policy bundle. No phone access, adb/fastboot/edl,
flash, push, or new device qualification was performed for this investigation.

## Delivered-artifact comparison

The earlier comparison of integ33 (`cedeb3f`) and integ34 (`1269395`) found no
encryption implementation/configuration regression:

| Input | Measured comparison |
|---|---|
| Kernel configuration, including embedded config | Only `CONFIG_CONSOLE_LOGLEVEL_DEFAULT=7` → `1` |
| Executable kernel text | Only two changed bytes between `_stext` and `_etext`: SysRq's console-level immediate and the embedded-config reader's compressed-data length. Crypto, UFS and printk record handling code unchanged. |
| Remaining kernel changes | Embedded configuration, size/derived metadata, build ID and `console_printk` initializer; crypto diagnostic strings retained |
| Boot ramdisk and delivered DTB | Byte-identical, including PID1 shim/logger |
| Kernel export tables | Both tables byte-identical |
| Installed vendor modules | All 103 checked against delivery records; 102 identical, only `pmi632-battery.ko` differs |
| Vendor fstab and wrapped-data/Keymaster startup | Byte-identical; f2fs `inlinecrypt`, `inlinecrypt_optimized+wrappedkey_v0`, wrapped metadata encryption retained |
| Primary boot-header command line | Byte-identical, including `qcom_ice.use_wrapped_keys=1` |
| Overflow command line | Only `loglevel=7` → `1` |

Read-only verification:
`python3 -B /home/user/A9-build/mainline/integ34-wrapped-analysis/verify.py`.
Its `verification.json`, `comparison.json` and `image-diff.json` retain the
original comparison. That report's statement that integ34 logs were unavailable
is historical; the pull below supersedes that limitation.

## What the completed pull establishes

Evidence: `/home/user/A9-build/mainline/sweep-integ34-f1-20261026`.
Numeric audit and hashes:
`/home/user/A9-build/mainline/integ34-fbe-evidence-host/pulled-log-audit.json`.

| Observation | Boot 154 | Boot 155 |
|---|---:|---:|
| `kernel.log:448`, `A9 ICE3.1 wrapped keys selected; SCM deferred until key use` | Present | Present |
| Saved kernel lines | 786 | 786 |
| Final kmsg sequence | 543 | 543 |
| Final timestamp, seconds after boot | 1.424700 | 1.522476 |
| Last message | SELinux policy capability `bpf_token_perms=0` | Same |
| `early_overruns` in `info.txt` | 0 | 0 |
| `logcat.log` size | 0 | 0 |
| Android policy handoff-complete marker | Absent | Absent |
| Wrapped-key-add / native-XTS markers | Absent | Absent |

The saved files stop at policy loading, while the sweep later reached mounted
f2fs, encrypted/file properties, framework/UI and PIN tests. They are incomplete
startup captures, not logs showing encryption disabled. Integ33 boot152 had the
later markers at lines1077/1082; integ34's saved streams never reach that phase.

Both actual command lines omit overflow `log_buf_len=4M` and explicit `loglevel`.
Both `kernel.log:83` report a **131072-byte data ring**. The nominal 4 MiB header
setting was ineffective here too. Lower console verbosity controls UART
forwarding; it does not suppress storage of printk records. The unchanged ring
can lose startup messages before a late `dmesg` read.

The initial `fbe-evidence.log` reports `capture_rc=0`, `data_rc=0`,
`data_ready=1`, `data_f2fs=1`, `data_tmpfs=0`, but no READ/SOURCE record. Thus its
root invocation completed, while no authenticated saved source was obtained.
The old acceptance code consequently counted live dmesg text. Its zero ICE
count conflicts with the positive saved ICE selection; it is demonstrably a
lost-evidence result. Readable later GPU text (`kernel_lines=1164`) does not
recover the startup interval.

The pulled `info.txt` first lines match the current strict parser's header
syntax. An extended-header mismatch is therefore **not established**. No
policy-handoff completion or durable read error survives. A quiet-console timing
change exposing the logger's SELinux handoff race is plausible, but the precise
logger failure (exit, blocked transition, access failure, etc.) remains unknown.
Neither saved FBE extractor output diagnoses crypto: it only extracts the
Keymaster KEY/CONFIG/LOCAL protocol, not ICE/native messages, and correctly
reports zero records from these truncated streams. Its latest-boot output also
must not be mixed with the initial pre-reboot snapshot.

The immutable `kernel.early.log` contains only the initial 256 records, ending
around 0.24 seconds. Adding it to the old parser would not recover this boot's
later file-key evidence. No speculative crypto/fstab/console rollback or logger
race fix is justified by this pull.

## Durable evidence path

`0066-fscrypt-durable-evidence.patch`, applied after compatibility patch0062,
adds two root-readable parameters under `/sys/module/fscrypto/parameters/`:

| Parameter | Event retained as a block-device major:minor |
|---|---|
| `a9_fbe_wrapped_68` | Completed successful legacy Android wrappedkey_v0 add ioctl with 68 raw bytes, on f2fs; follows key insertion and the identifier copy back to userspace |
| `a9_fbe_native_xts` | Successful 68-byte hardware-wrapped AES-256-XTS inline-key preparation on f2fs, after `blk_crypto_start_using_key()` succeeds on every filesystem device and every device passes native-support verification |

Values start at `0:0`, persist in kernel memory for this boot, and are independent
of all log consumers. A later successful event replaces that endpoint's device;
a different device makes the data probe fail. Getters emit no key bytes,
identifiers, user IDs or filenames. Mode0400 and an unconditional rejecting
setter prevent userspace **and kernel-command-line** fabrication. No crypto
selection, key format, public/private structure layout or export CRC changes.
The companion policy labels exactly these files and permits diagnostic
read/open/getattr, with no write grant.

`fbe-state.sh` compares both values privately with the unique `/data` mount's
major:minor from `/proc/self/mountinfo`. Only `crypto_state_read`,
`wrapped_key_68` and `native_wrapped_xts` booleans leave the device.
Acceptance requires all three plus the existing healthy real-f2fs mount and
`encrypted`/`file` properties. These replace the three log-count predicates;
there is **no fallback to log lines or declared configuration**. The initial
FBE hook also retains a whitelisted `A9_FBE_RUNTIME` record. Runtime packaging
and the acceptance source manifest include the shared shell probe; the kernel
builder applies/recompiles both changed fscrypt objects and refuses reuse of an
older kernel lacking this patch.

These are durable **successful-setup events for the data device in this boot**,
not a statement that every key remains resident now, a proof of every file's
I/O, or an endurance/unlock test. They reset on reboot. They must not be reused
after replacing/reformatting/remounting the data filesystem in the same boot;
the sweep mounts its disposable data once per boot. A broken root channel can
still prevent reading them, but cannot erase them: the row fails explicitly and
the same state remains queryable until reboot. Missing endpoints on old kernels
fail rather than silently accepting their old log evidence.

The repaired path has not run on the phone. It cannot supply the missing native
proof for the already completed integ34 boots.

## Why there are 29 failed scripts

There are **28 PID-named failure scripts plus `onb-root-failed-command.sh`**, a
byte-for-byte alias of the first failure. All 28 are the same
`hold-lease.py:renew()` root command, apart from the decreasing remaining-time
constant. Each reads the B slot/deadman path and uptime, sets/reads
`vendor.a9ml.maxstay`, then returns the fixed heartbeat path. None is the FBE
probe or a wrapped-key operation.

`hold-lease.log` contains exactly 28 `renewed=0` and 118 `renewed=1` records.
The keeper retries failed renewals after 3 seconds (successful ones after 60),
so a roughly 90-second root-channel outage naturally produces this collection.
The file timestamps cluster at 07:26–07:27. This is consistent with the sweep's
reboot/reconnection window, not proof of its precise cause. The helper saves
one source per failed invocation and a first-failure alias. Keeper stderr was
suppressed and its discarded failure stdout is not in this pull; transport,
timeout and remote-property failures cannot be distinguished retrospectively.
These later renewal failures do not explain the initial crypto probe's zero
counts or establish 29 independent crypto failures.

## Host verification and delivery limits

Evidence root: `/home/user/A9-build/mainline/integ34-fbe-evidence-host`.

- Native ARM64 compile, genksyms, modpost, link and Image generation passed;
  `kernel/abi.json` shows all **13198** export CRCs identical to the parent.
  Final frozen-source build is recorded separately in `frozen-kernel/`.
- `test-fbe-state.py` executes the complete changed kernel functions with fake
  kernel services: add/copy/start errors cannot latch, raw/fallback paths cannot
  prove native wrapped setup, success can, and setters reject. This is evidence
  logic testing, not a fake hardware qualification.
- Five cached Android-shell/real acceptance cases pass: success without logs,
  missing state, wrong device, missing native proof and missing data mount.
  `replay/result.json` records the results; only the first passes row29.
- FBE hook/redaction tests, acceptance selftests and manifest-driven runtime
  staging pass. Compiled production-policy queries permit diagnostic read/open
  and deny diagnostic write and ordinary-shell read (`policy/fbe-query.json`).

Representative reproduction commands (host only):

```sh
python3 -B -I /home/user/A9-wt/integ34-fbe-live-evidence-20261026/scripts/mainline/reboot/build14-kernel.py --base /home/user/A9-build/mainline/integ-20261026-33 --out /home/user/A9-build/mainline/integ34-fbe-evidence-host/frozen-kernel
HOSTCC=/nix/store/95k9rsn1zsw1yvir8mj824ldhf90i4qw-gcc-wrapper-14.3.0/bin/cc python3 -B -I /home/user/A9/scripts/mainline/reboot/test-fbe-state.py --kernel-source /home/user/A9-build/mainline/integ34-fbe-evidence-host/frozen-kernel/kernel-source --out /tmp/integ34-fbe-replay
```

The temporary worktree is removed after merge; the code is then on local main
at `/home/user/A9`. No runtime safety/credential/power behavior changed; this is
a source-scoped evidence change with host validation, not independent hardware
review. No phone job, lock, attempt, mount or restore was owned by this worker.

# INTEG35 fscrypt rebuild regression — host repair

2026-10-26. Implementation: `16046a9269b379e6b590f205ad5b94ec892c6912`.
Fresh worktree: `/home/user/A9-wt/integ35-boot-fix`.
Evidence and rebuilt kernel: `/home/user/A9-build/mainline/integ35-boot-fix`.
HOST-ONLY: no adb, fastboot, EDL, USB/phone access, push or device operation.

## Confirmed defect and repair

`ba45b99` added a rebuild of `fs/crypto/inline_crypt.o`, starting from
`linux-7.2.10-gpu/fs/crypto/inline_crypt.c`. That clean source lacks two Android
dm-default-key compatibility hooks present in the retained FIX11 source/object
used by integ34:

* `fscrypt_set_bio_crypt_ctx()` must set the bio's dm-default-key bypass flag for
  encrypted regular files, including files using software contents encryption.
* `fscrypt_mergeable_bio()` must refuse bios whose bypass flag differs from the
  next inode's requirement.

The delivered integ35 kernel dropped both hooks. Its unchanged dm-default-key
target returns `DM_MAPIO_KILL` when a bio already has a file-encryption context
but lacks the bypass flag. Software-encrypted file contents also incorrectly
receive the default metadata key; mixed bypass requirements can merge. This is
a functional regression despite identical public export CRCs and structures.

Patch **0067** restores both hooks before applying durable-evidence patch 0066.
The two restored functions in both the rebuilt object and linked ELF have the
same normalized disassembly as integ34: respectively 68 and 72 instructions,
versus integ35's 59 and 60. The dm-default-key object is byte-identical across
integ34, integ35 and this rebuild. Keyring's source change from the retained
baseline consists only of the intended 0066 evidence additions.

The production completed-kernel reuse path now requires and records the exact
0067 digest. It rejects the original integ35 kernel and accepts this rebuild.
Both read-only 0066 success latches, their policy labels and row-29 consumers
remain enabled. No log-derived or configuration-only fallback was introduced.

## What the boot evidence can establish

The failed saved boot156 stops at SELinux policy loading around 1.5 seconds;
the owner observed fastboot at 36 seconds. Pstore contains no panic record.
The good integ34 boots154/155 also lose their saved logger stream during policy
handoff, shortly after that same line. Thus the last saved message cannot locate
the physical boot failure or establish an init fatal error or `panic=5` reboot.

The delivered integ34/35 ramdisks are byte-identical, including init and logger.
The kernel configs and both export tables are identical. Existing production
ABI audit and the fresh audit below find no module mismatch.

Actual delivered integ35 Image plus its exact delivered binary policy loads
successfully under host QEMU, with SELinux enforcing. Integ34 Image/integ35
policy and integ35 Image/integ34 policy also load successfully. The fixed Image
boots and loads the same policy with enforcing enabled. These tests disprove a
basic kernel/policy-load incompatibility in the host replay; they do not boot
Android second stage or emulate the physical phone's storage/ICE hardware.

The dropped bio hooks are a reproduced crypto I/O failure and are repaired.
The precise physical reboot call path remains unobserved; no panic, init-death
stack or successful physical boot is claimed.

## Host validation

* `test-fbe-dm-default-key.py` compiles and runs the complete actual
  `fscrypt_set_bio_crypt_ctx()`, `fscrypt_mergeable_bio()`, bypass predicate and
  retained `default_key_map()` with host service stubs. Original integ35 source
  reproduces rejected inline-file I/O, unintended metadata-key attachment to
  software-encrypted file I/O, and missing merge isolation. Fixed source passes
  all those cases while ordinary metadata still receives its default key.
* Production `build14-kernel.py` completed native compilation, genksyms,
  modpost, linking, kallsyms, objcopy and Image generation. Every native `.rc`
  is zero. Config, embedded config, Module.symvers and vmlinux.symvers match
  integ34/35 exactly; linked Image matches the compressed delivery.
* Production module audit: **103 modules / 6,362 imports; zero CRC or vermagic
  mismatches**, using the delivered integ35 vendor image and fixed kernel.
* Existing `test-fbe-state.py` passes complete changed kernel-function replays,
  immutable getter tests, numeric output filtering and five actual Android
  shell/row cases. Row29 passes when both successful device latches match
  `/data`, even without logs; missing latches, wrong device, missing native
  success or missing mount remain failures.
* Host QEMU reads both actual fixed-kernel sysfs parameters as `0:0`, mode
  `0400`, before any FBE setup; write-open is refused. The existing function
  replay additionally verifies the setter returns `-EPERM`.
* Broken completed-kernel reuse refuses; fixed completed-kernel reuse passes.

Key evidence: `verification.json`, `repro-broken/result.json`,
`native-source-replay/result.json`, `bio-object-comparison.json`,
`bio-linked-comparison.json`, `fbe-state-replay/result.json`, `reuse-check.json`,
`module-audit.log`, `kernel-build.log`, and `qemu/*enforcing.log`.
Sources and host init used for QEMU are retained in `qemu/`.

Native rebuild command (already completed; preserve its output):

```sh
python3 -B -I /home/user/A9-wt/integ35-boot-fix/scripts/mainline/reboot/build14-kernel.py \
  --base /home/user/A9-build/mainline/integ-20261026-34 \
  --out /home/user/A9-build/mainline/integ35-boot-fix/kernel
```

Fixed `kernel/Image.gz`: **12,649,136 bytes**, SHA256
`ffae707cd5bf7fd22839ccae93f842d3832c0900e107f23c2193d960765f9ed3`.
Native compilation origin remains `16046a9`; subsequent documentation does not
change the build inputs. Only this worker's generated linker intermediates were
released after validation; linked ELFs, Image, sources, objects and logs remain.
No old build, cache, delivered image or another owner's job was changed.

## Delivery boundary

This is a source repair and host-tested native kernel, **not a replacement
boot/vendor delivery**. The original integ35 images remain immutable and should
not be reused as a fixed delivery. A subsequent integrated assembly must use
this fixed kernel (production `--reuse-completed` accepts its `kernel/`
directory), repack boot and refresh vendor kernel-digest files through the
existing packaging path. Physical boot and row29 qualification remain with
the phone owner.

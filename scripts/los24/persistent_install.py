#!/usr/bin/env python3
"""Option-A persistent installer. The shell entry owns the standard USB lock.

No phone access before --write, complete host validation and lock ownership.
The initializer is a separate frozen artifact, never an injected runtime command.
Explicit B return retires boot_a before creating B storage; reinstall A to use A again.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import signal
import struct
import subprocess as sp
import sys
import tempfile
import time

import aram_plan
import aram_resize
import persistent_plan as plan
import boot_guard

REPO = Path(__file__).resolve().parents[2]
q = shlex.quote


def require_a_deadline(images):
    """Offline before outage, and again before each post-format A boot.

    The normal write/readback path binds these host artifacts to the phone.
    A marker is a source/artifact contract, not proof the hardware WDT armed.
    """
    for part in ('boot_a', 'vendor_a', 'initializer'):
        rec = images[part]
        plan.record(Path(rec['path']), rec)
    boot_guard.check(images['boot_a']['path'])
    for part in ('vendor_a', 'initializer'):
        rc = plan.image_text(images[part]['path'], '/etc/init/hw/init.hlte556n.rc')
        plan.require(boot_guard.DISARM in rc, 'LOS24 boot deadline: vendor completion trigger missing')


class Owner:
    def __init__(self, args, images, backup, b):
        self.a, self.images, self.backup, self.b = args, images, backup, b
        self.adb, self.fb = os.environ['ADB'], os.environ['FB']
        self.out = args.state.resolve()
        self.data = json.loads(self.out.read_text()) if self.out.exists() else {}
        self.root = None
        self.started_on_b = False
        self.evidence = self.out.parent/(self.out.stem+'-evidence')
        self.evidence.mkdir(mode=0o700, parents=True, exist_ok=True)

    def save(self, phase, **extra):
        record = dict(self.data, phase=phase, **extra)
        # Keep the committed record through serialization/write/fsync failures.
        # Same-directory rename is atomic; directory fsync precedes any request.
        fd = os.open(self.out.parent, os.O_RDONLY | os.O_DIRECTORY)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', dir=self.out.parent,
                                             prefix='.'+self.out.name+'-', delete=False) as f:
                temporary = Path(f.name)
                json.dump(record, f, indent=2)
                f.write('\n')
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary, self.out)
            os.fsync(fd)
            self.data = record
        finally:
            os.close(fd)
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def run(self, *args, timeout=180, binary=False):
        with (self.evidence/'commands-private.jsonl').open('a') as f:
            f.write(json.dumps(dict(phase=self.data.get('phase'), argv=[str(x) for x in args]))+'\n')
        result = sp.run([str(x) for x in args], stdout=sp.PIPE, stderr=sp.PIPE, timeout=timeout)
        if result.returncode:
            # Raw output may include identifiers or crypto tables. Keep private.
            with (self.evidence/'command-errors-private.txt').open('ab') as f:
                f.write(result.stdout+result.stderr)
            raise RuntimeError('command failed; see private owner evidence')
        return result.stdout if binary else result.stdout.decode().replace('\r', '').strip()

    def shell(self, cmd):
        return self.run(self.adb, 'shell', cmd)

    def rs(self, cmd):
        if self.root is None:
            self.root = self.shell('id -u') == '0'
        return self.shell(cmd if self.root else 'su -c '+q(cmd))

    def prop(self, name):
        return self.shell('getprop '+name)

    def helper(self, name, *args):
        # Helper output contains personal references. Retain privately.
        result = self.run(REPO/'scripts'/name, *args, timeout=3600)
        (self.evidence/(name+'.log')).write_text(result+'\n')
        return result

    def fbvar(self, name):
        p = sp.run([self.fb, 'getvar', name], stdout=sp.PIPE, stderr=sp.PIPE, timeout=15)
        require = re.search(r'(?:^|\n)(?:\(bootloader\) )?'+re.escape(name)+r':\s*(\S+)',
                            (p.stdout+p.stderr).decode().replace('\r', ''))
        plan.require(p.returncode == 0 and require is not None, 'missing fastboot variable: '+name)
        return require[1]

    def wait(self, mode, seconds=180):
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            try:
                if mode in ('device', 'recovery'):
                    if self.run(self.adb, 'get-state', timeout=5) == mode:
                        self.shell('true')
                        self.root = None
                        return
                elif self.fbvar('is-userspace') == mode:
                    return
            except (RuntimeError, sp.TimeoutExpired):
                pass
            time.sleep(2)
        raise RuntimeError('mode timeout; owner must retain/recover TWRP')

    def android(self, slot, restore_netmgr=False):
        self.wait('device', 900)
        end = time.monotonic()+900
        while self.prop('sys.boot_completed') != '1':
            plan.require(time.monotonic() < end, 'Android boot timeout')
            time.sleep(3)
        plan.require(self.prop('ro.boot.slot_suffix') == '_'+slot, 'wrong Android slot')
        if restore_netmgr:
            plan.require(slot == 'b', 'netmgr repair is only for restored B')
            # Use B's Android policy, not recovery's labels. Repair before
            # unlock/health checks so restored netmgr labels cannot strand them.
            self.rs('restorecon -RF /data/vendor/netmgr')
            self.rs('sync')
        end = time.monotonic()+600
        while self.rs('am get-started-user-state 0') != 'RUNNING_UNLOCKED':
            plan.require(time.monotonic() < end, 'user 0 unlock timeout')
            time.sleep(3)
        self.helper('a9-health.sh', '--json')

    def recovery_slot(self):
        # A starts with the measured working stock vendor, then the corrected
        # initializer/persistent vendors. Mainline B lacks a TWRP-readable fstab.
        return 'a'

    def recovery_bootctl_ok(self):
        # TWRP 41344377139 (measured 2026-11-01): its recovery-built QTI HAL
        # reports 3 slots (Android B's reports 2), get-current-slot is correct.
        # Require a working client/HAL, at least A and B, and that the booted
        # slot index matches ro.boot.slot_suffix.
        count = self.shell('bootctl get-number-slots')
        current = self.shell('bootctl get-current-slot')
        suffix = self.prop('ro.boot.slot_suffix')
        return (count.isdigit() and int(count) >= 2 and
                current == {'_a': '0', '_b': '1'}.get(suffix))

    def recovery_decrypt(self):
        self.shell('test -s /vendor/etc/fstab.default || test -s /vendor/etc/fstab.qcom')
        self.shell('test -s /vendor/bin/qseecomd && '
                   'test -s /vendor/bin/hw/android.hardware.keymaster@4.1-service-qti')
        plan.require(self.prop('init.svc.vendor.qseecomd') == 'running',
                     'recovery vendor.qseecomd is not running; retain recovery')
        # TWRP leaves /data/user/0 empty; CE app data is at /data/data.
        # TWRP finishes its startup decrypt some seconds after qseecomd runs
        # (measured 2026-11-01: the first check raced it). Poll, then require.
        end = time.monotonic()+180
        check = 'test -d /data/data && test -d /data/user_de/0 && test -d /data/media/0'
        while sp.run([str(self.adb), 'shell', check], stdout=sp.DEVNULL, stderr=sp.DEVNULL,
                     timeout=60).returncode != 0 and time.monotonic() < end:
            time.sleep(3)
        self.shell('test -d /data/data && test -d /data/user_de/0 && '
                   'test -d /data/media/0')

    def recovery(self, decrypt=True, slot=None):
        slot = slot or self.recovery_slot()
        if self.a.return_b and slot == 'a':
            plan.require(self.data.get('a_retired') is True or
                         getattr(self, 'a_retirement_written', False),
                         'retire A before any return recovery-A selection')
        try:
            state = self.run(self.adb, 'get-state', timeout=5)
        except (RuntimeError, sp.TimeoutExpired):
            self.wait('no')
            state = 'bootloader'
        if state == 'recovery':
            self.wait('recovery')
            plan.require(self.prop('ro.boot.slot_suffix') == '_'+slot,
                         'wrong recovery slot for Data owner; retain recovery')
        else:
            direct = self.a.recovery_route == 'direct' and (
                self.prop('ro.boot.slot_suffix') == '_'+slot if state == 'device'
                else self.fbvar('current-slot') == slot)
            if direct and state == 'device':
                self.helper('twrp.sh', 'enter')
            elif direct:
                self.run(self.fb, 'reboot', 'recovery')
            else:
                if state == 'device':
                    # Verify retirement again before selecting recovery A on
                    # fresh B Data: A must never fall back to ordinary Android.
                    if self.a.return_b and self.data.get('b_fresh_storage'):
                        self.check_a_retired()
                    self.run(self.adb, 'reboot', 'bootloader')
                    self.wait('no')
                if not self.a.return_b and 'b_attributes' not in self.data:
                    self.data['b_attributes'] = {v: self.fbvar(v) for v in
                        ('slot-successful:b', 'slot-unbootable:b', 'slot-retry-count:b')}
                if self.a.return_b and self.data.get('b_fresh_storage'):
                    plan.require(self.data.get('a_retired') is True,
                                 'A must be durably retired before recovery selection on B storage')
                self.run(self.fb, 'set_active', slot)
                plan.require(self.fbvar('current-slot') == slot, 'recovery selection failed')
                self.run(self.fb, 'reboot', 'fastboot')
                self.wait('yes')
                self.run(self.fb, 'reboot', 'recovery')
            self.wait('recovery')
        plan.require(bool(self.prop('ro.twrp.version')), 'known TWRP required')
        # Older TWRP never finishes start-up with a LOS 24 vendor in vendor_a
        # (attempt 10); the R40 build marks itself. Refuse before any write/reset.
        plan.require(self.prop('ro.twrp.a9.los24_vendor') == '1',
                     'TWRP without LOS 24 vendor support (ro.twrp.a9.los24_vendor); flash R40+ first')
        # TWRP restarts adbd when it enables MTP a few seconds after start-up;
        # a long command started earlier dies with the connection (measured
        # 2026-11-01, install attempt 5). twrp-backup.sh waits the same way.
        # A start-up that never reaches MTP (e.g. stuck in decrypt) never runs
        # queued twrp commands either: attempt 10's format sat unprocessed.
        # Start-up is finished when TWRP's command queue answers. MTP (and its
        # adbd restart) then follows only if Data decrypted or the R40 crypto
        # timeout fired; with Data locked and no decrypt attempt (TWRP-B on the
        # mainline vendor) MTP never starts (measured 2026-11-02, attempt 11).
        end = time.monotonic()+180
        quiet = 0
        while True:
            # With Data locked (R40 crypto-wait timeout) TWRP skips the "MTP Enabled"
            # line; the FunctionFS-ready property marks the same adbd restart.
            if sp.run([str(self.adb), 'shell', 'grep -q "MTP Enabled" /tmp/recovery.log || '
                       '[ "$(getprop sys.usb.ffs.mtp.ready)" = 1 ]'],
                      stdout=sp.DEVNULL, stderr=sp.DEVNULL, timeout=30).returncode == 0:
                break
            try:
                ors = sp.run([str(self.adb), 'shell', 'twrp get tw_is_decrypted'], stdout=sp.PIPE,
                             stderr=sp.DEVNULL, text=True, timeout=15).stdout.strip()
            except sp.TimeoutExpired:
                ors = ''
            locked = ors.endswith('= 0') and self.prop('twrp.a9.crypto_timeout') != '1'
            quiet = quiet+1 if locked else 0
            if quiet >= 3:  # answered thrice, ~10 s apart, still locked and no MTP
                break
            plan.require(time.monotonic() < end, 'TWRP start-up did not finish; retain recovery')
            time.sleep(5)
        self.wait('recovery')
        plan.require(self.prop('ro.boot.slot_suffix') == '_'+slot, 'wrong TWRP vendor slot')
        self.root = True
        # Check the actual recovery client/HAL before image writes, slot
        # isolation or reset. A system-only bootctl package is insufficient.
        plan.require(self.recovery_bootctl_ok(),
                     'working recovery BootControl required before writes')
        self.isolate_return()
        if decrypt:
            self.recovery_decrypt()

    def isolate_return(self):
        if not self.a.return_b or not self.data.get('shared_reset'):
            return
        if self.data.get('a_retired') or self.data.get('phase') == 'b-a-retirement-started':
            # Block A before any further read/staging operation can fail.
            self.shell('bootctl set-slot-as-unbootable 0')
            self.check_unbootable(0)
            if self.data.get('b_fresh_storage'):
                self.select_b_recovery()
                self.check_a_retired()
            else:
                self.shell('bootctl set-slot-as-unbootable 1')
                self.check_unbootable(1)
        else:
            # A still owns Data; B must remain blocked even on an early failure.
            self.shell('bootctl set-slot-as-unbootable 1')
            self.check_unbootable(1)

    def check_unbootable(self, slot):
        if not self.prop('ro.twrp.version'):
            # Preserve Android B's existing client/output contract for the
            # pre-retirement interlock. The new ramdisk client is HIDL-only.
            plan.require(self.rs(f'bootctl is-slot-bootable {slot}; rc=$?; '
                                 '[ "$rc" -ne 0 ]') == '0', 'slot isolation readback failed')
            return
        # Android 12.1's HIDL bootctl prints nothing for false and exits
        # EX_SOFTWARE (70). Invalid-slot/HAL errors also exit 70, but emit a
        # diagnostic. Require both the exact status and no combined output;
        # command-not-found (127) must never look like an unbootable slot.
        self.rs(f'result=$(bootctl is-slot-bootable {slot} 2>&1); rc=$?; '
                '[ "$rc" -eq 70 ] && [ -z "$result" ]')

    def select_b_recovery(self):
        # setActiveBootSlot's successful CommandResult acknowledges the write.
        # get-active-boot-slot requires HAL 1.2; this phone exposes only 1.1.
        # Check B's bootability here, then read current-slot in the bootloader
        # before boot/DTBO writes. ro.boot.slot_suffix is the recovery's booted
        # vendor slot and cannot verify which slot will boot next.
        self.shell('bootctl set-active-boot-slot 1')
        self.shell('bootctl is-slot-bootable 1')

    def check_a_retired(self):
        # ABL requires ANDROID! at byte zero. A verified erased header prevents
        # Android A even when set_active re-enables A and recovery clears BCB.
        got = self.rs('head -c 4096 /dev/block/by-name/boot_a | sha256sum').split()[0]
        erased = {__import__('hashlib').sha256(bytes([fill])*4096).hexdigest() for fill in (0, 255)}
        plan.require(got in erased,
                     'A retirement readback differs; no B storage reset/selection')

    def retire_a(self):
        # Explicit B return discards A. Retire it BEFORE even the first recovery
        # selection: a prior A reset may itself have been interrupted, so Data
        # ownership is not inferred from the host phase. No recovery is changed.
        self.save('b-a-retirement-started')
        try:
            state = self.run(self.adb, 'get-state', timeout=5)
        except (RuntimeError, sp.TimeoutExpired):
            self.wait('no')
            state = 'bootloader'
        if state in ('device', 'recovery'):
            if state == 'recovery':
                plan.require(bool(self.prop('ro.twrp.version')), 'known TWRP required')
            plan.require(self.recovery_bootctl_ok() if state == 'recovery'
                         else self.rs('bootctl get-number-slots') == '2', 'working BootControl required')
            for slot in (1, 0):
                self.rs(f'bootctl set-slot-as-unbootable {slot}')
                self.check_unbootable(slot)
            if state == 'recovery':
                self.bootloader()
            else:
                self.run(self.adb, 'reboot', 'bootloader')
                self.wait('no')
        # Supported partition erase, fixed boot_a only. Never depend on the
        # bootloader accepting a deliberately invalid boot image for flashing.
        self.run(self.fb, 'erase', 'boot_a')
        self.a_retirement_written = True
        self.run(self.fb, 'set_active', 'a')
        # Validate that the existing recovery route still works, then prove
        # retirement from its shell BEFORE allowing any B-compatible Data.
        self.recovery(decrypt=False)
        self.check_a_retired()
        self.save('b-a-retired', a_retired=True)
        self.isolate_return()

    def bootloader(self):
        # Shared helper remounts disabled f2fs checkpoints, verifies mount
        # options and syncs. Required for fresh A Data as well as restored B.
        self.helper('twrp.sh', 'commit')
        self.helper('twrp.sh', 'bcb')
        self.run(self.adb, 'reboot', 'bootloader')
        self.wait('no')

    def boot(self, slot, restore_netmgr=False):
        if slot == 'a':
            require_a_deadline(self.images)
        if slot == 'b':
            # The initializer must not become firmware fallback on fresh B keys.
            self.shell('bootctl set-slot-as-unbootable 0')
        self.bootloader()
        if slot == 'a':
            plan.require(self.fbvar('slot-unbootable:b') == 'yes', 'B fallback is not blocked')
        else:
            plan.require(self.fbvar('slot-unbootable:a') == 'yes', 'A fallback is not blocked during B return')
            plan.require(self.data.get('b_fresh_storage') is True,
                         'B may boot only after explicit B-compatible storage reset')
        self.run(self.fb, 'set_active', slot)
        plan.require(self.fbvar('current-slot') == slot, 'slot selection failed')
        self.run(self.fb, 'reboot')
        self.android(slot, restore_netmgr=restore_netmgr)

    def block_b(self):
        # Supported QTI BootControl operation, never a handwritten GPT patch.
        # Recovery must provide bootctl + its working HAL; absence refuses BEFORE reset.
        plan.require(self.recovery_bootctl_ok(), 'working recovery BootControl required')
        self.shell('bootctl set-slot-as-unbootable 1')
        self.bootloader()
        plan.require(self.fbvar('slot-unbootable:b') == 'yes', 'B fallback isolation not confirmed')
        self.run(self.fb, 'set_active', 'a')
        plan.require(self.fbvar('current-slot') == 'a', 'A selection failed')
        # A still has the stock recovery vendor (initializer goes in after the
        # format). Old B Data is about to be discarded; this entry needs a
        # recovery shell/formatter, not decrypted app data.
        self.recovery(decrypt=False, slot='a')
        self.save('b-isolated', b_isolated=True)

    def tree(self, base):
        # exec-out transports NUL-delimited path TEXT, never a dd/block stream.
        # /sdcard is a symlink: descend after cd, rather than find on the link.
        cmd = 'cd '+q(base)+' && find . -mindepth 1 -print0'
        if not self.root:
            cmd = 'su -c '+q(cmd)
        names = self.run(self.adb, 'exec-out', cmd, binary=True).split(b'\0')
        result = {}
        for raw in names:
            if not raw:
                continue
            relative = raw.decode('utf-8')
            plan.require(relative.startswith('./') and '..' not in Path(relative).parts,
                         'unexpected storage inventory path')
            rel = relative[2:]
            path = base+'/'+rel
            if rel.split('/')[0] in plan.CACHES | {'TWRP'}:
                continue
            kind = self.rs('if [ -L '+q(path)+' ]; then echo link; elif [ -d '+q(path)+
                           ' ]; then echo dir; elif [ -f '+q(path)+' ]; then echo file; else exit 1; fi')
            plan.require(kind in ('dir', 'file'), 'unsafe internal storage entry')
            if kind == 'dir':
                result[rel] = dict(type='dir')
            else:
                result[rel] = dict(type='file', size=int(self.rs('stat -c %s '+q(path))),
                                   sha256=self.rs('sha256sum < '+q(path)).split()[0])
        return result

    def match_internal(self, base, exact=True):
        actual = self.tree(base)
        expected = self.backup['internal']
        plan.require(actual == expected if exact else all(actual.get(k) == v for k, v in expected.items()),
                     'internal storage inventory/hash mismatch; return is incomplete')

    def verify_b(self, mounted=False):
        for part, rec in self.b['images'].items():
            if part in ('system_b', 'vendor_b', 'product_b', 'system_ext_b'):
                # An intervening Android B boot can change mount metadata even
                # when checked later in recovery. Compare to the frozen host
                # image using the same ext4 policy in both environments.
                image = rec['readback_image']
                plan.record(Path(image['path']), image)
                mode = () if mounted else ('--recovery-read-only',)
                self.helper('a9-readback.sh', *mode, part, image['path'])
                continue
            got = self.rs(f'head -c {rec["size"]} /dev/block/by-name/{part} | sha256sum').split()[0]
            plan.require(got == rec['sha256'], 'B image differs: '+part+'; restore exact tuple offline before retry')

    def b_android_reference(self):
        for prop, expected in self.b['props'].items():
            plan.require(self.prop(prop) == expected, 'B identity/version/patch differs')
        self.helper('twrp-restore.sh', self.backup['name'], '--data-only')

    def storage(self, slot):
        plan.require(self.prop('ro.crypto.state') == 'encrypted' and
                     self.prop('ro.crypto.type') == 'file' and
                     self.prop('external_storage.casefold.enabled') in ('', 'false'), 'wrapped file encryption required')
        plan.require(self.prop('ro.crypto.dm_default_key.options_format.version') == '2', 'format2 required')
        if slot == 'a':
            plan.require(self.prop('vendor.a9.data.ready') == '1', 'real-data handoff absent')
        # Compare metadata's dev_t and recursively prove Data's sole physical leaf.
        # dmctl output stays inside the remote pipe and is never logged (may contain keys).
        self.rs(r'''set -e
mp=$(awk '$2=="/metadata" && $3=="ext4" {print $1}' /proc/mounts)
[ -n "$mp" ]; [ "$(stat -Lc '%t:%T' "$mp")" = "$(stat -Lc '%t:%T' /dev/block/by-name/metadata)" ]
[ -d /metadata/vold/metadata_encryption/key ]
[ -d /data/user_de/0 ]; [ -d /data/user/0 ]
dev=$(awk '$2=="/data" {n++; d=$1; if($3!="f2fs") bad=1} END {if(n==1 && !bad) print d; else exit 1}' /proc/mounts)
name=$(basename "$(readlink -f "$dev")")
dmname=$(cat /sys/class/block/"$name"/dm/name)
[ "$dmname" = userdata ]
dmctl table "$dmname" | grep -q 'default-key'
leaves() { local d=$1 s any=0; for s in /sys/class/block/"$d"/slaves/*; do [ -e "$s" ] || continue; any=1; leaves "${s##*/}" || return 1; done; [ "$any" = 1 ] || echo "$d"; }
[ "$(leaves "$name")" = "$(basename "$(readlink -f /dev/block/by-name/userdata)")" ]
dd if="$dev" of=/data/local/tmp/a9-persist-superblocks bs=4096 count=2
''')
        local = self.evidence/('data-superblocks-'+slot+'.bin')
        self.run(self.adb, 'pull', '/data/local/tmp/a9-persist-superblocks', local)
        self.rs('rm /data/local/tmp/a9-persist-superblocks')
        data = local.read_bytes()
        for start in (1024, 5120):
            plan.require(len(data) >= start+2184 and struct.unpack_from('<I', data, start)[0] == 0xf2f52010,
                         'invalid decrypted f2fs superblock')
            mask = struct.unpack_from('<I', data, start+2180)[0]
            plan.require(mask == 0x499, 'recovery-incompatible f2fs features')

    def lp(self, tag):
        # Binary-safe read: dd to recovery RAM, adb pull, never dd via exec-out.
        self.shell('dd if=/dev/block/by-name/super of=/tmp/a9-persist-lp bs=1048576 count=1')
        target = self.evidence/(tag+'-super-head.bin')
        self.run(self.adb, 'pull', '/tmp/a9-persist-lp', target)
        plan.require(target.stat().st_size == 1048576, 'truncated LP metadata copy')
        self.shell('rm /tmp/a9-persist-lp')
        first = self.run('lpdump', '--slot=0', target)
        count = re.search(r'Metadata slot count:\s*(\d+)', first)
        plan.require(count is not None and 2 <= int(count[1]) <= 8, 'unknown LP slot count')
        slots = [first]+[self.run('lpdump', '--slot='+str(i), target) for i in range(1, int(count[1]))]
        plan.require(all(re.findall(r'Metadata slot count:\s*(\d+)', s) == [count[1]] for s in slots),
                     'LP slot counts differ')
        parsed = [aram_plan.parse_lp(s) for s in slots]
        # Only metadata slots 0/1 back the _a/_b suffixes (liblp SlotNumberForSlotSuffix).
        # Extra slots (this phone advertises 3) may hold a stale layout: measured
        # 2026-11-01, slot 2 lacked system_a. Record them; they must parse and stay unchanged.
        plan.require(parsed[0] == parsed[1], 'LP metadata slots 0/1 differ')
        for i, text in enumerate(slots):
            (self.evidence/f'{tag}-lp{i}.txt').write_text(text+'\n')
        return slots

    def fit(self):
        slots = self.lp('before')
        # Snapshot check before any storage reset, using no-journal read-only mount.
        self.shell('mount -t ext4 -o ro,noload /dev/block/by-name/metadata /metadata')
        try:
            self.shell('test -r /metadata/ota/state')
            # TWRP has no snapshotctl; read the same files it reads (2026-11-01).
            state = self.evidence/'ota-state.bin'
            self.run(self.adb, 'pull', '/metadata/ota/state', state)
            listing = self.shell('ls -A /metadata/ota/snapshots')
            snap = aram_resize.ota_state_idle(state.read_bytes(), listing)
            for slot in slots:
                aram_resize.snapshot_clear(snap, slot)
        finally:
            self.shell('umount /metadata')
        sizes = {p: max(self.images[p]['size'], self.images['initializer']['size']) if p == 'vendor_a'
                 else self.images[p]['size'] for p in ('system_a', 'vendor_a')}
        aram_plan.check_lp(slots[0], slots[1], sizes)
        self.verify_mappers(slots[0])
        self.lp_before = [aram_plan.parse_lp(s) for s in slots]

    def verify_mappers(self, text):
        parts = aram_plan.parse_lp(text)['parts']
        super_blk = self.shell('basename $(readlink -f /dev/block/by-name/super)')
        for part in ('system_a', 'vendor_a'):
            cmd = 'for d in /sys/block/dm-*; do [ "$(cat "$d/dm/name")" = '+part+' ] && echo "$d"; done; true'
            dm = self.shell(cmd)
            plan.require(bool(re.fullmatch(r'/sys/block/dm-[0-9]+', dm)), 'no unique A mapper')
            plan.require(self.shell('ls '+dm+'/slaves') == super_blk and
                         int(self.shell('cat '+dm+'/size'))*512 == parts[part]['size'], 'mapper size/backing differs')
            # Unlike the old sysfs reconstruction, verify actual live extents.
            # TWRP has no dmsetup; dmctl ships in the ramdisk since TWRP build 41354926960.
            got = self.shell('dmctl table '+part)
            dev = self.shell("stat -Lc '%t:%T' /dev/block/by-name/super")
            dev = ':'.join(str(int(x, 16)) for x in dev.split(':'))
            expected = [(lo, hi-lo+1, dev, phys) for lo, hi, phys in parts[part]['extents']]
            parsed = []
            lines = got.splitlines()
            plan.require(lines[:1] == ['Targets in the device-mapper table for '+part+':'],
                         'unexpected live A mapping')
            for line in lines[1:]:
                # dmctl: "start-end: linear, maj:min phys" with end exclusive (measured on B).
                m = re.fullmatch(r'(\d+)-(\d+): linear, (\d+:\d+) (\d+)', line)
                plan.require(m is not None and int(m[2]) > int(m[1]), 'unexpected live A mapping')
                parsed.append((int(m[1]), int(m[2])-int(m[1]), m[3], int(m[4])))
            plan.require(parsed == expected, 'live A mapper differs from LP extents')

    def readback(self, part, rec):
        prefix = '/dev/block/mapper/' if part in ('system_a', 'vendor_a') else '/dev/block/by-name/'
        got = self.shell(f'head -c {rec["size"]} {prefix}{part} | sha256sum').split()[0]
        plan.require(got == rec['sha256'], 'readback differs: '+part+'; stay in recovery')

    def write_logical(self, part, rec):
        plan.require(part in ('system_a', 'vendor_a'), 'refused logical target')
        image = Path(rec['path'])
        plan.record(image, rec)  # Detect host changes immediately before writing.
        self.shell('dev=$(stat -Lc "%t:%T" /dev/block/mapper/'+part+'); '
                   'for m in $(awk \'$1 ~ /^\\/dev\\// {print $1}\' /proc/mounts); do '
                   '[ "$(stat -Lc "%t:%T" "$m")" != "$dev" ] || exit 1; done')
        self.shell(f'test $(blockdev --getsize64 /dev/block/mapper/{part}) -ge {rec["size"]}')
        self.shell(f'test $(df -Pk /tmp | awk \'NR==2 {{print $4}}\') -gt {rec["size"]//1024+65536}')
        self.run(self.adb, 'push', image, '/tmp/a9-persist-image', timeout=900)
        plan.require(self.shell('sha256sum /tmp/a9-persist-image').split()[0] == rec['sha256'],
                     'RAM transfer hash differs')
        self.shell(f'blockdev --setrw /dev/block/mapper/{part} && '
                   f'dd if=/tmp/a9-persist-image of=/dev/block/mapper/{part} bs=4M conv=fsync')
        self.readback(part, rec)
        self.shell('rm /tmp/a9-persist-image')

    def release_vendor(self):
        # Recovery's crypto services keep its borrowed vendor mounted. All
        # decrypted reads are complete; retain Data's existing fscrypt keys.
        self.helper('twrp.sh', 'commit')
        # boot-hal-1-1 maps the mounted vendor's QTI boot libs too (measured in
        # TWRP-A 2026-11-01: attempt 9's umount failed EBUSY). `stop` is async.
        services = ('vendor.keymaster-4-1', 'vendor.keymaster-4-0', 'gatekeeper-1-0',
                    'vendor.qseecomd', 'boot-hal-1-1')
        self.shell('; '.join('stop '+x for x in services))
        self.shell('for i in $(seq 50); do ok=1; for s in '+' '.join(services)+'; do '
                   'case "$(getprop init.svc.$s)" in ""|stopped) ;; *) ok=0 ;; esac; done; '
                   '[ $ok = 1 ] && exit 0; sleep 0.2; done; exit 1')
        self.shell('if mountpoint -q /vendor; then umount /vendor; fi')
        # The ramdisk's own /vendor carries the QTI boot HAL (TWRP-B loads it
        # from there); restart it so bootctl stays available for cleanup.
        self.shell('start boot-hal-1-1')

    def format(self, returning=False):
        # Record uncertainty BEFORE command. A repeated invocation may not format again.
        self.save('b-reset-started' if returning else 'a-reset-started', shared_reset=True,
                  b_fresh_storage=False)
        log = self.run(self.adb, 'shell', 'twrp format data', timeout=1800)
        (self.evidence/('format-b.txt' if returning else 'format-a.txt')).write_text(log+'\n')
        plan.check_log(log)
        self.run(self.adb, 'pull', '/tmp/recovery.log', self.evidence/'format-recovery-private.log')
        plan.check_log((self.evidence/'format-recovery-private.log').read_text(errors='replace'))
        # Validate actual metadata reset. Never assume format data cleared keys.
        # Do not implement an unqualified second formatter as an automatic repair.
        self.shell('mountpoint -q /metadata || mount -t ext4 /dev/block/by-name/metadata /metadata')
        self.shell('test ! -e /metadata/vold/metadata_encryption/key')
        self.shell('test "$(stat -Lc \'%t:%T\' $(awk \'$2=="/metadata" && $3=="ext4" {print $1}\' /proc/mounts))" = '
                   '"$(stat -Lc \'%t:%T\' /dev/block/by-name/metadata)"')
        self.shell('sync')
        if returning:
            self.save('b-storage-reset', b_fresh_storage=True)

    def install(self):
        plan.require(not self.data, 'state exists; never repeat a consumed takeover; use explicit --return')
        self.save('preflight', backup=self.backup, b_reference=self.b,
                  bundle_sha=plan.sha(self.a.bundle/'MANIFEST.json'), shared_reset=False,
                  recovery_vendor_a=self.images['vendor_a'])
        self.android('b')
        self.started_on_b = True
        self.b_android_reference()
        self.storage('b')
        self.match_internal('/sdcard')
        self.compare_apps()
        self.recovery()
        # TWRP-A uses the stock vendor while B still owns Data. Keep B selected
        # through the A image writes/readbacks; never boot ordinary A here.
        self.select_b_recovery()
        self.helper('a9-readback.sh', '--recovery-read-only', 'vendor_a', self.images['recovery_vendor']['path'])
        self.match_internal('/data/media/0')
        self.verify_b()
        self.helper('twrp.sh', 'commit')
        # Explicitly retire decrypted superblocks only after all backup reads;
        # never remount/reuse them for another decrypt in this recovery boot.
        self.shell('umount /data')
        self.shell('if mountpoint -q /metadata; then umount /metadata; fi')
        self.fit()
        self.write_logical('system_a', self.images['system_a'])
        # vendor_a keeps the stock recovery vendor until after the format:
        # TWRP-A decrypts at start-up from the slot's vendor, and with the
        # initializer vendor its qseecomd exits 255 and TWRP never finishes
        # starting (attempt 10, 2026-11-01). The initializer goes in after.
        self.bootloader()
        plan.require(self.fbvar('current-slot') == 'b', 'keep B selected until A readbacks pass')
        if 'b_attributes' not in self.data:
            self.data['b_attributes'] = {v: self.fbvar(v) for v in
                ('slot-successful:b', 'slot-unbootable:b', 'slot-retry-count:b')}
        for part in ('boot_a', 'dtbo_a'):
            rec = self.images[part]
            plan.record(Path(rec['path']), rec)
            self.run(self.fb, 'flash', part, rec['path'], timeout=300)
        # Both A writes are complete; B remains selected for readbacks. Do not
        # require a second decrypt of the old Data that we deliberately unmounted.
        self.recovery(decrypt=False, slot='b')
        for part in ('boot_a', 'dtbo_a'):
            self.readback(part, self.images[part])
        plan.require([aram_plan.parse_lp(s) for s in self.lp('after')] == self.lp_before,
                     'LP metadata changed; no storage reset')
        self.verify_b()
        self.block_b()
        self.format()
        self.release_vendor()
        self.write_logical('vendor_a', self.images['initializer'])
        self.save('a-bootstrap-started')
        self.boot('a')
        self.storage('a')
        self.rs('test -f /metadata/a9-los24-initialize/complete')
        # Vendor swap only. TWRP-A with a LOS 24 vendor starts but leaves Data
        # locked (keymaster aborts; measured 2026-11-02, TWRP 41370809646); the
        # next boot('a') + storage('a') proves Data in Android instead.
        self.recovery(decrypt=False)
        self.release_vendor()
        self.write_logical('vendor_a', self.images['vendor_a'])
        self.save('a-mount-only-boot-started')
        self.boot('a')
        self.storage('a')
        self.save('a-installed', b_isolated=True)
        print('A initialized and reopened with mount-only vendor. B remains unbootable until --return.')
        print('PIN/fingerprint/app/ATS/TEE and normal checkpoint/slot-success acceptance remain owner checks.')

    def restore_internal(self):
        for path in sorted((self.a.backup/'internal').iterdir()):
            if path.name not in plan.CACHES | {'TWRP'}:
                self.run(self.adb, 'push', path, '/sdcard/', timeout=1800)
        self.match_internal('/sdcard', exact=False)

    def compare_selected_files(self):
        uids = '\n'.join(sorted(self.rs('pm list packages -U').splitlines()))+'\n'
        plan.require(__import__('hashlib').sha256(uids.encode()).hexdigest() == self.b['packages_uids_sha256'],
                     'B package/UID mapping differs')
        for path, rec in self.b['files'].items():
            plan.require(self.rs('sha256sum < '+q(path)).split()[0] == rec['sha256'],
                         'selected B DE/CE file differs')
            plan.require(self.rs('stat -c %u:%g '+q(path)) == rec['owner'] and
                         self.rs('ls -Zd '+q(path)).split()[0] == rec['label'],
                         'selected B numeric owner/SELinux categories differ')

    def compare_apps(self):
        self.compare_selected_files()
        commands = {
            'packages.txt': 'pm list packages --show-versioncode',
            'packages-user.txt': 'pm list packages -3',
            'home.txt': 'cmd package resolve-activity --brief -c android.intent.category.HOME -a android.intent.action.MAIN | tail -1',
            'accounts.txt': 'dumpsys account | grep -E "^ +Account \\{" | sed "s/name=[^,]*/name=<redacted>/"',
            'appdata-counts.txt': 'ls /data/data | wc -l; ls /data/user_de/0 | wc -l',
        }
        for name, cmd in commands.items():
            # run() strips the whole output, which drops the first line's
            # indentation (dumpsys account); compare whitespace-trimmed lines.
            actual = [line.strip() for line in self.rs(cmd).splitlines()]
            expected = [line.strip() for line in (self.a.backup/'reference'/name).read_text().splitlines()]
            plan.require(sorted(actual) == sorted(expected), 'B reference differs: '+name+'; reconcile before accepting return')

    def return_b(self):
        plan.require(self.data.get('shared_reset') is True, 'no shared-storage takeover recorded')
        plan.require(self.data.get('backup') == self.backup and self.data.get('b_reference') == self.b,
                     'return backup/reference differs from takeover journal')
        plan.require(not self.data.get('phase', '').startswith('b-'),
                     'B return already started; retain recovery, reconcile journal, never repeat format automatically')
        self.retire_a()
        self.verify_b()
        # Neither Android may boot if power fails during the B reset.
        self.format(returning=True)
        self.save('b-bootstrap-started')
        self.boot('b')
        self.storage('b')
        self.b_android_reference()  # Existing helper runs IN ANDROID, retains signer check.
        self.save('b-restore-started')
        # Own entry explicitly for every transport, so the live vendor check
        # precedes staging/extraction. Android's signer check ran above.
        self.recovery()
        # Fixed RAM-free backup directory on already initialized encrypted Data.
        dest = '/data/media/0/TWRP/a9-persistent-return'
        self.shell('test ! -e '+dest)
        self.shell('mkdir -p '+dest)
        self.run(self.adb, 'push', str(self.a.backup/'twrp')+'/.', dest+'/', timeout=1800)
        for path in (self.a.backup/'twrp').iterdir():
            if path.is_file():
                want = plan.sha(path)
                plan.require(self.shell('sha256sum < '+q(dest+'/'+path.name)).split()[0] == want,
                             'staged backup hash differs')
        output = self.shell('twrp restore '+q(dest)+' D')
        plan.check_log(output)
        plan.require('Restore Complete' in output, 'no restore completion')
        # Retain the COMPLETE extraction log before commit/BCB-clear/reboot
        # can replace recovery's RAM evidence.
        self.run(self.adb, 'pull', '/tmp/recovery.log', self.evidence/'restore-recovery-private.log')
        plan.check_log((self.evidence/'restore-recovery-private.log').read_text(errors='replace'))
        self.helper('twrp.sh', 'commit')
        self.boot('b', restore_netmgr=True)
        self.restore_internal()
        self.storage('b')
        self.compare_apps()
        self.save('b-cold-boot-started')
        self.run(self.adb, 'reboot')
        self.android('b')
        self.b_android_reference()
        self.storage('b')
        self.match_internal('/sdcard', exact=False)
        self.compare_apps()
        self.verify_b(mounted=True)
        # Observe normal BootControl success; never mark the slot ourselves.
        self.rs('bootctl is-slot-marked-successful 1')
        self.save('b-returned', b_isolated=False, a_isolated=True)
        print('B returned; Data/internal hashes and saved references verified after reboot/unlock.')
        print('Re-enter your Wi-Fi password: Android keystore is excluded from the backup.')
        print('Owner must verify app/account usability and any hardware-bound sign-in; retain the backup.')

    def failure(self):
        # No formatter, B boot, generic golden restore or consumed-operation retry.
        # Reconcile slot isolation in recovery, including staging/extraction
        # failures already in TWRP. Never leave an enabled A on B storage.
        try:
            (self.evidence/'failure.txt').write_text('Failed at '+self.data.get('phase', 'unknown')+'\n')
        except OSError:
            pass  # A full evidence volume must not skip recovery/isolation.
        try:
            if not self.data.get('shared_reset'):
                # A failed/wrong initial Android preflight made no changes.
                if not self.started_on_b:
                    return
                self.pre_reset_b()
            else:
                self.recovery(decrypt=False)
        except Exception:
            print('Recovery/isolation unconfirmed; same owner must recover manually. '
                  'Never boot B on A17 data or re-enable an unretired A on B data.', file=sys.stderr)

    def pre_reset_b(self):
        # Until the shared reset, B owns Data. Never leave TWRP-A with A
        # selected merely because a readback/preflight failed. Do not boot or
        # format here. Prefer the existing recovery and fall back to supported
        # bootloader slot selection when its client/HAL/readback is unavailable.
        try:
            state = self.run(self.adb, 'get-state', timeout=5)
        except (RuntimeError, sp.TimeoutExpired):
            state = 'fastboot'
        if state == 'recovery':
            try:
                plan.require(bool(self.prop('ro.twrp.version')), 'known TWRP required')
                plan.require(self.recovery_bootctl_ok(),
                             'working recovery BootControl required')
                self.select_b_recovery()
                # Available on a 1.2 HAL. On this phone's 1.1 HAL use the
                # bootloader readback below, not get-current-slot (booted A).
                plan.require(self.shell('bootctl get-active-boot-slot') == '1',
                             'pre-reset B selection failed')
                return
            except (ValueError, RuntimeError, OSError, sp.SubprocessError):
                pass
            try:
                self.helper('twrp.sh', 'commit')
                self.helper('twrp.sh', 'bcb')
            except Exception:
                print('Pre-reset recovery commit/BCB unconfirmed; selecting B in bootloader.',
                      file=sys.stderr)
        if state in ('device', 'recovery'):
            self.run(self.adb, 'reboot', 'bootloader')
        elif self.fbvar('is-userspace') == 'yes':
            self.run(self.fb, 'reboot', 'bootloader')
        self.wait('no')
        self.run(self.fb, 'set_active', 'b')
        plan.require(self.fbvar('current-slot') == 'b', 'pre-reset B selection failed')


def arguments():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle', type=Path, default=Path('/share/build/los24-out/persist/option-a'))
    p.add_argument('--backup', type=Path, required=True, help='BACKUPS/twrp/NAME; immutable existing B backup')
    p.add_argument('--b-reference', type=Path, required=True, help='private JSON B image sizes/hashes and version tuple')
    p.add_argument('--state', type=Path, required=True, help='new private LOCAL host journal; reuse only for --return')
    p.add_argument('--max-backup-age-hours', type=float, default=24)
    p.add_argument('--recovery-route', choices=('direct', 'via-a-fastbootd'), required=True,
                   help='A must have stock vendor before takeover and corrected vendor after it')
    p.add_argument('--recovery-vendor', type=Path,
                   default=Path('/home/user/A9-build/stock-vendor-a/vendor_a.img'),
                   help='offline stock vendor_a reference already installed by coordinator; never flashed by this option')
    p.add_argument('--return', dest='return_b', action='store_true',
                   help='retire boot_a, explicitly initialize B storage and restore Data; reinstall A to reuse A')
    p.add_argument('--write', action='store_true')
    p.add_argument('--validate-only', action='store_true', help=argparse.SUPPRESS)
    return p.parse_args()


def main():
    a = arguments()
    plan.require(0 < a.max_backup_age_hours <= 168, 'backup age must be >0 and <=168 hours')
    a.backup = a.backup.resolve()
    a.bundle = a.bundle.resolve()
    a.state = a.state.resolve()
    for protected in (Path('/share'), Path(os.environ.get('A9_DATA', str(Path.home()/'a9-assets'))).resolve(),
                      a.backup.parent.parent, a.bundle):
        plan.require(not a.state.is_relative_to(protected), 'state journal must be on private local host storage')
    plan.require(a.state != a.b_reference.resolve(), 'journal must not overwrite B reference')
    images, m = ({}, {}) if a.return_b else plan.bundle(a.bundle, ready=a.write)
    if a.write and not a.return_b:
        require_a_deadline(images)
    backup = plan.backup(a.backup, a.max_backup_age_hours, fresh=not a.return_b)
    b = plan.b_reference(a.b_reference)
    # All checks are offline and precede a9-env/USB discovery in the shell entry.
    if not a.return_b:
        images['recovery_vendor'] = plan.record(a.recovery_vendor,
            dict(size=a.recovery_vendor.stat().st_size, sha256=plan.sha(a.recovery_vendor)))
        plan.recovery_vendor(images['recovery_vendor']['path'])
        plan.recovery_vendor(images['vendor_a']['path'], same_fstab=True)
        if plan.INIT_NAME in m['images']:
            init = plan.record(a.bundle/plan.INIT_NAME, m['images'][plan.INIT_NAME])
            plan.recovery_vendor(init['path'], same_fstab=True)
    if a.return_b:
        state = json.loads(a.state.read_text())
        vendor = state['recovery_vendor_a']
        plan.record(Path(vendor['path']), vendor)
        plan.recovery_vendor(vendor['path'], same_fstab=True)
        plan.require(state.get('backup') == backup and state.get('b_reference') == b,
                     'backup/B reference differs from original takeover')
        if a.write:
            plan.require(state.get('shared_reset') is True and not state.get('phase', '').startswith('b-'),
                         'no eligible takeover or B return already consumed; reconcile manually without another format')
    else:
        plan.require(not a.state.exists(), 'takeover journal exists; do not rerun a consumed installation')
    if a.write and a.validate_only and not a.return_b:
        result = sp.run([str(REPO/'scripts/abl-check.sh'), images['boot_a']['path'], 'boot',
                         '--dtbo', images['dtbo_a']['path'], '--json'],
                        stdout=sp.PIPE, stderr=sp.PIPE, timeout=180)
        plan.require(result.returncode == 0, 'offline ABL boot/DTBO check failed')
    print('Host validation passed. '+('Explicit B return' if a.return_b else
          'Persistent option A; install_ready='+str(m.get('install_ready', False)))+'.')
    if a.return_b:
        print('B return retires boot_a before resetting shared storage. Reinstall A images before using A again.')
    if not a.write or a.validate_only:
        print('No phone accessed. B must never boot on A17 data; --return formats, bootstraps B and restores Data/internal.')
        return
    owner_pid = int(os.environ.get('A9_USB_LOCK_OWNER', '0'))
    plan.require(owner_pid > 1, 'invoke install-a-persistent.sh under the existing USB lock')
    os.kill(owner_pid, 0)
    os.umask(0o077)
    # Existing helper looks up the named backup under this exact parent.
    os.environ['A9_BACKUPS'] = str(a.backup.parent.parent)
    owner = Owner(a, images, backup, b)
    def interrupted(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)
    try:
        owner.return_b() if a.return_b else owner.install()
    except BaseException:
        owner.failure()
        raise


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, TypeError, RuntimeError, OSError, sp.SubprocessError, KeyboardInterrupt) as exc:
        print('FAIL: '+(str(exc) if not isinstance(exc, sp.SubprocessError) else 'transport timeout/failure')+
              '. Retain owner evidence; no automatic format retry or B fallback.', file=sys.stderr)
        sys.exit(1)

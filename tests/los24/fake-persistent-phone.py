#!/usr/bin/env python3
"""Strict, file-backed fake adb/fastboot/lpdump. Unknown requests fail closed."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import signal
import shutil
import struct
import sys

root = Path(os.environ['FAKE_PERSISTENT'])
statepath = root/'phone.json'
mounts = root/'data-mounts'
s = json.loads(statepath.read_text())
tool = Path(sys.argv[0]).name
args = sys.argv[1:]
if tool != 'debugfs':  # Host-only image inspection is not a transport call.
    with (root/'calls.jsonl').open('a') as f:
        f.write(json.dumps([tool, args])+'\n')

def done(out='', rc=0):
    # Check every persisted command boundary, including recovery consuming BCB.
    needs_isolation = s.get('formats', 0) >= 2 or (s.get('track_a_isolation') and s.get('data_owner') == 'b')
    if needs_isolation and s['bootable']['a'] and s.get('a_header_valid', True):
        s.setdefault('unsafe_a_windows', []).append([tool, args])
    crash_parent = s.pop('crash_parent', False)
    statepath.write_text(json.dumps(s))
    if crash_parent:
        os.kill(os.getppid(), signal.SIGKILL)
    if isinstance(out, bytes):
        sys.stdout.buffer.write(out)
    elif out:
        print(out)
    sys.exit(rc)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def recovery_session(mode='recovery'):
    s['mode'] = mode
    s['bcb'] = False  # A recovery request is NOT an ordinary-boot interlock.
    s['recovery_log'] = 'Recovery startup\n'
    if s.get('fault') == 'benign-image-log':
        s['recovery_log'] += "E:String resource 'image' not found. Using default value.\n"
    s['session'] = s.get('session', 0)+1
    # Vendor is borrowed at recovery BOOT, not when BootControl later selects
    # another slot. Crypto binaries alone do not supply additional.fstab.
    s['recovery_slot'] = s['slot']
    s['decrypted'] = bool(s.get('vendor_crypto', {}).get(s['slot'], True) and
                          s.get('vendor_fstab', {}).get(s['slot'], False))
    # Measured 2026-11-02 (TWRP 41370809646): with a LOS 24 vendor in vendor_a,
    # TWRP-A finishes start-up but keymaster aborts, so Data stays locked.
    los24 = {digest(p) for p in (root/'bundle').glob('vendor-los24-a-*.img')}
    if (s['slot'] == 'a' and s.get('hashes', {}).get('vendor_a') in los24
            and not s.get('twrp_los24_decrypt', True)):
        s['decrypted'] = False
    s['vendor_released'] = False
    s.setdefault('recovery_entries', []).append(dict(slot=s['slot'], owner=s.get('data_owner'),
                                                   decrypted=s['decrypted'], mode=mode))
    # Both slots can present fresh/restored Data with a disabled checkpoint.
    mounts.write_text('/dev/block/dm-0 /data f2fs rw,checkpoint=disable:0,inlinecrypt 0 0\n'
                      if mode == 'recovery' and s['decrypted'] else '')


def leave_recovery():
    if s['mode'] != 'recovery':
        return
    if s.pop('pending_restore', False):
        committed = ' /data f2fs ' in mounts.read_text() and 'checkpoint=disable' not in mounts.read_text()
        s['restore_persisted'] = committed
        s['restored'] = committed  # Model silent rollback despite successful extraction.
    if mounts.exists() and 'checkpoint=disable' in mounts.read_text():
        s['uncommitted_handoff'] = True


def restored():
    assert s['decrypted']
    s['restored'] = True
    s['pending_restore'] = True
    s['netmgr_relabelled'] = False
    s['restore_session'] = s['session']
    s['recovery_log'] += ('E: Failed to set fscrypt policy for unsampled app\n'
                          if s.get('fault') == 'restore-log' else '')+'Restore Complete\n'


def boot():
    leave_recovery()
    slot = s['slot']
    if not s['bootable'][slot]:
        s['mode'] = 'bootloader'
        done(rc=1)
    if slot == 'a' and not s.get('a_header_valid', True):
        s['mode'] = 'bootloader'
        done(rc=1)
    # Reject exactly the forbidden boot, even if the installer missed a guard.
    if slot == 'b' and s.get('data_owner') == 'a':
        s['forbidden_b_boot'] = True
        done(rc=1)
    if slot == 'a' and s.get('formats', 0) >= 2:
        s['forbidden_a_boot'] = True
        done(rc=1)
    s['mode'] = 'device'
    s.setdefault('boots', []).append(slot)
    if s.get('fresh'):
        s['data_owner'] = slot
        s['fresh'] = False
    if s.get('fault') == 'boot-a' and slot == 'a':
        s['mode'] = 'bootloader'
        done(rc=1)
    done()

if tool in ('mount', 'sync'):
    # Only the actual shared checkpoint shell calls these strict fixtures.
    fault = s.get('fault', '')
    applies = s.get('pending_restore') or (fault == 'a-checkpoint' and s.get('data_owner') == 'a')
    if tool == 'mount':
        assert args == ['-o', 'remount,checkpoint=enable', '/data'] and s['mode'] == 'recovery'
        if applies and fault in ('checkpoint-remount', 'a-checkpoint'):
            done(rc=1)
        if not (applies and fault == 'checkpoint-still-disabled'):
            mounts.write_text(re.sub(r'checkpoint=disable[^, ]*', 'checkpoint=enable', mounts.read_text()))
        s.setdefault('checkpoint_enables', []).append(dict(slot=s['slot'], owner=s.get('data_owner')))
    else:
        assert not args and s['mode'] == 'recovery'
        if applies and fault == 'checkpoint-sync':
            done(rc=1)
        s['checkpoint_syncs'] = s.get('checkpoint_syncs', 0)+1
    done()

if tool in ('twrp.sh', 'twrp-restore.sh', 'a9-health.sh', 'a9-readback.sh', 'abl-check.sh'):
    if tool == 'twrp.sh':
        if args == ['enter']:
            recovery_session()
        else:
            assert s['mode'] == 'recovery' and args[0] in ('commit', 'bcb')
            if args == ['commit']:
                os.execvp('bash', ['bash', '-c', '. "$1"; a9_twrp_commit_data', 'fake-commit',
                                  str(Path(os.environ['A9_HOME'])/'scripts/twrp-checkpoint.sh')])
    elif tool == 'a9-health.sh':
        if s.get('restored'):
            assert s['restore_persisted'] and s['netmgr_relabelled']
    elif tool == 'a9-readback.sh':
        recovery = args[0] == '--recovery-read-only'
        target = args[1:] if recovery else args
        assert s['mode'] == ('recovery' if recovery else 'device')
        assert len(target) == 2 and target[0] in ('system_b', 'vendor_b', 'product_b', 'system_ext_b', 'vendor_a')
        assert Path(target[1]).is_file()
        if target[0] == 'vendor_a':
            assert s['recovery_slot'] == 'a' and digest(target[1]) == s['hashes']['vendor_a']
        s['recovery_b_readback' if recovery else 'mounted_b_readback'] = True
    elif tool == 'twrp-restore.sh':
        assert s['mode'] == 'device' and s['slot'] == 'b' and '--data-only' in args
        if '--write' in args:
            assert not ('--storage' in args and '--stay' in args)
            recovery_session()
            restored()
            if '--stay' not in args:
                boot()
    done('fixture helper complete')

if tool == 'lpdump':
    slot = next((a.split('=', 1)[1] for a in args if a.startswith('--slot=')), '0')
    extra = root/f'lp-slot{slot}.txt'
    done((extra if extra.exists() else root/'lp.txt').read_text())
if tool == 'debugfs':
    assert args[:1] == ['-R'] and args[1].startswith(('stat /', 'cat /'))
    op, path = args[1].split(' ', 1)
    raw = Path(args[2]).read_bytes()
    if op == 'cat':
        if path == '/etc/init/hw/init.hlte556n.rc' and b'BOOT_RC\n' in raw:
            done(raw.split(b'BOOT_RC\n')[1].split(b'END_BOOT_RC')[0])
        if path in ('/etc/fstab.default', '/etc/fstab.hlte556n') and b'FSTAB_DEFAULT\n' in raw:
            done(raw.split(b'FSTAB_DEFAULT\n')[1].split(b'END_FSTAB')[0])
        if path == '/etc/vintf/manifest.xml' and b'MANIFEST_CRYPTO\n' in raw:
            done(raw.split(b'MANIFEST_CRYPTO\n')[1].split(b'END_MANIFEST')[0])
        done()
    # Tiny synthetic filesystem directory encoded independently of manifests.
    present = path.encode() in raw
    done('Inode: 12   Type: regular    Mode: 0755\nUser: 0   Group: 0   Size: 7' if present else '')
if tool == 'fastboot':
    if args[0] == 'getvar':
        name = args[1]
        values = {'is-userspace': 'yes' if s['mode'] == 'fastbootd' else 'no',
                  'current-slot': s['slot'], 'slot-unbootable:a': 'no' if s['bootable']['a'] else 'yes',
                  'slot-unbootable:b': 'no' if s['bootable']['b'] else 'yes',
                  'slot-successful:b': 'yes', 'slot-retry-count:b': '7'}
        if s['mode'] not in ('bootloader', 'fastbootd'):
            done(rc=1)
        done(name+': '+values[name])
    if args[0] == 'set_active':
        if args[1] == 'b' and s.get('fault') == 'fastboot-select-b':
            done(rc=1)
        s['slot'] = args[1]
        s['bootable'][args[1]] = True
        if (s.get('fault') == 'interrupt-active-a' and args[1] == 'a' and
                not s.get('a_header_valid', True)):
            s['crash_parent'] = True
        done()
    if args[0] == 'flash':
        assert args[1] in ('boot_a', 'dtbo_a') and s['mode'] == 'bootloader'
        if args[1] == 'boot_a':
            raw = Path(args[2]).read_bytes()
            s['a_header_valid'] = raw[:8] == b'ANDROID!'
        s['hashes'][args[1]] = digest(args[2])
        done()
    if args[0] == 'erase':
        assert args == ['erase', 'boot_a'] and s['mode'] == 'bootloader'
        if s.get('fault') == 'retirement-erase':
            done(rc=1)
        s['a_header_valid'] = False
        s['hashes']['boot_a'] = hashlib.sha256(bytes(4096)).hexdigest()
        done()
    if args[0] == 'reboot':
        if len(args) == 1:
            boot()
        if args[1] in ('fastboot', 'recovery'):
            recovery_session('fastbootd' if args[1] == 'fastboot' else 'recovery')
        else:
            leave_recovery()
            s['mode'] = 'bootloader'
        done()
if tool == 'adb':
    if args[0] == 'get-state':
        done(s['mode'], 0 if s['mode'] in ('device', 'recovery') else 1)
    if args[0] == 'start-server':
        done()
    if args[0] == 'reboot':
        if len(args) == 1:
            boot()
        if args[1] == 'recovery':
            recovery_session()
        else:
            leave_recovery()
            s['mode'] = 'bootloader'
        done()
    if args[0] == 'push':
        src, dest = Path(args[1]), args[2]
        if dest == '/tmp/a9-persist-image':
            s['transfer'] = digest(src)
            s['transfer_fstab'] = b'FSTAB_DEFAULT\n' in src.read_bytes()
        elif dest == '/sdcard/':
            if s.get('fault') == 'storage-push':
                done(rc=1)
            s['storage_restored'] = True
        elif dest.startswith('/data/media/0/TWRP/'):
            if s.get('fault') == 'staging':
                done(rc=1)
            s['staged'] = str(src)
        else:
            done(rc=2)
        done()
    if args[0] == 'pull':
        src, dest = args[1:]
        if src == '/tmp/a9-persist-lp':
            Path(dest).write_bytes(bytes(1048576))
        elif src == '/data/local/tmp/a9-persist-superblocks':
            raw = bytearray(8192)
            for pos in (1024, 5120):
                struct.pack_into('<I', raw, pos, 0xf2f52010)
                struct.pack_into('<I', raw, pos+2180, 0x499)
            Path(dest).write_bytes(raw)
        elif src == '/metadata/ota/state':
            # Real idle state is an empty file; 0x08 0x03 = UpdateState Merging.
            Path(dest).write_bytes(b'\x08\x03' if s.get('fault') == 'snapshot' else b'')
        elif src == '/tmp/recovery.log':
            assert s['mode'] == 'recovery'
            Path(dest).write_text(s['recovery_log'])
            if 'restore-' in str(dest):
                s['captured_restore_session'] = s['session']
        else:
            done(rc=2)
        done()
    if args[0] == 'exec-out':
        assert s['mode'] != 'recovery' or s['decrypted']
        assert args[1].startswith('cd ')
        base = shlex.split(args[1])[1]
        paths = list(s['internal'])
        if s.get('fault') == 'missing-backup':
            paths.append('missing personal file.txt')
        done(b''.join(('./'+p).encode()+b'\0' for p in paths))
    if args[0] == 'shell':
        cmd = args[1]
        if s['mode'] not in ('device', 'recovery'):
            done(rc=1)
        if 'data_mount()' in cmd:
            assert s['mode'] == 'recovery'
            # Execute the unchanged checkpoint shell against a local mount
            # table; PATH resolves mount/sync exclusively to the fixtures above.
            os.execvp('bash', ['bash', '-c', cmd.replace('/proc/mounts', shlex.quote(str(mounts)))])
        if cmd.startswith('getprop '):
            prop = cmd.split()[1]
            props = {'sys.boot_completed': '1', 'ro.boot.slot_suffix': '_'+(
                         s.get('recovery_slot', s['slot']) if s['mode'] == 'recovery' else s['slot']),
                     'ro.twrp.version': '3.7.1' if s['mode'] == 'recovery' else '',
                     'ro.twrp.a9.los24_vendor': '1' if s['mode'] == 'recovery' and
                     s.get('fault') != 'old-twrp' else '',
                     'ro.crypto.state': 'encrypted', 'ro.crypto.type': 'file',
                     'external_storage.casefold.enabled': 'false',
                     'ro.crypto.dm_default_key.options_format.version': '2', 'vendor.a9.data.ready': '1'}
            props['init.svc.vendor.qseecomd'] = ('running' if s.get('decrypted') and
                s.get('fault') != 'qseecomd-stopped' else 'stopped')
            props.update(s['props'])
            done(props.get(prop, ''))
        if cmd in ('true', 'sync'):
            done()
        if cmd == 'id -u':
            done('0')
        if cmd.startswith('test -s /vendor/bin/qseecomd'):
            done(rc=0 if s.get('decrypted') else 1)
        if cmd.startswith('test -s /vendor/etc/fstab.default'):
            done(rc=0 if s.get('vendor_fstab', {}).get(s['recovery_slot']) else 1)
        if cmd.startswith('stop vendor.keymaster-4-1;'):
            assert cmd.endswith('; stop boot-hal-1-1')
            s['crypto_stopped'] = True
            done()
        if cmd.startswith('for i in $(seq 50); do ok=1; for s in '):
            assert 'boot-hal-1-1' in cmd
            done(rc=0 if s.get('crypto_stopped') else 1)
        if cmd == 'if mountpoint -q /vendor; then umount /vendor; fi':
            assert s.get('crypto_stopped')
            s['vendor_released'] = True
            done()
        if cmd == 'start boot-hal-1-1':
            assert s.get('vendor_released')
            done()
        if cmd.startswith(('test -d /data/data ', 'test -d /data/user/0 ')):
            done(rc=0 if s.get('decrypted') else 1)
        if cmd == 'am get-started-user-state 0':
            if s.get('restored') and s['mode'] == 'device':
                assert s['restore_persisted'] and s['netmgr_relabelled']
            done('RUNNING_UNLOCKED')
        if cmd == 'restorecon -RF /data/vendor/netmgr':
            assert s['mode'] == 'device' and s['slot'] == 'b' and s.get('restore_persisted')
            if s.get('fault') == 'netmgr-restorecon':
                done(rc=1)
            s['netmgr_relabelled'] = True
            done()
        if cmd.startswith(('bootctl ', 'result=$(bootctl ')):
            fault = s.get('fault', '')
            if s['mode'] == 'recovery' and fault == 'bootctl-missing':
                done('bootctl: not found', 127)
            if s['mode'] == 'recovery' and fault == 'bootctl-hal':
                done('Error getting bootctrl v1.0 module.', 70)
        if cmd == 'bootctl is-slot-marked-successful 1':
            done()
        if cmd == 'grep -q "MTP Enabled" /tmp/recovery.log || [ "$(getprop sys.usb.ffs.mtp.ready)" = 1 ]':
            # Real TWRP starts MTP only with Data decrypted (or after the R40 timeout).
            done(rc=0 if s['mode'] == 'recovery' and s.get('decrypted') else 1)
        if cmd == 'twrp get tw_is_decrypted':
            assert s['mode'] == 'recovery'
            done('tw_is_decrypted = '+('1' if s.get('decrypted') else '0'))
        if cmd == 'bootctl get-number-slots':
            # The real TWRP 41344377139 HAL reports 3 (measured 2026-11-01).
            done('1' if s.get('fault') == 'bootctl-slots' else
                 ('3' if s['mode'] == 'recovery' else '2'))
        if cmd == 'bootctl get-current-slot':
            booted = s.get('recovery_slot', s['slot']) if s['mode'] == 'recovery' else s['slot']
            done(str('ab'.index(booted)))
        if cmd == 'bootctl get-active-boot-slot':
            # The A9 recovery HAL implements only 1.1. Upstream bootctl has
            # this query only for 1.2; never fake get-current-slot as active.
            if not s.get('bootctl_active_supported'):
                done('Error getting bootctrl v1.2 module.', 70)
            if s.get('fault') == 'bootctl-active-readback':
                done('0')
            done(str('ab'.index(s['slot'])))
        if cmd.startswith('bootctl set-active-boot-slot '):
            if s.get('fault') == 'bootctl-select-b':
                done('Error setting active boot slot.', 70)
            s['slot'] = 'ab'[int(cmd.split()[-1])]
            s['bootable'][s['slot']] = True
            done()
        if cmd.startswith('bootctl set-slot-as-unbootable '):
            s['bootable']['ab'[int(cmd.split()[-1])]] = False
            done()
        if cmd.startswith('result=$(bootctl is-slot-bootable '):
            assert cmd.endswith(' 2>&1); rc=$?; [ "$rc" -eq 70 ] && [ -z "$result" ]')
            slot = int(cmd.split()[2])
            done(rc=1 if s['bootable']['ab'[slot]] else 0)
        if cmd.startswith('bootctl is-slot-bootable '):
            value = s['bootable']['ab'[int(cmd.split()[2].strip(';'))]]
            if s['mode'] == 'device':
                assert cmd.endswith('; rc=$?; [ "$rc" -ne 0 ]')
                done('1' if value else '0', 1 if value else 0)
            done(rc=0 if value else 70)  # HIDL client prints nothing.
        if cmd.startswith('if [ -L '):
            path = shlex.split(cmd)[3]
            rel = path.split('/sdcard/', 1)[-1] if '/sdcard/' in path else path.split('/data/media/0/', 1)[-1]
            done(s['internal'].get(rel, {'type': 'file'})['type'])
        if cmd.startswith('stat -c %s '):
            path = shlex.split(cmd)[3]
            rel = path.split('/sdcard/', 1)[-1] if '/sdcard/' in path else path.split('/data/media/0/', 1)[-1]
            done(str(s['internal'].get(rel, {'size': 1})['size']))
        if cmd.startswith('sha256sum < '):
            path = shlex.split(cmd)[2]
            if path.startswith('/data/media/0/TWRP/a9-persistent-return/'):
                done(digest(Path(s['staged'])/Path(path).name)+'  -')
            if path in s['files']:
                done(s['files'][path]['sha256']+'  -')
            rel = path.split('/sdcard/', 1)[-1] if '/sdcard/' in path else path.split('/data/media/0/', 1)[-1]
            done(s['internal'].get(rel, {'sha256': '0'*64})['sha256']+'  -')
        if cmd.startswith('stat -c %u:%g '):
            done(s['files'][shlex.split(cmd)[3]]['owner'])
        if cmd.startswith('ls -Zd '):
            done(s['files'][shlex.split(cmd)[2]]['label']+' file')
        if cmd in s['reference_commands']:
            done(s['reference_commands'][cmd])
        if cmd.startswith('set -e\nmp='):
            done()
        if cmd == 'ls -A /metadata/ota/snapshots':
            done()
        if cmd == 'basename $(readlink -f /dev/block/by-name/super)':
            done('sda17')
        if cmd.startswith('for d in /sys/block/dm-'):
            done('/sys/block/dm-'+('1' if 'system_a' in cmd else '2'))
        if cmd.startswith('ls /sys/block/dm-'):
            done('sda17')
        if cmd.startswith('cat /sys/block/dm-'):
            done('32')
        if cmd.startswith('dmctl table '):
            phys = '128' if 'system_a' in cmd else '160'
            done('Targets in the device-mapper table for '+cmd.split()[-1]+':\n'
                 '0-32: linear, 8:17 '+('999' if s.get('fault') == 'mapper' else phys))
        if cmd == "stat -Lc '%t:%T' /dev/block/by-name/super":
            done('8:11')
        if cmd == 'sha256sum /tmp/a9-persist-image':
            done(s['transfer']+'  image')
        if cmd.startswith('blockdev --setrw /dev/block/mapper/'):
            part = cmd.split('/dev/block/mapper/')[1].split()[0]
            s['hashes'][part] = s['transfer']
            s.setdefault('written', []).append(part)
            if part == 'vendor_a':
                assert s['vendor_released']
                s.setdefault('vendor_crypto', {})['a'] = True
                s.setdefault('vendor_fstab', {})['a'] = s['transfer_fstab']
            done()
        m = re.fullmatch(r'head -c ([0-9]+) /dev/block/(?:mapper|by-name)/(\w+) \| sha256sum', cmd)
        if m:
            part = m[2]
            if part == 'boot_a' and m[1] == '4096' and s.get('fault') == 'retirement-readback':
                done('0'*64+'  -')
            done(('0'*64 if s.get('fault') == 'readback' and part == 'system_a' else s['hashes'][part])+'  -')
        if cmd == 'twrp format data':
            s['formats'] = s.get('formats', 0)+1
            s['fresh'] = True
            s['data_owner'] = None
            s['recovery_log'] += 'Format complete\n'
            done('Format complete')
        if cmd == 'test ! -e /metadata/vold/metadata_encryption/key':
            done(rc=1 if s.get('fault') == 'metadata-retained' else 0)
        if cmd.startswith('twrp restore '):
            assert cmd.endswith(' D')
            restored()
            if s.get('fault') == 'extraction':
                done('E: extraction failed', 1)
            done('Restore Complete')
        if cmd == 'umount /data':
            mounts.write_text('')
            done()
        if cmd.startswith(('umount /data', 'if mountpoint -q /metadata;',
                           'mount -t ext4 -o ro,noload ', 'test -r /metadata/ota/state',
                           'umount /metadata', 'test $(blockdev ', 'test $(df ',
                           'dev=$(stat -Lc ', 'dd if=/dev/block/by-name/super ',
                           'rm /tmp/a9-persist-', 'rm /data/local/tmp/a9-persist-',
                           'mountpoint -q /metadata || ', 'test "$(stat -Lc ',
                           'test -f /metadata/a9-los24-initialize/complete',
                           'test -d /data/user/0 ', 'test ! -e /data/media/0/TWRP/',
                           'mkdir -p /data/media/0/TWRP/')):
            done()
done('unexpected fake request: '+tool+' '+str(args), 2)

#!/usr/bin/env python3
"""Offline installer scenarios, strict external fake; no firmware or USB needed."""
from datetime import datetime, timedelta, timezone
from contextlib import redirect_stderr
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess as sp
import sys
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO/'scripts/los24'))
import persistent_plan as plan
import persistent_install as installer
import boot_guard as guard
import make_boot_evidence as renderer


def h(data):
    return hashlib.sha256(data).hexdigest()


FSTAB = ('/dev/block/by-name/metadata /metadata ext4 noatime wait,check,formattable\n'
         '/dev/block/by-name/userdata /data f2fs noatime,inlinecrypt '
         'wait,latemount,fileencryption=aes-256-xts:aes-256-cts:v2+inlinecrypt_optimized+wrappedkey_v0,'
         'metadata_encryption=aes-256-xts:wrappedkey_v0,keydirectory=/metadata/vold/metadata_encryption\n')
CRYPTO_FILES = (*plan.RECOVERY_CRYPTO, '/bin/hw/android.hardware.gatekeeper@1.0-service-qti',
                *('/lib64/'+name for name in plan.RECOVERY_LIBS))
CRYPTO_MANIFEST = ('<manifest version="1.0" type="device">'
                   '<hal><name>android.hardware.keymaster</name><transport>hwbinder</transport><version>4.1</version></hal>'
                   '<hal><name>android.hardware.gatekeeper</name><transport>hwbinder</transport><version>1.0</version></hal>'
                   '</manifest>')


def vendor_fixture():
    data = bytearray(8192)
    data[1080:1082] = b'\x53\xef'
    payload = ('\n'.join(CRYPTO_FILES)+'\nFSTAB_DEFAULT\n'+FSTAB+'END_FSTAB\nMANIFEST_CRYPTO\n'+
               CRYPTO_MANIFEST+'END_MANIFEST\nBOOT_RC\n'+guard.DISARM+'END_BOOT_RC').encode()
    data[3000:3000+len(payload)] = payload
    return data


class Installer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='a9-persistent-fake-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        home = self.root/'home'
        scripts = home/'scripts/los24'
        scripts.mkdir(parents=True)
        for name in ('install-a-persistent.sh', 'persistent_install.py', 'persistent_plan.py', 'aram_plan.py', 'aram_resize.py', 'boot_guard.py'):
            shutil.copy(REPO/'scripts/los24'/name, scripts/name)
        # The external fake models a kernel; it never executes firmware.
        fake_guard = scripts/'boot_guard.py'
        fake_guard.write_text(fake_guard.read_text().replace(guard.KERNEL_PIN, h(b'fake ARM64 kernel')))
        shutil.copy(REPO/'scripts/a9-env.sh', home/'scripts/a9-env.sh')
        shutil.copy(REPO/'scripts/twrp-checkpoint.sh', home/'scripts/twrp-checkpoint.sh')
        self.fake = REPO/'tests/los24/fake-persistent-phone.py'
        for tool in ('twrp.sh', 'twrp-restore.sh', 'a9-health.sh', 'a9-readback.sh', 'abl-check.sh'):
            (home/'scripts'/tool).symlink_to(self.fake)
        binary = self.root/'bin'
        binary.mkdir()
        for tool in ('adb', 'fastboot', 'lpdump', 'mount', 'sync', 'debugfs'):
            (binary/tool).symlink_to(self.fake)
        self.entry = scripts/'install-a-persistent.sh'
        self.bundle = self.root/'bundle'
        self.bundle.mkdir()
        records = {}
        for name in (*plan.A_IMAGES.values(), plan.INIT_NAME, 'system.img'):
            data = bytearray(8192)
            if name.startswith('boot'):
                data[:8] = b'ANDROID!'
                struct.pack_into('<I', data, 36, 4096)
                struct.pack_into('<I', data, 40, 2)
                pin = b'androidboot.slot_suffix=_a'
                data[64:64+len(pin)] = pin
                fields = [0]*13
                fields[0], fields[1], fields[4] = 1, 0o100750, 1
                ram = guard.pack_records([(n, fields, b'fake '+n.encode())
                    for n in ('init', 'init.android', 'a9-mainline-logger')])
                parts = [b'fake ARM64 kernel', gzip.compress(ram), b'', b'', b'']
                raw = bytearray(data[:4096])
                body = bytearray()
                for field, blob in zip((8,16,24,1632,1648), parts):
                    struct.pack_into('<I', raw, field, len(blob))
                    body += blob
                    body += bytes(-len(body)%4096)
                with mock.patch.object(renderer, 'KERNEL_PIN', h(parts[0])):
                    data = bytearray(renderer.boot_image(bytes(raw+body), b'fake logger')[0])
            else:
                data[1080:1082] = b'\x53\xef'
                data[2000:2000+len(name)] = name.encode()
                if name.startswith('vendor'):
                    data = vendor_fixture()
                    data[2000:2000+len(name)] = name.encode()
            (self.bundle/name).write_bytes(data)
            records[name] = dict(size=len(data), sha256=h(data))
        self.manifest = dict(profile='los24-a-persistent-offline', install_ready=True, pending=[],
                             storage=plan.PHYSICAL, images=records,
                             system=dict(path=str(self.bundle/'system.img'), **records['system.img']),
                             initializer=dict(protocol=plan.INIT_PROTOCOL))
        self.manifest_path = self.bundle/'MANIFEST.json'
        self.manifest_path.write_text(json.dumps(self.manifest))
        self.recovery_vendor = self.root/'stock-vendor.img'
        self.recovery_vendor.write_bytes(vendor_fixture())
        (self.bundle/'tuple-check').mkdir()
        (self.bundle/'tuple-check/RESULT.json').write_text(json.dumps(dict(
            images=records, system=self.manifest['system'], vintf=dict(status='PASS'), linkage=dict(status='PASS'))))
        self.backup = self.root/'backups/twrp/fresh-b'
        for d in ('twrp', 'reference', 'internal/Folder with spaces', 'internal/empty directory'):
            (self.backup/d).mkdir(parents=True)
        (self.backup/'internal/Folder with spaces/file with spaces.txt').write_text('personal fixture\n')
        r = self.backup/'reference'
        files = {'props.txt': 'ro.boot.slot_suffix=_b\n',
                 'plat_mac_permissions.xml': '<signer signature="aa"><seinfo value="platform"/></signer>',
                 'packages.txt': 'package:example versionCode:1\n', 'packages-user.txt': 'package:example\n',
                 'accounts.txt': '    Account {name=<redacted>, type=com.google}\n', 'home.txt': 'example/.Home\n', 'appdata-counts.txt': '1\n1\n',
                 'twrp-path.txt': '/data/media/0/TWRP/BACKUPS/FAKE/fresh-b\n'}
        for name, content in files.items():
            (r/name).write_text(content)
        for index in range(2):
            archive = self.backup/f'twrp/data.f2fs.win{index:03d}'
            archive.write_text('opaque archive fixture '+str(index))
            Path(str(archive)+'.sha2').write_text(plan.sha(archive)+'  '+archive.name+'\n')
        (self.backup/'twrp/recovery.log').write_text('[BACKUP COMPLETED IN 441 SECONDS]\n')
        self.remanifest()
        (r/'backup.txt').write_text('name: fresh-b\ntaken: '+datetime.now(timezone.utc).isoformat()+'\n')
        self.b = dict(images={part: dict(size=8192, sha256=h(part.encode())) for part in plan.B_PARTS},
                      props={'ro.build.display.id': 'B fixture', 'ro.build.version.sdk': '36',
                             'ro.build.version.security_patch': '2026-05-01'},
                      fresh_key_bootstrap='mainline-wrapped-no-casefold',
                      packages_uids_sha256=h(b'package:example uid:10001\n'),
                      files={p: dict(sha256=h(b'fixture DE CE'), owner='10001:10001',
                                     label='u:object_r:app_data_file:s0:c1,c2') for p in
                             ('/data/user/0/example/files/state', '/data/user_de/0/example/files/state')})
        for part in ('system_b', 'vendor_b', 'product_b', 'system_ext_b'):
            image = self.root/(part+'.img')
            data = (part.encode()*8192)[:8192]
            if part == 'vendor_b':
                data = bytearray(data)
                data[1080:1082] = b'\x53\xef'
                crypto = '\n'.join(plan.RECOVERY_CRYPTO).encode()
                data[3000:3000+len(crypto)] = crypto
            image.write_bytes(data)
            self.b['images'][part]['readback_image'] = dict(path=str(image), size=8192, sha256=h(data))
        self.bpath = self.root/'b-reference.json'
        self.bpath.write_text(json.dumps(self.b))
        self.statepath = self.root/'phone.json'
        self.statepath.write_text(json.dumps(dict(
            mode='device', slot='b', bootable={'a': True, 'b': True}, data_owner='b',
            vendor_crypto={'a': True, 'b': True}, vendor_fstab={'a': True, 'b': False},
            props=self.b['props'], hashes={'vendor_a': plan.sha(self.recovery_vendor),
                **{p: r['sha256'] for p, r in self.b['images'].items()}},
            internal=plan.inventory(self.backup/'internal'), files=self.b['files'], reference_commands={
                'pm list packages -U': 'package:example uid:10001',
                'pm list packages --show-versioncode': files['packages.txt'].strip(),
                'pm list packages -3': files['packages-user.txt'].strip(),
                'cmd package resolve-activity --brief -c android.intent.category.HOME -a android.intent.action.MAIN | tail -1': files['home.txt'].strip(),
                # Real dumpsys output is indented; run() strips it (regression 2026-11-01).
                'dumpsys account | grep -E "^ +Account \\{" | sed "s/name=[^,]*/name=<redacted>/"': files['accounts.txt'],
                'ls /data/data | wc -l; ls /data/user_de/0 | wc -l': files['appdata-counts.txt'].strip(),
            })))
        self.log = self.root/'calls.jsonl'
        self.journal = self.root/'owner-state.json'
        lp = 'Metadata slot count: 3\n'
        for name, at in (('system_a', 128), ('vendor_a', 160), ('system_b', 192), ('vendor_b', 224)):
            lp += (f'------------------------\nName: {name}\nGroup: qti\nAttributes: readonly\n'
                   f'Extents:\n  0 .. 31 linear super {at}\n')
        lp += ('------------------------\nName: qti\nMaximum size: 8388608 bytes\n'
               '------------------------\nPartition name: super\nFirst sector: 128\nSize: 8388608 bytes\n')
        (self.root/'lp.txt').write_text(lp)
        self.env = dict(os.environ, FAKE_PERSISTENT=str(self.root), A9_SERIAL='FAKE-PERSISTENT',
                        A9_HOME=str(home), ADB=str(binary/'adb'), FB=str(binary/'fastboot'),
                        PATH=str(binary)+':'+os.environ['PATH'], XDG_RUNTIME_DIR=str(self.root))
        self.env.pop('A9_USB_LOCK_OWNER', None)
        self.args = ['--bundle', str(self.bundle), '--backup', str(self.backup),
                     '--b-reference', str(self.bpath), '--state', str(self.journal),
                     '--recovery-vendor', str(self.recovery_vendor), '--recovery-route', 'via-a-fastbootd']

    def remanifest(self):
        lines = [plan.sha(p)+'  '+p.relative_to(self.backup).as_posix() for p in sorted(self.backup.rglob('*'))
                 if p.is_file() and p.relative_to(self.backup).as_posix() not in ('manifest.txt', 'reference/backup.txt')]
        (self.backup/'manifest.txt').write_text('\n'.join(lines)+'\n')

    def invoke(self, *args, good=True, code=None):
        # Several locked recovery entries each retain three real 5s polls.
        p = sp.run(['bash', str(self.entry), *self.args, *args], env=self.env,
                   stdout=sp.PIPE,
                   stderr=sp.STDOUT, text=True, timeout=90)
        self.assertEqual(p.returncode, (0 if good else 1) if code is None else code, p.stdout)
        return p.stdout

    def phone(self):
        return json.loads(self.statepath.read_text())

    def fault(self, name):
        s = self.phone()
        s['fault'] = name
        self.statepath.write_text(json.dumps(s))

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def assert_scope(self):
        s = self.phone()
        self.assertFalse(s.get('forbidden_b_boot'))
        self.assertFalse(s.get('forbidden_a_boot'))
        self.assertFalse(s.get('unsafe_a_windows'))
        self.assertFalse(s.get('uncommitted_handoff'))
        self.assertTrue(set(s.get('written', [])) <= {'system_a', 'vendor_a'})
        for tool, args in self.calls():
            if tool == 'fastboot' and args[0] == 'flash':
                self.assertIn(args[1], ('boot_a', 'dtbo_a'))
            if tool == 'fastboot' and args[0] == 'erase':
                self.assertEqual(args, ['erase', 'boot_a'])
            self.assertNotIn('-w', args)

    def test_1_host_only_backup_and_readiness(self):
        self.invoke()
        self.assertEqual(self.calls(), [])
        self.manifest['install_ready'] = False
        self.manifest_path.write_text(json.dumps(self.manifest))
        self.assertIn('PREPARATORY', self.invoke('--write', good=False))
        self.assertEqual(self.calls(), [])
        self.manifest['install_ready'] = True
        self.manifest_path.write_text(json.dumps(self.manifest))
        archive = self.backup/'twrp/data.f2fs.win000'
        original = archive.read_bytes()
        archive.write_bytes(b'corrupt')
        self.invoke('--write', good=False)
        archive.write_bytes(original)
        ref = self.backup/'reference/backup.txt'
        ref.write_text('name: fresh-b\ntaken: '+(datetime.now(timezone.utc)-timedelta(days=2)).isoformat()+'\n')
        self.invoke('--write', good=False)
        self.assertEqual(self.calls(), [])

    def test_2_install_and_explicit_return(self):
        self.invoke('--write')
        s = self.phone()
        self.assertEqual(json.loads(self.journal.read_text())['phase'], 'a-installed')
        self.assertEqual(s['boots'], ['a', 'a'])
        self.assertEqual(s['formats'], 1)
        self.assertFalse(s['bootable']['b'])
        self.assertEqual([(r['slot'], r['owner']) for r in s['recovery_entries'] if r['mode'] == 'recovery'],
                         [('a', 'b'), ('b', 'b'), ('a', 'b'), ('a', 'a')])
        self.assertFalse([r for r in s['recovery_entries'] if r['slot'] == 'b'][0]['decrypted'])
        self.assertTrue(any(rec['owner'] == 'a' for rec in s['checkpoint_enables']))
        self.invoke('--return')  # plan is phone-free even after data takeover
        before = len(self.calls())
        self.invoke('--return')
        self.assertEqual(before, len(self.calls()))
        output = self.invoke('--return', '--write')
        s = self.phone()
        self.assertEqual(json.loads(self.journal.read_text())['phase'], 'b-returned')
        self.assertEqual(s['data_owner'], 'b')
        self.assertEqual(s['formats'], 2)
        self.assertTrue(s['restored'] and s['storage_restored'])
        self.assertTrue(s['restore_persisted'] and s['netmgr_relabelled'])
        self.assertIn('Re-enter your Wi-Fi password', output)
        self.assertEqual(s['slot'], 'b')
        self.assertFalse(s['bootable']['a'])
        entries = [r for r in s['recovery_entries'] if r['mode'] == 'recovery']
        self.assertEqual([(r['slot'], r['owner']) for r in entries[-2:]], [('a', 'a'), ('a', 'b')])
        restores = [args for tool, args in self.calls() if tool == 'twrp-restore.sh']
        self.assertTrue(restores and all('--data-only' in args for args in restores))
        self.assertTrue(any(tool == 'adb' and args == ['shell', 'twrp restore /data/media/0/TWRP/a9-persistent-return D']
                            for tool, args in self.calls()))
        self.assert_scope()

    def test_3_readback_failure_before_reset(self):
        self.fault('readback')
        self.invoke('--write', good=False)
        self.assertEqual(self.phone().get('formats', 0), 0)
        self.assertEqual(self.phone()['data_owner'], 'b')
        self.assertEqual(self.phone()['mode'], 'bootloader')
        self.assertEqual(self.phone()['slot'], 'b')
        self.assertTrue(self.phone()['bootable']['b'])
        # A normal reboot uses B's original storage even though the failure
        # occurred during the A readbacks in a recovery session.
        sp.run([self.env['FB'], 'reboot'], env=self.env, check=True)
        self.assertEqual(self.phone()['mode'], 'device')
        self.assertEqual(self.phone()['slot'], 'b')
        self.invoke('--write', good=False)
        self.assert_scope()

    def test_4_after_reset_failures_and_no_format_retry(self):
        self.fault('metadata-retained')
        self.invoke('--write', good=False)
        self.assertEqual(self.phone()['formats'], 1)
        self.assertFalse(self.phone()['bootable']['b'])
        self.assertEqual(self.phone().get('boots', []), [])
        self.fault('restore-log')
        self.invoke('--return', '--write', good=False)
        self.assertEqual(self.phone()['mode'], 'recovery')
        self.assertEqual(self.phone()['formats'], 2)
        self.invoke('--return', '--write', good=False)
        self.assertEqual(self.phone()['formats'], 2)
        self.assert_scope()

    def test_5_inventory_mapper_snapshot_stops_and_storage_failure(self):
        for fault in ('missing-backup', 'mapper', 'snapshot'):
            with self.subTest(fault=fault):
                self.fault(fault)
                self.invoke('--write', good=False)
                self.assertEqual(self.phone().get('formats', 0), 0)
                self.assertEqual(self.phone()['slot'], 'b')
                # Each is a separate pre-reset fixture operation, never a device retry.
                if self.journal.exists():
                    self.journal.unlink()
                s = self.phone()
                s.update(mode='device', slot='b')
                self.statepath.write_text(json.dumps(s))
        self.fault('')
        self.invoke('--write')
        self.args[-1] = 'direct'
        self.fault('storage-push')
        self.invoke('--return', '--write', good=False)
        self.assertNotEqual(json.loads(self.journal.read_text())['phase'], 'b-returned')
        self.assertEqual(self.phone()['mode'], 'recovery')
        self.assertTrue(any(tool == 'adb' and args[0] == 'shell' and args[1].startswith('twrp restore ')
                            for tool, args in self.calls()))
        self.assert_scope()

    def test_6_power_loss_after_recovery_a_selection(self):
        self.invoke('--write')
        self.fault('interrupt-active-a')
        self.invoke('--return', '--write', code=137)
        s = self.phone()
        self.assertEqual(s['data_owner'], 'a')
        self.assertEqual(s['slot'], 'a')
        self.assertTrue(s['bootable']['a'])  # No later cleanup ran after SIGKILL.
        self.assertFalse(s['a_header_valid'])
        self.assertFalse(s.get('bcb', False))
        # Model the next ordinary reset at exactly that persistent boundary.
        result = sp.run([self.env['FB'], 'reboot'], env=self.env, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.phone()['mode'], 'bootloader')
        self.invoke('--return', '--write', good=False)
        self.assertEqual(self.phone()['formats'], 1)  # Retirement consumed, no reset yet.
        self.assert_scope()

    def test_7_return_failures_reconcile_isolation(self):
        self.invoke('--write')
        original_phone = self.statepath.read_text()
        original_journal = self.journal.read_text()
        for fault in ('staging', 'extraction', 'restore-log', 'retirement-erase', 'retirement-readback'):
            with self.subTest(fault=fault):
                # Separate fake histories from the same pre-return fixture.
                self.statepath.write_text(original_phone)
                self.journal.write_text(original_journal)
                self.fault(fault)
                self.invoke('--return', '--write', good=False)
                s = self.phone()
                self.assertEqual(s['mode'], 'bootloader' if fault == 'retirement-erase' else 'recovery')
                self.assertFalse(s['bootable']['a'])
                if fault.startswith('retirement-'):
                    self.assertEqual(s['formats'], 1)
                    self.assertFalse(s['bootable']['b'])
                else:
                    self.assertEqual(s['formats'], 2)
                    self.assertEqual(s['slot'], 'b')
                self.assertNotEqual(json.loads(self.journal.read_text())['phase'], 'b-returned')
                self.assert_scope()

    def test_8_direct_restore_log_lifetime_and_success(self):
        self.invoke('--write')
        self.args[-1] = 'direct'
        original_phone = self.statepath.read_text()
        original_journal = self.journal.read_text()
        self.fault('restore-log')
        self.invoke('--return', '--write', good=False)
        s = self.phone()
        evidence = self.journal.parent/(self.journal.stem+'-evidence')
        log = evidence/'restore-recovery-private.log'
        self.assertIn('Failed to set fscrypt policy', log.read_text())
        self.assertEqual(s['captured_restore_session'], s['restore_session'])
        self.assertEqual(s['mode'], 'recovery')
        self.assertFalse(s['bootable']['a'])
        self.assertNotEqual(json.loads(self.journal.read_text())['phase'], 'b-returned')
        # A later clean recovery really does replace /tmp; the saved extraction
        # evidence and consumed refusal must survive it.
        sp.run([self.env['ADB'], 'reboot', 'recovery'], env=self.env, check=True, capture_output=True)
        self.assertNotIn('Failed', self.phone()['recovery_log'])
        self.assertIn('Failed', log.read_text())
        self.invoke('--return', '--write', good=False)
        self.assert_scope()
        # Separate clean history proves the owner's explicit boot/internal copy.
        self.statepath.write_text(original_phone)
        self.journal.write_text(original_journal)
        self.invoke('--return', '--write')
        s = self.phone()
        self.assertEqual(s['captured_restore_session'], s['restore_session'])
        self.assertTrue(s['storage_restored'])
        self.assertTrue(s['restore_persisted'] and s['netmgr_relabelled'])
        self.assertFalse(s['bootable']['a'])
        self.assertEqual(json.loads(self.journal.read_text())['phase'], 'b-returned')
        self.assert_scope()

    def test_9_atomic_journal_crash_and_io_errors(self):
        owner = installer.Owner.__new__(installer.Owner)
        owner.out = self.journal
        owner.data = dict(phase='a-installed', backup='immutable', shared_reset=True)
        self.journal.write_text(json.dumps(owner.data))
        previous = self.journal.read_bytes()
        def partial(record, stream, **kwargs):
            stream.write('{"phase":')
            raise OSError('simulated disk full during serialization')

        with mock.patch.object(installer.json, 'dump', partial):
            with self.assertRaises(OSError): owner.save('b-reset-started')
        self.assertEqual(self.journal.read_bytes(), previous)
        self.assertEqual(list(self.root.glob('.owner-state.json-*')), [])
        self.assertEqual(owner.data['phase'], 'a-installed')
        for target in ('fsync', 'replace'):
            with self.subTest(target=target), mock.patch.object(installer.os, target, side_effect=OSError(target)):
                with self.assertRaises(OSError): owner.save('b-reset-started')
            self.assertEqual(self.journal.read_bytes(), previous)
        # Abrupt host process death halfway through save leaves the real old
        # record readable; it may leave an uncommitted private temporary file.
        program = '''import json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import persistent_install as p
owner=p.Owner.__new__(p.Owner)
owner.out=Path(sys.argv[2]); owner.data=json.loads(owner.out.read_text())
def crash(record, stream, **kwargs):
    stream.write('{"phase":'); stream.flush(); os.fsync(stream.fileno()); os._exit(77)
p.json.dump=crash
owner.save('b-reset-started')
'''
        result = sp.run([sys.executable, '-B', '-c', program, str(REPO/'scripts/los24'), str(self.journal)])
        self.assertEqual(result.returncode, 77)
        self.assertEqual(self.journal.read_bytes(), previous)
        events = []
        fsync, replace = os.fsync, os.replace
        def sync(fd):
            events.append('dir-sync' if __import__('stat').S_ISDIR(os.fstat(fd).st_mode) else 'file-sync')
            fsync(fd)
        def rename(src, dest):
            self.assertEqual(Path(src).parent, Path(dest).parent)
            self.assertEqual(json.loads(Path(src).read_text())['phase'], 'b-reset-started')
            events.append('replace')
            replace(src, dest)
        with mock.patch.object(installer.os, 'fsync', sync), mock.patch.object(installer.os, 'replace', rename):
            owner.save('b-reset-started')
        self.assertEqual(events, ['file-sync', 'replace', 'dir-sync'])
        self.assertEqual(json.loads(self.journal.read_text()), owner.data)
        self.assertEqual(owner.data['backup'], 'immutable')
        self.assertEqual(self.journal.stat().st_mode & 0o777, 0o600)
        # Failure after rename cannot promise rollback: retain a COMPLETE,
        # consumed record, raise, and issue no subsequent destructive request.
        def directory_failure(fd):
            if __import__('stat').S_ISDIR(os.fstat(fd).st_mode):
                raise OSError('directory fsync failed')
            fsync(fd)
        with mock.patch.object(installer.os, 'fsync', directory_failure):
            with self.assertRaises(OSError): owner.save('b-bootstrap-started')
        self.assertEqual(json.loads(self.journal.read_text())['phase'], 'b-bootstrap-started')
        self.assertEqual(owner.data['phase'], 'b-reset-started')
        self.assertEqual(self.calls(), [])

    def test_10_return_with_uncertain_old_storage_ownership(self):
        self.invoke('--write')
        s = self.phone()
        # A reset was durably requested but may not have executed. Start in
        # recovery with B keys still present and neither slot allowed to boot.
        s.update(mode='recovery', slot='b', data_owner='b', track_a_isolation=True,
                 bootable={'a': False, 'b': False})
        self.statepath.write_text(json.dumps(s))
        journal = json.loads(self.journal.read_text())
        journal['phase'] = 'a-reset-started'
        self.journal.write_text(json.dumps(journal))
        len_before = len(self.calls())
        self.invoke('--return', '--write')
        self.assertEqual(json.loads(self.journal.read_text())['phase'], 'b-returned')
        calls = self.calls()
        retirement = next(i for i, (tool, args) in enumerate(calls) if
                          tool == 'fastboot' and args == ['erase', 'boot_a'])
        # No A selection can precede retirement in THIS return history.
        self.assertFalse(any(tool == 'fastboot' and args == ['set_active', 'a']
                             for tool, args in calls[len_before:retirement]))
        self.assert_scope()

    def test_11_exact_benign_recovery_line_and_full_logs(self):
        benign = "E:String resource 'image' not found. Using default value."
        # Exercise backup validation and the actual format/restore log pulls.
        log = self.backup/'twrp/recovery.log'
        log.write_text(benign+'\n[BACKUP COMPLETED IN 441 SECONDS]\n')
        self.remanifest()
        self.fault('benign-image-log')
        self.invoke('--write')
        self.assertTrue(self.phone()['recovery_b_readback'])
        self.invoke('--return', '--write')
        self.assertTrue(self.phone()['mounted_b_readback'])
        evidence = self.journal.parent/(self.journal.stem+'-evidence')
        for name in ('format-recovery-private.log', 'restore-recovery-private.log'):
            self.assertIn(benign, (evidence/name).read_text())
        self.assertEqual(json.loads(self.journal.read_text())['phase'], 'b-returned')
        self.assert_scope()
        # The allowlist is whole-line and case-sensitive; real failures still
        # refuse even when the benign warning appears in the same full log.
        for line in (benign.replace("'image'", "'other'"), benign+' extra',
                     benign.replace('E:', 'E: '), benign.lower(),
                     'E: Failed to set fscrypt policy', 'Unable to mount /data',
                     'error extracting archive', 'corrupt archive',
                     "Failed to unmount '/data' (Device or resource busy)",
                     'Atomic Commit failed, rc = 1', 'Failed to Get_Password_Data extra'):
            with self.subTest(line=line), self.assertRaises(ValueError):
                plan.check_log(benign+'\n'+line+'\nRestore Complete\n')
        noise = ("I:addFile '/data/data/x/files/shaderfx-error.log' including root: 1\n"
                 "Failed to unmount '/vendor' (Device or resource busy)\n"
                 "Atomic Commit failed in DisableNonMainCrtcs\nAtomic Commit failed, rc = 0\n"
                 "Failed to read '/data/system_de/0/spblob/02f9734afeed2e44c.pwd'\n"
                 "Failed to Get_Password_Data\n")
        plan.check_log(benign+'\n'+noise+'Restore Complete\n')

    def test_12_return_checkpoint_and_netmgr_failures(self):
        self.invoke('--write')
        original_phone = self.statepath.read_text()
        original_journal = self.journal.read_text()
        for fault in ('checkpoint-remount', 'checkpoint-still-disabled', 'checkpoint-sync', 'netmgr-restorecon'):
            with self.subTest(fault=fault):
                self.statepath.write_text(original_phone)
                self.journal.write_text(original_journal)
                self.fault(fault)
                self.invoke('--return', '--write', good=False)
                s = self.phone()
                self.assertEqual(s['mode'], 'recovery')
                self.assertEqual(s['formats'], 2)
                self.assertFalse(s['bootable']['a'])
                self.assertNotEqual(json.loads(self.journal.read_text())['phase'], 'b-returned')
                if fault == 'netmgr-restorecon':
                    self.assertTrue(s['restore_persisted'])
                    self.assertFalse(s['netmgr_relabelled'])
                else:
                    # Commit failure retains the extraction session: no B
                    # reboot can discard these still-pending recovery writes.
                    self.assertTrue(s['pending_restore'])
                    self.assertEqual(s['session'], s['restore_session'])
                    self.assertEqual(s['boots'][-1], 'b')  # Fresh-key bootstrap only.
                    self.assertEqual(s['boots'].count('b'), 1)
                self.invoke('--return', '--write', good=False)
                self.assertEqual(self.phone()['formats'], 2)
                self.assert_scope()

    def test_13_fresh_a_checkpoint_failure_retains_recovery(self):
        self.fault('a-checkpoint')
        self.invoke('--write', good=False)
        s = self.phone()
        self.assertEqual(s['mode'], 'recovery')
        self.assertEqual(s['data_owner'], 'a')
        self.assertEqual(s['boots'], ['a'])
        self.assertEqual(s['formats'], 1)
        self.assertFalse(s['bootable']['b'])
        # The new vendor-release commit catches this before replacing vendor_a.
        self.assertEqual(json.loads(self.journal.read_text())['phase'], 'a-bootstrap-started')
        self.invoke('--write', good=False)
        self.assertEqual(self.phone()['formats'], 1)
        self.assert_scope()

    def test_14_missing_crypto_candidates_refuse_before_phone(self):
        # Manifest hashes alone cannot assert that a decrypt-capable vendor exists.
        for candidate in ('vendor_a', 'initializer', 'recovery_vendor'):
            name = {'vendor_a': plan.A_IMAGES['vendor_a'], 'initializer': plan.INIT_NAME}.get(candidate)
            image = self.bundle/name if name else self.recovery_vendor
            original = image.read_bytes()
            for missing in plan.RECOVERY_CRYPTO:
                with self.subTest(candidate=candidate, missing=missing):
                    image.write_bytes(original.replace(missing.encode(), b'_'*len(missing)))
                    if name:
                        self.manifest['images'][name]['sha256'] = plan.sha(image)
                        self.manifest_path.write_text(json.dumps(self.manifest))
                        (self.bundle/'tuple-check/RESULT.json').write_text(json.dumps(dict(
                            images=self.manifest['images'], system=self.manifest['system'],
                            vintf=dict(status='PASS'), linkage=dict(status='PASS'))))
                    self.assertIn('recovery decrypt vendor lacks', self.invoke(good=False))
                    self.assertIn('recovery decrypt vendor lacks', self.invoke('--write', good=False))
                    self.assertEqual(self.calls(), [])
            image.write_bytes(original)
            if name:
                self.manifest['images'][name]['sha256'] = plan.sha(image)
                self.manifest_path.write_text(json.dumps(self.manifest))
                (self.bundle/'tuple-check/RESULT.json').write_text(json.dumps(dict(
                    images=self.manifest['images'], system=self.manifest['system'],
                    vintf=dict(status='PASS'), linkage=dict(status='PASS'))))

    def test_15_live_qseecomd_refusal_before_inventory_or_restore(self):
        self.fault('qseecomd-stopped')
        self.assertIn('vendor.qseecomd is not running', self.invoke('--write', good=False))
        self.assertEqual(self.phone().get('formats', 0), 0)
        self.assertFalse(self.phone().get('written'))
        self.assertFalse(any(tool == 'adb' and args[0] == 'exec-out' and '/data/media/0' in args[1]
                             for tool, args in self.calls()))
        # Separate clean fake history, then refuse after B bootstrap and before
        # backup staging/extraction. Retirement still precedes its first A route.
        self.journal.unlink()
        s = self.phone()
        s.update(mode='device', slot='b', fault='')
        self.statepath.write_text(json.dumps(s))
        self.invoke('--write')
        self.fault('qseecomd-stopped')
        self.assertIn('vendor.qseecomd is not running', self.invoke('--return', '--write', good=False))
        self.assertFalse(self.phone().get('staged'))
        self.assertFalse(self.phone().get('restored'))
        self.assertEqual(self.phone()['formats'], 2)
        self.assertFalse(self.phone()['bootable']['a'])
        self.assert_scope()

    def test_16_real_ext4_crypto_inspection_and_legacy_route(self):
        # Exercise actual host debugfs (not the transport fixture), including
        # debugfs's successful exit status when a path is absent.
        tree = self.root/'real-vendor/bin/hw'
        tree.mkdir(parents=True)
        (tree.parent/'qseecomd').write_text('qsee fixture')
        (tree/'android.hardware.gatekeeper@1.0-service-qti').write_text('gatekeeper fixture')
        (tree.parents[1]/'lib64').mkdir()
        for name in plan.RECOVERY_LIBS:
            (tree.parents[1]/'lib64'/name).write_text('stock library fixture')
        (tree.parents[1]/'etc').mkdir()
        (tree.parents[1]/'etc/fstab.default').write_text(FSTAB)
        (tree.parents[1]/'etc/fstab.hlte556n').write_text(FSTAB)
        (tree.parents[1]/'etc/vintf').mkdir()
        (tree.parents[1]/'etc/vintf/manifest.xml').write_text(CRYPTO_MANIFEST)
        image = self.root/'real-vendor.img'
        def build():
            image.write_bytes(b'')
            image.touch()
            with image.open('r+b') as stream:
                stream.truncate(4*1024*1024)
            sp.run(['mke2fs', '-q', '-F', '-t', 'ext4', '-d', str(tree.parents[1]), str(image)],
                   check=True, capture_output=True)
        build()
        with self.assertRaisesRegex(ValueError, 'keymaster'):
            plan.recovery_vendor(image)
        (tree/'android.hardware.keymaster@4.1-service-qti').write_text('keymaster fixture')
        build()
        plan.recovery_vendor(image)
        (tree.parent/'qseecomd').unlink()
        build()
        with self.assertRaisesRegex(ValueError, 'qseecomd'):
            plan.recovery_vendor(image)
        (tree.parent/'qseecomd').write_text('qsee fixture')
        (tree.parents[1]/'etc/fstab.default').unlink()
        build()
        with self.assertRaisesRegex(ValueError, 'fstab.default'):
            plan.recovery_vendor(image)
        (tree.parents[1]/'etc/fstab.default').write_text(FSTAB+'# wrong copy\n')
        build()
        with self.assertRaisesRegex(ValueError, 'fstab copy differs'):
            plan.recovery_vendor(image, same_fstab=True)
        # Corrected route uses the measured stock A vendor; B cannot decrypt.
        self.args[-1] = 'via-a-fastbootd'
        self.invoke('--write')
        self.assertEqual(self.phone()['recovery_entries'][0]['slot'], 'a')
        self.assert_scope()

    def test_17_missing_fstab_refuses_before_phone_and_old_route_is_rejected(self):
        image = self.bundle/plan.INIT_NAME
        raw = image.read_bytes()
        image.write_bytes(raw.replace(b'FSTAB_DEFAULT', b'FSTAB_MISSING'))
        self.manifest['images'][plan.INIT_NAME]['sha256'] = plan.sha(image)
        self.manifest_path.write_text(json.dumps(self.manifest))
        self.assertIn('lacks fstab.default', self.invoke(good=False))
        self.assertEqual(self.calls(), [])
        self.args[-1] = 'via-b-fastbootd'
        self.invoke(good=False, code=2)
        self.assertEqual(self.calls(), [])

    def test_18_recovery_bootctl_preflight_before_writes(self):
        for fault in ('bootctl-missing', 'bootctl-hal', 'bootctl-slots', 'bootctl-select-b'):
            with self.subTest(fault=fault):
                # Separate fixture runs: this is not a consumed-operation retry.
                self.fault(fault)
                self.invoke('--write', good=False)
                s = self.phone()
                self.assertEqual((s['mode'], s['slot'], s['data_owner']), ('bootloader', 'b', 'b'))
                self.assertEqual(s.get('written', []), [])
                self.assertEqual(s.get('formats', 0), 0)
                self.assertFalse(any(tool == 'fastboot' and args[0] in ('flash', 'erase')
                                     for tool, args in self.calls()))
                self.assert_scope()
                self.journal.unlink()
                s.update(mode='device', slot='b')
                self.statepath.write_text(json.dumps(s))

    def test_19_recovery_failure_prefers_bootctl_with_active_readback(self):
        s = self.phone()
        s['bootctl_active_supported'] = True
        self.statepath.write_text(json.dumps(s))
        self.fault('readback')
        self.invoke('--write', good=False)
        s = self.phone()
        self.assertEqual((s['mode'], s['slot'], s['data_owner']), ('recovery', 'b', 'b'))
        self.assertEqual(s['recovery_slot'], 'a')  # Active B, still using A's vendor.
        self.assertEqual(s.get('formats', 0), 0)
        self.assertEqual(self.calls()[-1], ['adb', ['shell', 'bootctl get-active-boot-slot']])
        self.assert_scope()

    def test_20_cleanup_from_recovery_a_and_bootloader_fallback(self):
        original = self.statepath.read_text()
        # Call the actual failure handler at the measured early TWRP-A state,
        # before the install path itself has selected B. No image writes.
        for support, fault in ((True, ''), (False, ''), (True, 'bootctl-active-readback'),
                               (True, 'bootctl-select-b'), (False, 'fastboot-select-b')):
            with self.subTest(support=support, fault=fault):
                s = json.loads(original)
                s.update(mode='recovery', slot='a', recovery_slot='a',
                         bootctl_active_supported=support, fault=fault)
                self.statepath.write_text(json.dumps(s))
                (self.root/'data-mounts').write_text('')
                errors = io.StringIO()
                with mock.patch.dict(os.environ, self.env), \
                        mock.patch.object(installer, 'REPO', self.entry.parents[2]), \
                        redirect_stderr(errors):
                    owner = installer.Owner(mock.Mock(state=self.journal), {}, {}, {})
                    owner.started_on_b = True
                    owner.failure()
                s = self.phone()
                if fault == 'fastboot-select-b':
                    self.assertIn('Recovery/isolation unconfirmed', errors.getvalue())
                    self.assertEqual((s['mode'], s['slot']), ('bootloader', 'b'))
                    # Recovery's acknowledged setter already selected B;
                    # failed fastboot must still report cleanup unconfirmed.
                else:
                    self.assertEqual(errors.getvalue(), '')
                    self.assertEqual((s['mode'], s['slot']),
                                     ('recovery' if support and not fault else 'bootloader', 'b'))
                self.assertEqual(s.get('formats', 0), 0)
                self.assertEqual(s.get('boots', []), [])
                self.assert_scope()

    def test_21_wrong_start_must_not_enable_b(self):
        s = self.phone()
        s.update(slot='a', data_owner='a', bootable={'a': True, 'b': False})
        self.statepath.write_text(json.dumps(s))
        self.invoke('--write', good=False)
        s = self.phone()
        self.assertEqual((s['mode'], s['slot'], s['data_owner']), ('device', 'a', 'a'))
        self.assertFalse(s['bootable']['b'])
        self.assertFalse(any(tool == 'fastboot' for tool, args in self.calls()))


    def test_22_stale_extra_lp_slot_is_ignored_but_ab_mismatch_refuses(self):
        # Measured 2026-11-01: metadata slot 2 held an old layout without system_a.
        lp = (self.root/'lp.txt').read_text()
        stale = lp.split('------------------------\nName: system_a')[0] + \
            '------------------------\nName: system_a'.join(lp.split('------------------------\nName: system_a')[1:]).split('\n', 4)[4]
        (self.root/'lp-slot1.txt').write_text(stale)
        self.assertIn('LP metadata slots 0/1 differ', self.invoke('--write', good=False))
        s = self.phone()
        self.assertEqual(s.get('written', []), [])
        self.assertEqual(s.get('formats', 0), 0)
        (self.root/'lp-slot1.txt').unlink()
        self.journal.unlink()
        s.update(mode='device', slot='b')
        self.statepath.write_text(json.dumps(s))
        (self.root/'lp-slot2.txt').write_text(stale)
        self.invoke('--write')
        self.assertEqual(json.loads(self.journal.read_text())['phase'], 'a-installed')

    def test_23_old_twrp_without_los24_vendor_support_refuses_before_writes(self):
        self.fault('old-twrp')
        self.assertIn('LOS 24 vendor support', self.invoke('--write', good=False))
        s = self.phone()
        self.assertEqual(s.get('written', []), [])
        self.assertEqual(s.get('formats', 0), 0)
        self.assertEqual(s['data_owner'], 'b')
        self.assertFalse(any(tool == 'fastboot' and args[0] in ('flash', 'erase')
                             for tool, args in self.calls()))

    def test_25_boot_deadline_refuses_before_phone(self):
        boot = self.bundle/plan.A_IMAGES['boot_a']
        original = boot.read_bytes()
        vendor = self.bundle/plan.INIT_NAME
        vendor_original = vendor.read_bytes()
        def repin(path):
            self.manifest['images'][path.name] = dict(size=path.stat().st_size, sha256=plan.sha(path))
            self.manifest_path.write_text(json.dumps(self.manifest))
            result = self.bundle/'tuple-check/RESULT.json'
            result.write_text(json.dumps(dict(images=self.manifest['images'], system=self.manifest['system'],
                vintf=dict(status='PASS'), linkage=dict(status='PASS'))))
        mutations = [
            ('disabled', lambda b: b.replace(b'a9_deadline=600', b'a9_deadline=000', 1)),
            ('marker', lambda b: b.replace(guard.CMDLINE_MARKER.encode(), b'androidboot.a9_deadline=bad', 1)),
            ('kernel', lambda b: b[:4096]+b'Fake ARM64 kernel'+b[4096+len(b'fake ARM64 kernel'):]),
        ]
        for name, change in mutations:
            with self.subTest(name=name):
                boot.write_bytes(change(original))
                repin(boot)
                self.assertIn('LOS24 boot deadline', self.invoke('--write', good=False))
                self.assertEqual(self.calls(), [])
        boot.write_bytes(original)
        repin(boot)
        vendor.write_bytes(vendor_original.replace(guard.DISARM.encode(), b' ' * len(guard.DISARM)))
        repin(vendor)
        self.assertIn('completion trigger missing', self.invoke('--write', good=False))
        self.assertEqual(self.calls(), [])

    def test_24_install_with_twrp_a_locked_on_los24_vendor(self):
        # Measured 2026-11-02 (TWRP 41370809646): TWRP-A with a LOS 24 vendor
        # starts but keeps Data locked. The vendor swap must not need decrypt.
        s = self.phone()
        s['twrp_los24_decrypt'] = False
        self.statepath.write_text(json.dumps(s))
        self.invoke('--write')
        s = self.phone()
        self.assertEqual(json.loads(self.journal.read_text())['phase'], 'a-installed')
        self.assertEqual(s['boots'], ['a', 'a'])
        self.assertEqual(s['formats'], 1)
        self.assertEqual(s['hashes']['vendor_a'], plan.sha(self.bundle/plan.A_IMAGES['vendor_a']))
        self.assertFalse([r for r in s['recovery_entries'] if r['slot'] == 'a'][-1]['decrypted'])

if __name__ == '__main__':
    unittest.main(verbosity=2)

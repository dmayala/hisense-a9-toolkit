#!/usr/bin/env python3
"""Five focused offline groups, external fake adb and real readback helper."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO/'scripts/los24'))
import persistent_plan as plan
import persistent_install as installer


class CaptureTests(unittest.TestCase):
    def setUp(self):
        private = Path('/home/user/A9/local')
        private.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix='test-b-reference-', dir=private)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root/'reference.json'
        self.images = {}
        for part in plan.B_PARTS:
            path = self.root/(part+'.img')
            path.write_bytes((part+' fixture').encode()*64)
            self.images[part] = path
        self.phone = dict(mode='device', root=True,
                          blocks={k: str(v) for k, v in self.images.items()},
                          props={'ro.boot.slot_suffix': '_b', 'sys.boot_completed': '1',
                                 'ro.twrp.version': 'fake', 'ro.build.display.id': 'PRIVATE_FIXTURE_ID',
                                 'ro.build.version.sdk': '36', 'ro.build.version.security_patch': '2026-06-01',
                                 'external_storage.casefold.enabled': 'false',
                                 'ro.crypto.state': 'encrypted', 'ro.crypto.type': 'file'},
                          bootstrap=(REPO/'scripts/mainline/reboot/vendor/bin/a9ml-wrapped-start.sh').read_text(),
                          fstab='/dev/block/by-name/userdata /data f2fs inlinecrypt '+
                                'fileencryption=aes-256-xts:aes-256-cts:v2+inlinecrypt_optimized+wrappedkey_v0,'+
                                'metadata_encryption=aes-256-xts:wrappedkey_v0,keydirectory=/metadata/vold/metadata_encryption',
                          files={p: dict(sha256=hashlib.sha256(p.encode()).hexdigest(), owner='10017:10017',
                                         label='u:object_r:app_data_file:s0:c17,c257,c512,c768')
                                 for p in ('/data/user/0/fake.app/shared_prefs/ce.xml',
                                           '/data/user_de/0/fake.app/shared_prefs/de.xml')})
        fake = self.root/'adb'
        fake.symlink_to(REPO/'tests/los24/fake-b-reference-phone.py')
        self.env = dict(os.environ, FAKE_B_REFERENCE=str(self.root), ADB=str(fake), FB=str(fake),
                        A9_SERIAL='', A9_USB_LOCKED='', A9_USB_LOCK_OWNER='',
                        XDG_RUNTIME_DIR=str(self.root), PYTHONDONTWRITEBYTECODE='1')

    def call(self, stage, expected=0, extra=(), out=None):
        (self.root/'phone.json').write_text(json.dumps(self.phone))
        args = [str(REPO/'scripts/los24/capture-b-reference.sh'), '--stage', stage,
                '--out', str(out or self.out)]
        if stage == 'android':
            for part in ('system_b', 'vendor_b', 'product_b', 'system_ext_b'):
                args += ['--image', part+'='+str(self.images[part])]
        result = sp.run(args+list(extra), env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, expected, result.stdout+result.stderr)
        self.assertNotIn('PRIVATE_FIXTURE_ID', result.stdout+result.stderr)
        self.assertNotIn('c17,c257', result.stdout+result.stderr)
        return result

    def test_1_complete_root_and_su(self):
        self.phone['root'] = False
        self.call('android')
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o600)
        self.phone.update(mode='recovery', root=True)
        self.call('recovery')
        result = plan.b_reference(self.out)
        self.assertEqual(set(result['props']), {'ro.build.display.id', 'ro.build.version.sdk',
                                               'ro.build.version.security_patch'})
        expected = 'package:fake.a uid:10010\npackage:fake.z uid:10017\n'
        self.assertEqual(result['packages_uids_sha256'], hashlib.sha256(expected.encode()).hexdigest())
        self.assertEqual(result['capture']['stage'], 'complete')
        for part, rec in result['images'].items():
            self.assertEqual(rec['sha256'], plan.sha(self.images[part]))
            self.assertEqual(rec['size'], self.images[part].stat().st_size)
        before = self.out.read_bytes()
        self.call('recovery', 1)
        self.assertEqual(before, self.out.read_bytes())
        calls = [json.loads(line) for line in (self.root/'calls.jsonl').read_text().splitlines()]
        self.assertTrue(all(c[0] in ('start-server', 'get-state', 'shell', 'pull') for c in calls))

    def test_2_wrong_slot_and_locked_bootstrap_refuse(self):
        self.phone['props']['ro.boot.slot_suffix'] = '_a'
        self.call('android', 1)
        self.phone['props']['ro.boot.slot_suffix'] = '_b'
        self.phone['unlocked'] = False
        self.call('android', 1)
        self.phone['unlocked'] = True
        self.phone['bootstrap'] = 'no fresh initialization'
        self.call('android', 1)
        self.assertFalse(self.out.exists())

    def test_3_local_mismatch_and_changed_ce_refuse(self):
        self.call('android')
        self.phone['mode'] = 'recovery'
        # Full partition size matters; a prefix-only local image cannot pass.
        remote = self.root/'vendor-full.img'
        remote.write_bytes(self.images['vendor_b'].read_bytes()+b'old allocation tail')
        self.phone['blocks']['vendor_b'] = str(remote)
        self.call('recovery', 1)
        self.out.unlink()
        self.phone['mode'] = 'device'
        self.call('android', extra=['--image', 'vendor_b='+str(remote)])
        self.phone['mode'] = 'recovery'
        self.call('recovery')
        self.assertEqual(plan.b_reference(self.out)['images']['vendor_b']['readback_image']['path'], str(remote))
        self.out.unlink()
        self.phone['mode'] = 'device'
        self.call('android')
        self.phone['mode'] = 'recovery'
        self.phone['files'][next(iter(self.phone['files']))]['sha256'] = '0'*64
        self.call('recovery', 1)
        self.assertEqual(json.loads(self.out.read_text())['capture']['stage'], 'android')
        # A pinned local file altered after Android refuses before USB.
        (self.root/'calls.jsonl').unlink()
        self.images['vendor_b'].write_bytes(b'changed')
        self.call('recovery', 1)
        self.assertFalse((self.root/'calls.jsonl').exists())

    def test_4_private_paths_and_sidecars_before_usb(self):
        self.call('android', 1, out=Path('/tmp/never-b-reference.json'))
        self.assertFalse((self.root/'calls.jsonl').exists())
        Path(str(self.images['vendor_b'])+'.sha256').write_text('0'*64+'  vendor.img\n')
        self.call('android', 1)
        self.assertFalse((self.root/'calls.jsonl').exists())
        Path(str(self.images['vendor_b'])+'.sha256').unlink()
        self.out.symlink_to(self.root/'nonexistent')
        self.call('android', 1)
        self.assertFalse((self.root/'calls.jsonl').exists())

    def test_5_recovery_ext4_allowance_and_data_refusal(self):
        local = self.images['system_b']
        with local.open('wb') as f:
            f.truncate(8*1024*1024)
        sp.run(['mke2fs', '-q', '-t', 'ext4', '-b', '4096', '-F', str(local)], check=True,
               stdout=sp.PIPE, stderr=sp.PIPE)
        remote = self.root/'mounted-system.img'
        shutil.copyfile(local, remote)
        with remote.open('r+b') as f:
            f.seek(1076)  # ext4 mount count in superblock/block zero
            f.write(b'\x01\x00')
        self.phone['blocks']['system_b'] = str(remote)
        self.call('android')
        self.phone['mode'] = 'recovery'
        self.call('recovery')
        data = plan.b_reference(self.out)
        self.assertNotEqual(data['images']['system_b']['sha256'],
                            data['images']['system_b']['readback_image']['sha256'])
        # Model another B mount AFTER recovery capture. The installer must use
        # the real ext4 helper against the pinned local image, not the saved
        # full-partition digest, when it returns to recovery.
        with remote.open('r+b') as f:
            f.seek(1076)
            f.write(b'\x02\x00')
        self.assertNotEqual(plan.sha(remote), data['images']['system_b']['sha256'])
        with mock.patch.dict(os.environ, self.env):
            owner = installer.Owner(SimpleNamespace(state=self.root/'install-state.json'), {}, {}, data)
            owner.verify_b()
            for part in ('boot_b', 'dtbo_b'):
                original = self.images[part].read_bytes()
                self.images[part].write_bytes(b'X'+original[1:])
                with self.subTest(part=part), self.assertRaisesRegex(ValueError, 'B image differs: '+part):
                    owner.verify_b()
                self.images[part].write_bytes(original)
        self.assertFalse((self.root/'remote-chunk').exists())
        calls = [json.loads(line) for line in (self.root/'calls.jsonl').read_text().splitlines()]
        for part in ('system_b', 'vendor_b', 'product_b', 'system_ext_b'):
            self.assertIn(['shell', 'blockdev --getsize64 /dev/block/mapper/'+part], calls)
        for call in calls:
            self.assertNotIn(call[0], ('reboot', 'push'))
            if call[0] == 'shell':
                self.assertNotIn('of=/data', call[1])
                if 'of=' in call[1]:
                    self.assertIn('of=/tmp/a9-readback.', call[1])
        self.out.unlink()
        self.phone['mode'] = 'device'
        self.call('android')
        with remote.open('r+b') as f:
            f.seek(7*1024*1024)
            f.write(b'BAD DATA')
        with mock.patch.dict(os.environ, self.env):
            with self.assertRaises(RuntimeError):
                owner.verify_b()
        self.phone['mode'] = 'recovery'
        self.call('recovery', 1)
        self.assertEqual(json.loads(self.out.read_text())['capture']['stage'], 'android')
        self.assertFalse((self.root/'remote-chunk').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)

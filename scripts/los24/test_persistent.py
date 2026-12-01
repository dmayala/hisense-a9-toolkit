#!/usr/bin/env python3
"""Focused offline renderer smoke; uses only the pinned donor and fixtures."""
import subprocess
import tempfile
import unittest
from pathlib import Path
import make_persistent as p


class Persistent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = p.common.SOURCE/'vendor.img'
        cls.meta = p.common.load('test_persistent_meta', p.common.REPO/'scripts/mainline/android/refresh-integrated-vendor.py')
        cls.files = set(cls.meta.vendor_files(cls.base))
        cls.changes, cls.removals = p.render(cls.base, cls.files, p.PHYSICAL)

    def test_storage_mapping_and_stock_crypto(self):
        original = p.common.read(self.base, 'etc/fstab.hlte556n').decode()
        for kind, args in [('physical', (None, None)), ('external', ('/dev/block/mmcblk1p2', '/dev/block/mmcblk1p3'))]:
            targets = p.storage_paths(kind, *args)
            text = p.persistent_fstab(original, targets)
            rows = {l.split()[1]: l.split() for l in text.splitlines() if l and not l.startswith('#')}
            self.assertEqual(rows['/data'][0], targets[0])
            self.assertEqual(rows['/metadata'][0], targets[1])
            self.assertEqual(rows['/data'][2], 'f2fs')
            self.assertIn('inlinecrypt', rows['/data'][3])
            self.assertIn('wrappedkey_v0', rows['/data'][4])
            self.assertIn('checkpoint=fs', rows['/data'][4])
            self.assertNotIn('fscompress', text)
        for args in [('physical', '/dev/block/mmcblk1p2', None), ('external', None, None),
                     ('external', '/dev/block/by-name/userdata', '/dev/block/mmcblk1p3'),
                     ('external', '/dev/block/mmcblk1p2', '/dev/block/mmcblk1p2')]:
            with self.assertRaises(ValueError): p.storage_paths(*args)

    def test_hardware_security_retained_and_client_not_bound(self):
        removed = self.removals
        for path in self.files:
            if Path(path).name in p.common.REMOVE_RC - {'init.a9-boot-client.rc'}:
                self.assertNotIn(path, removed)
        for path in ['bin/qseecomd', 'bin/hw/android.hardware.keymaster@4.1-service-qti',
                     'bin/hw/android.hardware.gatekeeper@1.0-service-qti',
                     'bin/hw/android.hardware.biometrics.fingerprint@2.1-service',
                     'bin/hw/android.hardware.boot@1.1-service', 'lib/modules/a9-sunwave.ko']:
            self.assertIn(path, self.files)
            self.assertNotIn(path, removed)
        self.assertIn('etc/init/init.a9-boot-client.rc', removed)
        self.assertFalse(any('nonsecure' in x for x in self.changes))
        self.assertIn(b'target-level="7"', self.changes['etc/vintf/manifest.xml'])
        self.assertNotIn(b'ro.a9ml.aram=', self.changes['build.prop'])
        hw = self.changes['etc/init/hw/init.hlte556n.rc']
        self.assertNotIn(b'mount tmpfs tmpfs /data', hw)
        self.assertNotIn(b'mount tmpfs tmpfs /metadata', hw)
        self.assertIn(b'exec_start a9ml_wrapped_mount', hw)
        self.assertIn(b'exec_start early_system_aconfigd_platform_init', hw)
        self.assertEqual(self.changes['etc/fstab.default'], self.changes['etc/fstab.hlte556n'])
        extra = p.initializer_changes(self.changes)
        self.assertNotIn('etc/fstab.default', extra)  # initializer inherits the identical copy
        for name in p.RECOVERY_LIBS:
            self.assertEqual(self.changes['lib64/'+name],
                             p.common.read(self.base, 'lib64/a9-wrapped-stock/'+name))

    def test_mount_only_no_init_or_ram_and_external_remap(self):
        text = self.changes['bin/a9ml-wrapped-start.sh'].decode()
        self.assertNotIn('encryptFstab', text)
        self.assertNotIn('mount -t tmpfs', text)
        self.assertIn('cryptfs mountFstab', text)
        self.assertLess(text.index('"$status" = 0'), text.index('setprop vendor.a9.data.ready 1'))
        before = p.common.read(self.base, 'bin/a9ml-wrapped-start.sh').decode()
        self.assertEqual(before[before.index('persist)'):before.index('\ndata)')],
                         text[text.index('persist)'):text.index('\ndata)')])
        targets = ('/dev/block/mmcblk1p2', '/dev/block/mmcblk1p3')
        external = p.persistent_mount(before, targets)
        for old in p.PHYSICAL: self.assertNotIn(old, external)
        for target in targets: self.assertIn(target, external)
        subprocess.run(['bash', '-n'], input=external, text=True, check=True)

    def test_mount_failure_never_sets_ready(self):
        text = self.changes['bin/a9ml-wrapped-start.sh'].decode()
        data = text[text.index('\ndata)')+len('\ndata)'):text.index('\n*) exit')]
        data = data[:data.rindex('    ;;')]
        # Execute the actual emitted branch with every external effect replaced
        # by functions. Fixture contains no real block device or mount call.
        data = data.replace('[ -d /metadata/vold/metadata_encryption/key ]', '[ "$KEYS" = yes ]')
        data = data.replace('/system/bin/timeout', 'mount_request')
        with tempfile.TemporaryDirectory(prefix='r32-mount-') as td:
            log = Path(td)/'calls'
            prefix = '''setprop() { echo "$*" >> "$CALLS"; }
trace() { :; }; log() { :; }; getprop() { echo false; }; fbe_failure_trace() { :; }
firmware_ready() { :; }
grep() { return "$META_RC"; }
awk() { return 1; }
mount_request() { echo mount_request >> "$CALLS"; return 1; }
'''
            import os
            for keys, meta in [('no', '0'), ('yes', '1'), ('yes', '0')]:
                log.write_text('')
                r = subprocess.run(['bash', '-c', prefix+data], env=dict(os.environ, CALLS=str(log), KEYS=keys, META_RC=meta))
                self.assertNotEqual(r.returncode, 0)
                self.assertNotIn('vendor.a9.data.ready 1', log.read_text())
                self.assertEqual('mount_request' in log.read_text(), keys=='yes' and meta=='0')

    def test_a17_wifi_camera_audio_fixes_and_shell_syntax(self):
        controller = self.changes['etc/a9-wifi/session/tools/coordinator-target.sh']
        self.assertIn(b'descriptors_once()', controller)
        self.assertIn(b'regulatory readback exceeded deadline', controller)
        self.assertIn(b'vendor.a9.data.ready', controller)
        self.assertNotIn(b'ro.a9ml.aram', controller)
        self.assertNotIn(b'LD_LIBRARY_PATH', self.changes['etc/init/init.a9ml-wifi-android.rc'])
        self.assertIn(b'exec > /dev/kmsg', self.changes['bin/a9-camera-load'])
        self.assertIn(b'seclabel u:r:a9ml_audio:s0', self.changes['etc/init/init.a9-audio-output.rc'])
        for name, data in self.changes.items():
            if data.startswith(b'#!/system/bin/sh'):
                subprocess.run(['bash', '-n'], input=data, check=True)


if __name__ == '__main__': unittest.main()

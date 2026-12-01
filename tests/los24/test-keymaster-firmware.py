#!/usr/bin/env python3
"""Offline R46 changed-path smoke; no USB, mounts, TA execution or key access.

Set A9_TEST_ANDROID_{SHELL,AWK,LINKER,LIBS} and A9_TEST_QEMU to existing
img35 binaries/libraries and QEMU. External awk uses the exact Android awk executable.
"""
import os
from pathlib import Path
import shlex
import subprocess as sp
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO/'scripts/los24'))
import make_persistent as p
import boot_guard as guard


class Firmware(unittest.TestCase):
    def test_shared_render_and_r43_derivative(self):
        base = p.OUT/'r43-img35-metadata-policy'
        paths = ['bin/a9ml-wrapped-start.sh', 'etc/selinux/vendor_sepolicy.cil',
                 'etc/init/hw/init.hlte556n.rc', 'etc/selinux/vendor_file_contexts']
        for image in ['vendor-los24-a-persistent.img', 'vendor-los24-a-initialize.img']:
            before = [p.common.read(base/image, n) for n in paths]
            after = p.firmware_changes(*before)
            self.assertEqual(before[2], after[2])
            self.assertIn(guard.DISARM.encode(), after[2])
            self.assertIn(b'/vendor/firmware_mnt(/.*)?', after[3])
            self.assertEqual(after[0].count(b'firmware_ready ||'), 1)
            self.assertNotIn(b'lshal list', after[0])
            if 'initialize' in image:
                self.assertIn(b'lshal debug android.hardware.keymaster@4.1::IKeymasterDevice/default', after[0])
            # Physical persist and the exclusive durable claim remain intact.
            def persist(s): return s[s.index(b'persist)'):s.index(b'\ndata)')]
            self.assertEqual(persist(before[0]), persist(after[0]))
            with self.assertRaises(ValueError): p.firmware_changes(*after)
        self.assertIn(b'firmware_ready ||', (p.HERE/'initialize-data.sh.inc').read_bytes())
        files = p.firmware_payload()
        prefix = 'firmware_mnt/image/keymaster64.'
        self.assertEqual(files[prefix+'mdt'], files[prefix+'b00']+files[prefix+'b01'])
        self.assertEqual(len(files), 9)
        self.assertEqual(sum(len(v) for v in files.values()), 232529)

    def test_actual_android_firmware_readiness(self):
        qemu = os.environ['A9_TEST_QEMU']
        linker, shell, android_awk, libs = [os.environ['A9_TEST_ANDROID_'+k]
                                       for k in ('LINKER', 'SHELL', 'AWK', 'LIBS')]
        loader = [qemu, '-E', 'LD_LIBRARY_PATH='+libs, linker]
        with tempfile.TemporaryDirectory(prefix='r46-firmware-smoke-') as td:
            root = Path(td)
            awk = root/'awk'
            awk.write_text('#!/bin/sh\nexec '+shlex.join(loader+[android_awk])+' "$@"\n')
            awk.chmod(0o755)
            mdt = root/'keymaster64.mdt'
            mounts = root/'mountinfo'
            body = (p.HERE/'firmware-ready.sh.inc').read_text()
            body = body.replace('/proc/self/mountinfo', str(mounts))
            body = body.replace('/vendor/firmware_mnt/image/keymaster64.mdt', str(mdt))
            fixture = ('getprop() { printf "%s\\n" "${SLOT:-_a}"; }\n'+body+'\nfirmware_ready\n')
            good = '10 1 8:1 / /vendor ro,nosuid,nodev - ext4 /dev/block/dm-1 ro\n'
            for kind in ('good', 'vfs-rw', 'super-rw', 'wrong-slot', 'missing-mdt'):
                text = good.replace(' ro,nosuid', ' rw,nosuid') if kind == 'vfs-rw' else good
                if kind == 'super-rw': text = text.replace('dm-1 ro', 'dm-1 rw')
                mounts.write_text(text)
                if mdt.exists(): mdt.unlink()
                if kind != 'missing-mdt': mdt.write_text('fixture, not firmware')
                env = dict(os.environ, PATH=str(root)+':'+os.environ['PATH'],
                           SLOT='_b' if kind == 'wrong-slot' else '_a')
                result = sp.run(loader+[shell, '-c', fixture], env=env, capture_output=True, timeout=10)
                self.assertEqual(result.returncode == 0, kind == 'good', (kind, result.stderr))


if __name__ == '__main__': unittest.main()

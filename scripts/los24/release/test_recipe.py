#!/usr/bin/env python3
"""Five focused host checks; final image policy/boot qualification is separate."""
import gzip
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

import plain_boot
import recipe
import render_vendor
import debug_policy
import project_license


class ReleaseChecks(unittest.TestCase):
    def test_primary_commandline(self):
        raw = bytearray(4096)
        raw[:8] = b'ANDROID!'
        struct.pack_into('<I', raw, 40, 2)
        text = b'a9_deadline=600 qcom_pon.beacon=1 androidboot.slot_suffix=_a enforcing=0 watchdog_thresh=30'
        raw[64:64+len(text)] = text
        extra = b'androidboot.slot_suffix=_b a9ml.hold=600'
        raw[608:608+len(extra)] = extra
        actual = recipe.boot_commandline(bytes(raw))
        tokens = (actual[64:576].split(b'\0')[0]+b' '+actual[608:1632].split(b'\0')[0]).split()
        self.assertIn(b'a9_deadline=0', tokens)
        self.assertIn(b'qcom_pon.beacon=0', tokens)
        self.assertIn(b'enforcing=1', actual[64:576].split())
        self.assertIn(b'watchdog_thresh=30', tokens)
        self.assertFalse(any(b'slot_suffix=' in t or b'hold=' in t for t in tokens))
        self.assertEqual(actual[:64], raw[:64])
        self.assertEqual(actual[1632:], raw[1632:])
        with self.assertRaises(ValueError):
            recipe.boot_commandline(b'bad')

    def test_vendor_security_preserves_crypto_version(self):
        source = ('ro.debuggable=1\nro.secure=0\nro.adb.secure=0\n'
                  'ro.vendor.build.fingerprint=A9/device/board:16/ID/1:userdebug/test-keys\n'
                  'ro.vendor.build.version.sdk=36\nro.vendor.build.security_patch=2022-04-05\n'
                  'ro.crypto.dm_default_key.options_format.version=2\npersist.sys.usb.config=adb\n')
        result = recipe.vendor_properties(source)
        self.assertIn('ro.adb.secure=1\n', result)
        self.assertIn('ro.secure=1\n', result)
        self.assertIn(':user/test-keys\n', result)
        for line in source.splitlines():
            if line.startswith(('ro.crypto.', 'ro.vendor.build.version.', 'ro.vendor.build.security_patch=')):
                self.assertIn(line+'\n', result)
        self.assertNotIn('persist.sys.usb.config=', result)
        self.assertEqual(recipe.vendor_properties(result), result)

    def test_hardware_crypto_services_survive(self):
        path = Path('/home/user/A9-build/los24-rc1/byakuya/assembly-fb2cb8c78ef9/attempts/attempt-heoctw8c/final-tree/etc/init/hw/init.hlte556n.rc')
        source = path.read_text()
        result = recipe.hardware_init(source)
        self.assertNotIn('/adb_keys', result)
        self.assertNotIn('start adbd\n', result)
        self.assertNotIn('/sys/module/a9_boot_deadline/', result)
        for command in ('start vendor.qseecomd', 'start vendor.keymaster-4-1',
                        'exec_start a9ml_metadata_mount', 'exec_start a9ml_wrapped_mount'):
            self.assertIn(command, result)
        changed, removed = render_vendor.changes(path.parents[3])
        self.assertEqual(changed['etc/init/hw/init.hlte556n.rc'],
                         project_license.mark('etc/init/hw/init.hlte556n.rc', debug_policy.quiet_init(result).encode()))
        self.assertNotIn('setprop vendor.a9.trace.', changed['etc/init/hw/init.hlte556n.rc'].decode())
        self.assertNotIn(b'setprop sys.usb.config adb', changed['bin/a9ml-usb.sh'])
        self.assertNotIn(b'restart adbd', changed['etc/init/init.a9ml-debug.rc'])
        self.assertIn('etc/adb_keys', removed)
        self.assertIn('bin/a9ml-adbd', removed)

    def test_real_r131_plain_boot(self):
        source = Path('/share/build/los24-r131/boot-r131.img').read_bytes()
        self.assertEqual(plain_boot.digest(source), 'b333a7e430cb0c81b211e4388e2c1f33b5bc3dd18a518898c4ace1e7ab70240c')
        actual, report = plain_boot.transform(source)
        original_primary = source[64:576].split(b'\0')[0].split()
        final_primary = actual[64:576].split(b'\0')[0].split()
        watchdog = [t for t in original_primary if t.startswith(b'qcom_wdt.')]
        self.assertTrue(watchdog)
        self.assertTrue(set(watchdog).issubset(final_primary))
        _, old = plain_boot.unpack(source)
        _, new = plain_boot.unpack(actual)
        entries = plain_boot.read_cpio(gzip.decompress(new[1]))
        self.assertEqual(entries['init'][1], plain_boot.read_cpio(gzip.decompress(old[1]))['init.android'][1])
        self.assertFalse(any('magisk' in n or n.startswith(('.backup', 'overlay.d')) for n in entries))
        for index in (0, 2, 3, 4):
            self.assertEqual(old[index], new[index])
        self.assertTrue(report['kernel_second_recovery_dtbo_dtb_unchanged'])
        self.assertFalse(report['runtime_identity_sanitized'])

    def test_lineage_patch_applies_to_selected_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'config').mkdir()
            selected = Path('/share/build/los24/vendor/lineage/config/common.mk')
            # r4 may have its temporary release patch installed in the live
            # checkout. Inspect pristine HEAD without touching that build.
            pristine = subprocess.check_output(['git', '-C', str(selected.parents[1]),
                                                'show', 'HEAD:config/common.mk'])
            (root/'config/common.mk').write_bytes(pristine)
            patch = Path(__file__).with_name('lineage-common.patch')
            subprocess.run(['git', 'apply', '--check', str(patch)], cwd=root, check=True)
            subprocess.run(['git', 'apply', str(patch)], cwd=root, check=True)
            text = (root/'config/common.mk').read_text()
            self.assertEqual(text.count('ifneq ($(A9_RELEASE),true)'), 3)
            self.assertIn('PRODUCT_PACKAGES += LineageSettingsProvider', text)


if __name__ == '__main__':
    unittest.main()

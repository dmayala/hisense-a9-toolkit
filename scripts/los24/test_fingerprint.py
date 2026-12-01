#!/usr/bin/env python3
"""Offline R71 renderer and init/property smoke; never accesses a phone."""
import argparse
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET
import make_persistent as p

DEVICE = Path('/share/build/los24/device/hisense/hlte556n')


class Fingerprint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = p.common.SOURCE/'vendor.img'
        cls.original = p.common.read(cls.base, 'etc/init/init.a9-fingerprint.rc')
        meta = p.common.load('fingerprint_meta', p.common.REPO/'scripts/mainline/android/refresh-integrated-vendor.py')
        cls.files = set(meta.vendor_files(cls.base))
        cls.changes, cls.removals = p.render(cls.base, cls.files, p.PHYSICAL)
        cls.rc = cls.changes['etc/init/init.a9-fingerprint.rc'].decode()

    def test_persistent_enable_after_module_and_data(self):
        post = self.rc.split('service vendor.fps_hal', 1)[0]
        self.assertLess(post.index('insmod '), post.index('setprop vendor.a9.fingerprint.enable 1'))
        self.assertLess(post.index('restorecon_recursive /data/vendor_de/0/fpdata'),
                        post.index('setprop vendor.a9.fingerprint.enable 1'))
        # Only the boot enable statement/comment changes; privacy and service
        # identity, credentials, TEE paths and both original property gates stay.
        added = ('    # Persistent LOS24 uses the real sensor; retain the QSEE listener start gate.\n'
                 '    setprop vendor.a9.fingerprint.enable 1\n')
        self.assertEqual(self.rc.replace(added, ''), self.original.decode())
        self.assertNotIn('etc/init/init.a9-fingerprint.rc', self.removals)

    def test_property_order_and_explicit_stop(self):
        actions = re.findall(r'^on (property:[^\n]+)\n((?:    [^\n]*\n)+)', self.rc, re.M)
        self.assertEqual(len(actions), 2)
        def event(props, name, value, calls):
            props[name] = value
            for condition, body in actions:
                terms = [term.removeprefix('property:').split('=', 1)
                         for term in condition.split(' && ')]
                if any(key == name for key, _ in terms) and all(props.get(k) == v for k, v in terms):
                    calls.extend(body.split())
        for ordering in [('vendor.sys.listeners.registered', 'vendor.a9.fingerprint.enable'),
                         ('vendor.a9.fingerprint.enable', 'vendor.sys.listeners.registered')]:
            props, calls = {}, []
            for i, key in enumerate(ordering):
                event(props, key, 'true' if 'listeners' in key else '1', calls)
                self.assertEqual(calls, [] if i == 0 else ['start', 'vendor.fps_hal'])
            event(props, 'vendor.a9.fingerprint.enable', '0', calls)
            self.assertEqual(calls[-2:], ['stop', 'vendor.fps_hal'])
        self.assertRegex(self.rc, r'interface android.hardware.biometrics.fingerprint@2.1::IBiometricsFingerprint default\n    disabled')

    def test_ram_profile_and_malformed_input(self):
        self.assertIn('init.a9-fingerprint.rc', p.common.REMOVE_RC)
        self.assertNotIn(b'setprop vendor.a9.fingerprint.enable', self.original)
        for raw in [b'', self.original * 2, p.persistent_fingerprint(self.original)]:
            with self.assertRaises(ValueError):
                p.persistent_fingerprint(raw)

    def test_device_sensor_and_virtual_inactive(self):
        root = ET.parse(DEVICE/'gsi/overlay/res/values/config.xml').getroot()
        resources = {e.get('name'): e for e in root}
        self.assertEqual([e.text for e in resources['config_biometric_sensors']], ['0:2:15'])
        self.assertEqual(resources['config_fingerprintMaxTemplatesPerUser'].text, '5')
        self.assertEqual(resources['config_is_powerbutton_fps'].text, 'true')
        self.assertEqual(len(resources['config_udfps_sensor_props']), 0)
        self.assertEqual(len(resources['config_sfps_sensor_props']), 0)
        payload = (DEVICE/'gsi/payload.mk').read_text()
        self.assertIn('$(call soong_config_set_bool,fingerprint_virtual,inactive,true)', payload)
        self.assertIn('A9GsiFrameworkConfig', payload)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device', type=Path, default=DEVICE)
    args, remaining = parser.parse_known_args()
    DEVICE = args.device
    unittest.main(argv=[__file__, *remaining])

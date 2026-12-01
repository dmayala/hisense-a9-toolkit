#!/usr/bin/env python3
"""Five offline radio groups; reuse the existing Android-shell copy fixtures."""
from pathlib import Path
import itertools
import os
import subprocess as sp
import tempfile
import unittest

import make_persistent as p
import radio

R = Path(__file__).resolve().parents[2]
startup = p.common.load('r70_copy_fixture', R/'tests/mainline-cellular/test-startup-order.py')
queue = p.common.load('r70_init_fixture', R/'tests/mainline-cellular/test-init-queue.py')


class Radio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = p.common.SOURCE/'vendor.img'
        cls.read = staticmethod(lambda name: p.common.read(cls.base, name))
        cls.changed = radio.changes(cls.read)
        cls.rc = cls.changed[radio.RC].decode()
        cls.copy = cls.changed[radio.PREPARE].decode()

    def fixture(self, mode, ready='1', slot='_a'):
        # Existing fixture performs real copies, SHA checks and path checks with
        # synthetic files; chown/restorecon are faked. Run the emitted production
        # helper in Android mksh. Only getprop and file roots are redirected.
        source = '''getprop() {
    case "$1" in
        vendor.a9.data.ready) echo %s ;;
        ro.boot.slot_suffix) echo %s ;;
        ro.a9ml.wifi.session) return 0 ;;
        *) command getprop "$@" ;;
    esac
}
''' % (ready, slot) + self.copy
        return startup.Startup.fixture(self, mode, source)

    def test_1_android_copy_both_slots_without_wlan_session(self):
        for slot in ('_a', '_b'):
            root, props, result = self.fixture('data_modules_failed', slot=slot)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(props['vendor.a9ml.cellular.stock.ready'], '1')
            self.assertEqual(props['vendor.a9ml.cellular.stock.count'], '134')
            self.assertEqual(props['vendor.a9ml.cellular.stock.netmgr'], 'blocked-kernel-abi')
            self.assertEqual(len(list((root/'data/vendor/modem_config').rglob('*.mbn'))), 134)
            self.assertTrue((root/'data/vendor/radio/copy_complete').is_file())

    def test_2_copy_failure_never_publishes_ready(self):
        for mode, ready in [('success', '0'), ('optout', '1'),
                            ('bad_checksum', '1'), ('symlink', '1')]:
            root, props, result = self.fixture(mode, ready)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(props['vendor.a9ml.cellular.stock.ready'], '0')
            self.assertNotIn('ro.vendor.ril.mbn_copy_completed', props)
            if (root/'outside').exists():
                self.assertEqual(list((root/'outside').iterdir()), [])

    def test_3_android_module_gates_and_unchanged_load_list(self):
        with tempfile.TemporaryDirectory(prefix='r70-modules-') as td:
            root = Path(td)
            loader = root/'loader.sh'
            loader.write_text('a9ml_module_load() { echo "$1" >> "$R70_CALLS"; }\n')
            text = self.changed[radio.MODULES].decode().replace(
                '. /vendor/bin/a9ml-module-load.sh', '. '+str(loader))
            prefix = '''getprop() {
    case "$1" in
        vendor.a9ml.cellular) echo "$R70_ENABLE" ;;
        vendor.a9.data.ready) echo "$R70_DATA" ;;
        ro.boot.slot_suffix) echo "$R70_SLOT" ;;
    esac
}
setprop() { :; }
'''
            for enable, data, slot in [('1', '1', '_a'), ('1', '1', '_b'),
                                       ('0', '1', '_a'), ('1', '0', '_a')]:
                calls = root/'calls'
                calls.write_text('')
                env = dict(os.environ, R70_CALLS=str(calls), R70_ENABLE=enable,
                           R70_DATA=data, R70_SLOT=slot)
                result = sp.run([startup.SH], input=prefix+text, text=True,
                                capture_output=True, env=env, timeout=10)
                ok = enable == data == '1'
                self.assertEqual(result.returncode == 0, ok, result.stderr)
                self.assertEqual(calls.read_text().split(),
                                 [n+'.ko' for n in ('mdt_loader', 'qcom_glink_smem',
                                  'qcom_common', 'qmi_helpers', 'qcom_sysmon', 'ipa', 'rmnet')] if ok else [])
        # Exercise the precise emitted A/B predicate in Android mksh. Data and
        # mount predicates following it are preserved by the renderer below.
        source = self.read('bin/a9ml-wifi-session.sh')
        persistent = p.persistent_wifi(source)
        line = next(l for l in persistent.decode().splitlines() if l.startswith('{ [ "$(getprop ro.boot.slot_suffix)"'))
        for slot, rc in [('_a', 0), ('_b', 0), ('', 1), ('_c', 1)]:
            script = 'getprop() { echo "$R70_SLOT"; }\n'+line+' :\n'
            result = sp.run([startup.SH], input=script, text=True, capture_output=True,
                            env=dict(os.environ, R70_SLOT=slot), timeout=10)
            self.assertEqual(result.returncode, rc, result.stderr)

    def test_4_init_boot_order_release_stop_and_explicit_retry(self):
        startup.RC = self.rc
        props = {'vendor.a9ml.cellular': '1', 'vendor.a9.data.ready': '1',
                 'ro.vendor.a6l.ril.slots': '2', 'vendor.a9ml.cellular.stock.ready': '1'}
        clients = {'vendor.qcrild', 'vendor.qcrild2', 'vendor.imsqmidaemon',
                   'vendor.ims_rtp_daemon', 'vendor.imsrcsservice'}
        for wlan in ('', 'starting', 'serving', 'failed', 'ending', 'ended'):
            props['vendor.a9ml.wifi.session.state'] = wlan
            self.assertEqual(set(startup.client_starts(props)), clients)
        props['vendor.ims.QMI_DAEMON_STATUS'] = '1'
        self.assertEqual(set(startup.client_starts(props)), clients | {'vendor.imsdatadaemon'})
        for key in ('vendor.a9ml.cellular', 'vendor.a9.data.ready', 'vendor.a9ml.cellular.stock.ready'):
            self.assertEqual(startup.client_starts({**props, key: '0'}), [])
        for trigger in ('property:vendor.a9ml.cellular=0', 'property:vendor.a9.data.ready=0', 'shutdown'):
            commands = dict(queue.actions(self.rc))[trigger]
            if trigger != 'shutdown':
                self.assertIn('setprop vendor.a9ml.cellular.stock.ready 0', commands)
            for client in clients | {'vendor.imsdatadaemon', 'vendor.netmgrd'}:
                self.assertIn('stop '+client, commands)
        reenable = [(t, c) for t, c in queue.actions(self.rc) if 'stock.state=stopped' in t]
        self.assertEqual(len(reenable), 1)
        self.assertIn('start a9ml-stock-radio-prepare', reenable[0][1])
        self.assertNotIn('stock.state=failed', self.rc)
        self.assertNotIn('owner_released', self.rc)
        self.assertNotIn('a9ml.wifi', self.rc)
        self.assertNotIn('start vendor.netmgrd', self.rc)
        for order in itertools.permutations([self.rc, self.changed[radio.WIFI_RC].decode()]):
            trace = queue.replay(order, {'vendor.a9.data.ready': '1', 'ro.vendor.a9ml.cellular': '1',
                                         'ro.a9ml.wifi': '1'})
            firmware = trace.index('exec_start a9ml_wifi_firmware')
            modules = trace.index('exec_start a9ml-cellular-prepare')
            copy = trace.index('exec_start a9ml-stock-radio-prepare')
            self.assertLess(firmware, modules)
            self.assertLess(modules, copy)
            self.assertLess(copy, trace.index('event zygote-start'))
            self.assertEqual(trace.count('exec_start a9ml-stock-radio-prepare'), 1)
        trace = queue.replay([self.changed[radio.WIFI_RC].decode()], {'vendor.a9.data.ready': '0',
                             'ro.vendor.a9ml.cellular': '1', 'ro.a9ml.wifi': '1'})
        self.assertNotIn('exec_start a9ml-stock-radio-prepare', trace)

    def test_5_actual_persistent_render_preserves_payload_and_ownership(self):
        meta = p.common.load('r70_vendor_meta', R/'scripts/mainline/android/refresh-integrated-vendor.py')
        files = set(meta.vendor_files(self.base))
        changes, removals = p.render(self.base, files, p.PHYSICAL)
        for path, data in self.changed.items():
            self.assertEqual(changes[path], data)
            self.assertNotIn(path, removals)
        self.assertIn(b'ro.vendor.a9ml.cellular=1\n', changes['build.prop'])
        for path in (radio.PREPARE, radio.MODULES):
            original = self.read(path)
            # Only the admission predicate and its one explanatory comment vary.
            restored = self.changed[path].replace(
                b'    [ "$(getprop vendor.a9.data.ready)" = 1 ] || return 1\n',
                b'    [ "$(getprop ro.a9ml.wifi.session)" = 1 ] &&\n    [ "$(getprop ro.boot.slot_suffix)" = _b ] || return 1\n'
            ) if path == radio.PREPARE else self.changed[path].replace(
                b'[ "$(getprop vendor.a9.data.ready)" = 1 ] || failed\n',
                b'[ "$(getprop ro.a9ml.wifi.session)" = 1 ] || failed\n[ "$(getprop ro.boot.slot_suffix)" = _b ] || failed\n')
            restored = restored.replace(b'cellular/real-data prerequisites', b'opt-in/B-slot prerequisites')
            self.assertEqual(restored, original)
        for path in ('bin/a9ml-wifi-session.sh', 'etc/a9-wifi/session/tools/coordinator-target.sh'):
            self.assertIn(b'getprop vendor.a9.data.ready', changes[path])
            self.assertIn(b'if ($3!="f2fs")', changes[path])
            self.assertIn(b'= _b ]; } &&', changes[path])
            sp.run([startup.SH, '-n'], input=changes[path], capture_output=True, check=True)
        original = self.read(radio.WIFI_RC).decode()
        # The MPSS-owner boot action and all service definitions remain exact.
        for trigger, body in queue.actions(original):
            if trigger.startswith('boot '):
                self.assertEqual(dict(queue.actions(changes[radio.WIFI_RC].decode()))[trigger], body)
        for bad in (b'', b'ro.vendor.a9ml.cellular=0\nro.vendor.a9ml.cellular=1\n'):
            with self.assertRaises(ValueError): radio.default(bad)
        # Model the existing persistent profile for the incremental path. The
        # complete existing renderer already supplies all non-radio changes.
        before = {**changes, **{path: self.read(path) for path in self.changed}}
        before['build.prop'] = changes['build.prop'].replace(b'ro.vendor.a9ml.cellular=1\n', b'ro.vendor.a9ml.cellular=0\n')
        for path in ('bin/a9ml-wifi-session.sh', 'etc/a9-wifi/session/tools/coordinator-target.sh'):
            before[path] = changes[path].replace(
                b'{ [ "$(getprop ro.boot.slot_suffix)" = _a ] || [ "$(getprop ro.boot.slot_suffix)" = _b ]; } &&\n',
                b'[ "$(getprop ro.boot.slot_suffix)" = _a ] &&\n').replace(
                    b'persistent data on slot A/B required', b'slot A persistent data required')
        update = radio.persistent_changes(lambda path: before.get(path, self.read(path)))
        self.assertEqual(len(update), 8)
        for path, payload in update.items():
            self.assertEqual(payload, changes[path], path)
        for path in self.changed:
            with self.assertRaises((ValueError, UnicodeError)):
                radio.changes(lambda name: b'bad donor' if name == path else self.read(name))


if __name__ == '__main__':
    unittest.main(verbosity=2)

#!/usr/bin/env python3
"""Input fixtures, unavailable inputs, R131 delta and R7 startup regressions.

No block devices, mounts, phone commands, real identifiers or compiler needed.
"""
import importlib.util
from pathlib import Path
import json
import os
import re
import struct
import shutil
import subprocess
import tempfile
import unittest
from preparation_fixture import PreparationFixture

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('identity_delta', HERE/'delta.py')
delta = importlib.util.module_from_spec(spec); spec.loader.exec_module(delta)
TREE = Path('/home/user/A9-build/los24-r131/compare/r131')


def shell(code, *args):
    return subprocess.run([*json.loads(os.environ.get('A9_IDENTITY_TEST_SHELL', '["bash"]')), '-c', '. "$1"; shift; '+code,
        'identity-test', str(HERE/'identity-lib.sh'), *map(str, args)], capture_output=True)


class IdentityTests(unittest.TestCase):
    def test_bt_published_identity_preflight(self):
        changes, _ = delta.vendor_delta(TREE, b'gate-fixture', b'mount-fixture')
        # Execute the actual setup preflight. Stop before any firmware/module
        # operation; the private owner directory is deliberately absent.
        code=changes['bin/a9ml-bluetooth.sh'].decode().split('BT_STEP=firmware-path\n',1)[0]
        self.assertNotIn('/mnt/vendor/a9-identity',code)
        with tempfile.TemporaryDirectory() as t:
            p=Path(t); (p/'lib/modules').mkdir(parents=True)
            (p/'lib/modules/modules.bluetooth').write_text('fixture.ko\n')
            address=p/'etc/bluetooth/local-bd-address'; address.parent.mkdir(parents=True)
            hooks='''getprop() { case "$1" in ro.vendor.a9.bluetooth) echo 1;; vendor.a9.bt.inputs.ready) echo "$FIXTURE_READY";; esac; }
setprop() { :; }
log() { :; }
'''
            code=hooks+code.replace('/vendor',str(p))
            target=json.loads(os.environ.get('A9_IDENTITY_TEST_SHELL','["bash"]'))
            for ready,published,expected in [('0',True,1),('1',False,1),('1',True,0)]:
                address.write_bytes(bytes([5,4,3,2,1,2]) if published else b'')
                r=subprocess.run([*target,'-c',code],env=dict(os.environ,FIXTURE_READY=ready),capture_output=True)
                self.assertEqual(r.returncode,expected,r.stderr.decode(errors='replace'))

    def test_sensors_hal_waits_for_setup(self):
        changes, _ = delta.vendor_delta(TREE, b'gate-fixture', b'mount-fixture')
        rc=changes['etc/init/android.hardware.sensors-service.a9.rc'].decode()
        service=rc.split('\non ',1)[0]
        self.assertIn('\n    disabled\n',service)
        self.assertNotIn('    interface ',service)
        owner=changes['etc/init/init.a9-owner-inputs.rc'].decode()
        self.assertIn('on early-boot && property:persist.a9.sensors=1 && property:ro.vendor.a9ml.sensors=1\n'
                      '    exec_start a9_owner_sensors\n    start vendor.a9-sensors',owner)
        # Evaluate the generated property actions using Android init's exact
        # equality / whole-value '*' semantics (action.cpp). No wall-clock wait.
        def starts(props,event=None):
            commands=[]
            for trigger,body in re.findall(r'^on ([^\n]+)\n((?:[ \t]+[^\n]*\n)+)',rc,re.M):
                terms=trigger.split(' && ')
                if terms[0] not in ('boot',) and not terms[0].startswith('property:'):
                    self.fail('unexpected generated trigger')
                if terms[0]=='boot':
                    if event!='boot':continue
                    terms=terms[1:]
                elif event is not None:continue
                pairs=[term.removeprefix('property:').split('=',1) for term in terms]
                if all((bool(props.get(k,'')) if v=='*' else props.get(k,'')==v) for k,v in pairs):
                    commands+=body.splitlines()
            return any(command.strip()=='start vendor.sensors-a9' for command in commands)
        props={'persist.a9.sensors':'1','init.svc.vendor.a9-sensors':'stopped'}
        self.assertFalse(starts(props))  # initial stopped state is not a failure
        props.update({'init.svc.vendor.a9-sensors':'running','vendor.a9.sensors.state':'starting'})
        # Replay the observed r6 gap, including beyond the HAL's old 20s wait.
        for elapsed in (0,15,20,29,45):
            self.assertFalse(starts(props),str(elapsed))
            self.assertFalse(starts(props,'boot'),str(elapsed))
        props['vendor.a9.sensors.ready']='1'
        self.assertTrue(starts(props))  # only now may the unchanged HAL discover
        props.update({'vendor.a9.sensors.ready':'0','vendor.a9.sensors.state':'fail:owner-inputs',
                      'init.svc.vendor.a9-sensors':'stopped'})
        self.assertTrue(starts(props))  # existing HAL reports failure immediately
        for value in ('0',''):
            self.assertTrue(starts({'persist.a9.sensors':value},'boot'))
        # Delta input comparison: R131 started setup in post-fs-data, but HAL
        # itself was class-started with a 20s native wait, not producer-gated.
        self.assertIn('on post-fs-data && property:persist.a9.sensors=1',
                      (TREE/'etc/init/init.a9-sensors.rc').read_text())
        self.assertNotIn('    disabled', (TREE/'etc/init/android.hardware.sensors-service.a9.rc').read_text())

    def test_bt_factory_record_and_unavailable(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)/'nv'
            # Synthetic RFC 7042 locally administered fixture, not a device.
            p.write_bytes(bytes([1, 1, 6, 5, 4, 3, 2, 1, 2]))
            r = shell('h=$(a9_bt_nv "$1") && a9_mac_le "$h"', p)
            self.assertEqual(r.returncode, 0, r.stderr.decode(errors='replace')); self.assertEqual(r.stdout, bytes([5,4,3,2,1,2]))
            p.write_bytes(b'\x01\x01\x06\x01')
            self.assertNotEqual(shell('a9_bt_nv "$1"', p).returncode, 0)
            self.assertNotEqual(shell('a9_bt_nv "$1"', p.with_name('missing')).returncode, 0)
        f=PreparationFixture()
        try:
            # First boot can fail after copying; retry must release/rebuild
            # only unpublished RAM, then a ready call must be harmless.
            library=f.root/'vendor/etc/a9-identity/identity-lib.sh'
            contents=library.read_bytes();library.unlink()
            r=f.run('bluetooth');self.assertNotEqual(r.returncode,0,r.stderr.decode(errors='replace'))
            self.assertIn('step=library state=failed',f.events())
            self.assertIn('state=exited',f.events())
            library.write_bytes(contents)
            target=f.root/'vendor/etc/bluetooth/local-bd-address'
            (f.root/'fail-publish').write_text(str(target))
            r=f.run('bluetooth');self.assertNotEqual(r.returncode,0,r.stderr.decode(errors='replace'))
            self.assertIn('step=bluetooth-publish state=failed',f.events(),r.stderr.decode(errors='replace'))
            self.assertFalse((f.root/'ram/bluetooth/ready').exists())
            self.assertFalse((f.root/'property-names').exists())
            (f.root/'fail-publish').unlink()
            r=f.run('bluetooth');self.assertEqual(r.returncode,0,r.stderr.decode(errors='replace'))
            self.assertEqual(target.read_bytes(),bytes([5,4,3,2,1,2]))
            r=f.run('bluetooth');self.assertEqual(r.returncode,0,r.stderr.decode(errors='replace'))
            self.assertIn('state=reused',f.events())
            self.assertEqual((f.root/'property-names').read_text().splitlines(),
                ['vendor.a9.bt.inputs.ready']*2)
            self.assertNotIn('020102030405',f.events()+r.stdout.decode(errors='replace')+r.stderr.decode(errors='replace'))
        finally:f.close()

    def test_wlan_owner_mac_and_unavailable(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t); (p/'wlan_mac.bin').write_text('Intf0MacAddress=020102030405\r\n')
            r = shell('a9_factory_mac "$1"', p)
            self.assertEqual(r.returncode, 0, r.stderr.decode(errors='replace')); self.assertEqual(r.stdout.strip(), b'020102030405')
            (p/'wlan_mac.bin').write_text('Intf0MacAddress=030102030405\n')
            self.assertNotEqual(shell('a9_factory_mac "$1"', p).returncode, 0)
            (p/'wlan_mac.bin').unlink()
            self.assertNotEqual(shell('a9_factory_mac "$1"', p).returncode, 0)
            source=p/'owner-store'; target=p/'ram-store'
            source.write_bytes(b'owner-store-fixture'.ljust(8192,b'0'))
            before=source.read_bytes()
            self.assertEqual(shell('a9_modem_copy "$1" "$2" 8192',source,target).returncode,0)
            self.assertEqual(source.read_bytes(),before); self.assertEqual(target.read_bytes(),before)
            self.assertNotEqual(shell('a9_modem_copy "$1" "$2" 8192',p/'absent',p/'missing-out').returncode,0)
        f=PreparationFixture()
        try:
            manifest=f.root/'vendor/etc/a9-wifi/assets.sha256'
            (f.root/'fail-publish').write_text(str(manifest))
            r=f.run('wifi');self.assertNotEqual(r.returncode,0,r.stderr.decode(errors='replace'))
            self.assertIn('step=manifest-publish state=failed',f.events(),r.stderr.decode(errors='replace'))
            self.assertEqual(list((f.root/'vendor/etc/a9-wifi/seeds').iterdir()),[])
            self.assertFalse((f.root/'ram/wifi/ready').exists())
            (f.root/'fail-publish').unlink()
            r=f.run('wifi');self.assertEqual(r.returncode,0,r.stderr.decode(errors='replace'))
            self.assertTrue((f.root/'ram/wifi/ready').is_file())
            self.assertFalse((f.root/'ram/wifi/persist').exists())
            (f.root/'ram/still-writable').write_text('ok')
            r=f.run('wifi');self.assertEqual(r.returncode,0,r.stderr.decode(errors='replace'))
            self.assertNotIn('020102030405',f.events()+r.stdout.decode(errors='replace')+r.stderr.decode(errors='replace'))
        finally:f.close()

    def test_registry_and_live_soc0_unavailable(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t); persist=p/'persist'; out=p/'out'; sys=p/'sys'
            (persist/'sensors/registry').mkdir(parents=True); out.mkdir()
            (persist/'sensors/registry/cal').write_bytes(b'owner-calibration-fixture')
            (sys/'devices/soc0').mkdir(parents=True)
            for n in delta.SOC0: (sys/'devices/soc0'/n).write_text('fixture\n')
            r = shell('a9_registry "$1" "$2" && a9_soc0 "$3" "$2/soc0"', persist, out, sys)
            self.assertEqual(r.returncode, 0, r.stderr.decode(errors='replace'))
            self.assertEqual((out/'sensors/registry/cal').read_bytes(), b'owner-calibration-fixture')
            (sys/'devices/soc0/revision').unlink()
            self.assertNotEqual(shell('a9_soc0 "$1" "$2/other"', sys, out).returncode, 0)
            (persist/'sensors/link').symlink_to('registry/cal')
            self.assertNotEqual(shell('a9_registry "$1" "$2"', persist, out).returncode, 0)
        f=PreparationFixture()
        try:
            (f.root/'fail-persist').touch()
            r=f.run('sensors');self.assertNotEqual(r.returncode,0,r.stderr.decode(errors='replace'))
            self.assertIn('step=persist-mount state=unavailable',f.events(),r.stderr.decode(errors='replace'))
            (f.root/'fail-persist').unlink()
            attr=f.root/'sys/devices/soc0/revision';attr.unlink()
            r=f.run('sensors');self.assertNotEqual(r.returncode,0,r.stderr.decode(errors='replace'))
            self.assertIn('step=soc0-platform-compatible state=failed',f.events())
            # Reproduce this kernel: no soc0/debugfs provider. Use only the
            # supported live DT platform tuple, never a copied owner value.
            shutil.rmtree(f.root/'sys/devices/soc0')
            dt=f.root/'sys/firmware/devicetree/base';dt.mkdir(parents=True)
            (dt/'compatible').write_bytes(b'hisense,hlte556n\0qcom,sm6115\0')
            (dt/'qcom,board-id').write_bytes(bytes.fromhex('0001000b00000000'))
            (dt/'qcom,msm-id').write_bytes(bytes.fromhex('000001a100010000000001bc00010000'))
            r=f.run('sensors');self.assertEqual(r.returncode,0,r.stderr.decode(errors='replace'))
            self.assertTrue((f.root/'ram/sensors/ready').is_file())
            profile=f.root/'ram/sensors/soc0'
            self.assertEqual((profile/'soc_id').read_text(),'444\n')
            self.assertEqual((profile/'hw_platform').read_text(),'QRD\n')
            self.assertIn('step=soc0-platform-profile state=complete',f.events())
            # Wrong-board DT and unavailable inputs still refuse the profile.
            (dt/'compatible').write_bytes(b'unsupported,fixture\0')
            self.assertNotEqual(shell('a9_soc0 "$1" "$2"',f.root/'sys',f.root/'bad-profile').returncode,0)
        finally:f.close()

    def test_vcom_and_identity_stripping(self):
        # Minimal hand-made FDT. Read the properties, never fixture identifiers.
        strings = b'local-bd-address\0fitipower,vcom-millivolt\0compatible\0'
        def prop(offset, value):
            return struct.pack('>III', 3, len(value), offset)+value+bytes(-len(value)%4)
        tokens = struct.pack('>I', 1)+bytes(4)
        tokens += prop(0, bytes([5,4,3,2,1,2]))+prop(17, struct.pack('>I', 2500))+prop(42, b'fixture\0')
        tokens += struct.pack('>II', 2, 9)
        header = struct.pack('>10I', 0xd00dfeed, 56+len(tokens)+len(strings), 56,
                             56+len(tokens), 40, 17, 16, 0, len(strings), len(tokens))
        blob=header+bytes(16)+tokens+strings
        clean, removed=delta.strip_dtb(blob)
        self.assertEqual(len(removed), 2); self.assertEqual(len(clean), len(blob))
        self.assertNotIn(bytes([5,4,3,2,1,2]), clean)
        self.assertNotIn(struct.pack('>I', 2500), clean)
        again, removed=delta.strip_dtb(clean)
        self.assertEqual(again, clean); self.assertFalse(removed)

    def test_r131_consumers_and_seed_removal(self):
        self.assertTrue(TREE.is_dir(), 'retained R131 extracted fixture required')
        changes, removals = delta.vendor_delta(TREE, b'gate-build-fixture', b'mount-build-fixture')
        self.assertEqual(changes['etc/bluetooth/local-bd-address'], b'')
        self.assertTrue(all('etc/a9-wifi/seeds/'+n+'.bin' in removals for n in delta.SEEDS))
        rows=changes['etc/a9-wifi/assets.sha256'].decode().splitlines()
        self.assertFalse(any(row.split()[0] in delta.SEEDS for row in rows))
        m=json.loads(changes['etc/a9-wifi/session/manifest.json'])
        import hashlib
        for name, pin in m['files'].items():
            data=changes[name] if name in changes else (TREE/name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), pin)
        for path, data in changes.items():
            if path.endswith('.sh'):
                r=subprocess.run(['bash','-n'],input=data,capture_output=True)
                self.assertEqual(r.returncode,0,path)
                target=json.loads(os.environ.get('A9_IDENTITY_TEST_SHELL','["bash"]'))
                parsed=subprocess.run([*target,'-n'],input=data,capture_output=True)
                self.assertEqual(parsed.returncode,0,parsed.stderr.decode(errors='replace'))
        for name in ('etc/init/init.a9ml-wifi.rc','etc/init/init.a9ml-wifi-session.rc'):
            self.assertIn(b'exec_start a9_owner_wifi\n    start a9ml_wifi_session',changes[name])
        self.assertIn(b'/vendor/bin/a9-owner-inputs.sh wifi',changes['bin/a9ml-wifi-session.sh'])
        self.assertNotIn(b'start vendor.a9-bt-setup',changes['etc/init/init.a9-bluetooth.rc'])
        self.assertNotIn(b'start vendor.a9-sensors',changes['etc/init/init.a9-sensors.rc'])
        self.assertIn(b'on boot && property:ro.vendor.a9.bluetooth=1',changes['etc/init/init.a9-owner-inputs.rc'])
        self.assertIn(b'--configure', changes['bin/a9ml-bluetooth.sh'])
        self.assertIn(b'--diagnose', changes['bin/a9ml-bluetooth.sh'])
        self.assertNotIn('etc/init/init.a9-bt-hal.rc',changes)
        self.assertIn(b'on property:vendor.a9.bt.inputs.ready=1 && property:vendor.a9.bt.firmware.ready=1',changes['etc/init/init.a9-owner-inputs.rc'])
        self.assertIn(b'setprop vendor.a9.bt.firmware.ready 1',changes['bin/a9ml-wifi-firmware.sh'])
        # Run the actual transformed producer with private synthetic firmware.
        # Failure must not publish readiness; later completion must publish it.
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            (p/'mnt/a9-wifi').mkdir(parents=True); (p/'mnt/a9-wifi').chmod(0o700)
            path=p/'sys/module/firmware_class/parameters/path';path.parent.mkdir(parents=True)
            path.write_text(str(p/'mnt/a9-wifi/firmware'))
            code=changes['bin/a9ml-wifi-firmware.sh'].decode()
            for root in ('/mnt','/vendor','/data','/sys'):
                code=code.replace(root,str(p)+root)
            code=code.replace('set -eu', 'set -eu\ngetprop() { echo 1; }\n'
                'stat() { if [ "$2" = %u ]; then echo 0; else command stat "$@"; fi; }\n'
                'setprop() { printf "%s %s\\n" "$1" "$2" >> "'+str(p/'properties')+'"; }')
            target=json.loads(os.environ.get('A9_IDENTITY_TEST_SHELL','["bash"]'))
            failed=subprocess.run([*target,'-c',code],capture_output=True)
            self.assertNotEqual(failed.returncode,0)
            self.assertFalse((p/'properties').exists())
            for name in ('qcom/sm6115/hisense/hlte556n/modem.mdt',
                         'ath10k/WCN3990/hw1.0/hisense/hlte556n/board.bin',
                         'regulatory.db','regulatory.db.p7s',
                         'hisense/a9-waveform.bin','hisense/a9-ctrl-template.bin','qca/fixture'):
                f=p/'vendor/firmware'/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b'fixture')
            for _ in range(2):
                ready=subprocess.run([*target,'-c',code],capture_output=True)
                self.assertEqual(ready.returncode,0,ready.stderr.decode(errors='replace'))
            self.assertEqual((p/'properties').read_text().splitlines(),['vendor.a9.bt.firmware.ready 1']*2)

        self.assertIn(b'/mnt/vendor/a9-identity/sensors', changes['bin/a9-sensors.sh'])
        helper=(HERE/'a9-owner-inputs.sh').read_text()
        self.assertIn('ro,noload,nosuid,nodev,noexec', helper)
        self.assertNotIn('of="/dev/', helper)
        self.assertNotIn('setprop persist.', helper)
        self.assertIn('$R/.$role.lock',helper)
        policy=(HERE/'owner-inputs.cil').read_text()
        self.assertIn('(allow a9_wifi_radio a9_wifi_private_file (dir (mounton)))',policy)
        self.assertIn('(allow a9_wifi_radio a9_wifi_private_file (file (mounton)))',policy)
        self.assertIn('(allow a9_wifi_radio tmpfs_202504 (filesystem (remount)))',policy)
        spec=importlib.util.spec_from_file_location('scan',HERE/'scan_images.py')
        scan=importlib.util.module_from_spec(spec);spec.loader.exec_module(scan)
        patterns=scan.forms([('synthetic','02:01:02:03:04:05')])
        self.assertTrue(scan.scan_data(bytes([2,1,2,3,4,5]),patterns))
        self.assertTrue(scan.scan_data(bytes([5,4,3,2,1,2]),patterns))
        self.assertFalse(scan.scan_data(b'clean fixture',patterns))
        spec=importlib.util.spec_from_file_location('assemble',HERE/'assemble.py')
        assembly=importlib.util.module_from_spec(spec);spec.loader.exec_module(assembly)
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)/'assembly'; expected={'source_commit':'synthetic-fixture'}
            assembly.owned_output(root,expected)
            (root/'build.lock').touch()  # persistent path, no held flock
            first=assembly.new_attempt(root);(first/'failure.log').write_text('retained')
            assembly.owned_output(root,expected)
            second=assembly.new_attempt(root)
            self.assertNotEqual(first,second)
            self.assertEqual((first/'failure.log').read_text(),'retained')
            with self.assertRaisesRegex(ValueError,'ownership mismatch'):
                assembly.owned_output(root,{'source_commit':'different-fixture'})


if __name__ == '__main__': unittest.main(verbosity=2)

#!/usr/bin/env python3
"""Host fixtures and actual Android ARM64 mksh/awk/toybox via QEMU; no phone."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ANDROID = Path('/home/user/A9-build/mainline/sol-wifi/target-audit')
QEMU = Path('/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64')
SOURCE = (HERE/'dev10-readonly.sh').read_text()
KINDS = ('accel', 'gyro', 'mag', 'light', 'proximity', 'step_counter', 'step_detector')
TYPES = ('accelerometer', 'gyroscope', 'magnetic_field', 'light', 'proximity', 'step_counter', 'step_detector')


def sensors(second=False, changed=True):
    text = 'Sensor List:\n'
    for i, kind in enumerate(TYPES, 1):
        text += f'  0x{i:08x}) Fixture {kind} | Fixture | ver: 1 | type: android.sensor.{kind} ({i}) |\n'
    text += 'Recent Sensor events:\n'
    for kind in TYPES:
        text += f'Fixture {kind}: last 1 events\n'
        text += f'  1 (ts={2 if second and changed else 1}.000000000, wall=PRIVATE) PRIVATE_VALUES\n'
    return text + 'Active sensors:\nPRIVATE_ADDRESS PRIVATE_ACCOUNT PRIVATE_LOCATION\n'


class Readonly(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin = self.root/'bin'; self.bin.mkdir()
        self.data = self.root/'data'; self.data.mkdir()
        self.trace = self.root/'trace'
        self.input = self.root/'input'; self.input.write_text(
            'N: Name="himax-touchscreen"\nH: Handlers=event0\n\n'
            'N: Name="gpio-keys"\nH: Handlers=kbd event1\n\n'
            'N: Name="PRIVATE_OTHER"\nH: Handlers=event2\n')
        self.etc = self.root/'etc'; self.etc.mkdir()
        self.xml = self.etc/'media_codecs_c2.xml'
        self.xml.write_text('<MediaCodecs><Decoders>\n'+''.join(
            f'<MediaCodec\n name="c2.v4l2.{kind}.{direction}" type="video/{kind}"/>\n'
            for kind in ('avc', 'hevc') for direction in ('encoder', 'decoder'))+
            '</Decoders></MediaCodecs>\n')
        self.put('lshal', '\n'.join(
            f'android.hardware.{part}@{version}::{interface}/default'
            for part, version, interface in (
                ('camera.provider', '2.4', 'ICameraProvider'), ('media.c2', '1.2', 'IComponentStore'),
                ('bluetooth', '1.0', 'IBluetoothHci'), ('gnss', '2.0', 'IGnss'),
                ('sensors', '2.1', 'ISensors'), ('biometrics.fingerprint', '2.1', 'IBiometricsFingerprint'),
                ('thermal', '2.0', 'IThermal'), ('health', '2.1', 'IHealth'),
                ('vibrator', '1.3', 'IVibrator'), ('audio', '6.0', 'IDevicesFactory'),
                ('drm', '1.3', 'IDrmFactory'))) + '\nandroid.hardware.drm@1.3::IDrmFactory/widevine\nandroid.hardware.drm@1.3::IDrmFactory/clearkey\nPRIVATE\n')
        self.put('getprop','_b\n')
        self.put('service', '0 android.hardware.vibrator.IVibrator/default: [android.hardware.vibrator.IVibrator]\nPRIVATE\n')
        self.put('media.camera', 'Number of camera devices: 2\nCamera ID: 0\nCamera ID: 1\nPRIVATE_CAMERA\n')
        self.put('bluetooth_manager', 'Bluetooth Status\n  enabled: false\n  state: OFF\nPRIVATE_BT_ADDRESS\n')
        self.put('sensorservice1', sensors())
        self.put('sensorservice2', sensors(True))
        self.put('battery', 'Current Battery Service state:\n  AC powered: false\n  USB powered: true\n  Wireless powered: false\n'
                 '  status: 2\n  health: 2\n  present: true\n  level: 0\n  scale: 100\n  voltage: 4000\n  temperature: 250\nPRIVATE\n')
        self.put('media.audio_policy', '  Device type: AUDIO_DEVICE_OUT_SPEAKER\n  - type: 0x80000004 (AUDIO_DEVICE_IN_BUILTIN_MIC)\nPRIVATE_AUDIO_ADDRESS\n')
        self.put('media.drm', 'Widevine security level: L3\nPRIVATE_UUID PRIVATE_SESSION\n')
        self.put('com.google.android.gms', 'package:/PRIVATE/gms.apk\n')
        self.put('com.android.vending', 'package:/PRIVATE/store.apk\n')
        # Executables are fake read-only Android services, never transport clients.
        driver=self.root/'driver.py'
        driver.write_text('import json,sys\nfrom pathlib import Path\nr=Path('+repr(str(self.root))+')\n'
            'name=Path(sys.argv[1]).name; args=sys.argv[2:]\n'
            'with (r/"trace").open("a") as f: f.write(json.dumps([name,*args])+"\\n")\n'
            'if name=="id": print("0"); sys.exit(0)\n'
            'if name=="lshal": assert args==["list","--types=b","--neat","-i"]; key=name\n'
            'elif name=="service": assert args==["list"]; key=name\n'
            'elif name=="getprop": assert args==["ro.boot.slot_suffix"]; key=name\n'
            'elif name=="dumpsys":\n'
            ' assert args[:2]==["-t","30"] and len(args)==3; key=args[2]\n'
            ' if key=="sensorservice":\n'
            '  counter=r/"sensor_calls"; n=int(counter.read_text())+1 if counter.exists() else 1; counter.write_text(str(n)); key+=str(n)\n'
            'elif name=="cmd":\n'
            ' assert args[:4]==["package","path","--user","0"] and len(args)==5; key=args[4]\n'
            'else: raise AssertionError(name)\n'
            'data=r/"data"/key; rc=r/"data"/(key+".rc")\n'
            'print(data.read_text() if data.exists() else "PRIVATE_FAILURE",end="")\n'
            'print("PRIVATE_STDERR",file=sys.stderr)\n'
            'sys.exit(int(rc.read_text()) if rc.exists() else (0 if data.exists() else 1))\n')
        for name in ('id','lshal','service','dumpsys','cmd','getprop'):
            f=self.bin/name
            f.write_text('#!/bin/sh\nexec '+shlex.quote(sys.executable)+' '+shlex.quote(str(driver))+' "$0" "$@"\n')
            f.chmod(0o700)

    def put(self, name, data):
        (self.data/name).write_text(data)

    def run_collector(self, android=False):
        self.trace.write_text('')
        (self.root/'sensor_calls').write_text('0')
        for name in ('awk','cat','timeout','sleep','printf'):
            p=self.bin/name
            if android:
                self.assertTrue(QEMU.exists(), 'cached QEMU required')
                tool=[QEMU,ANDROID/'linker64',ANDROID/'system/bin/awk'] if name=='awk' else [QEMU,ANDROID/'linker64',ANDROID/'system/bin/toybox',name]
                p.write_text('#!/bin/sh\nexec '+' '.join(shlex.quote(str(v)) for v in tool)+' "$@"\n')
            else:
                p.write_text('#!/bin/sh\nexec '+shlex.quote(shutil.which(name))+' "$@"\n')
            p.chmod(0o700)
        source=SOURCE.replace('PATH=/system/bin:/system/xbin', 'PATH='+str(self.bin))
        source=source.replace('/proc/bus/input/devices', str(self.input))
        for original in ('/vendor/etc/','/odm/etc/','/system/etc/','/apex/com.android.media.swcodec/etc/'):
            source=source.replace(original, str(self.etc)+'/')
        before={p:(p.read_bytes(),p.stat().st_mode) for p in [self.input,*self.data.iterdir(),*self.etc.iterdir()]}
        command=[QEMU,ANDROID/'linker64',ANDROID/'system/bin/sh'] if android else ['/bin/sh']
        env=dict(os.environ,LD_LIBRARY_PATH=str(ANDROID/'lib64'))
        result=sp.run(command,input=source,text=True,capture_output=True,env=env,timeout=55)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(all('failed to find generated linker configuration from' in line for line in result.stderr.splitlines()),result.stderr) if android else self.assertEqual(result.stderr,'')
        self.assertNotIn('PRIVATE',result.stdout)
        self.assertEqual(before,{p:(p.read_bytes(),p.stat().st_mode) for p in before})
        calls=[json.loads(s) for s in self.trace.read_text().splitlines()]
        self.assertEqual(len(calls),13)
        self.assertEqual(sum(c==['dumpsys','-t','30','sensorservice'] for c in calls),2)
        self.assertIn('collector_complete=1',result.stdout)
        # Every token is a fixed enum/key or a small count/allowed HAL field.
        for line in result.stdout.splitlines():
            self.assertRegex(line,r'^[a-z0-9_]+(?:[ =][A-Za-z0-9_=.-]+)*$')
        return result.stdout

    def test_positive_host_and_real_android_match(self):
        host=self.run_collector()
        android=self.run_collector(True)
        self.assertEqual(host,android)
        for row in ('camera_hal','camera_ids','hvenc','hw_decoders','bluetooth_adapter','gnss_hal','thermal_hal','health_hal','health_fields','vibrator_hal','audio_devices','widevine_hal','clearkey_hal','widevine_level','play_services','play_store','input_touch','input_keys','fingerprint_hal'):
            self.assertIn(row+' PASS ',host)
        for kind in KINDS:
            self.assertIn('sensor_'+kind+' PASS ',host)
            self.assertIn('sensor_events_'+kind+' PASS available=1 new_retained=1',host)
        self.assertIn('enabled=false state=OFF',host)
        self.assertIn('battery_level=0',host)
        self.assertIn('nfc NA ',host)
        self.assertIn('runtime=unobserved',host)

    def test_missing_denied_and_timeout_discard_positive_partial(self):
        for name in self.data.iterdir():
            self.put(name.name+'.rc','124')
        self.input.write_text('')
        self.xml.write_text('<!-- unavailable -->')
        output=self.run_collector(True)
        self.assertNotIn(' PASS ',output)
        self.assertIn('camera_ids FAIL query=124 count=unknown',output)
        self.assertIn('new_retained=unknown',output)
        self.assertIn('level=unknown',output)

    def test_idle_ring_unsupported_sensor_and_unscoped_drm(self):
        first=sensors().replace('android.sensor.gyroscope','android.sensor.orientation')
        self.put('sensorservice1',first)
        self.put('sensorservice2',first)
        self.put('media.drm','vendor: Google\nsecurityLevel: L1\nvendor: PRIVATE_OTHER_PLUGIN\nsecurityLevel: L3\n')
        output=self.run_collector(True)
        self.assertIn('sensor_gyro NA reason=not_fitted',output)
        self.assertIn('sensor_events_light FAIL available=1 new_retained=0',output)
        self.assertIn('widevine_level FAIL vendor=widevine level=unknown',output)

    def test_comments_multiline_duplicates_and_bad_fields(self):
        self.xml.write_text('<!--\n'+self.xml.read_text()+'\n-->\n<MediaCodecs><MediaCodec name="c2.android.avc.encoder" /></MediaCodecs>')
        self.put('battery','level: 999999\nvoltage: PRIVATE\ntemperature: 999999\nstatus: 888888\nhealth: 999999\n')
        self.put('bluetooth_manager','enabled: true PRIVATE\nstate: ON PRIVATE\n')
        self.put('media.camera','Number of camera devices: 999 PRIVATE\nCamera ID: PRIVATE\n')
        output=self.run_collector()
        self.assertIn('media_codecs PASS declared=1 ',output)
        self.assertIn('hvenc FAIL declared=0 ',output)
        self.assertIn('hw_decoders FAIL declared=0 ',output)
        self.assertIn('battery_level=unknown',output)
        self.assertIn('battery_status=unknown',output)
        self.assertIn('bluetooth_adapter FAIL ',output)
        self.assertIn('camera_ids FAIL ',output)

    def test_overridden_battery_and_missing_rings_are_not_current_hal_evidence(self):
        self.put('battery','UPDATES STOPPED -- use reset to restart\n'+(self.data/'battery').read_text())
        self.put('sensorservice2','Sensor List:\nPRIVATE_UNRECOGNIZED_DUMP\n')
        self.put('media.drm','Widevine security level: L1\nWidevine security level: L3\n')
        output=self.run_collector(True)
        self.assertIn('health_fields FAIL override=1',output)
        self.assertIn('sensor_events_light FAIL available=0 new_retained=unknown',output)
        self.assertIn('widevine_level FAIL vendor=widevine level=unknown',output)

    def test_camera_ordinal_alternative_and_aidl_only(self):
        self.put('lshal','PRIVATE\n');self.put('lshal.rc','1')
        self.put('getprop','_a\n')
        self.put('service','1 android.hardware.gnss.IGnss/default: [android.hardware.gnss.IGnss]\n')
        self.put('media.camera','Number of camera devices: 2\n== Camera device 0 (v3.5) static information: ==\n== Camera device 1 (v3.5) static information: ==\n')
        output=self.run_collector(True)
        self.assertIn('slot_b FAIL value=a',output)
        self.assertIn('camera_ids PASS ',output)
        self.assertIn('gnss_hal PASS registered=1 hidl_query=1 aidl_query=0',output)
        self.assertIn('camera_hal FAIL registered=0 hidl_query=1 aidl_query=0',output)

    def test_aizen_real_formats_aidl_sensors_audio_and_missing_drm(self):
        self.put('lshal', 'android.hardware.media.c2@1.2::IComponentStore/default\n')
        self.put('service', ''.join(
            f'{i} android.hardware.{part}.{interface}/default: [android.hardware.{part}.{interface}]\n'
            for i, (part, interface) in enumerate((('bluetooth','IBluetoothHci'), ('gnss','IGnss'),
                ('sensors','ISensors'), ('thermal','IThermal'), ('health','IHealth'), ('vibrator','IVibrator'))))+
            '98 android.hardware.drm.ICryptoFactory/widevine: [android.hardware.drm.ICryptoFactory]\n'
            '99 drm.drmManager: [drm.IDrmManagerService]\n')
        text='Sensor List:\n'+''.join(
            f'0x{i:08x}) {name} | {vendor} | ver: 1 | type: android.sensor.{kind}({number}) |\n'
            for i,name,vendor,kind,number in (
                (11,'KXTJ3 Accelerometer Non-wakeup','Kionix','accelerometer',1),
                (12,'ak0991x Magnetometer Non-wakeup','AKM','magnetic_field',2),
                (13,'stk3b6x Ambient Light Non-wakeup','Sensortek','light',5),
                (14,'stk3b6x Proximity Wakeup','Sensortek','proximity',8)))
        self.put('sensorservice1', text+'Active sensors:\nPRIVATE\n')
        self.put('sensorservice2', text+'Active sensors:\nPRIVATE\n')
        self.put('media.audio_policy', 'Available output devices:\n  1. Earpiece\n    - type: 0x1 (Earpiece)\n'
            '  2. Speaker\n    - type: 0x2 (Speaker)\nAvailable input devices:\n'
            '  1. Built-In Mic\n    - type: 0x80000004 (Built-In Mic)\n'
            '  2. Back Mic\n    - type: 0x80000080 (Back Mic)\nHw Modules:\n'
            '  - module 1:\n    - type: 0x2 (Speaker)\nPRIVATE_AUDIO_ADDRESS\n')
        output=self.run_collector(True)
        for kind in ('bluetooth','gnss','sensors','thermal','health','vibrator'):
            self.assertIn(kind+'_hal PASS registered=1',output)
        for kind in ('accel','mag','light','proximity'):
            self.assertIn('sensor_'+kind+' PASS query=0 listed=1',output)
        for kind in ('gyro','step_counter','step_detector'):
            self.assertIn('sensor_'+kind+' NA ',output)
            self.assertIn('sensor_events_'+kind+' NA ',output)
        self.assertIn('sensor_step_counter NA reason=not_exposed_by_current_hal stock_pedometer=present',output)
        self.assertIn('audio_devices PASS query=0 outputs=2 inputs=2 modules=1',output)
        self.assertIn('drm_hal FAIL registered=0',output)
        self.assertIn('widevine_hal FAIL registered=0',output)


if __name__=='__main__':
    unittest.main(verbosity=2)

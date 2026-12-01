#!/usr/bin/env python3
"""Focused host-only checks. No real phone tools/environment are loaded."""
import importlib.util
import os
import json
import hashlib
import struct
import zipfile
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import aram_resize as resize
import aram_providers as providers
import make_a_ram as builder

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('plan',HERE/'aram_plan.py')
plan=importlib.util.module_from_spec(spec);spec.loader.exec_module(plan)
GOLDEN=Path('/home/user/A9-build/mainline/android/golden/super-lpdump.txt')


class HostChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(prefix='aram-bundle-test-',dir='/tmp')
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.bundle=Path(cls.tmp.name)
        boot=bytearray(2048);boot[:8]=b'ANDROID!';struct.pack_into('<I',boot,40,2)
        cmd=b'androidboot.slot_suffix=_a';boot[64:64+len(cmd)]=cmd
        images={'boot-los24-a-ram.img':bytes(boot),'vendor-los24-a-ram.img':b'vendor fixture','dtbo.img':b'dtbo fixture'}
        records={}
        for name,data in images.items():
            (cls.bundle/name).write_bytes(data)
            records[name]={'sha256':hashlib.sha256(data).hexdigest(),'size':len(data)}
        (cls.bundle/'MANIFEST.json').write_text(json.dumps({'schema':1,'profile':'los24-a-ram-milestone1','install_ready':False,'pending':['fixture pending'],'images':records}))

    def setUp(self):
        self.text=GOLDEN.read_text()
        self.sizes={'system_a':3145728000,'vendor_a':847532032}
        self.lp=plan.parse_lp(self.text)
        self.tables={n:'\n'.join(f'{s}-{e+1}: linear, 8:0 {p}' for s,e,p in self.lp['parts'][n]['extents']) for n in self.sizes}

    def test_compat_listener_attribute_assignment(self):
        original=b'(type a9ml_compat)\n'+b'(allow phhsu_daemon vendor_file (file (read)))\n'*9
        result=builder.trim_policy(original)
        self.assertEqual(result.count(b'(typeattributeset a9_eink_compat_domain (a9ml_compat))'),1)
        self.assertNotIn(b'phhsu_daemon',result)
        self.assertNotIn(b'(typeattribute a9_eink_compat_domain)',result)
        with self.assertRaises(ValueError):builder.trim_policy(original.replace(b'(type a9ml_compat)',b''))

    def test_ram_manifest_retains_everything_except_fcm_target(self):
        original = b'''<?xml version="1.0"?>
<!-- Preserve this example: <manifest target-level="8"> -->
<manifest version="9.0" type="device" target-level="8">
    <sepolicy><version>202504</version></sepolicy>
    <hal format="hidl"><name>android.hardware.camera.provider</name>
        <fqname>@2.4::ICameraProvider/legacy/0</fqname></hal>
</manifest>
'''
        for quote in (b'"', b"'"):
            data = original.replace(b'target-level="8">\n', b'target-level = '+quote+b'8'+quote+b'>\n')
            expected = data.replace(b'target-level = '+quote+b'8'+quote,
                                    b'target-level = '+quote+b'7'+quote)
            self.assertEqual(builder.ram_manifest(data), expected)
        for data in (b'<manifest type="device"/>',
                     b'<manifest type="framework" target-level="8"/>',
                     b'<manifest type="device" target-level="9"/>'):
            with self.subTest(data=data), self.assertRaises(ValueError):
                builder.ram_manifest(data)

    def test_vulkan_query_service_can_read_only_drm_metadata(self):
        # App/SF Vulkan worked with the daily policy, while cmd gpu executes
        # as gpuservice. Preserve the existing readers and the exact static
        # uevent permission; extend membership rather than generic sysfs access.
        retained = (b'(typeattribute a9ml_drm_metadata_reader)\n'
                    b'(typeattributeset a9ml_drm_metadata_reader (appdomain surfaceflinger_202504))\n'
                    b'(allow a9ml_drm_metadata_reader a9ml_sysfs_eink_uevent (file (read open getattr)))\n')
        original = (b'(type a9ml_compat)\n' + retained +
                    b'(allow phhsu_daemon vendor_file (file (read)))\n' * 9)
        policy = builder.trim_policy(original)
        self.assertIn(retained, policy)
        self.assertEqual(policy.count(
            b'(typeattributeset a9ml_drm_metadata_reader (gpuservice_202504))'), 1)
        self.assertNotIn(b'(allow gpuservice', policy)
        self.assertNotIn(b'(allow gpu_sphal_domain', policy)
        self.assertNotIn(b'vendor_default_prop', policy)

    def test_ram_wifi_admission(self):
        original = b'''[ "$(getprop ro.boot.slot_suffix)" = _b ] || exit 7
echo admitted
'''
        script = builder.ram_wifi_script(original).decode()
        with tempfile.TemporaryDirectory(prefix='aram-wifi-gate-', dir='/tmp') as td:
            mounts = Path(td)/'mounts'
            script = script.replace('/proc/mounts',str(mounts))
            cases = [('_a','1','/dev/block/ram0 /data ext4 rw 0 0\n',True),
                     ('_a','1','/dev/block/dm-9 /data f2fs rw 0 0\n',False),
                     ('_b','1','/dev/block/ram0 /data ext4 rw 0 0\n',False),
                     ('_a','0','/dev/block/ram0 /data ext4 rw 0 0\n',False),
                     ('_a','1','/dev/block/ram0 /data ext4 rw 0 0\n'*2,False)]
            for slot,aram,mount,expected in cases:
                mounts.write_text(mount)
                getprop = 'getprop() { case "$1" in ro.boot.slot_suffix) echo '+slot+';; *) echo '+aram+';; esac; }\n'
                r = subprocess.run(['bash','-c',getprop+script],capture_output=True,text=True)
                self.assertEqual(r.returncode==0,expected,(slot,aram,mount,r.stderr))
        with self.assertRaises(ValueError):builder.ram_wifi_script(b'no slot gate')

    def test_wifi_netlink_message_permissions(self):
        original=b'(type a9ml_compat)\n'+b'(allow phhsu_daemon vendor_file (file (read)))\n'*9
        policy=builder.trim_policy(original).decode()
        # Both ordinary nlmsg permission and the message allowlist are needed
        # when SYSTEM enables netlink_xperm. Preserve old permissions too.
        for socket,message in [('netlink_route_socket','0x10 0x12'),('netlink_tcpdiag_socket','0x14')]:
            self.assertIn(f'(allow a9_wifi_radio self ({socket} (nlmsg)))',policy)
            self.assertIn(f'(allowx a9_wifi_radio self (nlmsg {socket} ({message})))',policy)
        self.assertNotIn('(typepermissive a9_wifi_radio)',policy)

    def test_wifi_descriptor_churn_revalidates_new_capability(self):
        source=(HERE.parent/'mainline/wifi/coordinator-target.sh').read_bytes()
        text=builder.ram_wifi_controller(source).decode()
        functions=text[text.index('fd_record() {'):text.index('\nobserve() {')]
        with tempfile.TemporaryDirectory(prefix='aram-fds-',dir='/tmp') as td:
            root=Path(td)
            for case in ('admitted', 'foreign', 'churn', 'denied', 'lifetime'):
                with self.subTest(case=case):
                    proc=root/case; fds=proc/'123/fd'; fds.mkdir(parents=True)
                    with (fds/'20').open('wb') as firmware: firmware.truncate(3814580)
                    for fd in ('21','22'): (fds/fd).touch()
                    calls=proc/'calls'; calls.write_text('0')
                    body=functions.replace('/proc/',str(proc)+'/')
                    setup=r'''
set -eu
die() { echo "$*" >&2; exit 1; }
kmsg_note() { :; }
freshness() { [ "$CASE" != lifetime ]; }
access_flags() { return 0; }
readlink() { echo /vendor/firmware/qcom/sm6115/hisense/hlte556n/wlanmdsp.mbn; }
stat() {
    if [ "$1 $2" = '-L -c' ]; then
        count=$(cat "$CALLS"); count=$((count+1)); echo "$count" > "$CALLS"
        if [ "$CASE" = denied ]; then echo 'Permission denied' >&2; return 1; fi
        command stat "$@"
        if [ "$count" = 1 ]; then
            case "$CASE" in
                admitted|lifetime) ln "$FD/21" "$FD/23";;
                foreign) touch "$FD/23";;
            esac
        fi
        if [ "$CASE" = churn ]; then mkfifo "$FD/$((count+30))"; fi
    elif [ "$1 $2 $3" = '-L -f -c' ]; then echo tmpfs
    else command stat "$@"; fi
}
pid=123; role=tqftpserv
'''
                    env=dict(os.environ,CASE=case,CALLS=str(calls),FD=str(fds))
                    run=subprocess.run(['bash','-c',setup+body+'\ndescriptors\n'],
                                       env=env,capture_output=True,text=True,timeout=5)
                    self.assertEqual(run.returncode==0,case=='admitted',run.stderr)
                    count=int(calls.read_text())
                    self.assertEqual(count,5 if case=='churn' else 2 if case in ('admitted','foreign') else 1)
                    if case=='foreign': self.assertIn('outside fixed admitted inodes',run.stderr)
                    if case=='churn': self.assertIn('did not settle',run.stderr)
        with self.assertRaises(ValueError): builder.ram_wifi_controller(b'no controller')

    def test_wifi_country_waits_for_readback_and_stops_on_fault(self):
        source=(HERE.parent/'mainline/wifi/coordinator-target.sh').read_bytes()
        text=builder.ram_wifi_controller(source).decode()
        function=text[text.index('session_regulatory() {'):text.index('\n# Evidence that must survive')]
        with tempfile.TemporaryDirectory(prefix='aram-reg-',dir='/tmp') as td:
            root=Path(td); country=root/'country'; country.write_text('US\n')
            function=function.replace('/vendor/etc/a9-wifi/session/country',str(country))
            setup=r'''
set -eu
die() { echo "$*" >&2; exit 1; }
clock_now() { clock_value=$now; }
monitors() { [ "$CASE" != monitor ]; }
sleep() { now=$((now+1)); }
dmesg() { :; }
wlan_mac_filter() { cat; }
timeout() {
    shift 5
    if [ "$1 $2" = 'reg get' ]; then
        n=$(cat "$D/reads"); n=$((n+1)); echo "$n" > "$D/reads"
        [ "$CASE" != unreadable ] || return 1
        if [ "$CASE" = delayed ] && [ "$n" -ge 3 ]; then echo 'country US: DFS-FCC'
        else echo 'country 00: DFS-UNSET'; fi
    fi
}
now=0; TOOLS=/fake; m="$D/modem"
'''
            for case in ('delayed','wrong','unreadable','modem','monitor'):
                with self.subTest(case=case):
                    out=root/case; (out/'modem').mkdir(parents=True)
                    (out/'modem/state').write_text('offline' if case=='modem' else 'running')
                    (out/'reads').write_text('0')
                    run=subprocess.run(['bash','-c',setup+function+'\nsession_regulatory\n'],
                        env=dict(os.environ,D=str(out),CASE=case),capture_output=True,text=True,timeout=5)
                    self.assertEqual(run.returncode==0,case=='delayed',run.stderr)
                    self.assertEqual(int((out/'reads').read_text()),
                                     {'delayed':3,'wrong':10,'unreadable':1,'modem':0,'monitor':0}[case])
                    if case=='wrong': self.assertIn('10-second timeout',run.stderr)

    def test_wifi_library_path_is_exec_scoped(self):
        rc = (HERE.parent/'mainline/wifi/android/a9-wifi-android.rc').read_bytes()
        original = (HERE.parent/'mainline/wifi/android/a9ml-wifi-android-start.sh').read_bytes()
        # The pinned daily launcher also waits for readiness on its early HAL
        # start. Exercise repeated property reads, not just the ready fast path.
        original = original.replace(
            b'[ "$(/system/bin/getprop vendor.a9ml.wifi.android.ready)" = 1 ] || exit 1',
            b'while [ "$(/system/bin/getprop vendor.a9ml.wifi.android.ready)" != 1 ]; do\n'
            b'    /system/bin/sleep 1\ndone')
        clean_rc, script = builder.ram_wifi_android(rc, original)
        self.assertNotIn(b'setenv LD_LIBRARY_PATH',clean_rc)
        self.assertEqual(rc.count(b'setenv LD_LIBRARY_PATH'),3)
        self.assertEqual(script.count(b'LD_LIBRARY_PATH='),3)
        with tempfile.TemporaryDirectory(prefix='aram-wifi-exec-',dir='/tmp') as td:
            root=Path(td); calls=root/'calls'; count=root/'count'; phy=root/'phy';phy.mkdir()
            prop=root/'getprop'; delay=root/'sleep'; binary=root/'native'
            prop.write_text('''#!/bin/sh
[ -z "${LD_LIBRARY_PATH-}${LD_PRELOAD-}" ] || exit 99
case "$1" in
  ro.a9ml.wifi.android) echo "$ENABLED" ;;
  vendor.a9ml.wifi.android.ap) echo "$AP" ;;
  *) n=$(cat "$COUNT"); n=$((n+1)); echo "$n" > "$COUNT"
     if [ "$n" -gt 1 ]; then echo 1; else echo 0; fi ;;
esac
''')
            delay.write_text('#!/bin/sh\n[ -z "${LD_LIBRARY_PATH-}${LD_PRELOAD-}" ] || exit 99\n')
            binary.write_text('#!/bin/sh\nprintf "%s\\n" "$LD_LIBRARY_PATH" "$@" > "$CALLS"\n')
            for p in (prop,delay,binary):p.chmod(0o755)
            text=script.decode().replace('/system/bin/getprop',str(prop)).replace('/system/bin/sleep',str(delay))
            text=text.replace('/sys/class/net/wlan0/phy80211',str(phy))
            for name in ('android.hardware.wifi-service','wpa_supplicant','hostapd'):
                text=text.replace('/vendor/bin/hw/'+name,str(binary))
            env=dict(os.environ,ENABLED='1',AP='1',COUNT=str(count),CALLS=str(calls))
            env.pop('LD_LIBRARY_PATH',None);env.pop('LD_PRELOAD',None)
            for role in ('hal','supplicant','hostapd'):
                count.write_text('0');calls.unlink(missing_ok=True)
                r=subprocess.run(['bash','-c',text,'wifi-start',role],env=env,capture_output=True,text=True,timeout=5)
                self.assertEqual(r.returncode,0,r.stderr)
                lines=calls.read_text().splitlines()
                directory='hal' if role=='hal' else 'supplicant'
                self.assertEqual(lines[0],'/vendor/lib64/a9-wifi/'+directory+':/vendor/lib64')
                self.assertEqual(lines[1:],['-Dnl80211','-O/data/vendor/wifi/wpa/sockets',
                    '-m/vendor/etc/wifi/p2p_supplicant.conf','-g@android:wpa_wlan0'] if role=='supplicant' else [])
                self.assertGreater(int(count.read_text()),1)
            for args,enabled,ap,exists in [(['bad'],'1','1',True),(['hal'],'0','1',True),
                                          (['hostapd'],'1','0',True),(['hal'],'1','1',False)]:
                count.write_text('1');calls.unlink(missing_ok=True)
                if not exists:phy.rmdir()
                r=subprocess.run(['bash','-c',text,'wifi-start',*args],env=dict(env,ENABLED=enabled,AP=ap),capture_output=True,timeout=5)
                self.assertEqual(r.returncode,1)
                self.assertFalse(calls.exists())
        with self.assertRaises(ValueError):builder.ram_wifi_android(rc,b'no exec targets')

    def test_camera_loader_diagnostics_and_modules(self):
        original=(HERE.parent/'mainline/cameras/camera-load.sh').read_bytes()
        script=builder.ram_camera_script(original).decode()
        self.assertIn('exec > /dev/kmsg 2>&1',script)
        self.assertNotIn('>> /dev/kmsg',script)
        with tempfile.TemporaryDirectory(prefix='aram-camera-',dir='/tmp') as td:
            root=Path(td)
            for path in ('dev/media0','dev/v4l-subdev0','dev/video0'):
                target=root/path;target.parent.mkdir(exist_ok=True);target.touch()
            for sensor in ('rear@10','front@20'):
                (root/'proc/device-tree/soc@0/cci@5c1b000/i2c-bus@0'/sensor).mkdir(parents=True)
            script=script.replace('/dev/',str(root/'dev')+'/').replace('/proc/device-tree/',str(root/'proc/device-tree')+'/').replace('/sys/module/',str(root/'sys/module')+'/')
            log=root/'loaded'
            # Exercise the actual generated loader, including set -e on an
            # insmod failure. All kernel/proc/device paths point at fixtures.
            for failed in ('','qcom-camss'):
                log.write_text('')
                prefix='insmod() { basename "$1" >> '+str(log)+'; [ "$1" != /vendor/lib/modules/'+failed+'.ko ]; }\n'
                result=subprocess.run(['bash','-c',prefix+script],capture_output=True,text=True)
                self.assertEqual(result.returncode,1 if failed else 0)
                loaded=log.read_text().splitlines()
                self.assertIn('s5k3l6-a9.ko',loaded)
                self.assertIn('hi556-a9.ko',loaded)
                self.assertEqual(loaded[-1],'qcom-camss.ko')
                self.assertIn('insmod', (root/'dev/kmsg').read_text())

    def test_bootstrap_and_kept_hardware(self):
        source = 'on early-fs\n    mkdir /config\n    mount tmpfs tmpfs /data\n\nservice a9ml_usb /system/bin/sh\n    disabled\n'
        hardware = builder.new_hardware(source)
        for service in ('vendor.power-default','vendor.power.stats-default','vendor.memtrack-default'):
            self.assertIn('    start '+service,hardware)
        for rc in ('init.a9-sensors.rc','init.a9-bluetooth.rc','init.a9-bt-hal.rc',
                   'init.a9ml-wifi-android.rc','init.a9ml-wifi-session.rc',
                   'init.a9-audio-output.rc','init.a9ml-video.rc'):
            self.assertNotIn(rc,builder.REMOVE_RC)
        self.assertNotIn('android.hardware.wifi',builder.REMOVE_HAL)
        self.assertIn('init.a9ml-stock-radio.rc',builder.REMOVE_RC)

    def test_audio_startup_waits_for_card_and_uses_confined_domain(self):
        original = (HERE.parent/'mainline/audio/output/init.a9-audio-output.rc').read_bytes()
        rc = builder.ram_audio_rc(original).decode()
        self.assertIn('seclabel u:r:a9ml_audio:s0',rc)
        self.assertNotIn('phhsu_daemon',rc)
        self.assertIn('service vendor.audio-hal-aidl /vendor/bin/hw/android.hardware.audio.service-aidl.a9\n    disabled\n',rc)
        self.assertIn('on property:vendor.a9.sensors.ready=1 && property:vendor.a9.audio.ready=0',rc)
        self.assertIn('on property:vendor.a9.audio.ready=1\n    restart vendor.audio-hal-aidl',rc)
        for setting in ('LD_LIBRARY_PATH /vendor/lib64/a9-audio',
                        'LD_PRELOAD /vendor/lib64/a9-audio/liba9audioroute.so',
                        'seclabel u:r:hal_audio_default:s0'):
            self.assertIn(setting,rc)
        with self.assertRaises(ValueError):builder.ram_audio_rc(original.replace(b'phhsu_daemon',b'unknown'))
        with tempfile.TemporaryDirectory(prefix='aram-audio-load-',dir='/tmp') as td:
            root=Path(td); log=root/'calls'
            pcm=root/'pcm';pcm.symlink_to('/dev/null')
            script=(HERE.parent/'mainline/audio/output/a9-audio-load.sh').read_text()
            script=script.replace('/dev/snd/pcmC0D0p',str(pcm))
            script=script.replace('/vendor/bin/a9ml-audio.sh','modules').replace('/vendor/bin/a9-audio-ctl','control')
            for failed in ('','modules','card'):
                log.write_text('')
                prefix=('setprop() { echo "$*" >> '+str(log)+'; }\n'
                        'modules() { echo "modules $*" >> '+str(log)+'; '+('return 1' if failed=='modules' else ':')+'; }\n'
                        'control() { echo "control $*" >> '+str(log)+'; '+('return 1' if failed=='card' else ':')+'; }\n'
                        'sleep() { :; }\n')
                result=subprocess.run(['bash','-c',prefix+script],capture_output=True,text=True)
                self.assertEqual(result.returncode,1 if failed else 0,result.stderr)
                calls=log.read_text()
                self.assertIn('modules load',calls)
                self.assertEqual('vendor.a9.audio.ready 1' in calls,not failed)
                self.assertNotIn('speaker',calls)
                self.assertNotIn('play',calls)
                if not failed:self.assertLess(calls.index('control '),calls.index('vendor.a9.audio.ready 1'))

    def test_video_startup_requires_decoder_and_preserves_encoder(self):
        script=(HERE.parent/'mainline/video/codec2/vendor/bin/a9-video-start').read_text()
        with tempfile.TemporaryDirectory(prefix='aram-video-start-',dir='/tmp') as td:
            root=Path(td);log=root/'calls'
            for i,name in enumerate(('venus-decoder','venus-encoder')):
                node=root/'sys'/('video'+str(i));node.mkdir(parents=True)
                (node/'name').write_text(name)
                dev=root/'dev'/node.name;dev.parent.mkdir(exist_ok=True);dev.symlink_to('/dev/null')
            script=script.replace('/sys/class/video4linux/',str(root/'sys')+'/').replace('/dev/',str(root/'dev')+'/')
            script=script.replace('/vendor/bin/a9-video-load','modules')
            for failed in ('','modules','decoder'):
                log.write_text('')
                (root/'sys/video0/name').write_text('camera' if failed=='decoder' else 'venus-decoder')
                prefix=('setprop() { echo "$*" >> '+str(log)+'; }\n'
                        'modules() { '+('return 1' if failed=='modules' else ':')+'; }\n'
                        'chown() { echo "chown $*" >> '+str(log)+'; }\n'
                        'chmod() { echo "chmod $*" >> '+str(log)+'; }\n'
                        'sleep() { :; }\n')
                result=subprocess.run(['bash','-c',prefix+script],capture_output=True,text=True)
                self.assertEqual(result.returncode,1 if failed else 0,result.stderr)
                self.assertEqual('vendor.a9.video.ready 1' in log.read_text(),not failed)
                if not failed:
                    self.assertIn('decoder=1 encoder=1',result.stderr)
                    self.assertIn('chmod 0660 '+str(root/'dev/video1'),log.read_text())

    def test_inplace_fit_and_live_table(self):
        r=plan.check_lp(self.text,self.text,self.sizes,self.tables,'8:0')
        self.assertTrue(r['b_extents_preserved'])
        self.assertGreater(r['remaining_bytes'],0)

    def test_metadata_extent_and_target_refusals(self):
        cases=[(self.text.replace('linear super 6146048','linear super 2048',1),self.text,self.sizes,self.tables,'8:0'),
               (self.text,self.text,{'system_b':1,'vendor_a':1},self.tables,'8:0'),
               (self.text,self.text,{'system_a':20*1024**3,'vendor_a':1},self.tables,'8:0'),
               (self.text,self.text,self.sizes,self.tables,'8:1')]
        for args in cases:
            with self.subTest(args=str(args[2])):
                with self.assertRaises(ValueError): plan.check_lp(*args)
        overlap=self.text.replace('linear super 6146048','linear super 2048',1)
        with self.assertRaises(ValueError):plan.check_lp(overlap,overlap,self.sizes)
        wrong=dict(self.tables);wrong['vendor_a']=wrong['vendor_a'].replace('14653440','16910336')
        with self.assertRaises(ValueError):plan.check_lp(self.text,self.text,self.sizes,wrong,'8:0')

    def test_preparatory_bundle_refuses_ready(self):
        records,m=plan.bundle(self.bundle)
        self.assertFalse(m['install_ready'])
        self.assertNotIn('SYSTEM',records)
        with self.assertRaises(ValueError):plan.bundle(self.bundle,True)

    def test_growth_and_all_slot_b_preservation(self):
        with tempfile.TemporaryDirectory(prefix='aram-resize-',dir='/tmp') as td:
            td=Path(td); before=td/'before';after=td/'after';before.mkdir();after.mkdir()
            for i in range(3): (before/f'lp{i}.txt').write_text(self.text)
            (before/'snapshot.txt').write_text('Update state: none\n')
            old=self.lp['parts']['system_a']['size']; size=old+16*1024**2
            result=resize.plan(before,size,self.sizes['vendor_a'])
            self.assertTrue(result['grow']);target=result['system_a_bytes']
            import re
            text=self.text
            for name in ('product_a','system_ext_a'):
                text=re.sub(r'  Name: '+name+r'\n.*?(?=------------------------)', '',text,flags=re.S)
            last=self.lp['parts']['system_a']['extents'][-1]
            text=text.replace(f'{last[0]} .. {last[1]} linear super {last[2]}',f'{last[0]} .. {last[1]+(target-old)//512} linear super {last[2]}',1)
            for i in range(3): (after/f'lp{i}.txt').write_text(text)
            self.assertTrue(resize.unchanged_b(before,after,target)['b_records_identical'])
            (after/'lp2.txt').write_text(text.replace('linear super 6146048','linear super 6146049',1))
            with self.assertRaises(ValueError):resize.unchanged_b(before,after,target)
            (after/'lp2.txt').write_text(text)
            (after/'lp1.txt').write_text(text.replace('Metadata slot count: 3','Metadata slot count: 2'))
            with self.assertRaises(ValueError):resize.unchanged_b(before,after,target)
            # Dropping an advertised slot must not make its B records disappear
            # from the before/after comparison, even when the others agree.
            (after/'lp2.txt').unlink()
            for i in range(2):
                (after/f'lp{i}.txt').write_text(text.replace('Metadata slot count: 3','Metadata slot count: 2'))
            with self.assertRaises(ValueError):resize.unchanged_b(before,after,target)
            with self.assertRaises(ValueError):resize.plan(before,20*1024**3,1)
            for status in ('Update state: merging\n','Update state: none\nSnapshot: system_b\n','',
                           'Read state file failed: Input/output error\nUpdate state: none\n',
                           'Unable to parse state file as SnapshotUpdateStatus, using the old format\nUpdate state: none\n'):
                with self.assertRaises(ValueError):resize.snapshot_clear(status,self.text)
            with self.assertRaises(ValueError):resize.snapshot_clear('Update state: none\n',self.text.replace('Attributes: readonly','Attributes: readonly,updated',1))

    def test_provider_collection_and_dependency_refusal(self):
        with tempfile.TemporaryDirectory(prefix='aram-provider-test-',dir='/tmp') as td:
            td=Path(td);vendor=td/'vendor'
            def put(rel,data):
                p=td/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);return p
            put('system/etc/llndk.libraries.txt',b'libc.so\n')
            policy=b'(type hal_keymint_default_exec)\n'
            put('vendor/etc/selinux/vendor_sepolicy.cil',policy)
            put('vendor/etc/selinux/vendor_file_contexts',b'/vendor(/.*)? u:object_r:vendor_file:s0\n')
            key=put('vendor/bin/hw/'+providers.KM,b'fake-elf-keymint')
            put('vendor/etc/init/'+providers.KM+'.rc',('service vendor.keymint /vendor/bin/hw/'+providers.KM+'\n').encode())
            for name in ('keymint','sharedsecret','secureclock'):
                put('vendor/etc/vintf/manifest/android.hardware.security.'+name+'-service.xml',b'<manifest version="1.0" type="device"/>')
            put('vendor/lib64/libnew.so',b'fake-elf-libnew')
            content={'etc/selinux/vendor_sepolicy.cil':policy,'etc/selinux/vendor_file_contexts':b'', 'lib64/libretained.so':b'fake-elf-retained'}
            inspect=lambda p: {providers.KM:['libnew.so','libc.so'],'libnew.so':['libretained.so']}.get(p.name,[])
            with mock.patch.object(providers,'needed',side_effect=inspect):
                changes,labels,proof=providers.collect(td,None,set(content),lambda b,p:content[p],True)
            self.assertIn('lib64/libnew.so',changes)
            self.assertEqual(labels['bin/hw/'+providers.KM]['label'],'u:object_r:hal_keymint_default_exec:s0')
            self.assertFalse(proof['gatekeeper'])
            self.assertEqual({d['origin'] for d in proof['dependencies']},{'injected vendor','retained vendor','LLNDK'})
            with mock.patch.object(providers,'needed',return_value=['libmissing.so']):
                with self.assertRaises(ValueError):providers.collect(td,None,set(content),lambda b,p:content[p],True)
            with self.assertRaises(ValueError):providers.needed(key)
            # Real debugfs round trip through a small synthetic ext4 APEX;
            # provider ELF dependency names remain mocked above.
            policy+=b'(type hal_gatekeeper_default_exec)\n'
            content['etc/selinux/vendor_sepolicy.cil']=policy
            put('vendor/etc/selinux/vendor_sepolicy.cil',policy)
            payload_root=td/'payload-root';payload_root.mkdir()
            exe=payload_root/'bin/hw/android.hardware.gatekeeper-service.nonsecure'
            exe.parent.mkdir(parents=True);exe.write_bytes(b'fake-gatekeeper');exe.chmod(0o755)
            for rel in ('etc/android.hardware.gatekeeper-service.nonsecure.rc','etc/vintf/android.hardware.gatekeeper-service.nonsecure.xml','etc/vintf/android.hardware.security.sharedsecret-gatekeeper.xml'):
                f=payload_root/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_text('fixture')
            payload=td/'fixture.img'
            subprocess.run(['mke2fs','-q','-t','ext4','-F','-d',str(payload_root),str(payload),'8192'],check=True,capture_output=True)
            label=td/'label';label.write_bytes(b'u:object_r:hal_gatekeeper_default_exec:s0\0')
            subprocess.run(['debugfs','-w','-R','ea_set -f '+str(label)+' /bin/hw/'+exe.name+' security.selinux',str(payload)],check=True,capture_output=True)
            apex=vendor/'apex'/(providers.GK+'.apex');apex.parent.mkdir()
            with zipfile.ZipFile(apex,'w',compression=zipfile.ZIP_DEFLATED) as z:z.write(payload,'apex_payload.img')
            with mock.patch.object(providers,'needed',side_effect=inspect):
                changes,labels,proof=providers.collect(td,None,set(content),lambda b,p:content[p],False)
            self.assertEqual(changes['apex/'+apex.name],apex.read_bytes())
            self.assertTrue(proof['gatekeeper'])

    def test_check_only_fake_phone_tripwires(self):
        # Use the standard fake-tool pattern: every possible device executable
        # is a failing sentinel. Check-only must not call even one of them.
        with tempfile.TemporaryDirectory(prefix='aram-fake-',dir='/tmp') as td:
            td=Path(td);called=td/'CALLED'
            for name in ('adb','fastboot','edl'):
                f=td/name;f.write_text('#!/bin/sh\necho called >> "'+str(called)+'"\nexit 99\n');f.chmod(0o755)
            env={**os.environ,'PATH':str(td)+':'+os.environ['PATH'],'ADB':str(td/'adb'),'FB':str(td/'fastboot'),'EDL':str(td/'edl')}
            r=subprocess.run(['bash',str(HERE/'install-a-ram.sh'),'--bundle',str(self.bundle)],env=env,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertFalse(called.exists())
            bad=subprocess.run(['bash',str(HERE/'install-a-ram.sh'),'--target','vendor_b'],env=env,capture_output=True,text=True)
            self.assertNotEqual(bad.returncode,0)
            self.assertFalse(called.exists())


if __name__=='__main__':unittest.main()

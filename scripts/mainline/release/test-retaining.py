#!/usr/bin/env python3
"""Focused retaining-image checks; fake sysfs/processes, no phone operations."""
import importlib.util
import os
from pathlib import Path
import re
import hashlib
import shutil
import subprocess as sp
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('retain', HERE/'retaining.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
ROOT = HERE.parent


class Retaining(unittest.TestCase):
    def test_boot_only_commandline_changes(self):
        p = Path('/home/user/A9-build/mainline/integ-20261027-42/boot.img')
        old = p.read_bytes(); new = m.commandline(old)
        self.assertEqual(new[1632:], old[1632:])
        self.assertEqual(new[576:608], old[576:608])
        tokens = (new[64:576].split(b'\0')[0]+b' '+new[608:1632].split(b'\0')[0]).split()
        self.assertIn(b'a9_deadline=0', tokens); self.assertIn(b'qcom_pon.beacon=0', tokens)
        self.assertNotIn(b'a9_deadline=300', tokens)
        self.assertIn(b'enforcing=1', new[64:576].split(b'\0')[0].split())

    def test_init_retains_adb_and_crypto_removes_timers(self):
        text = '''on init
    write /metadata/securize_disable 1
    start a9ml_deadman
    start adbd
    setprop sys.usb.config adb
    write /sys/module/qcom_pon/parameters/beacon 2
on post-fs-data
    copy /vendor/etc/adb_keys /data/misc/adb/adb_keys
    write /sys/power/wake_lock a9ml_test_awake
    exec_background u:r:a9ml_rootsh:s0 root -- settings put global stay_on_while_plugged_in 7
service a9ml_deadman /vendor/bin/a9ml-deadman.sh
    oneshot
service a9ml_wrapped_mount /vendor/bin/a9ml-wrapped-start.sh
    seclabel u:r:a9ml_rootsh:s0
'''
        new = m.init_rc(text)
        for token in ['start adbd', 'sys.usb.config adb', '/metadata/securize_disable',
                      'copy /vendor/etc/adb_keys', 'service a9ml_wrapped_mount']:
            self.assertIn(token, new)
        for token in ['a9ml_deadman','a9ml_test_awake','stay_on_while_plugged_in','beacon 2']:
            self.assertNotIn(token, new)

    def test_wifi_serves_after_old_four_hour_expiry(self):
        old = (ROOT/'wifi/coordinator-target.sh').read_text(); new = m.wifi_controller(old)
        body = new.split('    --session-body)\n',1)[1].split('        while :; do\n',1)[1]
        body = body.split('        read -r session_end_reason',1)[0]
        # Exercise the actual serving loop at an uptime far past the old cap.
        # The synthetic stop request ends it; no MPSS or real properties exist.
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); (d/'state').write_text('running\n'); (d/'recovery').write_text('disabled\n')
            for name in ('rmtfs.trace','rmtfs.log'):
                (d/name).write_bytes(b'x'*(1048576+4096))
            code='''set -eu
D="$1"; m="$1"; ROLES=rmtfs
monitors() { return 0; }
clock_now() { clock_value=90000; }
die() { echo "$*" >&2; exit 1; }
getprop() { if [ -e "$D/loop-ran" ]; then echo 1; else echo 0; fi; }
sleep() { touch "$D/loop-ran"; }
# Model the small device RAM filesystem, not the host's multi-GB free count
# (which can overflow Android mksh arithmetic on this unrelated fixture).
stat() { if [ "$1" = -f ]; then echo '16384 4096'; else command stat "$@"; fi; }
while :; do
'''+body+'''test "$(cat "$D/session-end")" = requested
test -e "$D/loop-ran"
test "$(stat -c %s "$D/rmtfs.trace")" -lt 1048576
test "$(stat -c %s "$D/rmtfs.log")" -lt 1048576
'''
            sr=Path('/home/user/A9-build/mainline/adsp/review77/manifest-sysroot/system')
            qemu='/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'
            sp.run([qemu,'-L','/',str(sr/'bin/linker64'),str(sr/'bin/sh'),
                    '-c',code,'test',str(d)], env=dict(os.environ,LD_LIBRARY_PATH=str(sr/'lib64')),
                   check=True,timeout=10)
            (d/'loop-ran').unlink()
            (d/'rmtfs.log').write_bytes(b'A9_WIFI_FAULT\n'+b'x'*(1048576+4096))
            bad=sp.run([qemu,'-L','/',str(sr/'bin/linker64'),str(sr/'bin/sh'),
                        '-c',code,'test',str(d)],env=dict(os.environ,LD_LIBRARY_PATH=str(sr/'lib64')),
                       stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=10)
            self.assertNotEqual(bad.returncode,0, 'rotation must never erase a fault')
            (d/'controller.sh').write_text(new)
            sp.run(['bash','-n',str(d/'controller.sh')],check=True)
        self.assertNotIn('sys.powerctl reboot,bootloader', new)
        self.assertNotIn('why=total-trial-240s-deadline', new)
        self.assertNotIn('bounded_until "$end" --session-body', new)

    def test_bounded_append_logging_and_unchanged_native_admission(self):
        old = (ROOT/'wifi/coordinator-target.sh').read_text(); new=m.wifi_controller(old)
        self.assertIn('"$TOOLS/strace" -A --kill-on-exit', new)
        self.assertIn('cat >> "$D/$role.log"', new)
        self.assertIn('companion reported fault', new)
        for name,next_name in [('firmware_gate','adsp_edge'), ('release_prepare','release_check')]:
            # Admission/capabilities and the one MPSS start-release protocol
            # must not be relaxed by removing the daily session time limit.
            begin=old.index(name+'()'); end=old.index(next_name+'()',begin)
            self.assertIn(old[begin:end], new)

    def test_daily_boot_and_lazy_startup(self):
        # Execute the rendered production gate, not a second implementation.
        ctl = m.wifi_controller((ROOT/'wifi/coordinator-target.sh').read_text())
        self.assertNotIn('init.svc.wpa_supplicant', ctl)
        rc = m.wifi_boot_rc(m.init_rc((ROOT/'wifi/a9-wifi.rc').read_text()))
        self.assertIn('on boot && property:ro.vendor.a9ml.retain=1 && property:vendor.a9.data.ready=1', rc)
        self.assertIn('exec_start a9ml_wifi_firmware\n    setprop vendor.a9ml.wifi.session.state armed\n    start a9ml_wifi_session', rc)
        android = m.wifi_android_rc((ROOT/'wifi/android/a9-wifi-android.rc').read_text())
        self.assertNotIn('start wpa_supplicant', android)
        self.assertIn('interface aidl android.hardware.wifi.supplicant.ISupplicant/default', android)
        self.assertIn('stop wpa_supplicant', android)
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp); mounts = d/'mountinfo'
            # An early framework request must wait until coordinator readiness,
            # never set readiness or invoke a privileged owner from the HAL UID.
            wrapper = m.wifi_android_starter((ROOT/'wifi/android/a9ml-wifi-android-start.sh').read_text())
            wrapper = wrapper.replace('/system/bin/getprop','getprop').replace('/system/bin/sleep','sleep').replace('/system/bin/log','log')
            wrapper = wrapper.replace('/sys/class/net/wlan0/phy80211',str(d))
            wrapper = wrapper.replace('/vendor/bin/hw/android.hardware.wifi-service',shutil.which('true'))
            prefix = '''n=0
getprop() { case "$1" in ro.a9ml.wifi.android) echo 1;;
vendor.a9ml.wifi.android.ready) [ "$n" -ge "$READY_AT" ] && echo 1 || echo 0;; esac; }
sleep() { n=$((n+1)); }
log() { echo radio-not-ready >&2; }
'''
            for ready_at, ok in [('3',True),('301',False)]:
                run = sp.run(['sh','-c',prefix+wrapper,'fixture','hal'],
                    env=dict(os.environ,READY_AT=ready_at),capture_output=True,text=True)
                self.assertEqual(run.returncode == 0,ok,run.stderr)

    def test_radio_release_does_not_require_framework_supplicant(self):
        old=(ROOT/'wifi/coordinator-target.sh').read_text()
        new=m.wifi_controller(old)
        def readiness(code):
            body=code.split('        setprop vendor.a9ml.wifi.android.ready 1\n',1)[1].split('        echo session >',1)[0]
            return '''set -eu
getprop() { case "$1" in init.svc.vendor.a9ml_wifi_hal) echo running;; *) echo stopped;; esac; }
die() { exit 8; }
cut() { echo 0; }
sleep() { exit 8; }
'''+body
        self.assertNotEqual(sp.run(['sh','-c',readiness(old)]).returncode,0)
        self.assertEqual(sp.run(['sh','-c',readiness(new)]).returncode,0)

    def test_existing_helper_retains_b_and_never_returns_a(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); scripts=d/'scripts'; target=scripts/'mainline/release'; target.mkdir(parents=True)
            android=scripts/'mainline/android'; android.mkdir()
            shutil.copyfile(ROOT/'android/android-boot.sh',android/'android-boot.sh')
            shutil.copyfile(HERE/'flash-retaining-b.sh',target/'flash-retaining-b.sh')
            env=dict(os.environ,A9_TEST_LOG=str(d/'calls'))
            # Every device effect is replaced; production helper uses a fake env.
            adb=d/'fake-adb'; fb=d/'fake-fastboot'
            adb.write_text('''#!/usr/bin/env bash
echo "adb $*" >> "$A9_TEST_LOG"
case "$*" in
  'shell getprop ro.boot.slot_suffix') echo _a;;
  *'head -c'*'system_b'*) echo "$A9_TEST_SYSTEM_SHA";;
  *'head -c'*'vendor_b'*) echo "$A9_TEST_VENDOR_SHA";;
  push*)
    # A real transfer must receive a regular resolved file, not the bundle link.
    [ ! -L "$2" ] && [ -f "$2" ] || exit 23
    [ "${A9_TEST_FAIL_PUSH:-0}" != 1 ] || exit 17;;
esac
''')
            fb.write_text('''#!/usr/bin/env bash
echo "fastboot $*" >> "$A9_TEST_LOG"
if [ "$*" = "flash boot_b $A9_TEST_BOOT_TARGET" ] && [ "${A9_TEST_FAIL_BOOT:-0}" = 1 ]; then exit 19; fi
''')
            adb.chmod(0o700); fb.chmod(0o700)
            (scripts/'a9-env.sh').write_text(f'ADB={adb}\nFB={fb}\n'+'''
a9_usb_lock() { :; }
a9_adb_state() { echo recovery; }
a9_wait_stable() { :; }
a9_wait_fastboot() { :; }
''')
            twrp=scripts/'twrp.sh'; twrp.write_text('#!/usr/bin/env bash\necho "twrp $*" >> "$A9_TEST_LOG"\n');twrp.chmod(0o700)
            boot=bytearray(4096);boot[:8]=b'ANDROID!';boot[40:44]=(2).to_bytes(4,'little')
            cmd=b'a9_deadline=0 qcom_pon.beacon=0 enforcing=1'
            boot[64:64+len(cmd)]=cmd
            args=['bash',str(android/'android-boot.sh'),'--retain']
            images=d/'image targets'; images.mkdir()
            for name,data in [('boot',boot),('system',b'fixture-system'),('vendor',b'fixture-vendor'),('dtbo',b'fixture-dtbo')]:
                target_image=images/(name+'.img'); target_image.write_bytes(data)
                p=d/(name+'.img'); p.symlink_to(target_image.relative_to(d))
                h=hashlib.sha256(data).hexdigest()
                p.with_suffix('.img.sha256').write_text(h+'  '+p.name+'\n')
                env['A9_TEST_'+name.upper()+'_SHA']=h;args+=['--'+name,str(p)]
            env['A9_TEST_BOOT_TARGET']=str(images/'boot.img')
            sp.run(args,env=env,check=True,stdout=sp.DEVNULL)
            self.assertFalse((d/'calls').exists(), 'offline mode must not source device env')
            sp.run(args+['--write'],env=env,check=True,stdout=sp.DEVNULL)
            calls=(d/'calls').read_text()
            for token in ['mapper/system_b','mapper/vendor_b','fastboot flash boot_b',
                          'fastboot flash dtbo_b','fastboot set_active b','fastboot reboot']:
                self.assertIn(token,calls)
            self.assertNotIn('set_active a',calls);self.assertNotIn('format data',calls)
            for name in ('system','vendor'):
                target_image=images/(name+'.img'); size=target_image.stat().st_size
                self.assertIn(f'adb push {target_image} /tmp/a9-retaining.img',calls)
                self.assertIn(f'/dev/block/mapper/{name}_b) -ge {size}',calls)
                self.assertIn(f'head -c {size} /dev/block/mapper/{name}_b',calls)
            for name in ('boot','dtbo'):
                self.assertIn(f'fastboot flash {name}_b {images}/{name}.img',calls)
            (d/'calls').write_text('')
            failure=sp.run(args+['--write'],env=dict(env,A9_TEST_FAIL_PUSH='1'),
                           stdout=sp.DEVNULL,stderr=sp.PIPE,text=True)
            self.assertEqual(failure.returncode,17)
            self.assertIn('pushing system image to TWRP RAM (exit 17',failure.stderr)
            self.assertNotIn('fastboot', (d/'calls').read_text())
            (d/'calls').write_text('')
            failure=sp.run(args+['--write'],env=dict(env,A9_TEST_FAIL_BOOT='1'),
                           stdout=sp.DEVNULL,stderr=sp.PIPE,text=True)
            self.assertEqual(failure.returncode,19)
            self.assertIn('flashing boot_b (exit 19',failure.stderr)
            calls=(d/'calls').read_text()
            self.assertNotIn('set_active',calls);self.assertNotIn('fastboot reboot',calls)


if __name__ == '__main__':
    unittest.main(verbosity=2)

#!/usr/bin/env python3
"""Offline fixtures only. No transport client or phone is invoked.

The host runner is copied with adb replaced by fixture-transport, which executes
its stdin payload locally against fake /sys, /proc and /data. The Android smoke
case uses the already cached ARM64 shell/awk/Toybox under QEMU.
"""
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SOURCE = (HERE / 'dev10-lowimpact.sh').read_text()
PAYLOAD = SOURCE.split("<<'DEVICE' || transport_rc=$?\n", 1)[1].split('\nDEVICE\n', 1)[0]
ANDROID = Path('/home/user/A9-build/mainline/sol-wifi/target-audit')
QEMU = Path('/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64')
SHELLCHECK = shutil.which('shellcheck') or '/nix/store/ayfrkdpk1sygzwwjqh19gcp5sfh557zd-shellcheck-0.10.0-bin/bin/shellcheck'
COUNTERS = 'success fail failed_freeze failed_prepare failed_suspend failed_suspend_late failed_suspend_noirq failed_resume_noirq failed_resume_early failed_resume'.split()


class Lowimpact(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='dev10-lowimpact-offline-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.trace = self.root / 'trace'
        self.trace.write_text('')
        self.state = self.root / 'data/local/tmp/dev10-lowimpact.state'
        self.state.parent.mkdir(parents=True)
        for channel in ('a9:warm:center', 'a9:white:center'):
            self.put('sys/class/leds/' + channel + '/brightness', '300\n')
            self.put('sys/class/leds/' + channel + '/max_brightness', '2047\n')
        for policy in (0, 4):
            self.put(f'sys/devices/system/cpu/cpufreq/policy{policy}/scaling_cur_freq', '600000\n')
        self.put('sys/class/thermal/thermal_zone0/temp', '34000\n')
        self.put('sys/class/thermal/cooling_device0/cur_state', '0\n')
        self.put('proc/stat', 'cpu 1 2 3 4\nbtime 1000\n')
        self.put('proc/uptime', '100.00 20.00\n')
        for key in COUNTERS:
            self.put('sys/power/suspend_stats/' + key, '5\n' if key == 'success' else '0\n')
        self.put('sys/power/suspend_stats/last_failed_errno', '0\n')
        self.put('sys/power/suspend_stats/last_failed_step', '\n')
        self.put('sys/power/suspend_stats/last_failed_dev', 'PRIVATE_SERIAL_12345\n')
        # Mainline regression fixture: no edge LEDs, haptic prop or debugfs.
        for index, name, active, total, prevent in (
            (0, 'PowerManagerService.Display', '1', '6000', '9000'),
            (1, 'PRIVATE_MAC_aa:bb:cc:dd:ee:ff', '7', '9000', '50'),
            (2, 'alarmtimer', '4', '20000', None),
            (3, 'PowerManagerService.WakeLocks', '3', '10000', '9000'),
        ):
            node = f'sys/class/wakeup/wakeup{index}/'
            for key, value in (('name', name), ('active_count', active), ('total_time_ms', total), ('prevent_suspend_time_ms', prevent)):
                if value is not None:
                    self.put(node + key, value + '\n')
        self.put('sys/class/udc/PRIVATE_CONTROLLER/state', 'configured\n')
        self.put('sys/class/udc/PRIVATE_CONTROLLER/device/power/runtime_status', 'active\n')
        self.put('config/usb_gadget/g1/UDC', 'PRIVATE_CONTROLLER\n')
        self.put('sys/class/android_usb/android0/state', 'CONFIGURED\n')
        self.put('services/power', '  mWakefulness=Awake\n  mDozeAfterScreenOff=true\n  Display Power: state=ON\n'
                 'PRIVATE_ACCOUNT alice@example.invalid PRIVATE_SSID\n  mWakefulness=Awake PRIVATE_IP_192.0.2.1\n')
        self.put('services/display', '  mScreenState=ON\n  mColorFadeEnabled=false\n  mDozeScreenState=DOZE_SUSPEND\n'
                 'PRIVATE_IMEI_123456789012345 PRIVATE_SERIAL\n')
        self.put('services/properties', 'unused')
        self.put('services/uid', '0')
        self.put('services/rc', '0')
        # Only exact read queries are accepted by the service stubs.
        driver = self.root / 'driver.py'
        driver.write_text('import sys\nfrom pathlib import Path\nr=Path(' + repr(str(self.root)) + ')\n'
            'name=sys.argv[1]; args=sys.argv[2:]\n'
            'with (r/"trace").open("a") as f: f.write(repr([name,*args])+"\\n")\n'
            'if name=="id":\n'
            ' assert args==["-u"]; print((r/"services/uid").read_text()); sys.exit(0)\n'
            'if name=="sleep":\n'
            ' assert args==["1"]; c=r/"sleep-count"; c.write_text(str(int(c.read_text())+1 if c.exists() else 1)); sys.exit(0)\n'
            'if name=="getprop":\n'
            ' values={"sys.linevibrator_open":"300", "sys.linevibrator_short":"300", "sys.linevibrator_touch":"2000", "sys.linevibrator_type":"96", "sys.linevibrator_on":"", "debug.a9.colorfade":""}\n'
            ' assert len(args)==1 and args[0] in values; print(values[args[0]]); sys.exit(0)\n'
            'if name=="dumpsys":\n'
            ' assert args[:2]==["-t","8"] and len(args)==3 and args[2] in ("power","display")\n'
            ' print((r/"services"/args[2]).read_text(),end=""); print("PRIVATE_STDERR",file=sys.stderr); sys.exit(int((r/"services/rc").read_text()))\n'
            'raise AssertionError([name,*args])\n')
        for name in ('id', 'sleep', 'getprop', 'dumpsys'):
            self.executable(self.bin / name, '#!/bin/sh\nexec ' + shlex.quote(sys.executable) + ' ' + shlex.quote(str(driver)) + ' ' + name + ' "$@"\n')
        self.tools(False)

    def put(self, name, text):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    @staticmethod
    def executable(path, text):
        path.write_text(text)
        path.chmod(0o700)

    def tools(self, android):
        for name in ('awk', 'head', 'timeout', 'printf', 'mktemp', 'mv', 'rm'):
            if android:
                tool = [QEMU, ANDROID / 'linker64', ANDROID / 'system/bin/awk'] if name == 'awk' else [QEMU, ANDROID / 'linker64', ANDROID / 'system/bin/toybox', name]
            else:
                tool = [shutil.which(name)]
            self.executable(self.bin / name, '#!/bin/sh\nexec ' + ' '.join(shlex.quote(str(x)) for x in tool) + ' "$@"\n')

    def payload(self):
        result = PAYLOAD.replace('PATH=/system/bin:/system/xbin', 'PATH=' + str(self.bin))
        for prefix in ('/sys/', '/proc/', '/data/', '/config/'):
            result = result.replace(prefix, str(self.root) + prefix)
        return result

    def before(self):
        return {p: (p.read_bytes(), p.stat().st_mode) for tree in ('sys', 'proc', 'config', 'services') for p in (self.root / tree).rglob('*') if p.is_file()}

    def collect(self, mode='snapshot', android=False):
        self.tools(android)
        before = self.before()
        (self.root / 'sleep-count').write_text('0')
        cmd = [QEMU, ANDROID / 'linker64', ANDROID / 'system/bin/sh'] if android else ['/bin/sh']
        env = dict(os.environ, LD_LIBRARY_PATH=str(ANDROID / 'lib64'))
        result = sp.run([str(x) for x in cmd] + ['-s', '--', mode], input=self.payload(), text=True, capture_output=True, env=env, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(before, self.before(), 'input readings or modes changed')
        self.assertEqual((self.root / 'sleep-count').read_text(), '10')
        self.assertNotIn('PRIVATE', result.stdout)
        self.assertIn('collector_complete=1', result.stdout)
        return result.stdout

    def test_syntax_and_shellcheck_host_and_payload(self):
        for cmd, source in ((['bash', '-n'], SOURCE), (['bash', '-n'], PAYLOAD), ([SHELLCHECK, '-s', 'bash', '-'], SOURCE), ([SHELLCHECK, '-s', 'sh', '-'], PAYLOAD)):
            result = sp.run(cmd, input=source, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_snapshot_matches_android_and_keeps_inputs_unchanged(self):
        host = self.collect()
        self.assertFalse(self.state.exists())
        if not QEMU.exists() or not (ANDROID / 'linker64').exists():
            self.fail('cached QEMU/Android tools required for Android smoke check')
        self.assertEqual(host, self.collect(android=True))
        for row in ('06_frontlight', '08_power', '08_display', '09_cpu_policy0', '09_cpu_policy4', '09_thermal', '10_suspend', '10_wakeup_sources', '11b_usb'):
            self.assertIn(row + ' PASS ', host)
        self.assertEqual(host.count('scaling_cur_freq_khz='), 22)
        self.assertIn('samples=11 min_khz=600000 max_khz=600000', host)
        self.assertIn('a9:warm:center.max_brightness=2047', host)
        self.assertIn('a9:white:center.max_brightness=2047', host)
        self.assertNotIn('a9:warm:edge', host)
        self.assertIn('sys.linevibrator_on INFO reason=unavailable_or_invalid', host)
        self.assertFalse((self.root / 'sys/kernel/debug').exists())
        self.assertIn('10_wakeup_sources PASS source=sysfs holders=4', host)
        self.assertIn('wakeup_source rank=1 row=3 holder=PowerManagerService.WakeLocks active_count=3 total_time_ms=10000 prevent_suspend_time_ms=9000', host)
        self.assertIn('wakeup_source rank=2 row=0 holder=PowerManagerService.Display', host)
        self.assertIn('wakeup_source rank=3 row=1 holder=other', host)
        self.assertIn('wakeup_source rank=4 row=2 holder=alarmtimer active_count=4 total_time_ms=20000 prevent_suspend_time_ms=unknown', host)
        self.assertIn('dwc3.runtime_status=active', host)
        self.assertFalse(self.state.exists())

    def test_delta_lifecycle_reset_and_failure_evidence(self):
        self.assertIn('reason=first_call', self.collect('delta'))
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)
        self.put('proc/uptime', '700.00 30.00\n')
        self.put('sys/power/suspend_stats/success', '8\n')
        delta = self.collect('delta', android=True)
        self.assertIn('10_suspend_delta PASS elapsed_seconds=600 success_delta=3 fail_delta=0', delta)
        self.assertIn('10_suspend_delta INFO elapsed_seconds=0 success_delta=0 fail_delta=0', self.collect('delta'))
        self.put('sys/power/suspend_stats/fail', '1\n')
        self.assertIn('10_suspend_delta FAIL elapsed_seconds=0 success_delta=0 fail_delta=1', self.collect('delta'))
        self.put('proc/stat', 'btime 2000\n')
        self.assertIn('reason=boot_changed', self.collect('delta'))
        self.put('sys/power/suspend_stats/success', '1\n')
        self.assertIn('reason=counter_reset', self.collect('delta'))
        self.state.write_text('$(touch PRIVATE_DO_NOT_EXECUTE)\n')
        self.assertIn('reason=invalid_previous_baseline', self.collect('delta'))
        self.assertFalse((self.root / 'PRIVATE_DO_NOT_EXECUTE').exists())
        self.assertEqual(list(self.state.parent.iterdir()), [self.state])

    def test_missing_and_denied_data_discard_partial_and_preserve_baseline(self):
        self.collect('delta')
        baseline = self.state.read_bytes()
        self.put('services/rc', '124')  # positive partial dumps must not pass
        self.put('sys/devices/system/cpu/cpufreq/policy4/scaling_cur_freq', 'PRIVATE_IMEI_123456789012345\n')
        (self.root / 'sys/power/suspend_stats/fail').unlink()
        for index in range(4):
            self.put(f'sys/class/wakeup/wakeup{index}/active_count', 'PRIVATE_INVALID\n')
        (self.root / 'sys/class/leds/a9:white:center/max_brightness').unlink()
        report = self.collect('delta')
        for row in ('06_frontlight', '08_power', '08_display', '09_cpu_policy4', '10_suspend', '10_wakeup_sources', '10_suspend_delta'):
            self.assertIn(row + ' FAIL ', report)
        self.assertNotIn('mWakefulness=', report)
        self.assertEqual(self.state.read_bytes(), baseline)

    def test_host_output_directory_forwarding_and_incomplete_capture(self):
        # Rename the transport token in this temporary runner: never execute adb.
        runner = self.root / 'runner.sh'
        self.assertIn('timeout 180 adb shell -T su -c "sh -s -- $mode"', SOURCE)
        runner_source = SOURCE.replace('for tool in adb timeout awk;', 'for tool in fixture-transport timeout awk;').replace('timeout 180 adb shell -T', 'timeout 180 fixture-transport shell -T')
        self.assertNotIn('timeout 180 adb ', runner_source)
        runner.write_text(runner_source)
        transport = self.bin / 'fixture-transport'
        driver = self.root / 'transport.py'
        driver.write_text('import sys,subprocess\nfrom pathlib import Path\n'
            'assert sys.argv[1:5]==["shell","-T","su","-c"]\n'
            'mode=sys.argv[5].split()[-1]; assert mode in ("snapshot","delta")\n'
            's=sys.stdin.read().replace("PATH=/system/bin:/system/xbin",'+repr('PATH='+str(self.bin))+')\n'
            'for p in ("/sys/","/proc/","/data/","/config/"): s=s.replace(p,'+repr(str(self.root))+'+p)\n'
            'print("PRIVATE_TRANSPORT_SERIAL",file=sys.stderr)\n'
            'sys.exit(subprocess.run(["/bin/sh","-s","--",mode],input=s,text=True).returncode)\n')
        self.executable(transport, '#!/bin/sh\nexec ' + shlex.quote(sys.executable) + ' ' + shlex.quote(str(driver)) + ' "$@"\n')
        env = dict(os.environ, PATH=str(self.bin) + ':' + os.environ['PATH'])
        out = self.root / 'host output'
        result = sp.run(['bash', str(runner), str(out), '--delta'], text=True, capture_output=True, env=env, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.state.exists(), '--delta not forwarded')
        self.assertEqual(sorted(p.name for p in out.iterdir()), ['06-frontlight.txt', '08-aod.txt', '09-cpu-thermal.txt', '10-suspend.txt', '11b-usb.txt', 'report.txt'])
        for p in out.iterdir():
            self.assertNotIn('PRIVATE', p.read_text())
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
        self.assertEqual(out.stat().st_mode & 0o777, 0o700)
        self.assertEqual(result.stderr, '')
        self.assertIn('collector PASS scope=complete_capture', result.stdout)
        original = (out / 'report.txt').read_bytes()
        again = sp.run(['bash', str(runner), str(out)], text=True, capture_output=True, env=env)
        self.assertEqual(again.returncode, 2)
        self.assertEqual(original, (out / 'report.txt').read_bytes())
        self.executable(transport, '#!/bin/sh\necho "section=06_frontlight"\necho "06_frontlight PASS scope=partial"\nexit 1\n')
        incomplete = sp.run(['bash', str(runner), str(self.root / 'incomplete')], text=True, capture_output=True, env=env)
        self.assertEqual(incomplete.returncode, 1)
        self.assertIn('reason=incomplete_capture', incomplete.stdout)


if __name__ == '__main__':
    unittest.main(verbosity=2)

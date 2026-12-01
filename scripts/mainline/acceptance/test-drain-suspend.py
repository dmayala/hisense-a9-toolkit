#!/usr/bin/env python3
"""The observed inhibitor, screen race and unavailable wakeup fallback; no phone."""
import importlib.util
import os
from pathlib import Path
import subprocess as sp
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('arm_fixture',HERE/'test-drain-arm.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
u=a.u

class Suspend(unittest.TestCase):
    setUp=a.Arm.setUp
    fixture=a.Arm.fixture
    android=a.Arm.android
    script=a.Arm.script

    def init_stub(self, deny_release=False):
        lock=self.root/'sys/power/wake_lock';ack=self.root/'ack'
        return ('getprop() { cat '+str(ack)+' 2>/dev/null || :; }\n'
                'setprop() { [ "$1" = vendor.a9ml.drain.suspend ] || exit 90; '
                'echo "$2" >> '+str(self.root/'actions')+'; '
                'if [ "$2" = 0 ]; then echo "other_lock a9ml_test_awake" > '+str(lock)+'; '
                'else '+(':' if deny_release else 'echo other_lock > '+str(lock))+'; fi; '
                'echo "$2" > '+str(ack)+'; }\n')

    def test_android_logger_releases_only_test_inhibitor_and_restores_after_error(self):
        script,measure=self.fixture(unplug=300,replug=4000)
        lock=self.root/'sys/power/wake_lock';lock.write_text('other_lock a9ml_test_awake\n')
        wake=self.root/'sys/class/wakeup/wakeup0';wake.mkdir(parents=True)
        for key,value in {'name':'a9ml_test_awake','active_count':'1','event_count':'1',
                          'wakeup_count':'0','total_time_ms':'12','prevent_suspend_time_ms':'12'}.items():
            (wake/key).write_text(value+'\n')
        # Empty debugfs table must try the labelled sysfs fallback.
        (self.root/'sys/kernel/debug/wakeup_sources').write_text('')
        self.android(self.init_stub()+script,'root',end=5000,window=21000,arm=1)
        log=(self.dir/'samples.log').read_text();result=u.m.parse(log)
        self.assertEqual(result['measured'],1)
        self.assertNotIn('test_awake_held 1',log)
        self.assertEqual(result['wakeup_samples_available'],result['samples'])
        self.assertIn('wakeup0 name a9ml_test_awake',(self.dir/'wakeup-0.txt').read_text())
        self.assertEqual(lock.read_text(),'other_lock a9ml_test_awake\n')
        self.assertEqual((self.root/'actions').read_text().split(),['0','1','0'])
        self.assertEqual(measure.read_text(),'0\n')
        for path in self.dir.iterdir():path.unlink()
        (self.root/'proc/uptime').write_text('100.00 0\n')
        (self.root/'sys/class/power_supply/a9-usb/present').write_text('1\n')
        clock=self.root/'data-local-tmp/a9-drain-clock'
        clock.write_text(clock.read_text().replace('4000','500'))
        self.android(self.init_stub()+script,'root',end=5000,arm=1,expected=1)
        self.assertEqual(u.m.parse((self.dir/'samples.log').read_text())['failed_reason'],'usb_reconnected')
        self.assertEqual(lock.read_text(),'other_lock a9ml_test_awake\n')
        self.assertEqual(measure.read_text(),'0\n')

    def test_android_common_restore_preserves_absence_and_failed_release(self):
        self.fixture()
        lock=self.root/'sys/power/wake_lock'
        library=(HERE/'drain-suspend.sh').read_text().replace('/sys',str(self.root/'sys')).replace('/data/local/tmp',str(self.root/'data-local-tmp'))
        source='suspend_state='+str(self.root/'data-local-tmp/a9-drain-state')+'\n'+library
        env=dict(os.environ,PATH=os.environ['PATH']+':'+str(u.ANDROID))
        shell=u.ANDROID/'sh'
        lock.write_text('other_lock\n')
        p=sp.run([shell],input=source+'\ndrain_suspend_release && drain_suspend_restore\n',text=True,env=env,capture_output=True,timeout=10)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertFalse((self.root/'actions').exists())
        self.assertEqual(lock.read_text(),'other_lock\n')
        lock.write_text('other_lock a9ml_test_awake\n')
        p=sp.run([shell],input=self.init_stub(deny_release=True)+source+
                 '\nsleep() { :; }\nif drain_suspend_release; then exit 91; fi\ndrain_suspend_restore\n',
                 text=True,env=env,capture_output=True,timeout=10)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(lock.read_text(),'other_lock a9ml_test_awake\n')
        self.assertEqual((self.root/'actions').read_text().split(),['0','1','0'])

    def test_android_framework_confirms_sleep_after_usb_wakeup(self):
        proc=self.root/'proc';proc.mkdir();(proc/'uptime').write_text('100.00 0\n')
        (self.dir/'request').write_text('0\n')
        asleep=self.root/'asleep';actions=self.root/'actions'
        stubs=('getprop() { echo _b; }\n'
               'touch() { :; }\n'
               'input() { echo "$*" >> '+str(actions)+'; echo 1 > '+str(asleep)+'; }\n'
               'cmd() { echo "Wifi is connected to fixture"; }\n'
               'dumpsys() { if [ -e '+str(asleep)+' ]; then echo mWakefulness=Asleep; else echo mWakefulness=Awake; fi; }\n'
               'timeout() { shift; "$@"; }\n'
               'sleep() { echo 200.00 > '+str(proc/'uptime')+'; }\n')
        self.android(stubs+self.script(),'framework',end=150,arm=1)
        self.assertEqual(actions.read_text(),'keyevent KEYCODE_SLEEP\n')
        self.assertIn('screen_off 1',(self.dir/'framework').read_text())

    def test_saved_journal_explains_first_bad_sample_without_hiding_bad_counter(self):
        p=Path('/home/user/A9-build/mainline/drain-arm-20261027/drain-unplugged.log')
        if not p.exists():self.skipTest('historical private journal not installed')
        text=p.read_text();r=u.m.parse(text)
        self.assertEqual(r['first_bad_sample'],0)
        self.assertEqual(r['invalid_screen_samples'],1)
        self.assertEqual(r['invalid_wifi_samples'],0)
        self.assertEqual(r['suspend_ms'],0)
        self.assertEqual(r['suspend_success_delta'],0)
        self.assertEqual(r['suspend_fail_delta'],0)
        self.assertEqual(r['wakeup_samples_available'],0)
        self.assertEqual(r['measured'],0)
        # Correcting screen evidence still exposes unqualified QG coverage;
        # never take abs() or claim a calibrated current for this failed run.
        with self.assertRaises(ValueError):u.m.parse(text.replace('screen_off 0','screen_off 1',1))

if __name__=='__main__':unittest.main(verbosity=2)

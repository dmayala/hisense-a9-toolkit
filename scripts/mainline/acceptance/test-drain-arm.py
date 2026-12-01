#!/usr/bin/env python3
"""ARM waiting/idle/collection checks. Cached Android shell, synthetic files only."""
import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import importlib.util

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('unplugged_tests', HERE/'test-unplugged.py')
u = importlib.util.module_from_spec(spec); spec.loader.exec_module(u)
m = u.m


class Arm(unittest.TestCase):
    script = u.Unplugged.script
    android = u.Unplugged.android

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.dir = self.root/'data-local-tmp/a9-drain-fixture'; self.dir.mkdir(parents=True)

    def fixture(self, unplug=1000, replug=8000, floor=80):
        sys = self.root/'sys'; proc = self.root/'proc'; proc.mkdir()
        files = {'module/a9_boot_deadline/parameters/boot_completed':'1',
                 'class/power_supply/a9-usb/present':'1',
                 'class/power_supply/battery/drain_capacity':str(floor),
                 'class/power_supply/battery/drain_measure':'0',
                 'power/wake_lock':'',
                 'kernel/debug/wakeup_sources':'name active_count\nfixture 1\n',
                 'power/suspend_stats/success':'0', 'power/suspend_stats/fail':'0'}
        for name, text in files.items():
            path = sys/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(text+'\n')
        (proc/'uptime').write_text('100.00 0\n')
        usb = sys/'class/power_supply/a9-usb/present'
        measure = sys/'class/power_supply/battery/drain_measure'
        clock = self.root/'data-local-tmp/a9-drain-clock'
        clock.write_text('#!/bin/sh\nread t rest < '+str(proc/'uptime')+'\nt=${t%.*}\n'
            'case "$1" in --alarm-check) exit 0;; --wait-until)\n'
            'echo "$2.00 0" > '+str(proc/'uptime')+'\n'
            'if [ "$(cat '+str(self.dir/'status')+')" = awaiting_replug ]; then\n'
            '  [ "$(cat '+str(measure)+')" = 0 ] || exit 95\n'
            '  echo "$2" >> '+str(self.root/'idle-alarms')+'\nfi\n'
            'if [ "$2" -ge '+str(unplug)+' ] && [ "$2" -lt '+str(replug)+' ]; then echo 0; else echo 1; fi > '+str(usb)+';;\n'
            '*) echo "DRAIN_CLOCK $((t*1000000000)) $((t*250000000)) 10";; esac\n')
        clock.chmod(0o700)
        stub = ('cat() { if [ "$1" = "'+str(sys/'class/power_supply/battery/drain_snapshot')+'" ]; then '
                'read t rest < '+str(proc/'uptime')+'; t=${t%.*}; '
                'printf "capacity 80\\ncharge_full_design 4000000\\ncharge_counter %s\\ncounter_sample_ms %s\\ncounter_elapsed_ms %s\\ncounter_wakeups %s\\n" '
                '"$((-t*100000/3600))" "$((t*1000))" "$((t*1000))" "$((t/19))"; '
                'else command cat "$@"; fi; }\n'
                'id() { echo 0; }\nsleep() { seq=$(cat "$dir/request"); printf "seq %s\\nwifi 1\\nscreen_off 1\\n" "$seq" > "$dir/framework"; }\n')
        return stub+self.script(), measure

    def test_android_wait_then_hour_then_idle_until_late_replug(self):
        script, measure = self.fixture()
        self.android(script, 'root', end=10000, window=21000, arm=1)
        result = m.parse((self.dir/'samples.log').read_text())
        self.assertEqual(result['measured'], 1)
        self.assertGreaterEqual(result['elapsed_ms'], 3600000)
        self.assertEqual(measure.read_text(), '0\n')
        # Replug is more than an hour after measurement ended. QG was stopped
        # throughout idle; the unchanged 70-minute QG cap was not spent there.
        alarms = list(map(int, (self.root/'idle-alarms').read_text().split()))
        self.assertGreater(alarms[-1]-alarms[0], 3300)
        self.assertGreaterEqual(alarms[-1], 8000)
        self.assertGreaterEqual(int((self.dir/'heartbeat').read_text()), 7900)
        self.assertEqual((self.dir/'status').read_text(), 'done\n')

    def test_android_never_unplugged_late_unplug_and_floor(self):
        script, measure = self.fixture(unplug=99999)
        # Existing owner clips even a 21000s requested wait; this is a skip.
        self.android(script, 'root', end=1000, window=21000, arm=1)
        self.assertEqual(m.parse((self.dir/'samples.log').read_text())['not_run'], 1)
        self.assertEqual(measure.read_text(), '0\n')
        for path in self.dir.iterdir(): path.unlink()
        (self.root/'proc/uptime').write_text('100.00 0\n')
        clock = self.root/'data-local-tmp/a9-drain-clock'
        clock.write_text(clock.read_text().replace('99999', '1000').replace('8000', '1300'))
        self.android(script, 'root', end=4000, window=21000, arm=1)
        self.assertEqual(m.parse((self.dir/'samples.log').read_text())['not_run'], 2)
        self.assertEqual(measure.read_text(), '0\n')
        for path in self.dir.iterdir(): path.unlink()
        (self.root/'proc/uptime').write_text('100.00 0\n')
        (self.root/'sys/class/power_supply/a9-usb/present').write_text('1\n')
        self.android(script.replace('wifi 1', 'wifi 0'), 'root', end=10000, window=21000, arm=1)
        self.assertEqual(m.parse((self.dir/'samples.log').read_text())['not_run'], 3)
        self.assertEqual(measure.read_text(), '0\n')
        for path in self.dir.iterdir(): path.unlink()
        (self.root/'proc/uptime').write_text('100.00 0\n')
        (self.root/'sys/class/power_supply/a9-usb/present').write_text('1\n')
        (self.root/'sys/class/power_supply/battery/drain_capacity').write_text('35\n')
        self.android(script, 'root', end=4000, arm=1, expected=1)
        self.assertEqual(m.parse((self.dir/'samples.log').read_text())['failed_reason'], 'battery_margin')
        self.assertEqual(measure.read_text(), '0\n')

    def test_android_helper_renews_during_wait_and_idle_without_samples(self):
        proc = self.root/'proc'; proc.mkdir(); (proc/'uptime').write_text('100.00 0\n')
        touches = self.root/'touches'
        (self.dir/'heartbeat').write_text('100\n')
        stubs = ('getprop() { echo _b; }\n'
                 'setprop() { exit 90; }\n'
                 'touch() { up >> '+str(touches)+'; }\n'
                 'sleep() { n=$(( $(up) + 180 )); echo "$n.00 0" > '+str(proc/'uptime')+'; echo "$n" > "$dir/heartbeat"; }\n')
        self.android(stubs+self.script(), 'framework', end=10000, arm=1)
        times = list(map(int, touches.read_text().split()))
        self.assertGreater(times[-1], 9000)
        self.assertLess(times[-1], 10000)
        self.assertLessEqual(max(b-a for a,b in zip(times, times[1:])), 180)
        self.assertFalse((self.dir/'framework').exists())

    def test_host_long_absence_or_clipped_wait_collects_with_original_bound(self):
        for never in (False, True):
            clock = [0]; root = self.root; root_calls = []; framework_calls = []
            class Sweep:
                adb='INERT'; assets=root; out=root
                def run(s, argv, **kwargs):
                    if argv[1:] == ['get-state']:
                        return (255, '') if not never and 1000 <= clock[0] < 10000 else (0, 'device\n')
                    if argv[1] == 'push': return 0, ''
                    if argv[1] == 'pull':
                        Path(argv[-1]).write_text(('not_run 1\n' if never else u.journal()) if str(argv[2]).endswith('samples.log') else 'fixture\n')
                        return 0, ''
                    raise AssertionError(argv)
            class Native:
                def root(s, source):
                    assert never or not 1000 <= clock[0] < 10000, 'native traffic while unplugged'
                    root_calls.append(source)
                    if 'cut -d.' in source: return '00000000-0000-0000-0000-000000000000\n1\n100\n'
                    if source.startswith('sed -n'): return '/dev/a9-row29-hold/stay\n'
                    if '/framework-ready' in source or '/armed' in source: return 'ready\n'
                    if '/status' in source: return 'done\n' if clock[0] >= (21400 if never else 10000) else 'running\n'
                    return ''
                def framework(s, source):
                    framework_calls.append(source)
                    if source.startswith('settings get'): return '7\n1\n'
                    if 'nohup setsid sh' in source: return 'ready\n'
                    return ''
                def install_clock(s, *args): pass
                def prepare_screen(s): pass
            def sleep(seconds): clock[0] += seconds
            with patch.dict(os.environ, {'A9_DRAIN_ARM':'1'}, clear=True), contextlib.redirect_stdout(io.StringIO()):
                result, restored = m.run(Sweep(), Native(), 30000, lambda:clock[0], sleep)
            self.assertTrue(restored)
            self.assertEqual(result['unplug_window_s'], 21000)
            self.assertEqual(result['device_deadline_uptime_s'], 21600)
            self.assertEqual(result.get('not_run') if never else result['measured'], 1)
            self.assertTrue(any('setprop vendor.a9ml.maxstay 21600' in s for s in root_calls))
            self.assertTrue(any(' 21480 /dev/a9-row29-hold/stay 21000 1' in s for s in root_calls))
            self.assertTrue(any('settings put global stay_on_while_plugged_in 7' in s for s in framework_calls))

    def test_explicit_charge_suspend_records_attached_usb_and_restores(self):
        d = u.load('attached_tests', HERE/'test-drain.py')
        clock = d.Clock(); native = d.Native(clock)
        native.context = dict(control=2)
        native.inspect = lambda: (native.context, {})
        native.install_clock = lambda *args: None
        class Sweep:
            drain_requested=True; drain_mode='charge_suspend'; drain_reserved=3900
            end=1100; out=self.root; assets=self.root
            results={'12_wifi':{'status':'PASS'}}
            def put(s, row, passed, **evidence): s.row=(row, passed, evidence)
            def not_run(s, *args, **kwargs): self.fail('unexpected refusal')
        original = d.m.measure
        def measure(n, watch, out, end, **kwargs):
            return original(n, watch, out, end, clock.now, clock.sleep, **kwargs)
        sweep = Sweep()
        with patch.dict(os.environ, A9_BTRY_OWNER_END='6000'), patch.object(d.m, 'Native', return_value=native), \
                patch.object(d.m, 'Watchdog', side_effect=lambda *args:d.Watch(native)), patch.object(d.m, 'measure', measure):
            d.m.run(sweep)
        self.assertTrue(sweep.row[1]); self.assertFalse(native.paused)
        self.assertGreaterEqual(native.restores, 2)
        self.assertEqual(sweep.row[2]['usb_stays_attached'], 1)
        self.assertEqual(sweep.row[2]['charge_suspend'], 1)
        self.assertIn('"usb_stays_attached": 1', (self.root/'drain-result.json').read_text())
        with patch.dict(os.environ, {'A9_DRAIN_MODE':'charge_suspend'}, clear=True):
            self.assertEqual(m.configured_mode(), 'charge_suspend')
            # A mode selection alone must never enable drain/charging writes.
            self.assertFalse(u.fake.sweep.Sweep().drain_requested)


if __name__ == '__main__': unittest.main(verbosity=2)

#!/usr/bin/env python3
"""Five host-only unplugged POC groups. No real transport, battery or RTC access."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
m = load('unplugged', HERE/'unplugged.py')
fake = load('unplugged_fake', HERE/'selftest.py')
ANDROID = Path('/home/user/A9-build/mainline/sol-wifi/target-audit/bin')


def journal(valid=1, qg=False):
    lines = []
    for index, seconds in enumerate([*range(0, 3601, 180), 3602]):
        lines += [f'sample {index}', f'DRAIN_CLOCK {seconds*10**9} {seconds*10**9//4} 10']
        data = dict(capacity=80-seconds//1800, charge_full_design=4000000,
                    charge_counter=3000000-seconds*100000//3600, counter_valid=valid,
                    usb_present=0, wifi=1, screen_off=1, seq=index,
                    suspend_success=index, suspend_fail=0)
        if qg:
            data.update(counter_qg=1, counter_sample_ms=seconds*1000,
                        counter_elapsed_ms=seconds*1000, counter_wakeups=seconds//19)
        lines += [f'{k} {v}' for k,v in data.items()]+['sample_end']
    return '\n'.join(lines+['complete 1', ''])


class Unplugged(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.dir = self.root/'data-local-tmp/a9-drain-fixture'; self.dir.mkdir(parents=True)

    def test_calculation_and_rejected_evidence(self):
        d = m.parse(journal())
        self.assertEqual(d['measured'], 1)
        self.assertAlmostEqual(d['average_current_ua'], 100000, delta=2)
        self.assertAlmostEqual(d['drain_millipercent_per_hour'], 2500, delta=1)
        self.assertEqual(d['suspend_permille'], 750)
        self.assertEqual(d['suspend_success_delta'], 21)
        qg = m.parse(journal(qg=True))
        self.assertEqual(qg['measured'], 1)
        self.assertEqual(qg['counter_coverage_permille'], 1000)
        for old, new in [('counter_sample_ms 180000', 'counter_sample_ms 100000'),
                         ('counter_elapsed_ms 180000', 'counter_elapsed_ms 0'),
                         ('counter_qg 1', 'counter_qg 0')]:
            with self.assertRaises(ValueError): m.parse(journal(qg=True).replace(old, new, 1))
        unavailable = m.parse(journal(0))
        self.assertEqual(unavailable['counter_available'], 0)
        self.assertEqual(unavailable['measured'], 0)
        self.assertNotIn('average_current_ua', unavailable)
        self.assertEqual(m.parse(journal().replace('complete 1', 'failure 3'))['measured'], 0)
        self.assertEqual(m.parse(journal().replace('usb_present 0', 'usb_present 1', 1))['measured'], 0)
        with self.assertRaises(ValueError): m.parse(journal().replace('charge_counter 3000000', 'charge_counter 0'))

    def script(self):
        source = (HERE/'drain-unplugged.sh').read_text()
        source = source.replace('. "$dir/suspend.sh"', (HERE/'drain-suspend.sh').read_text())
        for path in ('/data/local/tmp', '/sys', '/proc', '/vendor'):
            source = source.replace(path, str(self.root/path.strip('/').replace('/', '-')))
        return source

    def android(self, source, role, end=5000, expected=0, window=600, arm=0):
        script = self.root/(role+'.sh'); script.write_text(source)
        result = sp.run([ANDROID/'sh', script, role, self.dir, str(end), self.root/'data-local-tmp/a9-stay', str(window), str(arm)],
                        env=dict(os.environ, PATH=os.environ['PATH']+':'+str(ANDROID)),
                        capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, expected, result.stdout+result.stderr)

    def test_actual_android_root_logger_waits_for_usb_and_uses_alarms(self):
        sys = self.root/'sys'; proc = self.root/'proc'; proc.mkdir()
        files = {'module/a9_boot_deadline/parameters/boot_completed':'1',
                 'class/power_supply/a9-usb/present':'1',
                 'class/power_supply/battery/capacity':'80',
                 'class/power_supply/battery/drain_measure':'0',
                 'class/power_supply/battery/charge_full_design':'4000000',
                 'power/wake_lock':'',
                 'kernel/debug/wakeup_sources':'name active_count\nfixture 1\n',
                 'power/suspend_stats/success':'0', 'power/suspend_stats/fail':'0'}
        for name, text in files.items():
            path = sys/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(text+'\n')
        (proc/'uptime').write_text('100.00 0\n')
        # Test-only replacements provide the clock/alarm and shell-domain
        # receipt. The complete production root script runs under Android mksh.
        clock = self.root/'data-local-tmp/a9-drain-clock'
        clock.write_text('#!/bin/sh\nread t rest < '+str(proc/'uptime')+'\nt=${t%.*}\n'
            'case "$1" in --alarm-check) exit 0;; --wait-until) '
            'echo "$2.00 0" > '+str(proc/'uptime')+'; '
            'if [ "$(cat '+str(sys/'class/power_supply/a9-usb/present')+')" = 1 ]; then '
            '[ "$(cat '+str(sys/'class/power_supply/battery/drain_measure')+')" = 0 ] || exit 95; fi; '
            '[ "$2" -lt 300 ] || echo 0 > '+str(sys/'class/power_supply/a9-usb/present')+';; '
            '*) echo "DRAIN_CLOCK $((t*1000000000)) $((t*250000000)) 10";; esac\n')
        clock.chmod(0o700)
        stub = ('cat() { if [ "$1" = "' + str(sys/'class/power_supply/battery/drain_snapshot') + '" ]; then '
                'read t rest < ' + str(proc/'uptime') + '; t=${t%.*}; '
                'printf "capacity 80\\ncharge_full_design 4000000\\ncharge_counter %s\\ncounter_sample_ms %s\\ncounter_elapsed_ms %s\\ncounter_wakeups %s\\n" '
                '"$((-t*100000/3600))" "$((t*1000))" "$((t*1000))" "$((t/19))"; '
                'else command cat "$@"; fi; }\n')
        stub += 'id() { echo 0; }\nsleep() { [ "$(stat -c %a "$dir/request")" = 644 ] || exit 92; seq=$(cat "$dir/request"); printf "seq %s\\nwifi 1\\nscreen_off 1\\n" "$seq" > "$dir/framework"; }\n'
        self.android(stub+self.script(), 'root')
        log = (self.dir/'samples.log').read_text(); d = m.parse(log)
        self.assertEqual(d['measured'], 1); self.assertGreaterEqual(d['elapsed_ms'], 3600000)
        self.assertEqual(d['samples'], 22)
        self.assertEqual(d['counter_qg'], 1)
        self.assertEqual(d['counter_coverage_permille'], 1000)
        self.assertEqual((sys/'class/power_supply/battery/drain_measure').read_text(), '0\n')
        self.assertEqual((self.dir/'status').read_text().strip(), 'done')
        self.assertTrue((self.dir/'stop').exists())
        self.assertEqual(len(list(self.dir.glob('wakeup-*.txt'))), 22)
        self.assertNotIn('input_suspend', (HERE/'drain-unplugged.sh').read_text())
        # A nondefault short window expires without arming the gauge. The
        # successful default case above waited 200s, beyond the old 120s limit.
        (proc/'uptime').write_text('100.00 0\n')
        (sys/'class/power_supply/a9-usb/present').write_text('1\n')
        self.android(stub+self.script(), 'root', expected=1, window=120)
        self.assertEqual(m.parse((self.dir/'samples.log').read_text())['failed_reason'], 'unplug_timeout')
        self.assertEqual((sys/'class/power_supply/battery/drain_measure').read_text(), '0\n')
        # A denied alarm must identify startup failure before the host prompts.
        (self.dir/'armed').unlink()
        clock.write_text(clock.read_text().replace('--alarm-check) exit 0', '--alarm-check) exit 1'))
        self.android(stub+self.script(), 'root', expected=1)
        self.assertEqual((self.dir/'root-failed').read_text(), 'root_alarm\n')
        self.assertFalse((self.dir/'armed').exists())

    def test_actual_android_framework_helper_stops_lease_at_bound(self):
        proc = self.root/'proc'; proc.mkdir(); (proc/'uptime').write_text('100.00 0\n')
        vendor = self.root/'vendor/bin'; vendor.mkdir(parents=True)
        stay = self.root/'data-local-tmp/a9-stay'
        (vendor/'a9ml-deadman.sh').write_text('STAY='+str(stay)+'\n')
        (self.dir/'request').write_text('0\n')
        prop = self.root/'maxstay'; touches = self.root/'touches'
        stubs = ('getprop() { case "$1" in ro.boot.slot_suffix) echo _b;; vendor.a9ml.maxstay) cat '+str(prop)+';; esac; }\n'
                 'setprop() { echo denied >&2; exit 90; }\n'
                 'sed() { echo denied >&2; exit 91; }\n'
                 'touch() { up >> '+str(touches)+'; }\n'
                 'cmd() { echo "Wifi is connected to PRIVATE_SSID"; }\n'
                 'dumpsys() { echo mWakefulness=Asleep; }\n'
                 'timeout() { shift; "$@"; }\n'
                 'sleep() { n=$(( $(up) + 180 )); echo "$n.00 0" > '+str(proc/'uptime')+'; echo "$n" > "$dir/request"; }\n')
        self.android(stubs+self.script(), 'framework', 500)
        self.assertFalse(prop.exists())  # Shell must never set the root-only property.
        self.assertEqual([int(t) for t in touches.read_text().split()], [100,100,280,460])
        self.assertNotIn('PRIVATE_SSID', (self.dir/'framework').read_text())
        self.assertEqual((self.dir/'framework').read_text().splitlines()[1:], ['wifi 1', 'screen_off 1'])

    def test_host_arm_disconnect_replug_pull_and_ui_restore(self):
        clock = [0]; calls = []; root_calls = []; framework_calls = []
        root = self.root
        class Sweep:
            adb='INERT'; assets=root; out=root
            def run(s, argv, **kwargs):
                calls.append(list(map(str, argv)))
                if argv[1:] == ['get-state']: return (255, '') if 10 <= clock[0] < 4000 else (0, 'device\n')
                if argv[1] == 'push': return 0, ''
                if argv[1] == 'pull': Path(argv[-1]).write_text(journal() if str(argv[2]).endswith('samples.log') else 'fixture\n'); return 0, ''
                raise AssertionError(argv)
        class Native:
            def root(s, source):
                assert not 10 <= clock[0] < 4000, 'root traffic during unplug'
                root_calls.append(source)
                if 'cut -d.' in source: return '00000000-0000-0000-0000-000000000000\n1\n100\n'
                if source.startswith('sed -n'): return '/dev/a9-row29-hold/stay\n'
                if '/framework-ready' in source or '/armed' in source: return 'ready\n'
                if '/status' in source: return 'done\n' if clock[0] >= 3900 else 'running\n'
                return ''
            def framework(s, source):
                framework_calls.append(source)
                if source.startswith('settings get'): return '7\n1\n'
                if 'nohup setsid sh ' in source: return 'ready\n'
                return ''
            def install_clock(s, *args): pass
            def prepare_screen(s): pass
        def sleep(seconds): clock[0] += seconds
        replug_times = []
        class Output(io.StringIO):
            def write(s, text):
                if 'A9_DRAIN_REPLUG_NOW' in text:
                    self.assertGreaterEqual(clock[0],3910)  # No early grep-triggering mention.
                if text == 'A9_DRAIN_REPLUG_NOW': replug_times.append(clock[0])
                return super().write(text)
        with contextlib.redirect_stdout(Output()) as output, patch.object(sp, 'run', side_effect=AssertionError('real transport forbidden')):
            d, okay = m.run(Sweep(), Native(), 5000, lambda:clock[0], sleep)
        self.assertTrue(okay); self.assertEqual(d['measured'], 1)
        self.assertIn('A9_DRAIN_UNPLUG_NOW\n', output.getvalue())
        self.assertIn('A9_DRAIN_REPLUG_NOW\n', output.getvalue())
        self.assertEqual(replug_times,[3910])  # 65 minutes after disconnection at t=10.
        self.assertEqual(d['unplug_window_s'],600)
        self.assertRegex(output.getvalue(), r'average_ma=(99\.999|100\.000)')
        self.assertTrue(any('settings put global stay_on_while_plugged_in 7' in c for c in framework_calls))
        self.assertTrue(any('nohup setsid sh ' in c for c in root_calls))
        self.assertTrue(any('setprop vendor.a9ml.maxstay 5100' in c for c in root_calls))
        self.assertFalse(any('setprop' in c for c in framework_calls))
        self.assertEqual((root/'drain-unplugged.log').stat().st_mode & 0o777, 0o600)
        for role, response, expected in [('framework', 'framework_lease_touch', 'framework_lease_touch'),
                                         ('root', 'startup_timeout', 'root_logger_start'),
                                         ('root', 'PRIVATE transport identity', 'root_logger_start')]:
            clock[0] = 0
            method = Native.framework if role == 'framework' else Native.root
            def launch(s, source):
                return response if 'nohup setsid sh ' in source else method(s, source)
            with patch.object(Native, role, launch), contextlib.redirect_stdout(io.StringIO()) as failed_output:
                failed, restored = m.run(Sweep(), Native(), 5000, lambda:clock[0], sleep)
            self.assertTrue(restored)
            self.assertEqual(failed['failed_phase'], 2)
            self.assertEqual(failed['failed_reason'], expected)
            self.assertEqual(fake.sweep.numeric_tree(failed), failed)
            self.assertEqual(failed['attempted'], 0)
            self.assertNotIn('A9_DRAIN_UNPLUG_NOW', failed_output.getvalue())
            self.assertNotIn('PRIVATE', json.dumps(failed))
        with self.assertRaises(ValueError):
            fake.sweep.numeric_tree({'failed_reason': 'PRIVATE transport identity'})
        clock[0] = 0
        original_root = Native.root
        def bad_path(s, source):
            return '/PRIVATE/unexpected' if source.startswith('sed -n') else original_root(s, source)
        with patch.object(Native, 'root', bad_path), contextlib.redirect_stdout(io.StringIO()) as failed_output:
            failed, restored = m.run(Sweep(), Native(), 5000, lambda:clock[0], sleep)
        self.assertEqual(failed['failed_reason'], 'lease_path')
        self.assertNotIn('PRIVATE', json.dumps(failed))
        self.assertNotIn('A9_DRAIN_UNPLUG_NOW', failed_output.getvalue())
        owner = (HERE.parent/'boot-deadline/b-try.sh').read_text()
        forward = owner[owner.index('    # Forward the human unplug prompt'):owner.index('    wait "$hook_pid" || hook_rc=$?')]
        command = ('out='+str(root)+'\nunplug_announced=0\nreplug_announced=0\n'
                   '(echo A9_DRAIN_UNPLUG_NOW > "$out/onb.log"; sleep .2; echo A9_DRAIN_REPLUG_NOW >> "$out/onb.log") &\nhook_pid=$!\n'+forward+'\nwait "$hook_pid"\n')
        replay = sp.run(['/etc/profiles/per-user/user/bin/bash', '-c', command], capture_output=True, text=True, timeout=5)
        self.assertEqual(replay.returncode, 0, replay.stderr)
        self.assertIn('A9_DRAIN_UNPLUG_NOW', replay.stderr)
        self.assertIn('A9_DRAIN_REPLUG_NOW', replay.stderr)

    def test_default_unplugged_and_explicit_attached_fallback_reservation(self):
        with patch.dict(os.environ, {'A9_BTRY_LOGS':str(self.root), 'A9_BTRY_HOLD':'7200',
                                    'A9_BTRY_OWNER_END':'9999999999', 'A9_SWEEP_DRAIN':'1'}, clear=True):
            s = fake.sweep.Sweep(); self.assertEqual(s.drain_mode, 'unplugged'); self.assertEqual(s.drain_reserved,4800)
            with patch.dict(os.environ,A9_DRAIN_UNPLUG_WINDOW_S='900'):
                self.assertEqual(fake.sweep.Sweep().drain_reserved,5100)
                self.assertEqual(m.unplug_window(),900)
            for value in ('0','-1','x','21601'):
                with patch.dict(os.environ,A9_DRAIN_UNPLUG_WINDOW_S=value), self.assertRaises(ValueError):
                    m.unplug_window()
            with patch.dict(os.environ, A9_SWEEP_DRAIN_MODE='usb-input-suspend'):
                s = fake.sweep.Sweep(); self.assertEqual(s.drain_reserved,3900)


if __name__ == '__main__': unittest.main(verbosity=2)

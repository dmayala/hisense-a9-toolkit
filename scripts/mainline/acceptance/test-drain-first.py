#!/usr/bin/env python3
"""Owned drain ordering and launch options; every transport is inert."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('drain_first_fake', HERE/'selftest.py')
fake = importlib.util.module_from_spec(spec); spec.loader.exec_module(fake)


class DrainFirst(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.clock = fake.Clock()
        for context in (patch.dict(os.environ, {
                'A9_BTRY_LOGS': str(self.root), 'A9_BTRY_HOLD': '7200',
                'A9_BTRY_OWNER_END': '8200', 'A9_BTRY_IN_HOOK': '1', 'ADB': 'FAKE',
                'PATH': os.environ['PATH'],
                'A9_SWEEP_HVENC_QUALIFY': '0', 'A9_SWEEP_DRAIN': '1'}, clear=True),
                patch.object(fake.sweep.time, 'monotonic', self.clock.monotonic),
                patch.object(fake.sweep.time, 'sleep', self.clock.sleep),
                patch.object(fake.sweep.play.Hook, 'credentials',
                             return_value=('SECRET_TEST_SSID','SECRET_TEST_PASSWORD')),
                contextlib.redirect_stdout(io.StringIO())):
            context.__enter__(); self.addCleanup(context.__exit__, None, None, None)

    def candidate(self, measured=1, skip=None):
        clock = self.clock
        class Candidate(fake.Fake):
            def standby_drain(s):
                s.calls.append(['DRAIN'])
                s.end += s.drain_reserved
                s.command_end = s.end; s.wait_limit = s.end-300
                clock.sleep(3600)
                if skip: s.not_run('10_hourly_drain', reason=skip, measured=0, restored=1)
                else: s.put('10_hourly_drain', measured == 1, measured=measured, restored=1)
        return Candidate()

    def test_first_row_precedes_media_play_and_reuses_wifi_without_new_deadline(self):
        s = self.candidate(); end = s.qualification_end
        s.execute()
        drain = s.calls.index(['DRAIN'])
        media = next(i for i,c in enumerate(s.calls) if c[0] == 'APP' and 'sensors' in c[-1])
        self.assertLess(drain, media)
        self.assertEqual(s.calls.count(['DRAIN']), 1)
        self.assertEqual(sum(c == ['NATIVE', fake.sweep.play.START] for c in s.calls), 1)
        self.assertEqual(s.qualification_end, end)
        self.assertLessEqual(s.end, 8200)

    def test_drain_only_skips_codec_pin_usb_and_restores_on_pass_or_failure(self):
        for measured in (1, 0):
            with self.subTest(measured=measured), patch.dict(os.environ, {
                    'A9_SWEEP_DRAIN_ONLY': '1', 'A9_SWEEP_HVENC_QUALIFY': '1',
                    'A9_SWEEP_PIN_LIFECYCLE': 'fresh-disposable-formatted-b'}):
                self.clock.now = 1000
                s = self.candidate(measured)
                self.assertFalse(s.hvenc_qualify); self.assertFalse(s.pin_requested)
                with patch.object(fake.sweep, 'Sweep', return_value=s):
                    self.assertEqual(fake.sweep.main(), 0 if measured else 1)
                self.assertEqual(s.results['cleanup']['status'], 'PASS')
                self.assertFalse(s.rebooted)
                self.assertEqual(s.calls.count(['DRAIN']), 1)
                self.assertFalse(any(c[0] == 'ENCODER' for c in s.calls))
                self.assertFalse(any(c[0] == 'APP' and c[1] in
                    ('org.a9.cameraprobe', 'org.a9.videoprobe') for c in s.calls))
        with patch.dict(os.environ, A9_DRAIN_ARM='1'):
            self.clock.now = 1000
            s = self.candidate(skip='not_unplugged')
            with patch.object(fake.sweep, 'Sweep', return_value=s):
                self.assertEqual(fake.sweep.main(), 0)
            self.assertEqual(s.results['10_hourly_drain']['status'], 'NOT_RUN')
            self.assertEqual(s.results['10_hourly_drain']['reason'], 'not_unplugged')
            self.assertEqual(s.results['cleanup']['status'], 'PASS')

    def test_launcher_options_and_invalid_window_are_resolved_before_transport(self):
        scripts = self.root/'scripts/mainline'
        (scripts/'acceptance').mkdir(parents=True)
        (scripts/'boot-deadline').mkdir()
        shutil.copyfile(HERE/'run.sh', scripts/'acceptance/run.sh')
        owner = scripts/'boot-deadline/b-try.sh'
        capture = self.root/'launch.json'
        owner.write_text('#!/usr/bin/env python3\nimport json,os\nfrom pathlib import Path\n'
                         'Path('+repr(str(capture))+').write_text(json.dumps(dict(os.environ)))\n')
        owner.chmod(0o700)
        image = self.root/'image'; image.mkdir(exist_ok=True)
        env = dict(os.environ, A9_SWEEP_DRAIN_ONLY='1', A9_DRAIN_UNPLUG_WINDOW_S='900',
                   A9_SWEEP_PIN_LIFECYCLE='fresh-disposable-formatted-b', A9_BTRY_HOLD='7200')
        subprocess.run(['bash', scripts/'acceptance/run.sh', image], env=env,
                       capture_output=True, check=True, timeout=10)
        launched = json.loads(capture.read_text())
        self.assertEqual(launched['A9_DRAIN_UNPLUG_WINDOW_S'], '900')
        self.assertEqual(launched['A9_SWEEP_HVENC_QUALIFY'], '0')
        self.assertEqual(launched['A9_SWEEP_DRAIN'], '1')
        self.assertEqual(launched['A9_BTRY_HOLD'], '7200')
        self.assertNotIn('A9_SWEEP_PIN_LIFECYCLE', launched)
        capture.unlink()
        failed = subprocess.run(['bash', scripts/'acceptance/run.sh', image],
                                env=dict(env, A9_DRAIN_UNPLUG_WINDOW_S='0'),
                                capture_output=True, timeout=10)
        self.assertEqual(failed.returncode, 2)
        self.assertFalse(capture.exists())
        env.pop('A9_BTRY_HOLD'); env.pop('A9_DRAIN_UNPLUG_WINDOW_S')
        env.update(A9_DRAIN_ARM='1', A9_SWEEP_DRAIN_ONLY='0', A9_SWEEP_DRAIN_FIRST='0')
        subprocess.run(['bash', scripts/'acceptance/run.sh', image], env=env,
                       capture_output=True, check=True, timeout=10)
        launched = json.loads(capture.read_text())
        self.assertEqual(launched['A9_DRAIN_UNPLUG_WINDOW_S'], '21000')
        self.assertEqual(launched['A9_BTRY_HOLD'], '21600')
        self.assertEqual(launched['A9_SWEEP_DRAIN_ONLY'], '1')
        self.assertEqual(launched['A9_SWEEP_DRAIN_FIRST'], '1')
        self.assertNotIn('A9_DRAIN_MODE', launched)  # No automatic attached mode.
        env['A9_DRAIN_MODE'] = 'charge_suspend'
        subprocess.run(['bash', scripts/'acceptance/run.sh', image], env=env,
                       capture_output=True, check=True, timeout=10)
        self.assertEqual(json.loads(capture.read_text())['A9_DRAIN_MODE'], 'charge_suspend')


if __name__ == '__main__':
    unittest.main(verbosity=2)

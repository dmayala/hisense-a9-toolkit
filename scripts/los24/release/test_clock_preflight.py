#!/usr/bin/env python3
"""Five focused fallback groups; all container/Ninja execution is mocked."""
import importlib.util
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import test_user_build as retry_fixture
controller = retry_fixture.controller

spec = importlib.util.spec_from_file_location('clock', Path(__file__).with_name('clock_preflight.py'))
clock = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clock)


class ClockFallback(unittest.TestCase):
    def fixture(self):
        fixture = retry_fixture.UserBuildRetry()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        helper = fixture.kit/'scripts/los24/release/clock_preflight.py'
        helper.parent.mkdir(parents=True)
        helper.write_text('fixture helper')
        return fixture

    def test_ninja_build_keeps_copy_restore_cache_and_artifact_checks(self):
        f = self.fixture()
        with patch.object(controller.shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(500*clock.GIB, 0, 500*clock.GIB)):
            f.invoke('--clock-safe-ninja')
        f.assert_restored()
        self.assertTrue((f.out/'system-build.json').is_file())
        self.assertIn('python3', f.calls[0])

    def test_preflight_refusal_and_retry_never_swap_source_or_build(self):
        f = self.fixture()
        (f.out/'build-inputs.json').write_text('previous inputs')
        f.behavior = 'canary-fail'
        with patch.object(controller.shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(500*clock.GIB, 0, 500*clock.GIB)):
            with self.assertRaises(subprocess.CalledProcessError):
                f.invoke('--clock-safe-ninja', '--preflight-only')
            f.assert_restored()
            f.behavior = 'success'
            f.invoke('--clock-safe-ninja', '--preflight-only')
        f.assert_restored()
        self.assertFalse((f.out/'system-build.json').exists())
        self.assertEqual((f.out/'build-inputs.json').read_text(), 'previous inputs')
        self.assertTrue(all('python3' in command for command in f.calls))

    def test_disk_floors_refuse_before_build(self):
        f = self.fixture()
        with patch.object(controller.shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(10*clock.GIB, 0, 10*clock.GIB)):
            with self.assertRaisesRegex(RuntimeError, '15 GiB'):
                f.invoke('--clock-safe-ninja')
        f.assert_restored()
        self.assertFalse(f.calls)
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)/'probe'
            with patch.object(clock.shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(100*clock.GIB, 0, 100*clock.GIB)), \
                 patch('sys.argv', ['clock', '--root', temp, '--out', str(out)]):
                with self.assertRaisesRegex(RuntimeError, '200 GiB'):
                    clock.main()
            import json
            self.assertFalse(json.loads((out/'preflight.json').read_text())['passed'])

    def test_clock_bounds_real_server_mtime_not_client_utime(self):
        from types import SimpleNamespace
        for skew, accepted in ((12.9, True), (0, True), (31, False), (-2, False)):
            with self.subTest(skew=skew), tempfile.TemporaryDirectory() as temp, \
                 patch.object(clock.time, 'time_ns', return_value=100_000_000_000), \
                 patch.object(clock.os, 'fstat', return_value=SimpleNamespace(st_mtime_ns=int((100+skew)*1e9))):
                if accepted:
                    self.assertEqual(len(clock.measure(Path(temp))), 3)
                else:
                    with self.assertRaisesRegex(RuntimeError, 'outside supported'):
                        clock.measure(Path(temp))

    def test_canary_requires_rebuild_noop_and_strict_missing_output(self):
        permit_missing = False
        def fake(command, **kw):
            root = kw['cwd']
            self.assertIn('missingoutfile=err', command)
            self.assertIn('oldoutput=err', command)
            if command[-1] == 'never-created':
                return subprocess.CompletedProcess(command, 0 if permit_missing else 1,
                    'ninja: output file missing after successful execution: never-created')
            data = (root/'input').read_bytes()
            output = root/'output'
            message = 'ninja: no work to do.' if output.exists() and output.read_bytes() == data else 'copy'
            output.write_bytes(data)
            return subprocess.CompletedProcess(command, 0, message)
        with tempfile.TemporaryDirectory() as temp, patch.object(clock.sp, 'run', side_effect=fake):
            self.assertEqual(len(clock.canary(Path('/fixture/ninja'), Path(temp))), 4)
        permit_missing = True
        with tempfile.TemporaryDirectory() as temp, patch.object(clock.sp, 'run', side_effect=fake):
            with self.assertRaisesRegex(RuntimeError, 'unexpected result'):
                clock.canary(Path('/fixture/ninja'), Path(temp))


if __name__ == '__main__':
    unittest.main()

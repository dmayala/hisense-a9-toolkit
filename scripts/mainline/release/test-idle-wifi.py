#!/usr/bin/env python3
"""Exercise daily rendering and reuse the existing lifecycle fixture."""
import importlib.util
from pathlib import Path
import subprocess as sp
import unittest

HERE = Path(__file__).resolve().parent


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE/filename)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


idle = load('idle', 'idle-wifi.py')
daily_test = load('daily_test', 'test-daily-wifi.py')
before = daily_test.CONTROL
daily_test.CONTROL = idle.controller(before)


class Render(unittest.TestCase):
    def test_diagnostics_removed_and_enforcement_kept(self):
        after = daily_test.CONTROL
        sp.run(['sh', '-n'], input=after, text=True, check=True)
        self.assertNotIn('"$TOOLS/strace"', after)
        self.assertNotIn('"$D/$role.trace"', after)
        self.assertNotIn('awk -f "$AUDIT"', after)
        self.assertIn('runcon u:r:a9_wifi_radio:s0 "/vendor/bin/a9-wifi-lifetime" "$role"', after)
        # Every immutable sandbox/descriptor check survives. Parent exe checks
        # change identity only; ordered stop still freezes and joins that parent.
        for first, following in [('firmware_gate()', 'admission_file()'),
                                 ('release_check()', 'release_watch()'),
                                 ('descriptors()', 'observe()'),
                                 ('load_identity()', 'freshness()')]:
            self.assertIn(before[before.index(first):before.index(following, before.index(first))], after)
        for token in ['NoNewPrivs:', 'Seccomp:', 'CapBnd', 'noswap/',
                      'stop_modem # do not dismantle storage', 'kill -STOP "$tracer"']:
            self.assertIn(token, after)
        self.assertIn('            sleep 5\n', after)
        self.assertIn('            sleep 10\n', after)
        watcher = (HERE.parent/'android/vendor/bin/a9ml-eink.sh').read_text()
        self.assertEqual(idle.eink_watcher(watcher), watcher)
        self.assertIn('kernel recovery remains active', idle.eink_watcher('header\nwatch)\n    original-body\n'))
        self.assertIn('    original-body\n', idle.eink_watcher('header\nwatch)\n    original-body\n'))


if __name__ == '__main__':
    suite = unittest.TestSuite([Render('test_diagnostics_removed_and_enforcement_kept')])
    for name in ['test_full_owner_two_failures_then_serving_after_slow_proofs',
                 'test_daily_post_start_accepts_wlan_services_without_diag_handshake',
                 'test_rearm_keeps_ram_when_writer_uncertain_or_worker_alive']:
        suite.addTest(daily_test.Daily(name))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())

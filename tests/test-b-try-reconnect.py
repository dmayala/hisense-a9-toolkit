#!/usr/bin/env python3
"""Replay production mode detection using shell fakes only; no USB or adb."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT/'scripts/mainline/boot-deadline/b-try.sh').read_text()
MODE = SOURCE[SOURCE.index('mode() {'):SOURCE.index('reset_edl() {')]


class Reconnect(unittest.TestCase):
    def test_state_recheck_and_bounded_reconnect(self):
        for initial, retried, reconnect_rc, expected, reconnect in (
                ('offline', 'device', 0, 'device', True),
                ('offline', 'offline', 124, 'offline', True),
                ('device', 'device', 0, 'device', False),
                ('recovery', 'recovery', 0, 'recovery', False)):
            with self.subTest(initial=initial, retried=retried), tempfile.TemporaryDirectory() as tmp:
                script = r'''
timeout() {
  printf 'timeout %s\n' "$*" >> "$FIXTURE/calls"
  while [[ $1 == --* ]]; do shift; done
  shift; "$@"
}
edl_count() { echo 0; }
fake_fb() { return 1; }
fake_adb() {
  printf '%s\n' "$*" >> "$FIXTURE/adb-calls"
  case "$*" in
    'get-state')
      if [[ -f $FIXTURE/reconnected ]]; then echo "$RETRIED"; else echo "$INITIAL"; fi ;;
    'reconnect offline') touch "$FIXTURE/reconnected"; return "$RECONNECT_RC" ;;
    *) return 99 ;;
  esac
}
ADB=fake_adb FB=fake_fb
''' + MODE + '\nmode\n'
                p = subprocess.run(['bash', '-eu', '-o', 'pipefail', '-c', script],
                                   env=dict(os.environ, FIXTURE=tmp, INITIAL=initial,
                                            RETRIED=retried, RECONNECT_RC=str(reconnect_rc)),
                                   capture_output=True, text=True, timeout=3)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(p.stdout.strip(), expected)
                calls = (Path(tmp)/'adb-calls').read_text().splitlines()
                self.assertEqual(calls, ['get-state', 'reconnect offline', 'get-state']
                                 if reconnect else ['get-state'])
                if reconnect:
                    self.assertIn('timeout --kill-after=1 3 fake_adb reconnect offline',
                                  (Path(tmp)/'calls').read_text())


if __name__ == '__main__':
    unittest.main(verbosity=2)

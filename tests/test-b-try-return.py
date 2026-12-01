#!/usr/bin/env python3
"""Production A wait/repair/return with inert transports; no phone access."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT/'scripts/mainline/boot-deadline/b-try.sh').read_text()
FUNCTIONS = SOURCE[SOURCE.index('android_a() {'):SOURCE.index('\nrecovery() {')]
FAKES = r'''
set -euo pipefail
formatted=1 attempted=1 a_repair_attempted=0 a_return_recovery=0 a_prepare_attempted=0
deadline=300 boot_slot= boot_completed= m_state=device slot=_b
formats=0 clears=0 ADB=adb_cmd FB=fb_cmd SECONDS=0
timeout() { while [[ $1 == --* ]]; do shift; done; shift; "$@"; }
mode() { echo "$m_state"; }
sleep() { SECONDS=$((SECONDS+$1)); }
wait_mode() { [[ $m_state == "$1" ]]; }
probe_boot() {
  boot_slot=$slot; boot_completed=0
  if [[ $m_state == device ]]; then boot_completed=1; fi
}
adb_cmd() {
  printf 'adb %s\n' "$*" >>"$out/calls"
  case "$*" in
    get-state) echo "$m_state" ;;
    'reboot recovery') m_state=recovery ;;
    'shell getprop ro.boot.slot_suffix')
      if [[ $SCENARIO == wrong-slot || ( $SCENARIO == retry-wrong-slot && $formats == 1 ) ]]; then
        echo _b
      else echo "$slot"; fi ;;
    *A9_RETURN_A_DIAGNOSTICS*)
      [[ $SCENARIO != capture-error ]] || return 1
      echo 'A9_RETURN_A_DIAGNOSTICS'; ;;
    'shell twrp format data')
      formats=$((formats+1))
      if [[ $SCENARIO == format-error ]]; then return 1; fi
      if [[ $SCENARIO == retry* && ( $formats == 1 || $SCENARIO == retry-error ) ]]; then
        echo 'Unable to wipe: In use'
      else echo Done; fi ;;
    'shell dd if=/dev/zero of=/dev/block/by-name/metadata bs=1M count=4') clears=$((clears+1)) ;;
    'shell sh /system/bin/rebootsystem.sh') [[ $SCENARIO != bcb-error ]] ;;
    reboot)
      if [[ $SCENARIO != android-retry-failed ]]; then m_state=device; fi ;;
    *) return 99 ;;
  esac
}
bootloader() { echo bootloader >>"$out/calls"; m_state=fastboot; }
fb_cmd() {
  printf 'fb %s\n' "$*" >>"$out/calls"
  case "$*" in
    'set_active a') slot=_a ;;
    'reboot fastboot')
      [[ $SCENARIO != fallback && $SCENARIO != entry-failed ]] || return 1
      m_state=fastbootd ;;
    'getvar is-userspace')
      echo 'is-userspace: yes' ;;
    'reboot recovery')
      [[ $m_state == fastbootd ]] || return 99
      if [[ $SCENARIO == wait-failed ]]; then m_state=fastboot; else m_state=recovery; fi ;;
    reboot)
      if [[ $SCENARIO == healthy-unformatted || $SCENARIO == never-attempted ||
            ( $formats -gt 0 && $SCENARIO != android-retry-failed && $SCENARIO != format-error && $SCENARIO != bcb-error && $SCENARIO != retry-* ) ]]; then
        m_state=device
      else m_state=recovery; fi ;;
    *) return 99 ;;
  esac
}
case "$SCENARIO" in
  healthy-unformatted|unformatted-fallback) formatted=0 ;;
  never-attempted) attempted=0 ;;
  unavailable) m_state=fastboot ;;
esac
first=0 second=0
return_a || first=$?
return_a || second=$?  # A later return/log collection must not format again.
printf '[%s,%s,%s,%s,%s]\n' "$formats" "$clears" "$a_repair_attempted" "$first" "$second"
'''


class ReturnA(unittest.TestCase):
    def replay(self, scenario):
        with tempfile.TemporaryDirectory() as temp:
            # Execute the real 480s Android A wait and recovery detection with
            # a virtual clock, as well as the real format/retry/return code.
            p = subprocess.run(['bash', '-c', FUNCTIONS + FAKES],
                               env=dict(os.environ, out=temp, SCENARIO=scenario),
                               capture_output=True, text=True, timeout=5)
            self.assertEqual(p.returncode, 0, p.stdout+p.stderr)
            return json.loads(p.stdout), (Path(temp)/'calls').read_text().splitlines(), p.stderr

    def test_formatted_run_prepares_a_before_first_android_boot_once(self):
        for scenario in ('prepare', 'capture-error'):
            with self.subTest(scenario=scenario):
                flags, calls, stderr = self.replay(scenario)
                self.assertEqual(flags, [1, 0, 1, 0, 0])
                formatted = calls.index('adb shell twrp format data')
                self.assertLess(calls.index('fb set_active a'), calls.index('fb reboot fastboot'))
                self.assertLess(calls.index('fb reboot recovery'), formatted)
                self.assertLess(formatted, calls.index('adb reboot'))
                self.assertLess(formatted, calls.index('fb reboot'))
                self.assertEqual(calls.count('fb reboot fastboot'), 1)
                self.assertEqual(calls.count('adb shell twrp format data'), 1)
                self.assertIn('before first Android A boot', stderr)
                self.assertNotIn('Android A entered recovery', stderr)
                captured = next(i for i, call in enumerate(calls) if 'A9_RETURN_A_DIAGNOSTICS' in call)
                self.assertLess(captured, formatted)

    def test_entry_failure_retains_the_real_a_fallback_allowance(self):
        for scenario in ('entry-failed', 'wait-failed'):
            with self.subTest(scenario=scenario):
                flags, calls, stderr = self.replay(scenario)
                self.assertEqual(flags, [1, 0, 1, 0, 0])
                self.assertEqual(calls.count('adb shell twrp format data'), 1)
                self.assertIn('Android A entered recovery before boot_completed', stderr)
                self.assertIn('one TWRP data-format repair', stderr)

    def test_unformatted_run_keeps_normal_return_and_recovery_fallback(self):
        for scenario in ('healthy-unformatted', 'never-attempted'):
            with self.subTest(scenario=scenario):
                flags, calls, _ = self.replay(scenario)
                self.assertEqual(flags, [0, 0, 0, 0, 0])
                self.assertNotIn('fb reboot fastboot', calls)
        flags, calls, stderr = self.replay('unformatted-fallback')
        self.assertEqual(flags, [1, 0, 1, 0, 0])
        self.assertNotIn('fb reboot fastboot', calls)
        self.assertIn('Android A entered recovery', stderr)

    def test_wrong_slot_and_format_or_bcb_failure_cannot_repeat_format(self):
        flags, calls, stderr = self.replay('wrong-slot')
        self.assertEqual(flags, [0, 0, 0, 1, 1])
        self.assertNotIn('adb shell twrp format data', calls)
        self.assertIn('recovery is not on slot A', stderr)
        for scenario in ('format-error', 'bcb-error', 'android-retry-failed'):
            with self.subTest(scenario=scenario):
                flags, calls, _ = self.replay(scenario)
                self.assertEqual(flags, [1, 0, 1, 1, 1])
                self.assertEqual(calls.count('adb shell twrp format data'), 1)

    def test_in_use_retry_is_bounded_and_rechecks_slot_a(self):
        for scenario, expected in (('retry', [2, 1, 1, 0, 0]),
                                   ('retry-wrong-slot', [1, 1, 1, 1, 1]),
                                   ('retry-error', [2, 1, 1, 1, 1])):
            with self.subTest(scenario=scenario):
                flags, calls, _ = self.replay(scenario)
                self.assertEqual(flags, expected)
                self.assertEqual(calls.count('adb reboot recovery'), 1)


if __name__ == '__main__': unittest.main(verbosity=2)

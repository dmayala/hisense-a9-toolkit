#!/usr/bin/env python3
"""Five focused groups; real Android mksh, mocked property/HAL commands only."""
import os
from pathlib import Path
import subprocess as sp
import unittest

HERE = Path(__file__).resolve().parent
QEMU = '/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'


class MarkSuccessful(unittest.TestCase):
    def run_script(self, **values):
        # Replace external effects, retaining the actual script's control flow,
        # command substitutions, exit statuses and exact bootctl argument list.
        body = (HERE/'mark-successful.sh').read_text()
        for name in ('getprop', 'log', 'timeout'):
            body = body.replace('/system/bin/'+name, 'fake_'+name)
        prefix = '''fake_getprop() {
    case "$1" in
      sys.boot_completed) echo "$BOOT" ;;
      ro.boot.slot_suffix) echo "$SLOT" ;;
    esac
}
fake_log() { echo "LOG $*"; }
fake_timeout() {
    [ "$1 $2 $3 $4" = '-s KILL 8 /system/bin/bootctl' ] || exit 99
    shift 4
    echo "CALL $*" >&2
    case "$*" in
      get-current-slot) echo "$CURRENT"; return "$CURRENT_RC" ;;
      mark-boot-successful) return "$MARK_RC" ;;
      'is-slot-marked-successful 0') echo "$READBACK"; return "$READBACK_RC" ;;
      *) exit 98 ;;
    esac
}
'''
        env = dict(os.environ, BOOT='1', SLOT='_a', CURRENT='0', CURRENT_RC='0',
                   MARK_RC='0', READBACK='1', READBACK_RC='0', **{})
        env.update({k: str(v) for k, v in values.items()})
        android = Path(os.environ['MARK_SUCCESSFUL_ANDROID'])
        return sp.run([QEMU, '-E', 'LD_LIBRARY_PATH='+str(android/'libs'),
                       str(android/'libs/linker64'), str(android/'sh'), '-c', prefix+body],
                      env=env, text=True, capture_output=True, timeout=10)

    def test_preconditions_never_call_boot_control(self):
        for values in [dict(BOOT='0'), dict(BOOT=''), dict(SLOT='_b'), dict(SLOT='')]:
            with self.subTest(values=values):
                r = self.run_script(**values)
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertNotIn('CALL', r.stderr)

    def test_success_and_idempotent_repeat(self):
        for _ in range(2):
            r = self.run_script()
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual([s for s in r.stderr.splitlines() if s.startswith('CALL ')], ['CALL get-current-slot',
                'CALL mark-boot-successful', 'CALL is-slot-marked-successful 0'])
            self.assertIn('slot A marked successful after boot_completed', r.stdout)

    def test_current_slot_mismatch_or_query_failure(self):
        for values in [dict(CURRENT='1'), dict(CURRENT=''), dict(CURRENT='0\n1'),
                       dict(CURRENT_RC=70), dict(CURRENT_RC=137)]:
            r = self.run_script(**values)
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertEqual([s for s in r.stderr.splitlines() if s.startswith('CALL ')], ['CALL get-current-slot'])

    def test_mark_failure_or_timeout_does_not_claim_success(self):
        for status in [70, 137]:
            r = self.run_script(MARK_RC=status)
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertNotIn('CALL is-slot-marked-successful', r.stderr)
            self.assertNotIn('slot A marked successful', r.stdout)

    def test_readback_and_init_contract(self):
        for values in [dict(READBACK='0', READBACK_RC=70), dict(READBACK_RC=137),
                       dict(READBACK='0'), dict(READBACK=''), dict(READBACK='1\n0')]:
            r = self.run_script(**values)
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertNotIn('slot A marked successful', r.stdout)
        rc = (HERE/'init.a9-mark-successful.rc').read_text()
        self.assertEqual(rc.count('    start a9ml_mark_successful\n'), 1)
        self.assertIn('on property:sys.boot_completed=1 && property:ro.boot.slot_suffix=_a\n', rc)
        self.assertIn('    disabled\n    oneshot\n    timeout_period 30\n', rc)
        self.assertNotIn('/sys/module/a9_boot_deadline', rc)
        import make_persistent as persistent
        rendered = persistent.mark_successful_changes(b'# existing contexts\n')
        self.assertEqual(rendered['bin/a9-mark-successful.sh'], (HERE/'mark-successful.sh').read_bytes())
        self.assertEqual(rendered['etc/init/init.a9-mark-successful.rc'], rc.encode())
        with self.assertRaises(ValueError):
            persistent.mark_successful_changes(rendered['etc/selinux/vendor_file_contexts'])


if __name__ == '__main__':
    unittest.main()

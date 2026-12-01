#!/usr/bin/env python3
"""Five host-only groups exercising the shared helper with an executable fake adb."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('host_adb_sweep', HERE/'onb.py')
sweep = importlib.util.module_from_spec(spec); spec.loader.exec_module(sweep)
host = sweep.adb_host

FAKE = r'''
import json, os, sys, time
from pathlib import Path
root = Path(os.environ['FAKE_ADB_ROOT'])
args = sys.argv[1:]
with (root/'calls').open('a') as f: f.write(json.dumps(args)+'\n')
if args in (['push', '--hold'], ['-L', 'tcp:5037', 'fork-server', 'server', '--hold']):
    print('holding', flush=True)
    time.sleep(60)
    sys.exit(0)
cfg = json.loads((root/'state').read_text())
def save(): (root/'state').write_text(json.dumps(cfg))
if args == ['reconnect', 'offline']:
    if cfg['recovery'] == 'reconnect': cfg['offline'] = False
    save(); sys.exit(0)
if args == ['kill-server']: sys.exit(0)
if args == ['start-server']:
    if cfg['recovery'] == 'server': cfg['offline'] = False
    save(); sys.exit(0)
if args == ['get-state']:
    if cfg['recovery'] == 'slow': time.sleep(60)
    print('offline' if cfg['offline'] else 'device')
    sys.exit(1 if cfg['offline'] and not cfg.get('state_rc0') else 0)
if args == ['reboot']:
    if cfg['offline']:
        print('error: device offline', file=sys.stderr); sys.exit(1)
    cfg.update(offline=True, rebooted=True); save()
    print('error: closed PRIVATE_IDENTIFIER', file=sys.stderr); sys.exit(1)
if cfg['trigger'] == args[0] or (cfg['trigger'] == 'execute' and args[0] == 'shell'):
    cfg.update(offline=True, trigger=''); save()
if cfg['offline']:
    message = 'adb: error: failed to get feature set: device offline' if args[0] == 'push' else 'error: device offline'
    print(message, file=sys.stderr); sys.exit(1)
if args[0] == 'push': sys.exit(0)
if args[0] == 'shell':
    if cfg.get('remote_failure'):
        print('command started\nerror: device offline\n__A9_ONB_RC=7'); sys.exit(1)
    if args[-1].startswith('cat /proc/sys/kernel/random/boot_id;'):
        boot = 'new' if cfg.get('rebooted') and not cfg.get('same_boot') else 'old'
        print(boot+'\n_b'+ ('\n1' if 'sys.boot_completed' in args[-1] else ''))
    else: print('native_ok 1\n__A9_ONB_RC=0')
    sys.exit(0)
raise SystemExit(99)
'''


class HostAdb(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.adb = self.root/'fake-adb'
        self.adb.write_text('#!'+sys.executable+'\n'+FAKE); self.adb.chmod(0o700)
        env = patch.dict(os.environ, ADB=str(self.adb), FAKE_ADB_ROOT=str(self.root),
                         XDG_RUNTIME_DIR=str(self.root), A9_BTRY_LOGS=str(self.root),
                         A9_BTRY_IN_HOOK='1', A9_BTRY_ROOT='nc', A9_SWEEP_SECONDS='3300',
                         A9_SWEEP_HVENC_QUALIFY='0')
        env.start(); self.addCleanup(env.stop)
        self.configure()

    def configure(self, **kwargs):
        cfg = dict(offline=False, trigger='', recovery='reconnect')
        cfg.update(kwargs)
        (self.root/'state').write_text(json.dumps(cfg))
        (self.root/'calls').write_text('')

    def calls(self):
        return [json.loads(line) for line in (self.root/'calls').read_text().splitlines()]

    def invoke(self, obj=None, **kwargs):
        return (obj or host.Host(self.adb)).run([str(self.adb), 'shell', '-T', 'inert'],
                    stdout=sp.PIPE, stderr=sp.STDOUT, timeout=kwargs.pop('timeout', 3), **kwargs)

    def test_restart_recovers_without_resending_request_or_faking_health(self):
        for recovery, same_boot in [('reconnect', False), ('server', False), ('reconnect', True)]:
            with self.subTest(recovery=recovery, same_boot=same_boot):
                self.configure(recovery=recovery, same_boot=same_boot)
                obj = sweep.Sweep()
                obj.monitor = lambda **kw: None
                obj.wait_restart = lambda seconds, predicate: any(predicate() for _ in range(3))
                obj.native = lambda source: (0, 'sensor_ready 1\naudio_ready 1\ndata_mounts 1\n'
                                             'real_data_required 1\ndata_f2fs 1\ndata_tmpfs 0\ndata_ready 1\n')
                obj.app = lambda *args: dict(completed=1, camera_count=2, sensor_count=4)
                health_ok = recovery == 'reconnect' and not same_boot
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(obj.restart(), not same_boot)
                    if not same_boot:
                        self.assertEqual(obj.results['01_restart']['status'], 'NOT_RUN')
                        obj.restart_health(health_ok, health_ok)
                row = obj.results['01_restart']; d = row['evidence']
                self.assertEqual(row['status'], 'PASS' if health_ok else 'FAIL')
                self.assertEqual(d['request_rc'], 1)
                self.assertEqual(d['request_error_kind'], 2)
                self.assertEqual(d['boot_id_changed'], int(not same_boot))
                self.assertEqual(d['host_adb_reconnects'], 1)
                self.assertEqual(d['host_adb_server_restarts'], int(recovery == 'server'))
                self.assertEqual(self.calls().count(['reboot']), 1)
                self.assertNotIn('PRIVATE_IDENTIFIER', (self.root/'acceptance.json').read_text()+output.getvalue())

    def test_real_root_push_and_execute_recover_but_remote_failure_is_not_replayed(self):
        for trigger in ('push', 'execute', 'remote_failure'):
            with self.subTest(trigger=trigger):
                self.configure(trigger=trigger, remote_failure=trigger == 'remote_failure')
                result = sp.run([sys.executable, '-B', HERE.parent/'boot-deadline/onb-root.py'],
                                input='printf "inert 1\\n"', text=True, capture_output=True, timeout=5)
                calls = self.calls()
                self.assertEqual(result.returncode == 0, trigger != 'remote_failure', result.stderr)
                self.assertEqual(sum(c[0] == 'push' for c in calls), 2 if trigger == 'push' else 1)
                self.assertEqual(sum(c[0] == 'shell' for c in calls), 2 if trigger == 'execute' else 1)
                self.assertEqual(calls.count(['reconnect', 'offline']), int(trigger != 'remote_failure'))

    def test_another_transfer_or_shared_command_lock_prevents_server_restart(self):
        self.configure(offline=True, recovery='server')
        client = sp.Popen([str(self.adb), 'push', '--hold'], stdout=sp.PIPE)
        try:
            self.assertEqual(client.stdout.readline(), b'holding\n')
            self.assertTrue(host.other_adb_client(self.adb))
            obj = host.Host(self.adb); self.assertNotEqual(self.invoke(obj).returncode, 0)
            self.assertEqual(obj.evidence['restart_busy'], 1)
            self.assertNotIn(['kill-server'], self.calls())
            self.assertIsNone(client.poll())
        finally:
            client.terminate(); client.wait(timeout=3); client.stdout.close()
        # Cooperative commands are protected even before an adb child exists.
        with obj.lock(time.monotonic()+3):
            self.assertFalse(host.Host(self.adb).recover(time.monotonic()+1))
        self.assertNotIn(['kill-server'], self.calls())
        server = sp.Popen([str(self.adb), '-L', 'tcp:5037', 'fork-server', 'server', '--hold'], stdout=sp.PIPE)
        try:
            self.assertEqual(server.stdout.readline(), b'holding\n')
            self.assertFalse(host.other_adb_client(self.adb))
            self.assertEqual(self.invoke().returncode, 0)
            self.assertIsNone(server.poll())  # Only the fake kill-server command was issued.
        finally:
            server.terminate(); server.wait(timeout=3); server.stdout.close()
        self.assertEqual(self.calls().count(['kill-server']), 1)

    def test_persistent_offline_has_one_restart_across_helper_instances_and_a_deadline(self):
        self.configure(offline=True, recovery='never')
        for _ in range(2): self.assertNotEqual(self.invoke().returncode, 0)
        self.assertEqual(self.calls().count(['kill-server']), 1)
        self.assertEqual(self.calls().count(['start-server']), 1)
        self.assertEqual(sum(c[0] == 'shell' for c in self.calls()), 2)
        self.configure(offline=True, recovery='slow')
        start = time.monotonic()
        self.assertNotEqual(self.invoke(timeout=.3).returncode, 0)
        self.assertLess(time.monotonic()-start, 1)
        self.assertNotIn(['kill-server'], self.calls())
        self.configure(offline=True, state_rc0=True)
        obj = host.Host(self.adb)
        result = obj.run([str(self.adb), 'get-state'], stdout=sp.PIPE, stderr=sp.STDOUT, timeout=3)
        self.assertEqual(result.stdout, b'device\n')
        self.assertEqual(self.calls(), [['get-state'], ['reconnect', 'offline'], ['get-state'], ['get-state']])

    def test_nonoffline_errors_do_not_trigger_recovery_and_reboot_is_never_retried(self):
        for output in ('device unauthorized', 'no devices/emulators found', 'permission denied',
                       'native data\nerror: device offline', 'device offline\n__A9_ONB_RC=1'):
            self.assertFalse(host.offline(output))
            with patch.object(host.sp, 'run', return_value=sp.CompletedProcess([], 1, b'', output.encode())) as run:
                self.assertEqual(self.invoke().returncode, 1)
                self.assertEqual(run.call_count, 1)
        obj = host.Host(self.adb)
        # Force the one reboot command itself to return offline before dispatch.
        with patch.object(host.sp, 'run', wraps=sp.run) as run:
            self.configure(offline=True)
            result = obj.run([str(self.adb), 'reboot'], stdout=sp.PIPE, stderr=sp.PIPE, timeout=3)
        self.assertEqual(result.returncode, 1)
        self.assertIn(b'offline', result.stderr)
        self.assertEqual(self.calls().count(['reboot']), 1)
        self.assertEqual(run.call_count, 3)  # request, reconnect, get-state
        self.assertFalse(json.loads((self.root/'state').read_text()).get('rebooted'))


if __name__ == '__main__': unittest.main(verbosity=2)

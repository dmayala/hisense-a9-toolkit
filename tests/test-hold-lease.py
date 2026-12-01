#!/usr/bin/env python3
"""Actual lease writer and deadman predicates, fake clock/sysfs, Android shell."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('lease', ROOT/'scripts/mainline/boot-deadline/hold-lease.py')
lease = importlib.util.module_from_spec(spec); spec.loader.exec_module(lease)
ANDROID = Path('/home/user/A9-build/mainline/sol-wifi/target-audit/bin')
DEADMAN = (ROOT/'scripts/mainline/android/vendor/bin/a9ml-deadman.sh').read_text()
PREDICATES = DEADMAN[DEADMAN.index('cap() {'):DEADMAN.index('\n# phase 1')]


class Lease(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.stay = self.root/'stay'
        self.script = self.root/'deadman'; self.script.write_text('STAY=/dev/a9-row29-hold/stay\n')
        self.up = self.root/'uptime'; self.prop = self.root/'maxstay'
        self.host = 0; self.phone = 200; self.calls = 0; self.slot = '_b'

    def renew(self, *args, **kwargs):
        kwargs.setdefault('probe', self.transport)
        return lease.renew(*args, **kwargs)

    def shell(self, source, root=False):
        self.up.write_text(str(self.phone)+'.00 0\n')
        source = source.replace('/vendor/bin/a9ml-deadman.sh', str(self.script)).replace('/proc/uptime', str(self.up))
        source = source.replace('touch "$stay"', 'touch '+str(self.stay))
        stubs = ('getprop() { case "$1" in ro.boot.slot_suffix) echo '+self.slot+';; '
                 'sys.boot_completed) echo 1;; vendor.a9ml.maxstay) cat '+str(self.prop)+';; esac; }\n'
                 'setprop() { '+('' if root else 'return 1; ')+
                 '[ "$1" = vendor.a9ml.maxstay ] || exit 90; echo "$2" >'+str(self.prop)+'; }\n')
        if not root: stubs += 'sed() { return 1; }\n'
        return subprocess.run([str(ANDROID/'sh'), '-c', stubs+source], capture_output=True,
                              env=dict(os.environ, PATH=str(ANDROID)+':'+os.environ['PATH']), timeout=5)

    def transport(self, argv, **kwargs):
        self.calls += 1
        if argv[0] == sys.executable:
            self.assertEqual(Path(argv[2]).name, 'onb-root.py')
            self.assertEqual(argv[3], '--timeout')
            self.assertLessEqual(float(argv[4]), 8)
            return self.shell(kwargs['input'].decode(), root=True)
        self.assertEqual(argv[:3], ['FAKE', 'shell', '-T'])
        self.assertNotIn('setprop', argv[-1])
        self.assertNotIn('sed ', argv[-1])
        result = self.shell(argv[-1])
        if result.returncode == 0 and 'A9_HOLD_READY' not in argv[-1]:
            os.utime(self.stay, (self.phone, self.phone))
        return result

    def held(self):
        source = ('STAY='+str(self.stay)+'\nMAXSTAY=7200\nFRESH=600\n'
                  'up() { echo '+str(self.phone)+'; }\n'
                  'date() { echo '+str(self.phone)+'; }\n'+PREDICATES+'\nheld\n')
        return self.shell(source).returncode == 0

    def test_restart_renews_volatile_lease_without_restarting_owner_deadline(self):
        self.assertTrue(self.renew('FAKE', 10800, now=lambda:self.host, run=self.transport))
        self.assertEqual(int(self.prop.read_text()), 11060)
        # 01_restart clears /dev and properties. The same host deadline remains.
        self.stay.unlink(); self.prop.unlink(); self.host = 1000; self.phone = 110
        self.assertTrue(self.renew('FAKE', 10800, now=lambda:self.host, run=self.transport))
        self.assertEqual(int(self.prop.read_text()), 9970)
        # Beyond the old 7200s uptime cap, a live owner's heartbeat still holds.
        self.host += 7403; self.phone += 7403
        self.assertTrue(self.renew('FAKE', 10800, now=lambda:self.host, run=self.transport))
        self.assertTrue(self.held())
        self.assertEqual(int(self.prop.read_text()), 9970)
        # Losing the owner does not disable the original 600s freshness bound.
        self.phone += 601
        self.assertFalse(self.held())
        self.host = 10800; before = self.calls
        self.assertFalse(self.renew('FAKE', 10800, now=lambda:self.host, run=self.transport))
        self.assertEqual(self.calls, before)

    def test_failed_renewals_recover_and_deadman_still_expires(self):
        def renew():
            return self.renew('FAKE', 10800, now=lambda:self.host, run=self.transport)
        self.assertTrue(renew())
        saved = self.prop.read_text()
        # Integ34's 28 fast failures: no new heartbeat/property during outage.
        for _ in range(28):
            self.host += 3; self.phone += 3
            self.assertFalse(self.renew('FAKE', 10800, now=lambda:self.host,
                run=lambda *a, **k: subprocess.CompletedProcess(a, 1, stdout=b''), report=lambda _:None))
        self.assertTrue(self.held()); self.assertEqual(self.prop.read_text(), saved)
        self.assertTrue(renew())
        self.phone += 599; self.assertTrue(self.held())
        self.phone += 1; self.assertFalse(self.held())
        # A fresh file cannot bypass the absolute owner-derived uptime cap.
        self.phone = int(self.prop.read_text())
        os.utime(self.stay, (self.phone, self.phone))
        self.assertFalse(self.held())

    def test_real_root_helper_reports_push_and_execution_failures_then_recovers(self):
        mode = self.root/'mode'; mode.write_text('push')
        pidfile = self.root/'client-pid'
        fake = self.root/'fake-adb'
        fake.write_text('#!'+sys.executable+'\nimport os,sys,time\nfrom pathlib import Path\n'
            'mode=Path('+repr(str(mode))+').read_text()\n'
            'if sys.argv[1:]==["reconnect","offline"]:\n'
            ' Path('+repr(str(mode))+').write_text("booting");sys.exit(0)\n'
            'if sys.argv[1:]==["get-state"]:\n'
            ' print("device");sys.exit(0)\n'
            'if sys.argv[1:3]==["shell","-T"] and "A9_HOLD_READY" in sys.argv[-1]:\n'
            ' if mode in ("absent","offline"):\n'
            '  print("error: no devices/emulators found" if mode=="absent" else "error: device offline");sys.exit(1)\n'
            ' print("A9_HOLD_READY slot=_b completed="+("0" if mode=="booting" else "1"));sys.exit(0)\n'
            'if sys.argv[1]=="push":\n'
            ' if mode=="push":\n'
            '  print("adb: device PRIVATE_IDENTIFIER not found");sys.exit(1)\n'
            'else:\n'
            ' if mode=="execute":\n'
            '  Path('+repr(str(pidfile))+').write_text(str(os.getpid()));time.sleep(60)\n'
            ' print("/dev/a9-row29-hold/stay\\n__A9_ONB_RC=0")\n')
        fake.chmod(0o700)
        env = dict(os.environ, ADB=str(fake), A9_BTRY_IN_HOOK='1',
                   A9_BTRY_ROOT='nc', A9_BTRY_LOGS=str(self.root), XDG_RUNTIME_DIR=str(self.root))
        reports = []
        def transport(argv, **kwargs):
            if argv[0] != sys.executable: return self.transport(['FAKE', *argv[1:]], **kwargs)
            # Exercise the actual helper with a short synthetic client budget.
            self.assertEqual(argv[3:], ['--timeout', '8'])
            return subprocess.run(argv[:-1]+['.2'], env=env, **kwargs)
        def renew():
            return self.renew('FAKE', 10800, now=lambda:self.host, run=transport, report=reports.append)
        self.assertFalse(renew())
        self.assertEqual(reports.pop(), 'HOLD_LEASE failure=root phase=1 rc=1 kind=1')
        self.assertFalse(self.stay.exists())
        mode.write_text('execute')
        self.assertFalse(renew())
        self.assertEqual(reports.pop(), 'HOLD_LEASE failure=root phase=2 rc=124 kind=6')
        self.assertFalse(Path('/proc/'+pidfile.read_text()).exists())
        self.assertFalse(self.stay.exists())
        mode.write_text('okay')
        self.assertTrue(renew()); self.assertTrue(self.stay.exists())
        self.assertEqual(reports, [])
        # The actual helper is no longer invoked throughout integ39's 28
        # absent-transport renewals. Offline recovery may reconnect, but cannot
        # push until the shell reports a completed B boot.
        failed = set(self.root.glob('onb-root-failed-*.sh'))
        self.stay.unlink()
        host = lease.adb_host.Host(str(fake))
        with patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.root)}):
            mode.write_text('absent')
            for _ in range(28):
                self.assertFalse(self.renew(str(fake), 10800, now=lambda:self.host,
                                           run=transport, probe=host.run, report=reports.append))
            self.assertEqual(reports, ['HOLD_LEASE waiting=transport']*28)
            reports.clear()
            for state in ('booting', 'offline'):
                mode.write_text(state)
                self.assertFalse(self.renew(str(fake),10800,now=lambda:self.host,
                                           run=transport,probe=host.run,report=reports.append))
                self.assertEqual(reports.pop(), 'HOLD_LEASE waiting=boot')
            self.assertEqual(host.evidence['reconnects'], 1)
            self.assertEqual(host.evidence['server_restarts'], 0)
            self.assertEqual(set(self.root.glob('onb-root-failed-*.sh')), failed)
            self.assertFalse(self.stay.exists())
            mode.write_text('okay')
            self.assertTrue(self.renew(str(fake),10800,now=lambda:self.host,
                                      run=transport,probe=host.run,report=reports.append))
            self.assertTrue(self.stay.exists())
        # No heartbeat if the owner expires while the root request is in flight.
        self.stay.unlink()
        def late(argv, **kwargs):
            self.host = 10800
            return subprocess.CompletedProcess(argv, 0, stdout=b'/dev/a9-row29-hold/stay\n')
        self.assertFalse(self.renew('FAKE',10800,now=lambda:self.host,run=late))
        self.assertFalse(self.stay.exists())
        self.host = 0
        def late_probe(argv, **kwargs):
            self.host = 10800
            return subprocess.CompletedProcess(argv, 0, stdout=b'A9_HOLD_READY slot=_b completed=1\n')
        self.assertFalse(self.renew('FAKE',10800,now=lambda:self.host,
                                    probe=late_probe,run=lambda *a,**k:self.fail('root after deadline')))

    def test_no_renewal_on_a_and_original_uptime_cap_remains(self):
        self.slot = '_a'
        self.assertFalse(self.renew('FAKE', 7200, now=lambda:0, run=self.transport))
        self.assertFalse(self.stay.exists()); self.assertFalse(self.prop.exists())
        self.slot = '_b'
        self.assertTrue(self.renew('FAKE', 86400, now=lambda:0, run=self.transport))
        self.assertEqual(int(self.prop.read_text()), 21600)
        self.phone = 21600
        self.assertFalse(self.held())
        requests = []
        def bad_path(argv, **kwargs):
            requests.append(argv)
            return subprocess.CompletedProcess(argv, 0, stdout=b'/unexpected/lease\n')
        self.assertFalse(self.renew('FAKE', 7200, now=lambda:0, run=bad_path))
        self.assertEqual(len(requests), 1)  # Never interpolate an arbitrary root response into shell.

    def test_keeper_exits_when_its_host_owner_exits(self):
        marker = self.root/'renewed'
        fake = self.root/'fake-transport'
        fake.write_text('#!'+sys.executable+'\nfrom pathlib import Path\nPath('+repr(str(marker))+').touch()\n')
        fake.chmod(0o700)
        helper = ROOT/'scripts/mainline/boot-deadline/hold-lease.py'
        parent = ('import subprocess,sys,time\nfrom pathlib import Path\n'
                  'p=subprocess.Popen([sys.executable,"-B",'+repr(str(helper))+',"--deadline",str(time.monotonic()+60)],'
                  'stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\nprint(p.pid,flush=True)\n'
                  'end=time.monotonic()+5\n'
                  'while not Path('+repr(str(marker))+').exists() and time.monotonic()<end: time.sleep(.02)\n')
        result = subprocess.run([sys.executable, '-c', parent], env=dict(os.environ, ADB=str(fake),
                                A9_BTRY_IN_HOOK='1', A9_BTRY_LOGS=str(self.root), A9_BTRY_ROOT='adb',
                                XDG_RUNTIME_DIR=str(self.root)),
                                capture_output=True, text=True, check=True, timeout=8)
        self.assertTrue(marker.exists())
        pid = int(result.stdout)
        end = time.monotonic()+3
        while time.monotonic() < end:
            try:
                stat = Path('/proc/'+str(pid)+'/stat').read_text()
                if stat[stat.rfind(')')+2:].split()[0] in ('Z', 'X'): return
            except FileNotFoundError: return
            time.sleep(.05)
        self.fail('lease keeper survived its owner')


if __name__ == '__main__': unittest.main(verbosity=2)

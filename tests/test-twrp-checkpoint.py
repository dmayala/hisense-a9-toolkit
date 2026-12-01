#!/usr/bin/env python3
"""Three focused host groups; all adb/mount/sync operations are fakes."""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess as sp
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]


class Checkpoint(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='a9-twrp-checkpoint-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        scripts = self.root / 'scripts'; scripts.mkdir()
        for name in ('twrp.sh', 'twrp-backup.sh', 'twrp-restore.sh', 'twrp-checkpoint.sh'):
            shutil.copyfile(REPO / 'scripts' / name, scripts / name)
        (scripts / 'a9-env.sh').write_text('''
A9_HOME="$TEST_ROOT"; A9_BACKUPS="$TEST_ROOT/backups"
a9_usb_lock_inherit() { :; }
a9_adb_state() { if [ -f "$TEST_ROOT/rebooted" ]; then echo device; else echo recovery; fi; }
a9_wait_stable() { :; }; a9_wait_boot() { :; }
a9_run_dir() { A9_RUN="$TEST_ROOT/run"; mkdir -p "$A9_RUN"; }
a9_su() { :; }
''')
        # twrp.sh is called as an executable by backup/restore.
        (scripts / 'twrp.sh').chmod(0o755)
        (scripts / 'a9-health.sh').write_text('#!/bin/sh\necho "{}"\n')
        (scripts / 'a9-health.sh').chmod(0o755)
        self.log = self.root / 'calls'; self.log.touch()
        self.mounts = self.root / 'mounts'
        self.mounts.write_text('/dev/dm-0 /data f2fs rw,checkpoint=disable:0,inlinecrypt 0 0\n')
        binpath = self.root / 'bin'; binpath.mkdir()
        for name, body in {
            'sleep': 'exit 0',
            'sync': 'echo sync >> "$TEST_ROOT/calls"; test "${SYNC_FAIL:-0}" = 0',
            'mount': '''echo enable >> "$TEST_ROOT/calls"
[ "${REMOUNT_FAIL:-0}" = 0 ] || exit 1
[ "${KEEP_DISABLED:-0}" = 0 ] || exit 0
sed -i 's/checkpoint=disable[^, ]*/checkpoint=enable/g' "$TEST_ROOT/mounts"''',
        }.items():
            p = binpath / name; p.write_text('#!/bin/sh\n' + body + '\n'); p.chmod(0o755)
        fake = binpath / 'fake-adb'
        fake.write_text('''#!/usr/bin/env python3
from pathlib import Path
import hashlib,os,shutil,subprocess,sys
r=Path(os.environ['TEST_ROOT']); a=sys.argv[1:]
def log(s):
 with (r/'calls').open('a') as f:f.write(s+'\\n')
if a==['get-state']: print('device' if (r/'rebooted').exists() else 'recovery')
elif a==['reboot']: log('reboot');(r/'rebooted').touch()
elif a and a[0]=='shell':
 c=a[1];log('shell '+c.splitlines()[0])
 if 'data_mount()' in c:
  sys.exit(subprocess.run(['bash','-c',c.replace('/proc/mounts',str(r/'mounts'))]).returncode)
 elif c.startswith('dd if=/dev/zero '):log('bcb')
 elif c.startswith('dd if='):print('0000000 0 0\\n0000020')
 elif c.startswith('twrp backup '):sys.exit(int(os.environ.get('TWRP_FAIL','0')))
 elif c.startswith('twrp restore '):sys.exit(int(os.environ.get('TWRP_FAIL','0')))
 elif c.startswith('ls -d /data/media'):print('/data/media/0/TWRP/BACKUPS/FAKE/backup')
 elif c.startswith('cd /data/media'):print(hashlib.sha256(b'fake-data').hexdigest())
 elif c.startswith('grep -q " /data "'):sys.exit(0 if ' /data ' in (r/'mounts').read_text() else 1)
 elif c.startswith('grep -q "MTP Enabled"') or c.startswith('grep -E '):pass
 else:raise SystemExit('UNEXPECTED fake shell: '+c)
elif a and a[0]=='pull':
 target=Path(a[2]);target.mkdir(parents=True,exist_ok=True)
 (target/'data.win').write_bytes(b'fake-data')
 (target/'data.win.sha2').write_text(hashlib.sha256(b'fake-data').hexdigest()+'  data.win\\n')
else:raise SystemExit('UNEXPECTED fake adb: '+repr(a))
''')
        fake.chmod(0o755)
        self.env = dict(os.environ, TEST_ROOT=str(self.root), ADB=str(fake), A9_SERIAL='FAKE',
                        PATH=str(binpath)+':'+os.environ['PATH'], A9_SETTLE='0')

    def run_script(self, name, *args, **env):
        return sp.run(['bash', str(self.root/'scripts'/name), *args], env=self.env|env,
                      capture_output=True, text=True, timeout=15)

    def commit(self, **env):
        return sp.run(['bash','-c','. "$1"; a9_twrp_commit_data','test',str(self.root/'scripts/twrp-checkpoint.sh')],
                      env=self.env|env, capture_output=True, text=True, timeout=5)

    def calls(self):
        return self.log.read_text().splitlines()

    def test_mount_options_and_commit_errors(self):
        for opts, expected in [('rw,checkpoint=disable',True),('rw,checkpoint=disable:0',True),
                               ('rw,checkpoint=disable:100%',True),('rw,inlinecrypt',False)]:
            self.mounts.write_text('/dev/dm-0 /data f2fs '+opts+' 0 0\n');self.log.write_text('')
            p=self.commit();self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual('enable' in self.calls(),expected)
            self.assertEqual(self.calls()[-1],'sync')
        self.mounts.write_text('/dev/dm-0 /other f2fs rw,checkpoint=disable 0 0\n')
        self.log.write_text('');self.assertEqual(self.commit().returncode,0)
        self.assertNotIn('enable',self.calls())
        for failure in ('REMOUNT_FAIL','KEEP_DISABLED','SYNC_FAIL'):
            self.mounts.write_text('/dev/dm-0 /data f2fs rw,checkpoint=disable:0 0 0\n')
            self.assertNotEqual(self.commit(**{failure:'1'}).returncode,0)

    def test_exit_orders_commit_before_bcb_and_refuses_reboot_on_failure(self):
        p=self.run_script('twrp.sh','exit');self.assertEqual(p.returncode,0,p.stderr)
        calls=self.calls()
        self.assertLess(calls.index('enable'),calls.index('sync'))
        self.assertLess(calls.index('sync'),calls.index('bcb'))
        self.assertLess(calls.index('bcb'),calls.index('reboot'))
        self.log.write_text('');self.mounts.write_text('/dev/dm-0 /data f2fs rw,checkpoint=disable:0 0 0\n')
        p=self.run_script('twrp.sh','exit',REMOUNT_FAIL='1');self.assertNotEqual(p.returncode,0)
        self.assertNotIn('bcb',self.calls());self.assertNotIn('reboot',self.calls())

    def test_backup_restore_stay_handoff_and_error_exit(self):
        for name in ('twrp-backup.sh','twrp-restore.sh'):
            for failure in ('0','17'):
                # Synthetic backup only; no source or destination under a9-assets.
                backup=self.root/'backups/twrp/backup'
                if backup.exists():shutil.rmtree(backup)
                args=['backup','--data-only','--stay']
                if name=='twrp-backup.sh':args.append('--no-storage')
                else:
                    (backup/'twrp').mkdir(parents=True);(backup/'reference').mkdir()
                    (backup/'twrp/data.win').write_bytes(b'fake-data')
                    digest=hashlib.sha256(b'fake-data').hexdigest()
                    (backup/'twrp/data.win.sha2').write_text(digest+'  data.win\n')
                    (backup/'reference/backup.txt').write_text('taken: synthetic\n')
                    (backup/'reference/twrp-path.txt').write_text('/data/media/0/TWRP/BACKUPS/FAKE/backup\n')
                    (backup/'manifest.txt').write_text(digest+'  twrp/data.win\n')
                    args.append('--write')
                self.mounts.write_text('/dev/dm-0 /data f2fs rw,checkpoint=disable:0 0 0\n');self.log.write_text('')
                p=self.run_script(name,*args,TWRP_FAIL=failure)
                self.assertEqual(p.returncode==0,failure=='0',p.stdout+p.stderr)
                self.assertEqual(self.calls().count('enable'),1,p.stdout+p.stderr)
                self.assertEqual(self.calls().count('sync'),1)
                self.assertNotIn('reboot',self.calls())

if __name__=='__main__':unittest.main()

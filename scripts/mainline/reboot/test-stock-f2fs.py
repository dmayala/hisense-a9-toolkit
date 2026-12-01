#!/usr/bin/env python3
"""Host-only stock-compatible Data rendering and isolated TWRP selection tests."""
import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[2]
spec=importlib.util.spec_from_file_location('fbe_config_test',HERE/'fbe-config.py')
fbe=importlib.util.module_from_spec(spec);spec.loader.exec_module(fbe)
FSTAB=('/dev/block/by-name/metadata /metadata ext4 noatime check,formattable\n'
       '/dev/block/by-name/userdata /data f2fs noatime,inlinecrypt '
       'latemount,quota,'+','.join(sorted(fbe.DATA_FLAGS))+',checkpoint=fs\n')

class StockF2fs(unittest.TestCase):
    def test_render_preserves_encryption_and_replaces_startup_override(self):
        tab,props=fbe.render(FSTAB,'x=y\n'+fbe.CASEFOLD+'=true\n')
        self.assertEqual(tab,FSTAB.replace(' check,',' wait,check,').replace(' latemount,',' wait,latemount,'))
        self.assertEqual(props,'x=y\n'+fbe.FORMAT+'=2\n'+fbe.CASEFOLD+'=false\n')
        self.assertEqual(fbe.render(tab,props),(tab,props))
        rc='on early-init\n    setprop '+fbe.CASEFOLD+' true\n    setprop unrelated keep\n'
        fixed=fbe.recovery_compatible_rc(rc)
        self.assertEqual(fixed,rc.replace(' true\n',' false\n'))
        self.assertEqual(fbe.recovery_compatible_rc(fixed),fixed)

    def test_other_format_and_crypto_policies_do_not_silently_change(self):
        for tab,props in [(FSTAB.replace('latemount,','fscompress,latemount,'),''),
                          (FSTAB+'/dev/block/other /other f2fs noatime fscompress\n',''),
                          (FSTAB.replace('wrappedkey_v0','software'),''),
                          (FSTAB,fbe.FORMAT+'=1\n')]:
            with self.subTest(tab=tab,props=props),self.assertRaises(ValueError):fbe.render(tab,props)
        with self.assertRaises(ValueError):fbe.recovery_compatible_rc('on early-init\n')

    def run_tool(self,tool,args,fail_restore=False,expected=0):
        # All helpers, environment and transport are private fakes. No real
        # adb/fastboot executable or real backup path is resolved or invoked.
        with tempfile.TemporaryDirectory(prefix='a9-twrp-data-only-') as tmp:
            root=Path(tmp);scripts=root/'scripts';scripts.mkdir()
            shutil.copyfile(REPO/'scripts'/tool,scripts/tool)
            shutil.copyfile(REPO/'scripts/twrp-checkpoint.sh',scripts/'twrp-checkpoint.sh')
            (scripts/'a9-env.sh').write_text('''
ADB="$FAKE_TRANSPORT"
A9_BACKUPS="$FAKE_ROOT/backups"
a9_usb_lock_inherit() { :; }
a9_run_dir() { A9_RUN="$FAKE_ROOT/run"; mkdir -p "$A9_RUN"; }
a9_adb_state() { echo recovery; }
a9_wait_stable() { :; }
''')
            (scripts/'sleep').write_text('#!/bin/sh\nexit 0\n');(scripts/'sleep').chmod(0o700)
            transport=root/'fake-transport'
            transport.write_text('''#!/usr/bin/env python3
import hashlib,os,pathlib,shutil,sys
root=pathlib.Path(os.environ['FAKE_ROOT']);args=sys.argv[1:]
with (root/'calls').open('a') as f:f.write(' '.join(args)+'\\n')
if args[0]=='shell':
 c=' '.join(args[1:])
 if c.startswith('twrp restore') and os.environ['FAIL_RESTORE']=='1':sys.exit(7)
 if c.startswith('ls -d '):print('/private-trial')
 elif c.startswith('cd '):print(hashlib.sha256(b'trial-data').hexdigest())
 elif c.startswith('dd '):
  (root/'raw-snapshot-requested').touch()
elif args[0]=='pull':
 dest=pathlib.Path(args[2]);dest.mkdir(parents=True,exist_ok=True)
 shutil.copy(root/'fixture/data.f2fs.win000',dest/'data.f2fs.win000')
 shutil.copy(root/'fixture/data.f2fs.win000.sha2',dest/'data.f2fs.win000.sha2')
''');transport.chmod(0o700)
            fixture=root/'fixture';fixture.mkdir();data=fixture/'data.f2fs.win000';data.write_bytes(b'trial-data')
            digest=hashlib.sha256(data.read_bytes()).hexdigest()
            (fixture/'data.f2fs.win000.sha2').write_text(digest+'  data.f2fs.win000\n')
            if tool=='twrp-restore.sh':
                backup=root/'backups/twrp/trial';(backup/'twrp').mkdir(parents=True);(backup/'reference').mkdir()
                shutil.copytree(fixture,backup/'twrp',dirs_exist_ok=True)
                (backup/'reference/backup.txt').write_text('taken: synthetic\n')
                (backup/'reference/twrp-path.txt').write_text('/private-trial\n')
                (backup/'manifest.txt').write_text(digest+'  twrp/data.f2fs.win000\n')
            env=dict(os.environ,FAKE_ROOT=str(root),FAKE_TRANSPORT=str(transport),FAIL_RESTORE=str(int(fail_restore)),PATH=str(scripts)+':'+os.environ['PATH'])
            r=sp.run(['bash',str(scripts/tool),'trial',*args],env=env,capture_output=True,text=True,timeout=10)
            self.assertEqual(r.returncode,expected,r.stdout+r.stderr)
            calls=(root/'calls').read_text() if (root/'calls').exists() else ''
            return calls,(root/'raw-snapshot-requested').exists(),r.stdout

    def test_data_only_backup_has_no_boot_or_raw_snapshots(self):
        calls,raw,_=self.run_tool('twrp-backup.sh',['--data-only','--no-storage','--stay'])
        self.assertIn('shell twrp backup DO trial',calls)
        self.assertNotIn('backup DBO',calls);self.assertFalse(raw)

    def test_data_only_restore_stays_before_reboot(self):
        calls,_,output=self.run_tool('twrp-restore.sh',['--write','--data-only','--stay'])
        self.assertIn('shell twrp restore /private-trial D\n',calls)
        self.assertNotIn(' DB',calls);self.assertNotIn('reboot',calls)
        self.assertIn('verify Android separately',output)
        calls,_,_=self.run_tool('twrp-restore.sh',['--write','--stay'])
        self.assertIn('shell twrp restore /private-trial DB\n',calls)
        calls,_,output=self.run_tool('twrp-restore.sh',['--write','--data-only','--stay'],fail_restore=True,expected=1)
        self.assertIn('TWRP restore command failed',output)
        self.assertNotIn('reboot',calls)

if __name__=='__main__':unittest.main()

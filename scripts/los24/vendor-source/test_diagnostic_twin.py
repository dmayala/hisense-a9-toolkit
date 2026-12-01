# SPDX-License-Identifier: Apache-2.0
import copy
from pathlib import Path
import subprocess
import tempfile
import unittest
import diagnostic_twin as twin

class DiagnosticTwin(unittest.TestCase):
    def test_all_release_files_and_metadata_must_stay_identical(self):
        row={'kind':'file','sha256':'a'*64,'size':3,'mode':'0644','uid':0,'gid':0,'xattrs':{'security.selinux':'label'}}
        base={'build.prop':row};added={'bin/debug':dict(row,sha256='b'*64)}
        actual={**copy.deepcopy(base),**copy.deepcopy(added)}
        self.assertEqual(twin.compare(base,actual,added)['status'],'PASS')
        for key,value in (('sha256','c'*64),('mode','0600'),('xattrs',{})):
            changed=copy.deepcopy(actual);changed['build.prop'][key]=value
            self.assertEqual(twin.compare(base,changed,added)['status'],'FAIL')
        actual['undeclared']=row
        self.assertEqual(twin.compare(base,actual,added)['status'],'FAIL')

    def test_capture_records_failed_readers_without_fatal_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);tools=root/'tools';tools.mkdir();data=root/'data'
            # Run bounded host fixture; exact Android shell syntax is checked
            # separately using selected platform sh under qemu-aarch64.
            commands={
                'cat':'case "$1" in */boot_id) echo abc-123;; */uptime) echo "1.00 1.00";; */kmsg-fixture) exit 8;; */attr/current) echo u:r:a9ml_rootsh:s0;; esac',
                'mkdir':'exec /run/current-system/sw/bin/mkdir "$@"',
                'logcat':'echo "fixture denied reader" >&2; exit 7',
                'getprop':'echo fixture', 'sync':':','sleep':'/run/current-system/sw/bin/sleep 0.05'}
            for name,body in commands.items():
                p=tools/name;p.write_text('#!/run/current-system/sw/bin/sh\n'+body+'\n');p.chmod(0o755)
            source=(twin.HERE/'diagnostic/capture.sh').read_text()
            source=source.replace('/system/bin/',str(tools)+'/').replace('/data/vendor/rc1m-boot-diagnostic',str(data)).replace('"$i" -lt 600','"$i" -lt 2').replace('/dev/kmsg',str(root/'kmsg-fixture'))
            script=root/'capture.sh';script.write_text(source)
            result=subprocess.run(['/run/current-system/sw/bin/sh',str(script)],timeout=5)
            self.assertEqual(result.returncode,0)
            status=(data/'abc-123/capture-status.txt').read_text()
            self.assertIn('logcat exited rc=7',status);self.assertIn('kmsg exited rc=8',status)
            self.assertIn('capture time limit reached',status)
            self.assertEqual((data/'abc-123/capture-status.txt').stat().st_mode&0o777,0o600)
            self.assertIn('fixture denied reader',(data/'abc-123/logcat.stderr').read_text())
            probe=subprocess.run(['/run/current-system/sw/bin/sh',str(script),'--probe'],timeout=5)
            self.assertEqual(probe.returncode,0)
            self.assertIn('u:r:a9ml_rootsh:s0',(data/'probe.txt').read_text())
            self.assertIn('RC1M_DIAG_PROBE_PERSISTED',(root/'kmsg-fixture').read_text())

if __name__=='__main__':unittest.main()

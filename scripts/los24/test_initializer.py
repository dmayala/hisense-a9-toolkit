#!/usr/bin/env python3
"""Five offline initializer groups. Only temporary fixtures, never USB/block I/O."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import unittest
import make_persistent as p

QEMU = '/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'


class Initializer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='r34-initializer-')
        cls.root = Path(cls.tmp.name)
        cls.metadata = cls.root/'metadata'
        cls.hal = p.common.load('test_init_hal', p.common.REPO/'scripts/mainline/android/check-hal-needed.py')
        cls.marker = cls.root/'marker'
        sp.run([str(cls.hal.READELF.with_name('aarch64-linux-android30-clang')),
                '-O2', '-Wall', '-Wextra', '-Werror', '-static',
                '-DA9_METADATA="'+str(cls.metadata)+'"', str(p.HERE/'initialize-marker.c'),
                '-o', str(cls.marker)], check=True)
        cls.body = (p.HERE/'initialize-data.sh.inc').read_text()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        if self.metadata.exists(): shutil.rmtree(self.metadata)
        self.metadata.mkdir()
        self.calls = self.root/'calls'
        self.calls.write_text('')
        self.mounts = self.root/'mounts'
        self.mounts.write_text('/dev/fake-metadata /metadata ext4 rw,nodev 0 0\n')
        self.slaves = self.root/'sys/class/block/dm-0/slaves'
        self.slaves.mkdir(parents=True, exist_ok=True)
        for f in self.slaves.iterdir(): f.unlink()
        (self.slaves/'fake-userdata').write_text('')
        self.fixture = self.root/'fixture.py'
        # Fake wrappers below model only the changed branch. No real device
        # executable, mount, key service, table or filesystem formatter runs.
        self.fixture.write_text('''import json, os, pathlib, sys
args=sys.argv[1:]
with open(os.environ['CALLS'], 'a') as f: f.write(json.dumps(args)+'\\n')
if args[0]=='vdc':
 assert args[1:]==['cryptfs','encryptFstab','/dev/block/by-name/userdata','/data','true','f2fs','false','0','',''],args
 marker=pathlib.Path(os.environ['META'])/'a9-los24-initialize/started'
 assert marker.read_text()=='physical-vold-encryptFstab-once-v1\\n'
 if os.environ.get('VDC_FAIL')=='1': sys.exit(1)
 (pathlib.Path(os.environ['META'])/'vold/metadata_encryption/key').mkdir(parents=True)
 with open(os.environ['MOUNTS'], 'a') as f: f.write('/dev/block/dm-0 /data f2fs rw,nodev 0 0\\n')
elif args[0]=='stat':
 if os.environ.get('STAT_FAIL')=='1': sys.exit(1)
 print('8:1')
elif args[0]=='readlink': print('/dev/block/'+('fake-userdata' if args[-1].endswith('userdata') else 'dm-0'))
elif args[0]=='dmctl':
 assert args[1:]==['table','userdata'],args
 print('Targets in the device-mapper table for dm-0:')
 print('0-100: default-key, aes-xts-plain64 FAKEKEY 0 8:2 0 1 '+('wrappedkey_v0' if os.environ.get('BAD_MAPPING')!='1' else 'software'))
elif args[0]=='dd': print('1177' if os.environ.get('BAD_FEATURES')!='1' else '5273')
elif args[0]=='cat': print('userdata')
else: sys.exit(2)
''')

    def marker_run(self, arg):
        return sp.run([QEMU, str(self.marker), arg], capture_output=True)

    def run_body(self, **extra):
        env = dict(os.environ, CALLS=str(self.calls), META=str(self.metadata),
                   MOUNTS=str(self.mounts), FIXTURE=str(self.fixture), MARKER=str(self.marker),
                   QEMU=QEMU, PYTHON=shutil.which('python3'), **extra)
        prefix = r'''
log() { :; }; trace() { :; }; fbe_failure_trace() { :; }; sleep() { :; }
firmware_ready() { return "${FIRMWARE_RC:-0}"; }
getprop() {
    case "$1" in
      ro.boot.slot_suffix) echo _a ;;
      ro.crypto.dm_default_key.options_format.version) echo 2 ;;
      external_storage.casefold.enabled) echo false ;;
      vold.has_compress) echo false ;;
      vendor.sys.listeners.registered) echo "${LISTENERS:-true}" ;;
      init.svc.*) echo running ;;
      ro.crypto.state) echo encrypted ;;
      ro.crypto.type) echo file ;;
    esac
}
setprop() { printf 'prop %s %s\n' "$1" "$2" >> "$CALLS"; }
fixture() { "$PYTHON" "$FIXTURE" "$@"; }
bounded() {
    op=${1##*/}; shift
    case "$op" in
      a9-initialize-marker) "$QEMU" "$MARKER" "$@" ;;
      *) fixture "$op" "$@" ;;
    esac
}
fake_timeout() {
    shift; shift; shift
    op=${1##*/}; shift
    case "$op" in
      lshal) [ "$*" = 'debug android.hardware.keymaster@4.1::IKeymasterDevice/default' ] && return "${KEYMASTER_RC:-0}" ;;
      service) echo 'Service vold: found' ;;
      vdc) fixture vdc "$@" ;;
      *) return 2 ;;
    esac
}
fake_od() { cat; }
'''
        body = self.body.replace('/metadata/', str(self.metadata)+'/')
        body = body.replace('[ -b "$metadata" ] && [ -b /dev/block/by-name/metadata ]', 'true')
        body = body.replace('/proc/mounts', str(self.mounts))
        body = body.replace('/sys/class/block/', str(self.root/'sys/class/block')+'/')
        body = body.replace('/system/bin/timeout', 'fake_timeout').replace('/system/bin/od', 'fake_od')
        command = ['bash']
        # Optional exact SYSTEM mksh replay using the existing tuple-check
        # linker root. It supplies exact Bionic from shipped APEX artifacts.
        if os.environ.get('INITIALIZER_SHELL_ROOT'):
            root = Path(os.environ['INITIALIZER_SHELL_ROOT'])
            command = [QEMU, '-L', str(root), '-E', 'LD_LIBRARY_PATH=/apex/com.android.runtime/lib64/bionic',
                       str(root/'system/bin/sh')]
        return sp.run(command+['-c', prefix+body], env=env, capture_output=True)

    def test_1_artifact_integration(self):
        base = p.common.SOURCE/'vendor.img'
        meta = p.common.load('test_init_meta', p.common.REPO/'scripts/mainline/android/refresh-integrated-vendor.py')
        changes, _ = p.render(base, set(meta.vendor_files(base)), p.PHYSICAL)
        initial = p.initializer_changes(changes)
        old = changes['bin/a9ml-wrapped-start.sh'].decode()
        new = initial['bin/a9ml-wrapped-start.sh'].decode()
        self.assertEqual(old[:old.index('\ndata)')], new[:new.index('\ndata)')])
        self.assertNotIn('mountFstab', new)
        self.assertEqual(new.count('vdc cryptfs encryptFstab'), 1)
        self.assertIn('0 "" ""', new)
        self.assertIn('exec_start a9ml_initialize', initial['etc/init/hw/init.hlte556n.rc'].decode())
        self.assertNotIn('exec_start a9ml_wrapped_mount', initial['etc/init/hw/init.hlte556n.rc'].decode())
        sp.run(['bash', '-n'], input=new.encode(), check=True)
        self.assertFalse(p.argument_parser().parse_args(['system', '--out', '/tmp/unrun']).initializer)
        import check_persistent as checker
        m = dict(images={'vendor-los24-a-initialize.img': {}},
                 initializer=dict(protocol=p.INIT_PROTOCOL),
                 pending=['Exact tuple VINTF and namespace/symbol checks pending'])
        self.assertTrue(checker.publication_status(m, dict(offline_ready=True))['install_ready'])
        m['pending'].append('unresolved separate integration issue')
        self.assertEqual(checker.publication_status(m, dict(offline_ready=True))['pending'],
                         ['unresolved separate integration issue'])

    def test_2_native_durable_journal_and_consumed_success(self):
        self.assertEqual(self.marker_run('start').returncode, 0)
        started = self.metadata/'a9-los24-initialize/started'
        self.assertEqual(started.read_text(), p.INIT_PROTOCOL+'\n')
        self.assertEqual(started.stat().st_mode & 0o777, 0o600)
        self.assertNotEqual(self.marker_run('start').returncode, 0)
        self.assertEqual(self.marker_run('complete').returncode, 0)
        self.assertNotEqual(self.marker_run('complete').returncode, 0)
        self.assertNotEqual(self.marker_run('start').returncode, 0)

    def test_3_partial_claim_and_symlink_refuse(self):
        claim = self.metadata/'a9-los24-initialize'
        claim.mkdir()
        self.assertNotEqual(self.marker_run('start').returncode, 0)
        self.assertNotEqual(self.marker_run('complete').returncode, 0)
        claim.rmdir()
        outside = self.root/'outside'
        outside.mkdir(exist_ok=True)
        claim.symlink_to(outside, target_is_directory=True)
        self.assertNotEqual(self.marker_run('start').returncode, 0)
        self.assertNotEqual(self.marker_run('complete').returncode, 0)
        self.assertEqual(list(outside.iterdir()), [])

    def test_4_preconditions_and_failed_vdc_no_retry(self):
        for env in ({'LISTENERS': 'false'}, {'STAT_FAIL': '1'}, {'FIRMWARE_RC': '1'}, {'KEYMASTER_RC': '1'}):
            r = self.run_body(**env)
            self.assertNotEqual(r.returncode, 0, r.stderr)
            self.assertNotIn('["vdc"', self.calls.read_text())
            self.assertFalse((self.metadata/'a9-los24-initialize').exists())
        r = self.run_body(VDC_FAIL='1')
        self.assertNotEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.metadata/'a9-los24-initialize/started').exists())
        self.assertNotIn('prop vendor.a9.data.ready 1', self.calls.read_text())
        self.assertNotEqual(self.run_body().returncode, 0)
        self.assertEqual(self.calls.read_text().count('["vdc"'), 1)

    def test_5_mount_proof_and_completion_handoff(self):
        for env in ({'BAD_MAPPING': '1'}, {'BAD_FEATURES': '1'}, {}):
            self.setUp()
            r = self.run_body(**env)
            calls = self.calls.read_text()
            self.assertEqual(calls.count('["vdc"'), 1, calls)
            complete = self.metadata/'a9-los24-initialize/complete'
            if env:
                self.assertNotEqual(r.returncode, 0, r.stderr)
                self.assertFalse(complete.exists())
                self.assertNotIn('prop vendor.a9.data.ready 1', calls)
            else:
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(complete.read_text(), p.INIT_PROTOCOL+'\n')
                self.assertIn('prop vendor.a9.data.ready 1', calls)
                self.assertNotEqual(self.run_body().returncode, 0)
                self.assertEqual(self.calls.read_text().count('["vdc"'), 1)


if __name__ == '__main__': unittest.main()

#!/usr/bin/env python3
"""Bounded product-discovery/retry/restore checks; no real AOSP/container run."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('controller', Path(__file__).with_name('coordinator_user_build.py'))
controller = importlib.util.module_from_spec(spec)
spec.loader.exec_module(controller)


class UserBuildRetry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.build = self.root/'los24'
        self.out = self.root/'outputs'
        self.kit = self.root/'kit'
        self.source = self.root/'device-clone'
        self.device = self.build/'device/hisense/hlte556n'
        self.device.mkdir(parents=True)
        (self.device/'original-source').write_text('preserve this source')
        info = self.device.stat()
        self.original_identity = (info.st_dev, info.st_ino)
        self.common = self.build/'vendor/lineage/config/common.mk'
        self.common.parent.mkdir(parents=True)
        self.common.write_text('original Lineage config\n')
        self.lock = self.build/'.build-lock'
        self.lock.write_text('free\n')
        stage = self.out/'source-stage'
        snapshot = stage/'device'
        snapshot.mkdir(parents=True)
        (snapshot/'AndroidProducts.mk').write_text('PRODUCT_MAKEFILES := gsi/lineage_a9_gsi.mk\n')
        (stage/'device-commit.txt').write_text('d'*40+'\n')
        cache = self.out/'out-user'
        cache.mkdir()
        (cache/'incremental-cache').write_text('retain this cache')
        in_tree_cache = self.build/controller.BUILD_OUT
        in_tree_cache.mkdir()
        (in_tree_cache/'incremental-cache').write_text('retain relative cache')
        daily = self.build/'out'
        daily.mkdir()
        (daily/'daily-owner').write_text('daily output must stay unchanged')
        (self.out/'system-build.log').write_text('previous product discovery error\n')
        self.runtime = self.root/'runtime.md'; self.runtime.write_text('runtime report')
        self.closure = self.root/'closure.md'; self.closure.write_text('closure report')
        self.calls = []
        self.behavior = 'success'

    def fake_git(self, root, *args):
        if args == ('status', '--porcelain'):
            return ''
        if args == ('rev-parse', 'HEAD'):
            return ('d' if root == self.source else 'c')*40
        raise AssertionError(args)

    def fake_run(self, command, **kwargs):
        self.calls.append(command)
        if command[-1] == 'repo manifest -r':
            kwargs['stdout'].write('<manifest/>\n')
        elif '--out' in command and 'python3' in command:
            self.assertEqual(self.common.read_text(), 'original Lineage config\n')
            self.assertTrue((self.device/'original-source').is_file())
            if self.behavior == 'canary-fail':
                raise subprocess.CalledProcessError(1, command)
        elif command[0] == 'git' and 'apply' in command:
            if '--check' not in command:
                self.common.write_text('patched Lineage config\n')
        elif command[0] == str(self.kit/'scripts/los24/run.sh'):
            # Match discovery from the parent without following symlinks:
            # pathlib glob/rglob will not discover a symlinked device project.
            self.assertFalse(self.device.is_symlink())
            discovered = list((self.build/'device').rglob('AndroidProducts.mk'))
            self.assertIn(self.device/'AndroidProducts.mk', discovered)
            self.assertEqual(self.common.read_text(), 'patched Lineage config\n')
            self.assertEqual(self.lock.read_text().strip(), 'toshiro-rc1b-user-build')
            script = Path(command[-1]).read_text()
            self.assertIn('export OUT_DIR=out-rc1-user\n', script)
            self.assertNotIn('export OUT_DIR='+str(self.out), script)
            if '--clock-safe-ninja' in sys.argv:
                self.assertIn('export SOONG_NINJA=ninja\n', script)
                self.assertIn("export NINJA_EXTRA_ARGS='-w missingoutfile=err -w oldoutput=err -w outputdir=err'", script)
                self.assertLess(script.index('--measure-only'), script.index('m -j'))
                self.assertNotIn('LD_PRELOAD=', script)
            if self.behavior == 'foreign-replacement':
                self.device.rename(self.root/'owned-copy-moved-by-fixture')
                self.device.mkdir()
                (self.device/'foreign-content').write_text('do not delete')
                raise subprocess.CalledProcessError(1, command)
            if self.behavior == 'fail':
                raise subprocess.CalledProcessError(1, command)
            output = self.build/controller.BUILD_OUT
            image = output/'target/product/generic_arm64/system.img'
            image.parent.mkdir(parents=True, exist_ok=True)
            image.write_bytes(b'fixture user SYSTEM')
            files = {
                'target/product/generic_arm64/obj/PACKAGING/target_files_intermediates/lineage_a9_gsi-target_files.zip': b'fixture native target-files',
                'soong/.intermediates/build/make/tools/otatools_package/otatools-package/linux_glibc_x86_64/gen/otatools.zip': b'fixture OTA tools',
                'host/linux-x86/bin/sepolicy-analyze': b'fixture policy query tool',
            }
            for name, data in files.items():
                if self.behavior == 'missing-artifact' and name.endswith('/otatools.zip'):
                    continue
                target = output/name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                if name.endswith('/sepolicy-analyze'):
                    target.chmod(0o755)
        else:
            raise AssertionError(command)
        return subprocess.CompletedProcess(command, 0)

    def invoke(self, *extra):
        argv = ['controller', '--device-source', str(self.source), '--runtime-report', str(self.runtime),
                '--closure-report', str(self.closure), *extra]
        with patch.object(controller, 'ROOT', self.build), patch.object(controller, 'OUT', self.out), \
             patch.object(controller, 'KIT', self.kit), patch.object(controller, 'git', side_effect=self.fake_git), \
             patch.object(controller.sp, 'run', side_effect=self.fake_run), patch.object(sys, 'argv', argv):
            controller.main()

    def assert_restored(self):
        self.assertFalse(self.device.is_symlink())
        info = self.device.stat()
        self.assertEqual((info.st_dev, info.st_ino), self.original_identity)
        self.assertEqual((self.device/'original-source').read_text(), 'preserve this source')
        self.assertEqual(self.common.read_text(), 'original Lineage config\n')
        self.assertEqual(self.lock.read_text(), 'free\n')
        self.assertFalse((self.out/'shared-device-before-build').exists())
        self.assertEqual((self.out/'out-user/incremental-cache').read_text(), 'retain this cache')
        self.assertEqual((self.build/controller.BUILD_OUT/'incremental-cache').read_text(), 'retain relative cache')
        self.assertEqual((self.build/'out/daily-owner').read_text(), 'daily output must stay unchanged')

    def test_real_copy_failure_retry_and_completed_reuse(self):
        self.behavior = 'fail'
        with self.assertRaises(subprocess.CalledProcessError):
            self.invoke()
        self.assert_restored()
        copies = list((self.out/'source-stage').glob('device-attempt-*/device/AndroidProducts.mk'))
        self.assertEqual(len(copies), 1)
        prior = list((self.out/'source-stage').glob('device-attempt-*/previous-system-build.log'))
        self.assertEqual(prior[0].read_text(), 'previous product discovery error\n')
        self.behavior = 'success'
        self.invoke()
        self.assert_restored()
        import json
        result = json.loads((self.out/'system-build.json').read_text())
        self.assertEqual(result['inputs']['out_dir'], 'out-rc1-user')
        self.assertEqual(set(result['artifacts']), {'system', 'target_files', 'otatools', 'sepolicy_analyze'})
        self.assertTrue(Path(result['system']).is_relative_to(self.out))
        self.assertEqual(Path(result['system']).read_bytes(), b'fixture user SYSTEM')
        for record in result['artifacts'].values():
            self.assertTrue(Path(record['path']).is_relative_to(self.out))
            self.assertEqual(controller.sha(record['path']), record['sha256'])
        self.assertEqual(Path(result['artifacts']['sepolicy_analyze']['path']).stat().st_mode & 0o777, 0o755)
        self.assertEqual(len(list((self.out/'source-stage').glob('device-attempt-*/device/AndroidProducts.mk'))), 2)
        before = len(self.calls)
        self.invoke()
        self.assertEqual(len(self.calls), before)
        self.assert_restored()

    def test_missing_artifact_does_not_record_completed_build(self):
        self.behavior = 'missing-artifact'
        with self.assertRaisesRegex(RuntimeError, 'required artifact: otatools'):
            self.invoke()
        self.assert_restored()
        self.assertFalse((self.out/'system-build.json').exists())
        self.assertFalse(list((self.out/'source-stage').glob('device-attempt-*/artifacts')))
        self.behavior = 'success'
        self.invoke()
        self.assert_restored()
        self.assertTrue((self.out/'system-build.json').exists())

    def test_wrong_snapshot_is_refused_with_originals_restored(self):
        (self.out/'source-stage/device-commit.txt').write_text('another commit\n')
        with self.assertRaises(SystemExit):
            self.invoke()
        self.assert_restored()

    def test_foreign_lock_is_not_overwritten(self):
        self.lock.write_text('another-build-owner\n')
        with self.assertRaises(SystemExit):
            self.invoke()
        self.assertEqual(self.lock.read_text(), 'another-build-owner\n')
        self.assertEqual(self.common.read_text(), 'original Lineage config\n')
        self.assertTrue((self.device/'original-source').exists())
        self.assertEqual(self.calls, [])

    def test_replaced_directory_is_never_deleted_to_restore(self):
        self.behavior = 'foreign-replacement'
        with self.assertRaisesRegex(RuntimeError, 'shared device path changed'):
            self.invoke()
        self.assertEqual((self.device/'foreign-content').read_text(), 'do not delete')
        self.assertTrue((self.out/'shared-device-before-build/original-source').is_file())
        self.assertEqual(self.lock.read_text().strip(), 'toshiro-rc1b-user-build')


if __name__ == '__main__':
    unittest.main()

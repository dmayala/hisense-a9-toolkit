#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Focused pure staging fixtures; no compiler, platform cache, device or network."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('hal_stage', HERE / 'stage.py')
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


class StageTests(unittest.TestCase):
    def fixture(self, root):
        source = root / 'export'
        source.mkdir()
        (source / 'service.cpp').write_bytes(b'// frozen fixture\n')
        row = dict(repository='toolkit', revision='a' * 40, path='service.cpp', stage='src/service.cpp',
                   sha256=s.digest(b'// frozen fixture\n'), bytes=18)
        plan = dict(files=[row], blueprint_sha256=s.digest((HERE / 'Android.bp.in').read_bytes()),
                    modules=[dict(srcs=['src/service.cpp'])])
        return {'toolkit': source}, plan

    def test_valid_stage_and_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repos, plan = self.fixture(root)
            receipt = s.stage(repos, root / 'stage', plan)
            self.assertEqual(receipt['status'], 'STAGED_NOT_BUILT')
            self.assertEqual((root / 'stage/src/service.cpp').read_bytes(), b'// frozen fixture\n')
            with self.assertRaisesRegex(ValueError, 'fresh'):
                s.stage(repos, root / 'stage', plan)

    def test_drift_refused_before_stage_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repos, plan = self.fixture(root)
            (repos['toolkit'] / 'service.cpp').write_text('changed')
            with self.assertRaisesRegex(ValueError, 'hash/size mismatch'):
                s.stage(repos, root / 'stage', plan)
            self.assertFalse((root / 'stage').exists())

    def test_traversal_duplicate_and_symlink_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repos, plan = self.fixture(root)
            unsafe = copy.deepcopy(plan)
            unsafe['files'][0]['stage'] = '../escape'
            with self.assertRaises(ValueError):
                s.load_payload(repos, unsafe)
            duplicate = copy.deepcopy(plan)
            duplicate['files'] *= 2
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                s.load_payload(repos, duplicate)
            (repos['toolkit'] / 'alias.cpp').symlink_to('service.cpp')
            plan['files'][0]['path'] = 'alias.cpp'
            with self.assertRaisesRegex(ValueError, 'regular'):
                s.load_payload(repos, plan)

    def test_six_exact_target_and_frozen_dependency_closure(self):
        plan = json.loads((HERE / 'source-stage-map.json').read_text())
        deps = json.loads((HERE / 'platform-dependencies.json').read_text())
        self.assertEqual({m['flavor'] for m in plan['modules']},
                         {'gnss', 'radio', 'sensors', 'thermal', 'usb.gadget', 'vibrator'})
        for module in plan['modules']:
            self.assertEqual(module['target'], 'vendor/bin/hw/' + module['stem'])
            self.assertTrue(module['srcs'])
            self.assertFalse(any('-latest-' in name for name in module['static_libs']))
            for name in module['static_libs']:
                interface, version = name.removesuffix('-ndk').rsplit('-V', 1)
                self.assertTrue(any('/aidl_api/' + interface + '/' + version + '/.hash' in '/' + r['path']
                                    for r in deps['files']), name)
        sns = next(m for m in plan['modules'] if m['flavor'] == 'sensors')
        self.assertIn('GPL-2.0-only', sns['observed_license_kinds'])
        self.assertEqual(sum(p.endswith(('.c', '.cpp', '.cc')) for p in sns['srcs']), 6)


if __name__ == '__main__':
    unittest.main()

#!/usr/bin/env python3
"""Pure archive/dependency/provider fixtures; no compiler, network or device."""
import importlib.util
import io
from pathlib import Path
import tarfile
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('codec_stage', Path(__file__).with_name('stage.py'))
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)


class Fixtures(unittest.TestCase):
    def archive(self, root, name, content=b'public source', mtime=0):
        path = root / ('fixture-' + str(mtime) + '.tar')
        with tarfile.open(path, 'w') as tar:
            entry = tarfile.TarInfo(name)
            entry.size, entry.mtime = len(content), mtime
            tar.addfile(entry, io.BytesIO(content))
        return path

    def test_content_pin_ignores_tar_metadata_but_changes_with_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = self.archive(root, 'service/service.cpp', mtime=1)
            b = self.archive(root, 'service/service.cpp', mtime=2)
            c = self.archive(root, 'service/service.cpp', b'changed', 3)
            self.assertEqual(stage.tree_sha(a), stage.tree_sha(b))
            self.assertNotEqual(stage.tree_sha(a), stage.tree_sha(c))

    def test_archive_cannot_escape_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.archive(Path(tmp), '../escape.cpp')
            with self.assertRaisesRegex(ValueError, 'unsafe'):
                stage.archive_entries(path)

    def test_source_dependency_missing_or_changed_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'public/API.h'
            path.parent.mkdir()
            path.write_bytes(b'expected')
            pin = {'projects': [{'project': 'public', 'files': [
                {'path': 'API.h', 'sha256': stage.sha(b'expected'), 'role': 'interface'}]}]}
            self.assertEqual(len(stage.qualify_platform(root, pin)), 1)
            path.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'changed'):
                stage.qualify_platform(root, pin)
            path.unlink()
            with self.assertRaisesRegex(ValueError, 'missing'):
                stage.qualify_platform(root, pin)

    def test_provider_targets_are_exact_hidl_arm64_outputs(self):
        plans = stage.provider_plan()
        self.assertEqual(len(plans), 3)
        self.assertEqual(plans[-1]['target'], 'vendor/bin/hw/android.hardware.media.c2@1.2-service-v4l2-64')
        self.assertTrue(all('android_vendor_arm64' in p['native_metadata_hint'] for p in plans))
        self.assertTrue(all(p['native_metadata_hint'].endswith('/meta_lic') for p in plans))


if __name__ == '__main__':
    unittest.main()

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Source-only fixtures; no native compilation or actual image extraction."""
from pathlib import Path
import subprocess
import tempfile
import unittest
import stage

class SourceTests(unittest.TestCase):
    def test_stage_preserves_historical_storage_and_a9_registration(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'stage'
            result = stage.stage(dest)
            self.assertFalse(result['native_executed'])
            self.assertEqual((dest/'storage/Storage.cpp').read_bytes(), (stage.HERE/'storage/Storage.cpp').read_bytes())
            self.assertNotIn('init_rc:', (dest/'Android.bp').read_text())
            self.assertIn('"com.google.cf.health.storage"', (dest/'storage/Android.bp').read_text())
            with self.assertRaises(ValueError):
                stage.stage(dest)

    def test_real_health_uses_base_and_retains_main(self):
        original = (stage.HERE/'upstream/health-aidl.cpp').read_bytes()
        patched = stage.health_transform(original)
        self.assertEqual(patched, (stage.HERE/'health-aidl.cpp').read_bytes())
        self.assertEqual(original[original.index(b'int main('):], patched[patched.index(b'int main('):])
        for name in ['UpdateHealthInfo(', 'getChargeCounterUah(', 'getCurrentNowMicroamps(', 'getCurrentAverageMicroamps(', 'getCapacity(', 'getChargeStatus(', 'getBatteryHealthData(']:
            self.assertNotIn(name, patched.decode())

    def test_published_patches_apply_to_exact_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root/'guest/hals/health/health-aidl.cpp'
            target.parent.mkdir(parents=True)
            target.write_bytes((stage.HERE/'upstream/health-aidl.cpp').read_bytes())
            for patch in ['0001-health-real-telemetry.patch', '0002-restore-historical-storage.patch']:
                subprocess.run(['git', '-C', tmp, 'apply', str(stage.HERE/patch)], check=True, capture_output=True)
            self.assertEqual(target.read_bytes(), (stage.HERE/'health-aidl.cpp').read_bytes())
            for row in stage.verify()['files']:
                if row['repository'] == 'cuttlefish-history':
                    self.assertEqual((root/row['path']).read_bytes(), (stage.HERE/row['published_copy']).read_bytes())

    def test_corruption_and_unsafe_paths_refuse(self):
        row = stage.verify()['files'][0]
        with self.assertRaises(ValueError):
            stage.checked(b'wrong', row)
        for path in ['/etc/source', '../source', 'a/../source']:
            with self.assertRaises(ValueError):
                stage.relative(path)

if __name__ == '__main__':
    unittest.main()

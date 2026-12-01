# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import tempfile
import unittest
import soong_discovery as sd

class DiscoveryTests(unittest.TestCase):
    def fixture(self,root):
        for name in ['modules/Android.bp','evidence/current/Android.bp','evidence/deps/Android.mk']:
            path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('fixture')
        marker=Path(__file__).parent/'legacy-source/recipes/evidence/.find-ignore'
        (root/'evidence/.find-ignore').write_bytes(marker.read_bytes())
        return lambda:sd.inspect(root,['modules','evidence'],{'modules/Android.bp'},{'evidence'})
    def test_pinned_marker_prunes_bp_and_mk_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=self.fixture(Path(tmp));v=run();self.assertEqual(v['active'],['modules/Android.bp'])
            self.assertEqual(v['ignored'],['evidence/current/Android.bp','evidence/deps/Android.mk'])
        h=Path(__file__).parent/'legacy-source';rows=json.loads((h/'source-stage-map.json').read_text())['recipes']
        self.assertIn({'stage':'evidence/.find-ignore','sha256':'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'},rows)
    def test_missing_marker_reproduces_discovery_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);run=self.fixture(root);(root/'evidence/.find-ignore').unlink()
            with self.assertRaisesRegex(ValueError,'marker missing'):run()
    def test_other_stray_bp_or_mk_refuses(self):
        for name in ['modules/stray/Android.bp','modules/Android.mk']:
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);run=self.fixture(root);p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('stray')
                with self.assertRaisesRegex(ValueError,'extra='):run()
    def test_cannot_hide_intended_modules_or_use_other_marker(self):
        for name in ['modules/.find-ignore','modules/.out-dir']:
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);run=self.fixture(root);(root/name).write_bytes(b'')
                with self.assertRaisesRegex(ValueError,'unauthorized'):run()
    def test_visible_symlinks_and_nonempty_marker_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);run=self.fixture(root);(root/'modules/link.bp').symlink_to('Android.bp')
            with self.assertRaisesRegex(ValueError,'symlink'):run()
            (root/'modules/link.bp').unlink();(root/'evidence/.find-ignore').write_text('altered')
            with self.assertRaisesRegex(ValueError,'unauthorized'):run()
if __name__=='__main__':unittest.main()

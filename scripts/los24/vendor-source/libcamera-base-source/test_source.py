# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import json
import tempfile
import unittest
import produce

class SourceTests(unittest.TestCase):
    def test_portable_recipe_changes_only_explicit_locations(self):
        source=b'#!/bin/bash\nW=${A9_CAMERA_ANDROID_OUT:-/opaque/workspace}\nNDK=/opaque/toolchain\nflags=unchanged\n'
        expected=b'#!/bin/bash\nW=${A9_CAMERA_ANDROID_OUT:?set A9_CAMERA_ANDROID_OUT}\nNDK=${ANDROID_NDK_HOME:?set ANDROID_NDK_HOME}\nflags=unchanged\n'
        self.assertEqual(produce.portable_recipe(source),expected)
        original=[{'original_path':'opaque-origin','sha256':'a'*64}]
        normalized=produce.normalized(original)
        self.assertNotIn('original_path',normalized[0])
        self.assertEqual(normalized[0]['original_path_sha256'],produce.sha(b'opaque-origin'))
        self.assertEqual(normalized[0]['sha256'],'a'*64)

    def test_every_declared_published_input_exists_without_private_logs(self):
        plan=json.loads((produce.HERE/'producer-plan.json').read_text())
        for row in plan['files']:
            data=produce.read(produce.HERE,row['published_copy'])
            self.assertEqual(produce.sha(data),row['sha256'])
            self.assertEqual(len(data),row['bytes'])
        logs=[row for row in plan['producer_evidence'] if row['path'].endswith('.log')]
        self.assertEqual(len(logs),2)
        self.assertTrue(all(not row['published_copy'].endswith('.log') for row in plan['files']))

    def test_unsafe_path_refuses(self):
        for path in ['../source', '/source', 'a/../source']:
            with self.assertRaises(ValueError):
                produce.read(produce.HERE, path)

    def test_symlink_input_refuses(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'source').write_text('public source fixture')
            (root/'alias').symlink_to('source')
            with self.assertRaises(ValueError):
                produce.read(root, 'alias')

if __name__ == '__main__':
    unittest.main()

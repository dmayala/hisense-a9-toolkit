# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import subprocess as sp
import tempfile
import unittest

import source_check


class SourceChecks(unittest.TestCase):
    def test_api_property_translation_empty_and_stale_framework_controls(self):
        sources = ['wm.einkRefreshFocusedUid; wm.requestEinkRefresh(1) // wm.einkFake']
        aidl = 'int getEinkRefreshFocusedUid(); void requestEinkRefresh(int mode);'
        self.assertEqual(source_check.api_contract(aidl, sources),
                         ['getEinkRefreshFocusedUid', 'requestEinkRefresh'])
        for bad in ('void requestEinkRefresh(int mode);',
                    'long getEinkRefreshFocusedUid(); void requestEinkRefresh(int mode);'):
            with self.assertRaises(ValueError):source_check.api_contract(bad, sources)
        with self.assertRaisesRegex(ValueError, 'empty'):source_check.api_contract(aidl, ['// wm.einkFake'])

    def test_exact_tree_rejects_partial_delta_without_mutating_real_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            def git(*args):return sp.check_output(['git','-C',tmp,*args]).decode().strip()
            git('init','-q');git('config','user.name','Test');git('config','user.email','test@example.invalid')
            (p/'api').write_text('old')
            git('add','api');git('-c','commit.gpgsign=false','commit','-qm','fixture')
            index=(p/'.git/index').read_bytes();old=git('rev-parse','HEAD^{tree}')
            (p/'api').write_text('new coupled API')
            new=source_check.prepared_tree(p)
            self.assertNotEqual(new,old)
            self.assertEqual((p/'.git/index').read_bytes(),index)
            with self.assertRaisesRegex(ValueError,'tree differs'):
                source_check.check(p,[{'path':'.','expected_tree':old}])
            self.assertEqual(source_check.check(p,[{'path':'.','expected_tree':new}])['.'],new)

    def test_recorded_coupled_revisions_and_published_trees(self):
        here=Path(__file__).resolve().parent
        rows={r['path']:r for r in json.loads((here/'local-projects.json').read_text())}
        ref=json.loads((here/'r5-source-reference.json').read_text())
        proof={r['project']:r for r in json.loads((here/'patch-preflight.json').read_text())['results']}
        for name,rev in ref['coupled_revisions'].items():
            self.assertEqual(rows[name]['recorded'],rev)
            self.assertEqual(rows[name]['expected_tree'],proof[name]['result_tree'])
            self.assertEqual(rows[name]['r5_source_tree'],proof[name]['r5_source_tree'])
        self.assertTrue(rows['frameworks/native']['patch'].startswith('recipe:'))
        self.assertNotEqual(rows['frameworks/base']['expected_tree'],rows['frameworks/base']['r5_source_tree'])

# SPDX-License-Identifier: Apache-2.0
"""Pure declaration/source provenance checks; no device or native generators."""
import copy
from pathlib import Path
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import inventory
import repo_bundle
HERE=Path(__file__).resolve().parent

class Batch1Sources(unittest.TestCase):
    def test_original_hal_contracts_match_public_initializers(self):
        contracts=repo_bundle.assemble.load(HERE/'declarative-hal-contracts.json')['contracts']
        catalog=repo_bundle.assemble.load(HERE/'producer-catalog.json')['files']
        sources=repo_bundle.assemble.load(HERE/'integration-source.json')['files']
        self.assertEqual(len(contracts),2)
        for name,contract in contracts.items():
            path=HERE/'integration'/name.removeprefix('vendor/')
            self.assertEqual(inventory.sha(path),contract['source_sha256'])
            root=ET.parse(path).getroot()
            self.assertEqual(root.attrib,{'version':'1.0','type':'device'})
            self.assertEqual(len(root.findall('hal')),1)
            hal=root.find('hal')
            self.assertEqual(hal.attrib,{'format':'hidl'})
            self.assertEqual(hal.findtext('transport'),'hwbinder')
            self.assertEqual(hal.findtext('name'),contract['package'])
            self.assertEqual(hal.findtext('version'),contract['version'])
            declared={n.findtext('name'):[v.text for v in n.findall('instance')] for n in hal.findall('interface')}
            self.assertEqual(declared,contract['interfaces'])
            init=HERE/contract['init'];self.assertEqual(inventory.sha(init),contract['init_sha256'])
            for interface,instances in declared.items():
                for instance in instances:
                    self.assertIn('interface '+contract['package']+'@'+contract['version']+'::'+interface+' '+instance,init.read_text())
            self.assertEqual(catalog[name]['bucket'],'repo')
            self.assertNotEqual(sources[name]['reference_sha256'],contract['source_sha256'])
            self.assertFalse(sources[name]['H3_transform_applied'])

    def test_repo_source_and_notice_drift_refused(self):
        records=repo_bundle.source_records();self.assertTrue(records)
        original=repo_bundle.assemble.load(HERE/'integration-source.json');name=next(iter(records))
        bad=copy.deepcopy(original);bad['files'][name]['sha256']='0'*64
        load=repo_bundle.assemble.load
        def changed(path):return bad if Path(path).name=='integration-source.json' else load(path)
        with mock.patch.object(repo_bundle.assemble,'load',side_effect=changed):
            with self.assertRaisesRegex(ValueError,'source identity'):repo_bundle.source_records()
        bad=copy.deepcopy(original)
        bad['files'][name]['notices']=[{'path':'declarative-hal-contracts.json','sha256':'0'*64}]
        with mock.patch.object(repo_bundle.assemble,'load',side_effect=changed):
            with self.assertRaisesRegex(ValueError,'notice identity'):repo_bundle.source_records()

if __name__=='__main__':unittest.main()

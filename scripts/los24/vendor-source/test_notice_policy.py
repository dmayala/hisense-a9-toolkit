# SPDX-License-Identifier: Apache-2.0
import copy
import json
from pathlib import Path
import tempfile
import unittest
import notice_policy as np

H='1'*64

def fixture():
    index=dict(kernel_texts=['GPL'],pins={'distribution-policy.json':{'sha256':H}},firmware={},bpf_notice='bpf')
    texts={key:dict(sha256=H) for key in ['Apache-2.0','GPL','project-grant','MIT','ndk','musl','bpf']}
    profile=dict(_kernel_source_lock_sha256=H,kernel=dict(expected_source_commit='a'*40),firmware=dict(notice_files={},archive_sha256=H))
    return profile,index,texts

class PolicyTests(unittest.TestCase):
    def test_explicit_helper_license_runtime_preserved(self):
        p,i,t=fixture();target='vendor/bin/helper';catalog={'files':{target:{'bucket':'project'}}}
        row=dict(mode='source',notices=['GPL','MIT'],runtime='static-native',runtime_notices=['musl'],source_evidence={'source_sha256':H})
        policy=np.plan(p,catalog,i,t,{'files':{target:row}}, {})
        self.assertEqual(policy['files'][target]['notices'],['GPL','MIT'])
        self.assertEqual(policy['files'][target]['runtime_notices'],['musl'])
    def test_unknown_grant_and_missing_fulltext_refuse(self):
        p,i,t=fixture();target='vendor/bin/unknown';c={'files':{target:{'bucket':'project'}}}
        with self.assertRaises(np.Pending) as raised:np.plan(p,c,i,t,{'files':{}},{})
        self.assertIn(target,raised.exception.missing[0])
        with self.assertRaises(np.Pending):np.plan(p,c,i,t,{'files':{target:{'mode':'source','notices':['unavailable']}}},{})
    def test_native_container_and_typed_json_roles(self):
        p,i,t=fixture();c={'files':{np.AUDIO:{'bucket':'LOS'},np.BPF:{'bucket':'LOS'},np.BASE:{'bucket':'RC1-J-addition'},'vendor/apex/test.apex':{'bucket':'LOS'}}}
        foss={'vendor/lib64/libcamera.so':{'component':'libcamera','notices':['MIT'],'source_evidence':{'source_sha256':H}}}
        r=np.plan(p,c,i,t,{'files':{}},foss)['files']
        self.assertEqual(r[np.AUDIO]['qualified_container_batch'],'native_batch1')
        self.assertEqual(r[np.BPF]['source_metadata_kind'],'native-bpf-producer')
        self.assertEqual(r[np.BASE]['source_metadata_kind'],'qualified-libcamera-base-component')
        self.assertEqual(r['vendor/apex/test.apex']['mode'],'container')
    def test_owner_empty_skipped_kernel_fullcorpus(self):
        p,i,t=fixture();c={'files':{'vendor/private/input':{'bucket':'owner'},'vendor/empty':{'bucket':'generated-empty'},'vendor/lib/modules/test.ko':{'bucket':'RC1-G'}}}
        r=np.plan(p,c,i,t,{'files':{}},{})['files']
        self.assertEqual(set(r),{'vendor/lib/modules/test.ko'});self.assertEqual(next(iter(r.values()))['notices'],['GPL'])
    def test_published_corpus_hash_drift_and_no_bare_grants(self):
        index,texts=np.descriptors()
        self.assertIn('ndk:NOTICE',texts);self.assertIn('ndk:NOTICE.toolchain',texts)
        template=np.load(np.CORPUS/'source-policy.json')
        self.assertEqual(sum(r.get('role')=='native-helper' for r in template['files'].values()),22)
        for target in ['vendor/bin/a9-gpu-probe','vendor/lib64/a9-stock-radio/liba9-rtp-getline.so']:
            r=template['files'][target];self.assertIn('project-grant',r['notices'])
            self.assertTrue(all(s['grant'].startswith('exact H3') for s in r['source_evidence']['sources']))
        with tempfile.TemporaryDirectory() as tmp:
            corpus=Path(tmp);(corpus/'license').write_text('changed')
            (corpus/'corpus.json').write_text(json.dumps({'texts':{'x':dict(relative='license',logical_path='LICENSE',sha256=H,package='fixture',provenance={'source_sha256':H})}}))
            with self.assertRaisesRegex(ValueError,'hash drift'):np.descriptors(corpus)

if __name__=='__main__':unittest.main()

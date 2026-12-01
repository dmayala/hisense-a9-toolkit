# SPDX-License-Identifier: Apache-2.0
"""Finite source-native adapters; no real binaries or owner inputs."""
import gzip
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
import notice_claims as nc
H='1'*64
A='vendor/etc/aconfig/flag.info'
class NativeNoticeTests(unittest.TestCase):
    def producer(self,root):
        payload=root/'payload';payload.write_text('generated fixture\n')
        meta=root/'meta.json';meta.write_text(json.dumps({'kind':'native-vendor-aconfig-generation'}))
        plan=root/'plan.json';plan.write_text('{}')
        row={'source':str(payload),'sha256':nc.sha(payload.read_bytes()),'producer_metadata':str(meta),'producer_metadata_sha256':nc.sha(meta.read_bytes())}
        receipt=root/'native-build.json';receipt.write_text(json.dumps({'kind':'los-native-batch1','status':'PASS','restored_shared_sources':True,'plan_sha256':nc.sha(plan.read_bytes()),'outputs':{A:row}}))
        p={'native_batch1':{'plan':{'path':str(plan),'sha256':nc.sha(plan.read_bytes())},'receipt':str(receipt)}}
        r=dict(row,_source_path=str(payload),provenance={'native_build_receipt_sha256':nc.sha(receipt.read_bytes())})
        return p,r
    def test_scope_and_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,r=self.producer(Path(tmp));nc.qualified_native(p,A,r,'native_batch1')
            with self.assertRaisesRegex(ValueError,'scope'):nc.qualified_native(p,'vendor/private/anything',r,'native_batch1')
            r['sha256']=H
            with self.assertRaisesRegex(ValueError,'differs'):nc.qualified_native(p,A,r,'native_batch1')
    def test_metadata_receipt_and_path(self):
        for change in ('metadata','receipt','path'):
            with tempfile.TemporaryDirectory() as tmp:
                p,r=self.producer(Path(tmp))
                if change=='receipt':r['provenance']['native_build_receipt_sha256']=H
                elif change=='path':r['_source_path']=str(Path(tmp)/'other')
                else:r['producer_metadata_sha256']=H
                with self.assertRaises(ValueError):nc.qualified_native(p,A,r,'native_batch1')
    def test_multiple_apex(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);files={};cat={'files':{}};policies={}
            for n in ('a','b'):
                target='vendor/apex/'+n+'.apex';path=root/(n+'.apex')
                with zipfile.ZipFile(path,'w') as z:z.writestr('assets/NOTICE.html.gz',gzip.compress(('Source copyright '+n+'; permission granted.\n').encode(),mtime=0))
                files[target]={'source':path.name,'sha256':nc.sha(path.read_bytes()),'module':n};cat['files'][target]={'bucket':'LOS','producer_kinds':['los']};policies[target]={'mode':'container'}
            rp=root/'producer.json';rp.write_text(json.dumps({'schema':1,'kind':'los','status':'PASS','files':files,'provenance':{'source_lock_sha256':H,'recipe_sha256':H,'native_build_receipt_sha256':H}}))
            binding={'native':{'root':str(root),'receipt':str(rp),'receipt_sha256':nc.sha(rp.read_bytes())}}
            policy=root/'policy.json';policy.write_text(json.dumps({'files':policies}))
            p={'final_notice':{'policy_file':{'path':str(policy),'sha256':nc.sha(policy.read_bytes())},'texts':{},'recipe':{'path':nc.__file__,'sha256':nc.sha(Path(nc.__file__).read_bytes())},'binding':str(root/'out/binding.json')}}
            result=nc.build(p,cat,binding,{},[],root/'out');self.assertEqual(nc.validate(p,cat),result);nc.verify_bindings(p,cat,binding)
    def test_legacy_fulltext(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'LICENSE';p.write_bytes(b'Copyright \xa9 old source. Permission granted.\n')
            d={'path':str(p),'sha256':nc.sha(p.read_bytes()),'package':'fixture','provenance':{'revision':'a'*40}};n=nc.load_text(d)
            self.assertEqual(n['provenance']['source_bytes_sha256'],d['sha256']);self.assertEqual(n['sha256'],nc.sha(n['text'].encode()));self.assertIn('\u00a9',n['text'])
if __name__=='__main__':unittest.main()

# SPDX-License-Identifier: Apache-2.0
import copy
import gzip
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
import final_notice
import notice_claims as nc

H='1'*64
TEXT='Fixture source copyright and license grant.\nPermission is granted to copy this fixture.\n'
T=nc.sha(TEXT.encode())
TARGET='vendor/etc/fixture.conf'

def note():
    return dict(path='fixture/LICENSE',sha256=T,package='fixture',text=TEXT,provenance=dict(revision='a'*40))

def record(kind='repo'):
    return dict(kind=kind,sha256=H,receipt_sha256=H,_receipt_path='/fixture/receipt.json',
                _source_path='/fixture/payload',provenance=dict(source_lock_sha256=H))

def fixture():
    catalog=dict(files={TARGET:dict(bucket='repo',producer_kinds=['repo'])})
    context=dict(policy=dict(files={TARGET:dict(mode='source',notices=['source'],source_evidence=dict(policy_sha256=H))}),
                 texts={'source':note()},nodes={},graph_texts={})
    return catalog,{TARGET:[record()]},context

class ClaimTests(unittest.TestCase):
    def test_actual_fixture_build_validate_and_payload_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);payload=root/'payload';payload.write_text('fixture data\n')
            text=root/'LICENSE';text.write_text(TEXT)
            receipt=dict(schema=1,status='PASS',kind='repo',files={TARGET:dict(source='payload',sha256=nc.sha(payload.read_bytes()))},
                         provenance=dict(source_lock_sha256=H,recipe_sha256=H))
            rp=root/'producer.json';rp.write_text(json.dumps(receipt))
            bindings={'fixture':dict(root=str(root),receipt=str(rp),receipt_sha256=nc.sha(rp.read_bytes()))}
            policy=root/'policy.json';policy.write_text(json.dumps(fixture()[2]['policy']))
            recipe=Path(nc.__file__)
            profile=dict(final_notice=dict(policy_file=dict(path=str(policy),sha256=nc.sha(policy.read_bytes())),
                         texts={'source':dict(path=str(text),sha256=T,package='fixture',provenance=dict(revision='a'*40))},
                         recipe=dict(path=str(recipe),sha256=nc.sha(recipe.read_bytes())),binding=str(root/'out/binding.json')))
            result=nc.build(profile,fixture()[0],bindings,{},[],root/'out')
            self.assertEqual(nc.validate(profile,fixture()[0]),result)
            payload.write_text('changed fixture\n')
            with self.assertRaises(final_notice.Pending):nc.validate(profile,fixture()[0])

    def test_recursive_native_graph_and_missing_static_dependency(self):
        c,r,x=fixture();c['files'][TARGET]=dict(bucket='LOS',producer_kinds=['los'])
        r[TARGET]=[dict(record('los'),module='fixture',producer_metadata_sha256=H)]
        x['policy']['files'][TARGET]={'mode':'native'}
        x['nodes']={'out/a/meta_lic':dict(sha256=H,fields={'module_name':['fixture']},static_deps=['out/static/meta_lic'],notices=['a'],provenance={'snapshot_sha256':H}),
                    'out/static/meta_lic':dict(sha256='2'*64,fields={'module_name':['static']},static_deps=[],notices=['a'],provenance={'snapshot_sha256':'2'*64})}
        x['graph_texts']={'a':note()}
        payloads,claims=nc.collect(c,r,x)
        self.assertEqual(len(claims[TARGET]['metadata']),2)
        del x['nodes']['out/static/meta_lic']
        with self.assertRaisesRegex(final_notice.Pending,'static metadata dependency absent'):nc.collect(c,r,x)
        x['policy']['files'][TARGET]=dict(mode='source',notices=['source'],source_evidence={'policy_sha256':H})
        with self.assertRaisesRegex(final_notice.Pending,'cannot replace native metadata'):nc.collect(c,r,x)

    def test_static_runtime_requires_explicit_fulltext_set(self):
        c,r,x=fixture();x['policy']['files'][TARGET]['runtime']='static-native'
        with self.assertRaisesRegex(final_notice.Pending,'runtime notices absent'):nc.collect(c,r,x)
        x['policy']['files'][TARGET]['runtime_notices']=['runtime'];x['texts']['runtime']=dict(note(),path='runtime/COPYRIGHT',package='runtime')
        p,claims=nc.collect(c,r,x)
        self.assertEqual(len(claims[TARGET]['notices']),2)
        with tempfile.TemporaryDirectory() as tmp:final_notice.render(c,p,claims,Path(tmp)/'notice')

    def test_owner_generated_and_unknown_claim_refusals(self):
        c,r,x=fixture();x['policy']['files'].clear()
        with self.assertRaisesRegex(final_notice.Pending,'disposition absent'):nc.collect(c,r,x)
        c['files'][TARGET]=dict(bucket='owner',producer_kinds=['owner']);r[TARGET]=[record('owner')]
        with self.assertRaisesRegex(final_notice.Pending,'extraction receipt absent'):nc.collect(c,r,x)
        r[TARGET][0]['provenance']['owner_extraction_receipt_sha256']=H
        p,claims=nc.collect(c,r,x);self.assertEqual(claims[TARGET]['disposition'],'owner-input');self.assertFalse(claims[TARGET]['notices'])
        c['files'][TARGET]=dict(bucket='generated-empty');x['generated']={TARGET:dict(kind='empty',sha256=nc.sha(b''),receipt_sha256=H)}
        p,claims=nc.collect(c,{},x);self.assertEqual(claims[TARGET]['disposition'],'generated-no-text')
        x['generated'][TARGET]['sha256']=H
        with self.assertRaises(final_notice.Pending):nc.collect(c,{},x)

    def test_complete_container_notice_hash_and_native_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'fixture.apex';packed=gzip.compress(TEXT.encode(),mtime=0)
            with zipfile.ZipFile(path,'w') as archive:archive.writestr('assets/NOTICE.html.gz',packed)
            actual=nc.sha(path.read_bytes());r=dict(record('los'),sha256=actual,native_build_receipt_sha256=H)
            d=dict(path=str(path),sha256=actual,container_sha256=actual,native_build_receipt_sha256=H,
                   member='assets/NOTICE.html.gz',packed_sha256=nc.sha(packed),text_sha256=T,package='fixture')
            self.assertEqual(nc.container_text(d,r)['text'],TEXT)
            d['packed_sha256']='2'*64
            with self.assertRaisesRegex(ValueError,'gzip changed'):nc.container_text(d,r)

if __name__=='__main__':unittest.main()

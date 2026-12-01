# SPDX-License-Identifier: Apache-2.0
"""Five focused groups using tiny Git/receipt/ZIP fixtures; no native build."""
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile
sys.dont_write_bytecode=True
import assemble
import inventory
import qualified_inputs as qualified
from manifest_inputs import ManifestInputs
import real_materialize as real


class SupplementInputs(unittest.TestCase):
    def fixture(self,root):
        output=root/'outputs';output.mkdir();(output/'payload').write_bytes(b'ELF fixture');(output/'meta').write_text('module_name: "example"\nlicense_conditions: "notice"\n')
        completion=root/'los.json';inventory.save(completion,{'actual':'completion'})
        source=root/'source.json';inventory.save(source,{'actual':'source plan'})
        row={'target':'vendor/bin/example','module':'example','source':'payload','metadata':'meta'}
        plan=root/'plan.json';inventory.save(plan,{'targets':['payload','meta'],'outputs':[row],'r5_completion':str(completion),'source_plan':str(source)})
        receipt=root/'receipt.json';inventory.save(receipt,{'status':'PASS','kind':'los-native-supplement','shared_sources_restored':True,
            'plan_sha256':inventory.sha(plan),'source_manifest_sha256':'manifest','r5_completion_sha256':inventory.sha(completion),
            'source_plan_sha256':inventory.sha(source),'targets':['payload','meta'],'installed_rows':[row],
            'files':{n:{'path':str(output/n),'bytes':(output/n).stat().st_size,'sha256':inventory.sha(output/n)} for n in ('payload','meta')}})
        pin=lambda p:{'path':str(p),'sha256':inventory.sha(p)}
        return {'plan':pin(plan),'receipt':pin(receipt),'root':str(output)}, {'inputs':{'source_manifest_sha256':'manifest'}}

    def test_exact_supplement_coverage_source_restoration_and_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);config,los=self.fixture(root)
            self.assertEqual(set(qualified.supplement(config,los)),{'vendor/bin/example'})
            receipt=Path(config['receipt']['path']);original=assemble.load(receipt)
            for key,value in [('installed_rows',[]),('targets',[]),('shared_sources_restored',False),('source_manifest_sha256','other')]:
                changed=dict(original);changed[key]=value;inventory.save(receipt,changed);config['receipt']['sha256']=inventory.sha(receipt)
                with self.assertRaises(ValueError):qualified.supplement(config,los)
            inventory.save(receipt,original);config['receipt']['sha256']=inventory.sha(receipt)
            (root/'outputs/payload').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'changed'):qualified.supplement(config,los)

    def test_existing_license_refusal_and_required_notice(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);config,los=self.fixture(root);receipt=Path(config['receipt']['path']);data=assemble.load(receipt)
            p=root/'outputs/meta';p.write_text('module_name: "example"\nlicense_conditions: "proprietary"\n')
            data['files']['meta'].update(bytes=p.stat().st_size,sha256=inventory.sha(p));inventory.save(receipt,data);config['receipt']['sha256']=inventory.sha(receipt)
            with self.assertRaisesRegex(ValueError,'licensing'):qualified.supplement(config,los)
            for case in ('good','missing','empty','duplicate'):
                path=root/(case+'.apex')
                with zipfile.ZipFile(path,'w') as z:
                    z.writestr('apex_payload.img',b'image');z.writestr('apex_manifest.pb',b'manifest')
                    if case!='missing':z.writestr('assets/NOTICE.html.gz',gzip.compress(b'license' if case!='empty' else b''))
                    if case=='duplicate':z.writestr('apex_manifest.pb',b'duplicate')
                if case=='good':self.assertEqual(qualified.apex_notice(path)['text_bytes'],7)
                else:
                    with self.assertRaises(ValueError):qualified.apex_notice(path)

    def test_immutable_blob_is_distinct_from_working_file_qualification(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);project=root/'project';project.mkdir()
            def git(*args):return subprocess.check_output(['git','-C',str(project),'-c','user.name=Fixture','-c','user.email=dmayala@users.noreply.github.com','-c','commit.gpgsign=false',*args],stderr=subprocess.DEVNULL).decode().strip()
            git('init');(project/'source').write_bytes(b'pinned');(project/'link').symlink_to('source');git('add','.');git('commit','-m','first');rev=git('rev-parse','HEAD');digest=hashlib.sha256(b'pinned').hexdigest()
            (project/'source').write_bytes(b'later');git('add','.');git('commit','-m','second')
            manifest=root/'manifest.xml';manifest.write_text('<manifest><project path="project" revision="'+rev+'"/></manifest>')
            qualifier=ManifestInputs(root,manifest,inventory.sha(manifest))
            with self.assertRaisesRegex(ValueError,'revision differs'):qualifier.describe(project/'source')
            self.assertEqual(qualified.blob(project,rev,'source',digest)[0],b'pinned')
            for relative,sha in [('link',digest),('../escape',digest),('source','0'*64)]:
                with self.assertRaises(ValueError):qualified.blob(project,rev,relative,sha)

    def test_finite_snapshot_never_discovers_ambient_cache_candidates(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);baseline=root/'baseline.json';inventory.save(baseline,{'profile_sha256':'old','resolved':{}})
            supplement=root/'supplement.json';inventory.save(supplement,{'outputs':[]})
            profile={'qualified_inputs':{'baseline':{'path':str(baseline),'sha256':inventory.sha(baseline)},'baseline_profile_sha256':'old','supplement':{'plan':{'path':str(supplement),'sha256':inventory.sha(supplement)}},'copies':{}},
                'los':{'build_out':str(root/'out'),'source':str(root),'source_manifest':'unused'}}
            catalog={'files':{'vendor/bin/native':{'bucket':'LOS'},'vendor/bin/helper':{'bucket':'project'}}}
            with mock.patch.object(qualified,'ManifestInputs') as manifest,mock.patch.object(qualified,'supplement',return_value={}),mock.patch.object(qualified,'source_copies',return_value={}),mock.patch.object(qualified.los_outputs,'resolve',side_effect=AssertionError('ambient resolver called')):
                result,copies,missing,index,_=qualified.resolve(profile,{'inputs':{'source_manifest_sha256':'manifest'}},catalog)
            self.assertEqual({r['path'] for r in missing},set(catalog['files']));self.assertEqual(index['implicit_cache_candidates'],0)
            replacement=root/'replacement-plan.json';inventory.save(replacement,{'targets':['vendor/bin/helper']})
            profile['qualified_inputs']['project_replacements']={'plan':{'path':str(replacement),'sha256':inventory.sha(replacement)}}
            profile['qualified_inputs']['project_addition']={'binding':'old'}
            old={'vendor/bin/helper':{'kind':'project','source':'old','sha256':'old'}}
            for revised in ({},{'vendor/bin/helper':{'kind':'project','source':'new','sha256':'new'}}):
                with mock.patch.object(qualified,'ManifestInputs'),mock.patch.object(qualified,'supplement',return_value={}),mock.patch.object(qualified,'source_copies',return_value={}),mock.patch.object(qualified,'project_addition',side_effect=[(old,{}),(revised,{})]):
                    result,_,missing,_,_=qualified.resolve(profile,{'inputs':{'source_manifest_sha256':'manifest'}},catalog)
                if revised:self.assertEqual(result['vendor/bin/helper']['source'],'new')
                else:self.assertNotIn('vendor/bin/helper',result);self.assertIn('vendor/bin/helper',{r['path'] for r in missing})
            profile['qualified_inputs'].pop('project_replacements');profile['qualified_inputs'].pop('project_addition')
            # A separately typed partial project completion is exact to its own plan.
            payload=root/'payloads';payload.mkdir();(payload/'helper').write_bytes(b'native fixture')
            native=root/'native-build.json';receipt=root/'receipt.json';binding=root/'binding.json';planfile=root/'helper-plan.json'
            plan={'source_commit':'commit','source_root':str(root),'targets':['vendor/bin/helper'],
                'recipe_sha256':'recipe','source_files':{'source.c':'source-hash'},'tools':{'compiler':'pinned'}}
            inventory.save(planfile,plan);spec={'plan':{'path':str(planfile),'sha256':inventory.sha(planfile)},'binding':str(binding),'native_receipt':str(native)}
            profile.update(materializer_source_commit='commit',toolkit=str(root))
            self.assertEqual(qualified.project_addition(spec,profile,catalog),({},{}))
            files={'vendor/bin/helper':{'source':'helper','module':'helper','sha256':inventory.sha(payload/'helper')}}
            inventory.save(native,{'status':'PASS','kind':'project-standalone-native-build','source_commit':'commit',
                'source_lock_sha256':inventory.sha(planfile),'recipe_sha256':'recipe','source_files':plan['source_files'],'tools':plan['tools'],'files':files,'target_executed':False,'shared_sources_modified':False})
            inventory.save(receipt,{'status':'PASS','kind':'project','files':files,'provenance':{'source_lock_sha256':inventory.sha(planfile),'recipe_sha256':'recipe','native_build_receipt_sha256':inventory.sha(native)}})
            inventory.save(binding,{'project':{'root':str(payload),'receipt':str(receipt),'receipt_sha256':inventory.sha(receipt)}})
            additions,controls=qualified.project_addition(spec,profile,catalog)
            self.assertEqual(set(additions),{'vendor/bin/helper'});self.assertEqual(len(controls),3)
            inventory.save(native,{'status':'PASS','kind':'source-only-notice-collection'})
            with self.assertRaises(ValueError):qualified.project_addition(spec,profile,catalog)

    def test_source_copy_has_repo_provenance_and_preserved_notice(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);data=b'configuration';digest=hashlib.sha256(data).hexdigest();notice=b'upstream license';nh=hashlib.sha256(notice).hexdigest()
            copies={'vendor/etc/config':{'data':data,'sha256':digest,'module':'source copy','origin':{'revision':'pinned'},'git_blob':'blob',
                'notices':[{'sha256':nh,'data':notice,'project':'public','relative':'LICENSE','revision':'pin'}]}}
            staged,files,notices=qualified.stage_copies(copies,root)
            self.assertEqual((staged/'NOTICE'/nh).read_bytes(),notice)
            binding=real.receipt(root,'copy','repo',staged,files,'source-lock',None,{'source_notices':notices})
            self.assertEqual(assemble.bundle_records(binding)['vendor/etc/config'][0]['kind'],'repo')
            self.assertNotIn('native_build_receipt_sha256',assemble.load(root/'copy-receipt.json')['provenance'])

if __name__=='__main__':unittest.main()

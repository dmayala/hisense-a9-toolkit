# SPDX-License-Identifier: Apache-2.0
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import sqlite3
from types import SimpleNamespace
import unittest
import xml.etree.ElementTree as ET
from unittest import mock
import aosp_notice as notice
import inventory
import batch3_inputs
import prepared_abi
import aosp_vendor_selection as selection
import real_materialize as real
from contextlib import ExitStack
from test_batch3_inputs import Batch3Inputs,save

class AospNotice(unittest.TestCase):
    def test_aosp_content_and_complete_appendix_are_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'LICENSE';path.write_text('Full upstream source notice.\n')
            aosp=gzip.compress(b'<licenses><file-name contentId="native">/vendor/lib/native.so</file-name><file-content contentId="native">AOSP native full text</file-content></licenses>')
            descriptor={'path':str(path),'sha256':inventory.sha(path),'package':'upstream'}
            packed,trace=notice.compose(aosp,{'kernel':descriptor,'firmware':descriptor})
            root=ET.fromstring(gzip.decompress(packed))
            self.assertEqual(len(root.findall('file-name')),3)
            self.assertEqual(len(root.findall('file-content')),2)
            self.assertEqual(root.find('file-content').text,'AOSP native full text')
            self.assertEqual(trace[0]['source_sha256'],descriptor['sha256'])
            path.write_text('different source')
            with self.assertRaises(ValueError):notice.compose(aosp,{'kernel':descriptor})

    def test_real_file_binding_and_native_source_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source.xml.gz';source.write_bytes(gzip.compress(b'<licenses/>'))
            plan=root/'plan';save(plan,{'public_source':'pinned'})
            native=root/'native.json';save(native,{'status':'PASS','restored_shared_sources':True,'plan_sha256':inventory.sha(plan),'aosp_vendor_notice':{'path':source.name,'sha256':inventory.sha(source)}})
            cfg={'plan':{'path':str(plan),'sha256':inventory.sha(plan)},'receipt':str(native)}
            p={'native_batch3':cfg,'final_notice':{'mode':notice.MODE,'texts':{},'binding':str(root/'final/binding.json')}}
            catalog={'files':{}}
            binding=notice.build(p,catalog,{}, {},None,root/'final')
            self.assertEqual(notice.validate(p,catalog),binding)
            extra=root/'wifi.xml.gz';extra.write_bytes(gzip.compress(b'<licenses><file-name contentId="wifi">/vendor/lib64/a9-wifi/hal/libwifi-hal.so</file-name><file-content contentId="wifi">Wi-Fi source license</file-content></licenses>'))
            wifi=root/'wifi-native.json';save(wifi,{'files':{'notice':{'path':str(extra),'sha256':inventory.sha(extra)}}})
            p['wifi_native']={'receipt':str(wifi),'receipt_sha256':inventory.sha(wifi)}
            p['final_notice']['binding']=str(root/'wifi-final/binding.json')
            binding=notice.build(p,catalog,{}, {},None,root/'wifi-final')
            self.assertEqual(notice.validate(p,catalog),binding)
            packed,_=notice.native_source(p)
            self.assertIn(b'Wi-Fi source license',gzip.decompress(packed))
            source.write_bytes(b'changed')
            with self.assertRaises(ValueError):notice.validate(p,catalog)

class HardwareIntake(Batch3Inputs):
    def test_hardware_policy_needs_files_and_signer_but_no_layout_or_license_forest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);profile,los,catalog,receipt=self.fixture(root)
            cfg=profile['native_batch3'];planfile=Path(cfg['plan']['path']);plan=json.loads(planfile.read_text());plan['qualification_policy']='hardware';plan['abi']['mode']='hardware-report';save(planfile,plan)
            cfg['plan']['sha256']=inventory.sha(planfile);receipt['plan_sha256']=cfg['plan']['sha256']
            receipt['qualifications']={'consumer_abi':'hardware-qualification'};receipt['abi']={'status':'REPORT_ONLY'}
            receipt['notice']={'status':'PENDING_AOSP_APPENDIX','reason':'AOSP vendor NOTICE capture'}
            source=root/'aosp.xml.gz';source.write_bytes(gzip.compress(b'<licenses/>'))
            receipt['aosp_vendor_notice']={'path':source.name,'sha256':inventory.sha(source)}
            receipt.pop('notice_graph');self.rewrite(profile,receipt)
            rows,_=batch3_inputs.resolve(profile,los,catalog);self.assertEqual(len(rows),34)
            source.write_bytes(b'changed')
            with self.assertRaises(ValueError):batch3_inputs.resolve(profile,los,catalog)


class OutcomeReports(unittest.TestCase):
    def test_symbol_analysis_failure_is_a_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(prepared_abi,'qualify',side_effect=ValueError('model has no process context')):
                result=prepared_abi.report({'qualification_policy':'hardware'},{},{},Path(tmp)/'abi',{})
            self.assertEqual(result['status'],'REPORT_ONLY')
            self.assertFalse(result['runtime_qualified'])

    def test_completed_inputs_assemble_without_reacquiring_owner_files(self):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            root=Path(tmp);profile={'qualification_policy':'hardware','foss_bundle':'foss','los':{'source':'source','source_manifest':'manifest','build_out':'build'}}
            prepared={'status':'PASS','kind':'complete-vendor-prepared-inputs','profile_sha256':hashlib.sha256(json.dumps(profile,sort_keys=True).encode()).hexdigest(),'bindings':{},'input_resolution':{}}
            save(root/'prepared.json',prepared)
            ready={'los':{'inputs':{'source_manifest_sha256':'manifest-sha'},'artifacts':{'otatools':{}}}}
            stack.enter_context(mock.patch.object(real,'check',return_value={'missing':[]}))
            for obj,name in [(real.assemble,'bundle_records'),(real.notice_claims,'verify_bindings'),(real,'frozen_sources'),(real,'frozen_records'),(real.qualified_inputs,'verify_records')]:stack.enter_context(mock.patch.object(obj,name))
            stack.enter_context(mock.patch.object(real,'ManifestInputs'));stack.enter_context(mock.patch.object(real,'native_tools',return_value={}))
            stack.enter_context(mock.patch.object(real.host_tools,'plan',return_value={}));stack.enter_context(mock.patch.object(real.host_tools,'stage',return_value={}))
            stack.enter_context(mock.patch.object(real.assemble,'fresh',return_value=root/'image'))
            build=stack.enter_context(mock.patch.object(real,'assemble_inputs',return_value='assembled'))
            owner=stack.enter_context(mock.patch.object(real,'materialize',side_effect=AssertionError('repeated acquisition')))
            self.assertEqual(real.from_prepared(profile,ready,root/'prepared.json',root/'image'),'assembled')
            build.assert_called_once();owner.assert_not_called()
            prepared['profile_sha256']='changed';save(root/'prepared.json',prepared)
            with self.assertRaisesRegex(ValueError,'profile changed'):real.from_prepared(profile,ready,root/'prepared.json',root/'another')

    def test_aosp_selection_preserves_inheritance_and_static_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);db=root/'original.db';c=sqlite3.connect(db)
            c.execute('create table modules(id text,name text,package text,installed_files text,built_files text,licenses text,static_dep_files text,whole_static_dep_files text)')
            c.execute('insert into modules values(?,?,?,?,?,?,?,?)',('1','native','upstream/package','out/system/lib/native.so','out/native.so','','out/static.a',''))
            c.execute('create table make_metadata(installed_file text,module_path text,is_soong_module text,is_prebuilt_make_module text,product_copy_files text,kernel_module_copy_files text,is_platform_generated text,license_text text)');c.commit();c.close()
            plan={'out_dir':'out','aosp_notice_selection':[{'target':'vendor/lib/native.so','module':'native','source':'out/system/lib/native.so'},{'target':'vendor/generated','module':'unknown','source':'absent'}]}
            def run(args,**kwargs):
                copied=sqlite3.connect(root/'notice/selected-compliance.db')
                row=copied.execute("select package,licenses,static_dep_files from modules where id='rc1-selected-0'").fetchone()
                self.assertEqual(row,('upstream/package','','out/static.a'));copied.close()
                (root/'notice/NOTICE.xml.gz').write_bytes(gzip.compress(b'<licenses><file-name contentId="1">/vendor/lib/native.so</file-name><file-content contentId="1">full\x0ctext</file-content></licenses>'))
                return SimpleNamespace(returncode=0,stdout='')
            with mock.patch.object(selection.subprocess,'run',run):result=selection.generate(plan,db,root/'notice')
            self.assertEqual(result['license_texts'],1);self.assertEqual(len(result['unresolved_providers']),1)
            packed,_=notice.compose((root/'notice/NOTICE.xml.gz').read_bytes(),{})
            self.assertIn('full\\u000ctext',ET.fromstring(gzip.decompress(packed)).find('file-content').text)
            c=sqlite3.connect(db);self.assertEqual(c.execute('select installed_files from modules').fetchone()[0],'out/system/lib/native.so');c.close()

if __name__=='__main__':unittest.main()

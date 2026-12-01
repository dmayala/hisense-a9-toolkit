# SPDX-License-Identifier: Apache-2.0
"""Five focused source-only groups; no real producer/image/native execution."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import sys
import zipfile
sys.dont_write_bytecode=True
import assemble
import inventory
import los_outputs
import real_materialize as real


class RealMaterialization(unittest.TestCase):
    def test_source_identity_ignores_generated_bytecode_but_detects_source_edits(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);source=root/'source.py';source.write_text('original source')
            with mock.patch.object(assemble,'HERE',root):
                before=assemble.source_identity()
                cache=root/'__pycache__';cache.mkdir();(cache/'source.cpython-313.pyc').write_bytes(b'generated')
                (root/'legacy.pyc').write_bytes(b'generated')
                self.assertEqual(assemble.source_identity(),before)
                self.assertEqual(set(assemble.component_files()),{source})
                source.write_text('changed source')
                self.assertNotEqual(assemble.source_identity(),before)

    def controls(self,root):
        profile={'los':{'completion':str(root/'los.json'),'expected_inputs':{'variant':'user'},
            'build_out':str(root/'FORBIDDEN-live-output')},
            'kernel':{'completion':str(root/'kernel.json'),'expected_source_commit':'pinned',
                'release_policy':'compiled-default-zero-paired-tuple'},
            'firmware':{'completion':str(root/'firmware.json')}}
        inventory.save(root/'los.json',{'inputs':{'variant':'user'},'build_output_directory':profile['los']['build_out'],
            'artifacts':dict.fromkeys(('system','target_files','otatools','sepolicy_analyze'),{})})
        inventory.save(root/'kernel.json',{'source_commit':'pinned','build_result':'not-read','build_result_sha256':'pinned',
            'release_policy':'compiled-default-zero-paired-tuple'})
        inventory.save(root/'firmware.json',{'status':'PASS','tag':'20250917','fresh_upstream_download':True})
        inventory.save(root/'foss.json',{'foss':{'not_inspected_until_all_complete':True}})
        return profile

    def test_completion_gate_reads_control_records_only_and_refuses_missing_foss(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);profile=self.controls(root)
            original=Path.open
            def guarded(path,*args,**kwargs):
                if 'FORBIDDEN-live-output' in path.parts:raise AssertionError('read live output')
                return original(path,*args,**kwargs)
            with mock.patch.object(Path,'open',guarded),mock.patch.object(real.subprocess,'run') as native:
                with self.assertRaises(real.Pending) as missing:real.gates(profile,None)
                self.assertIn('--foss-bundle absent',str(missing.exception.items));native.assert_not_called()
                (root/'los.json').unlink()
                with self.assertRaises(real.Pending):real.gates(profile,root/'foss.json')
                (root/'los.json').write_text('{')
                with self.assertRaises(real.Pending):real.gates(profile,root/'foss.json')
                self.controls(root)
                ready=real.gates(profile,root/'foss.json');self.assertEqual(len(ready['record_sha256']),4)
                inventory.save(root/'los.json',{'inputs':{'variant':'userdebug'}})
                with self.assertRaisesRegex(ValueError,'pinned r4'):real.gates(profile,root/'foss.json')
                with self.assertRaisesRegex(ValueError,'completion changed'):real.frozen_records(ready)

    def test_one_shot_missing_input_does_not_consume_output_or_start_native_work(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);profile=self.controls(root);out=root/'never-created'
            profile.update(source_component_sha256='synthetic',source_files={})
            inventory.save(root/'profile.json',profile)
            command=['real','--profile',str(root/'profile.json'),'--out',str(out)]
            with mock.patch.object(sys,'argv',command),mock.patch.object(assemble,'source_identity',return_value='synthetic'), \
                 mock.patch.object(real,'materialize') as materialize,redirect_stdout(io.StringIO()) as log:
                self.assertEqual(real.main(),75);materialize.assert_not_called()
            self.assertFalse(out.exists());self.assertIn('output_consumed',log.getvalue())

    def test_soong_mapping_uses_real_metadata_and_refuses_ambiguity_escapes_and_private(self):
        with tempfile.TemporaryDirectory() as temporary:
            source=Path(temporary);build=source/'out';(build/'soong').mkdir(parents=True)
            native=build/'target/product/a9/vendor/lib64/libtest.so';native.parent.mkdir(parents=True);native.write_bytes(b'native')
            meta=build/'soong/.intermediates/native/android_vendor_arm64_armv8-a_shared/meta_lic';meta.parent.mkdir(parents=True)
            meta.write_text('module_name: "libtest"\nlicense_conditions: "notice"\ninstalled: "'+str(native)+'"\n')
            bridge=build/'soong/Android-lineage_a9_gsi.mk'
            bridge.write_text('include $(CLEAR_VARS)\nLOCAL_MODULE := libtest\nLOCAL_SOONG_LICENSE_METADATA := '+str(meta)+'\n')
            catalog={'files':{'vendor/lib64/private/libtest.so':{'bucket':'LOS','module':'libtest'}}}
            result,missing,_=los_outputs.resolve(source,build,catalog);self.assertFalse(missing)
            self.assertEqual(result['vendor/lib64/private/libtest.so']['sha256'],inventory.sha(native))
            other=native.with_name('other')/'libtest.so';other.parent.mkdir();other.write_bytes(b'other')
            meta.write_text(meta.read_text()+'installed: "'+str(other)+'"\n')
            self.assertIn('ambiguous',los_outputs.resolve(source,build,catalog)[1][0]['reason'])
            meta.write_text('license_conditions: "proprietary"\n')
            with self.assertRaisesRegex(ValueError,'licensing'):los_outputs.resolve(source,build,catalog)
            with self.assertRaisesRegex(ValueError,'escapes'):los_outputs.output_path(source,build,'outside')

    def test_target_files_extracts_only_native_partitions_and_exact_installed_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);archive=root/'native.zip';work=root/'work';work.mkdir()
            with zipfile.ZipFile(archive,'w') as stream:
                stream.writestr('SYSTEM/etc/native',b'platform');stream.writestr('DATA/private',b'excluded')
                stream.writestr('VENDOR/etc/NOTICE.xml.gz',b'notice')
            with mock.patch.object(real.shutil,'disk_usage',return_value=mock.Mock(free=100*1024**3)):
                partitions=real.extract_partitions(archive,work)
            self.assertEqual((partitions['system']/'etc/native').read_bytes(),b'platform')
            self.assertFalse((work/'data').exists())
            catalog={'files':{'vendor/etc/NOTICE.xml.gz':{'bucket':'LOS'},'vendor/bin/absent':{'bucket':'LOS'}}}
            result=los_outputs.packaged(archive,catalog,catalog['files'])
            self.assertEqual(set(result),{'vendor/etc/NOTICE.xml.gz'})
            for case in ('traversal','symlink-ancestor'):
                bad=root/(case+'.zip');destination=root/case;destination.mkdir()
                with zipfile.ZipFile(bad,'w') as stream:
                    if case=='traversal':stream.writestr('SYSTEM/../../escape',b'bad')
                    else:
                        info=zipfile.ZipInfo('SYSTEM/escape');info.external_attr=0o120777<<16
                        stream.writestr(info,'/outside');stream.writestr('SYSTEM/escape/file',b'bad')
                with mock.patch.object(real.shutil,'disk_usage',return_value=mock.Mock(free=100*1024**3)):
                    with self.assertRaises(ValueError):real.extract_partitions(bad,destination)

    def test_external_native_binding_and_differences_bind_exact_bytes_and_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);(root/'file').write_bytes(b'fresh')
            target='vendor/bin/foss';receipt={'kind':'foss','status':'PASS',
                'provenance':{'source_lock_sha256':'source','recipe_sha256':'recipe','native_build_receipt_sha256':'native'},
                'files':{target:{'source':'file','sha256':inventory.sha(root/'file')}}}
            inventory.save(root/'receipt.json',receipt)
            binding={'foss':{'root':str(root),'receipt':str(root/'receipt.json'),'receipt_sha256':inventory.sha(root/'receipt.json')}}
            inventory.save(root/'binding.json',binding)
            accepted=real.external_binding(root/'binding.json','foss',{target})
            before={'kind':'file','mode':'0755','uid':0,'gid':2000,'xattrs':{},'sha256':'old','size':3}
            changes=real.qualified_changes({'files':{'bin/foss':before}},accepted)
            after=changes['bin/foss']['after'];self.assertEqual(after['sha256'],inventory.sha(root/'file'))
            self.assertEqual(assemble.compare({'bin/foss':before},{'bin/foss':after},changes)['status'],'PASS')
            altered=dict(after,uid=1000)
            self.assertEqual(assemble.compare({'bin/foss':before},{'bin/foss':altered},changes)['status'],'FAIL')
            with self.assertRaisesRegex(ValueError,'exact declared'):real.external_binding(root/'binding.json','foss',set())
            inventory.save(root/'fixture.json',{'status':'PASS','scope':'object/archive relink fixture'})
            with self.assertRaisesRegex(ValueError,'native binding'):real.external_binding(root/'fixture.json','foss',{target})
            (root/'file').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'differs'):real.external_binding(root/'binding.json','foss',{target})


if __name__=='__main__':unittest.main()

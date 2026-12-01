#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Source-only providers, overlay ownership, cleanup, notices and layout fixtures.
No native compiler, lock, container or device.
"""
import contextlib
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import signal
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile
import batch3_graph as graph
import batch3_native as native


@contextlib.contextmanager
def ignored_signals():
    previous={s:signal.signal(s,signal.SIG_IGN) for s in native.SIGNALS}
    try:
        yield
    finally:
        for sig,handler in previous.items():
            signal.signal(sig,handler)


class Runner(unittest.TestCase):
    def test_keep_going_native_failure_never_reaches_signing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);stage=root/'stage';stage.mkdir();(root/'build').mkdir()
            (root/'build/envsetup.sh').write_text('lunch() { :; }\nget_build_var() { echo build/make/target/product/security/testkey; }\nm() { if [[ "$1" == nothing ]]; then return 0; fi; printf "%s\\n" "$NINJA_EXTRA_ARGS" > ninja-flags; return 17; }\n')
            installs=root/'out/soong/installs-lineage_a9_gsi.mk';installs.parent.mkdir(parents=True);installs.write_text('# fixture\n')
            (stage/'m-targets.txt').write_text('one\ntwo\n')
            tools=root/'tools';tools.mkdir();stub=tools/'python3'
            stub.write_text('#!/bin/sh\ncase "$1" in *batch2_signing.py) touch signing-reached;; esac\nexit 0\n');stub.chmod(0o755)
            plan={'root':str(root),'out_dir':'out','lunch':'fixture','jobs':2}
            script=root/'native.sh';script.write_text(native.build_script(plan,stage))
            import os
            env=dict(os.environ,PATH=str(tools)+':'+os.environ['PATH'])
            result=subprocess.run(['bash',str(script)],env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,17,result.stderr)
            flags=(root/'ninja-flags').read_text().split()
            self.assertEqual(flags[-2:],['-k','0'])
            self.assertIn('missingoutfile=err',flags)
            self.assertFalse((root/'signing-reached').exists())

    def test_custom_bpf_make_assignment_whitespace_and_finite_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge=Path(tmp)/'bridge'
            prefix='out/soong/.intermediates/hardware/interfaces/health/utils/libhealthloop/filterPowerSupplyEvents.o/'
            producer=prefix+'android_vendor_common/obj/hardware/interfaces/health/utils/libhealthloop/filterPowerSupplyEvents.o'
            module='filterPowerSupplyEvents.o_filterPowerSupplyEvents.o'
            row={'module':module,'kind':'los','build_kind':'bpf','target':'vendor/etc/bpf/filterPowerSupplyEvents.o',
                 'source':producer,'metadata_prefix':prefix}
            block='include $(CLEAR_VARS)  # bpf.bpf.obj\nLOCAL_MODULE :=  '+module+'\nLOCAL_PREBUILT_MODULE_FILE := '+producer+'\nLOCAL_MODULE_CLASS := ETC\n'
            phony='include $(CLEAR_VARS)  # bpf.bpf\nLOCAL_MODULE :=  filterPowerSupplyEvents.o\n'
            bridge.write_text(block+phony);plan={'outputs':[row],'out_dir':'out'}
            chosen=graph.select(plan,bridge)['records'][module]
            self.assertEqual((chosen['source'],chosen['metadata']),(producer,None))
            self.assertEqual(graph.audit(plan,bridge)['rows'][0]['qualified_providers'],1)
            planfile=Path(tmp)/'plan.json';native.save(planfile,plan)
            selected=Path(tmp)/'selection.json';audited=Path(tmp)/'audit.json'
            argv=['python3','-B',graph.__file__,'--plan',str(planfile),'--bridge',str(bridge),
                  '--out',str(selected),'--targets',str(Path(tmp)/'targets.txt'),'--audit-out',str(audited)]
            subprocess.run(argv,check=True,capture_output=True,text=True)
            self.assertEqual(native.load(audited)['status'],'PASS')
            self.assertEqual(native.load(selected),graph.select(plan,bridge))
            bridge.write_text(block.replace(producer,producer+'.foreign')+phony)
            with self.assertRaises(graph.ProviderError):graph.select(plan,bridge)
            bridge.write_text(block+block.replace(producer,producer+'.second'))
            row['source_candidates']=[producer,producer+'.second']
            with self.assertRaises(graph.ProviderError) as failure:graph.select(plan,bridge)
            self.assertEqual(failure.exception.qualified,2)
            native.save(planfile,plan);selected.unlink()
            self.assertEqual(subprocess.run(argv,capture_output=True,text=True).returncode,1)
            self.assertEqual(native.load(audited)['status'],'FAIL')
            self.assertFalse(selected.exists())

    def test_vendor_prefs_wrapper_uses_actual_license_variant_and_install_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);bridge=root/'bridge'
            prefix='out/soong/.intermediates/device/example/project-resources/a9_batch2_prefs/'
            variant='android_vendor_arm64_armv8-a';producer=prefix+variant+'/prefs.jar'
            installed='out/target/product/device/vendor/etc/a9-aod/prefs.jar'
            row={'module':'a9_batch2_prefs','kind':'project','build_kind':'native',
                 'target':'vendor/etc/a9-aod/prefs.jar','source':installed,'metadata_prefix':prefix}
            block={'LOCAL_MODULE':'a9_batch2_prefs','LOCAL_SOONG_MODULE_TYPE':'prebuilt_etc',
                   'LOCAL_MODULE_CLASS':'ETC','LOCAL_PREBUILT_MODULE_FILE':producer,
                   'LOCAL_SOONG_INSTALLED_MODULE':installed,'LOCAL_SOONG_LICENSE_METADATA':prefix+variant+'/meta_lic',
                   'LOCAL_SOONG_INSTALL_PAIRS':producer+':'+installed}
            def emit(*blocks):
                bridge.write_text(''.join('include $(CLEAR_VARS)\n'+''.join(k+' := '+v+'\n' for k,v in b.items()) for b in blocks))
            emit(block);plan={'out_dir':'out','outputs':[row]}
            with self.assertRaises(graph.ProviderError) as failure:graph.select(plan,bridge)
            self.assertEqual((failure.exception.declared,failure.exception.qualified),(1,0))
            row['bridge_module_type']='prebuilt_etc'
            self.assertEqual(graph.select(plan,bridge)['records']['a9_batch2_prefs']['metadata'],prefix+variant+'/meta_lic')
            self.assertEqual(graph.audit(plan,bridge)['rows'][0]['qualified_providers'],1)
            for field,value in [('LOCAL_SOONG_MODULE_TYPE','java_library'),('LOCAL_MODULE_CLASS','JAVA_LIBRARIES'),
                                ('LOCAL_PREBUILT_MODULE_FILE',producer.replace('project-resources','foreign')),
                                ('LOCAL_SOONG_INSTALL_PAIRS',producer+':'+installed+'.wrong'),
                                ('LOCAL_SOONG_LICENSE_METADATA',prefix+'android_common/meta_lic'),
                                ('LOCAL_SOONG_LICENSE_METADATA',prefix+'android_vendor_arm_armv7-a/meta_lic')]:
                emit(dict(block,**{field:value}))
                self.assertEqual(graph.audit(plan,bridge)['status'],'FAIL',field)
            other=dict(block,LOCAL_SOONG_LICENSE_METADATA=prefix+variant+'_cfi/meta_lic',
                       LOCAL_PREBUILT_MODULE_FILE=prefix+variant+'_cfi/prefs.jar',
                       LOCAL_SOONG_INSTALL_PAIRS=prefix+variant+'_cfi/prefs.jar:'+installed)
            emit(block,other)
            with self.assertRaises(graph.ProviderError) as failure:graph.select(plan,bridge)
            self.assertEqual((failure.exception.declared,failure.exception.qualified),(2,2))
            row2=dict(row,module='missing',bridge_module_type=None,target='vendor/bin/missing')
            complete=graph.audit(dict(plan,outputs=[row,row2,{'target':'vendor/lib64/external.so','kind':'foss','build_kind':'libcamera-base'}]),bridge)
            self.assertEqual([r['status'] for r in complete['rows']],['FAIL','FAIL','EXTERNAL_PRODUCER'])

    def test_install_audit_reports_findings_and_preserves_bootstrap_failure(self):
        from test_install_audit import PLAN, OWN, PLATFORM, rule
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);stage=root/'stage';stage.mkdir()
            shutil.copyfile(native.HERE/'install_audit.py',stage/'install_audit.py')
            native.save(stage/'build-inputs.json',PLAN)
            installs=root/'out/soong/installs-lineage_a9_gsi.mk'
            installs.parent.mkdir(parents=True)
            target='out/target/product/device/vendor/lib64/a9-legacy/libexif.so'
            for bootstrap_rc,collision,missing,expected in [(7,False,False,7),(0,True,False,0),(0,False,True,0),(0,False,False,0)]:
                installs.write_text(rule(target,OWN)+(rule(target,PLATFORM) if collision else ''))
                if missing:installs.unlink()
                compiled=root/'compiled'
                if compiled.exists():compiled.unlink()
                script='set -euo pipefail\nm() { return '+str(bootstrap_rc)+'; }\n'+native.install_gate_script(PLAN,stage)+'touch compiled\n'
                result=subprocess.run(['bash','-c',script],cwd=root,capture_output=True,text=True)
                self.assertEqual(result.returncode,expected,result.stderr)
                self.assertEqual(compiled.exists(),expected==0)
                if not missing:
                    self.assertEqual((stage/'installs-after-bootstrap.mk').read_bytes(),installs.read_bytes())
                    self.assertEqual(native.load(stage/'install-audit.json')['status'],'FAIL' if collision else 'PASS')

    def test_fresh_finite_aliases_apex_bpf_and_provider_ambiguity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            rows=[];blocks=[]
            for index in range(28):
                name='module'+str(index)
                kind='storage-apex' if index==15 else 'bpf' if index==16 else 'native'
                suffix='.jar' if index==25 else '.apk' if index in (26,27) else ''
                source='out/target/vendor/'+name+suffix
                prefix='out/soong/.intermediates/public/'+name+'/'
                row={'module':name,'kind':'project' if index in (*range(17,23),25,26,27) else 'los','build_kind':kind,'target':'vendor/'+name+suffix,
                     'source':source,'metadata_prefix':prefix}
                if kind=='storage-apex':row['notice_source_from_metadata']=True
                if index==0:row['bridge_module']=name+'.vendor'
                rows.append(row)
                block='include $(CLEAR_VARS)\nLOCAL_MODULE := '+row.get('bridge_module',name)+'\nLOCAL_SOONG_INSTALLED_MODULE := '+source+'\n'
                if kind=='storage-apex':block+='LOCAL_PREBUILT_MODULE_FILE := '+prefix+'android_common_module15/module15.apex\n'
                elif kind!='bpf':block+='LOCAL_SOONG_LICENSE_METADATA := '+prefix+('android_common' if kind=='storage-apex' or suffix else 'android_vendor_arm64_armv8-a_shared')+'/meta_lic\n'
                else:block+='LOCAL_PREBUILT_MODULE_FILE := '+source+'\n'
                blocks.append(block)
            rows.extend([dict(rows[0],target='vendor/alias-one'),dict(rows[0],target='vendor/alias-two'),dict(rows[1],target='vendor/alias-three')])
            rows.extend([{'kind':'los','build_kind':'icu-apex','target':'vendor/lib64/a9-wrapped-stock/libicui18n.so'},
                         {'kind':'los','build_kind':'icu-apex','target':'vendor/lib64/a9-wrapped-stock/libicuuc.so'}])
            rows.append({'kind':'foss','build_kind':'libcamera-base','target':'vendor/lib64/a9-camera/libcamera-base.so'})
            plan={'outputs':rows,'out_dir':'out','extra_targets':['out/native-bpf-target']}
            bridge=root/'bridge';bridge.write_text(''.join(blocks))
            result=graph.select(plan,bridge)
            self.assertEqual((len(result['records']),len(result['aliases'])),(28,31))
            self.assertIsNone(result['records']['module16']['metadata'])
            targets=graph.targets(plan,result)
            self.assertIn(rows[15]['metadata_prefix']+'android_common_module15/NOTICE.html.gz',targets)
            self.assertEqual(result['records']['module15']['metadata'],rows[15]['metadata_prefix']+'android_common_module15/meta_lic')
            self.assertIn('out/native-bpf-target',targets)
            self.assertIn('module0.vendor',targets)
            self.assertIn('apksigner',targets)
            rows[2]['bridge_module']='module2.vendor.unapproved'
            with self.assertRaisesRegex(ValueError,'suffix'):graph.select(plan,bridge)
            rows[2].pop('bridge_module')
            bridge.write_text(''.join(blocks)+blocks[0].replace('armv8-a_shared','armv8-a_cfi_shared'))
            with self.assertRaisesRegex(ValueError,'unique'):graph.select(plan,bridge)
            bridge.write_text(''.join(blocks));rows[1]['source']='other/out/provider'
            with self.assertRaisesRegex(ValueError,'foreign'):graph.select(plan,bridge)

    def test_directory_overlay_partial_install_absence_and_changed_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);target=root/'target';source=root/'source';backup=root/'backup'
            target.mkdir();source.mkdir();(target/'old').write_text('public original');(source/'new').write_text('public selected')
            identity=native.DirectoryOverlay.identity(target)
            overlay=native.DirectoryOverlay(target,source,backup,root/'journal',ignored_signals)
            rename=Path.rename;handlers=[]
            def fail_second(path,dest):
                handlers.append(signal.getsignal(signal.SIGTERM))
                if path==source:raise OSError('injected second rename failure')
                return rename(path,dest)
            with mock.patch.object(Path,'rename',fail_second):
                with self.assertRaises(OSError):overlay.install()
            self.assertEqual(handlers,[signal.SIG_IGN,signal.SIG_IGN])
            overlay.restore();self.assertEqual(native.DirectoryOverlay.identity(target),identity)
            overlay.install();(target/'new').write_text('unowned change')
            with self.assertRaisesRegex(RuntimeError,'identity/content changed'):overlay.restore()
            self.assertTrue(backup.exists())
            # Distinct fixture proves an originally absent overlay is removed.
            target2=root/'absent';source2=root/'fresh';source2.mkdir();(source2/'a').write_text('source')
            overlay2=native.DirectoryOverlay(target2,source2,root/'backup2',root/'journal2',ignored_signals)
            overlay2.install();overlay2.restore()
            self.assertFalse(target2.exists());self.assertTrue(source2.exists())
            self.assertEqual(native.load(root/'journal2')['state'],'RESTORED')
            interfaces=root/'hardware/interfaces';interfaces.mkdir(parents=True)
            current=interfaces/'current.txt';current.write_bytes(b'old public hash list')
            patch=root/'fixed.patch';patch.write_bytes(b'--- a/current.txt\n+++ b/current.txt\n@@ -1 +1 @@\n-old public hash list\n\\ No newline at end of file\n+new public hash list\n\\ No newline at end of file\n')
            spec={'path':str(patch),'sha256':native.sha(patch),'before_sha256':native.sha(current),'after_sha256':hashlib.sha256(b'new public hash list').hexdigest()}
            owned=native.InterfacePatch(root,spec,root/'file-journal',ignored_signals)
            def apply_fixture(argv,**kwargs):
                if '--check' not in argv:current.write_bytes(b'new public hash list')
            with mock.patch.object(native.sp,'run',side_effect=apply_fixture),mock.patch.object(native.sp,'check_output',return_value=b'1\t1\tcurrent.txt\0'):owned.apply()
            owned.restore();self.assertEqual(current.read_bytes(),b'old public hash list')
            with mock.patch.object(native.sp,'run',side_effect=apply_fixture),mock.patch.object(native.sp,'check_output',return_value=b'1\t1\tcurrent.txt\0'):owned.apply()
            current.write_bytes(b'other agent changed selected source')
            with self.assertRaisesRegex(RuntimeError,'identity changed'):owned.restore()
            # Two real temporary source patches prove declared numstat scope,
            # application and reverse restoration without touching shared files.
            import subprocess
            specs=[]
            for project_name in ('external/libchrome','frameworks/fixture'):
                project=root/project_name;project.mkdir(parents=True)
                subprocess.run(['git','init','-q',str(project)],check=True)
                target=project/'Android.bp';target.write_bytes(b'package {}\n')
                patchfile=root/(project_name.replace('/','-')+'.patch')
                patchfile.write_bytes(b'--- a/Android.bp\n+++ b/Android.bp\n@@ -1 +1 @@\n-package {}\n+package { visibility: ["//visibility:public"] }\n')
                specs.append({'relative':project_name+'/Android.bp','project':project_name,'path':str(patchfile),
                              'sha256':native.sha(patchfile),'before_sha256':native.sha(target),
                              'after_sha256':hashlib.sha256(b'package { visibility: ["//visibility:public"] }\n').hexdigest()})
            plan={'root':str(root),'out':str(root/'private-out'),'source_file_patches':specs,
                  'controls':{item['path']:item['sha256'] for item in specs}}
            declared=native.source_patch_hashes(plan)
            self.assertEqual(set(declared),{item['relative'] for item in specs})
            patches=[native.InterfacePatch(root,item,root/('source-patch-'+str(index)+'.json'),ignored_signals) for index,item in enumerate(specs)]
            for item in patches:item.apply()
            self.assertTrue(all(native.sha(root/item['relative'])==item['after_sha256'] for item in specs))
            native.restore_sources(True,patches,SimpleNamespace(restore=lambda:None),lambda:None,SimpleNamespace(restore=lambda:None))
            self.assertTrue(all(native.sha(root/item['relative'])==item['before_sha256'] for item in specs))
            second=root/'hidden.patch';second.write_bytes(Path(specs[0]['path']).read_bytes()+b'--- a/Other.bp\n+++ b/Other.bp\n@@ -1 +1 @@\n-old\n+hidden\n')
            bad=dict(specs[0],path=str(second),sha256=native.sha(second))
            with self.assertRaisesRegex(ValueError,'exactly one'):
                native.InterfacePatch(root,bad,root/'bad-journal',ignored_signals).apply()
            self.assertEqual(native.sha(root/specs[0]['relative']),specs[0]['before_sha256'])
            wrong=dict(specs[0],relative='external/libchrome/Wrong.bp')
            with self.assertRaisesRegex(ValueError,'numstat differs'):
                native.InterfacePatch(root,wrong,root/'wrong-journal',ignored_signals).audit()
            with self.assertRaisesRegex(ValueError,'outside selected project'):
                native.InterfacePatch(root,dict(specs[0],relative='frameworks/fixture/Android.bp'),root/'escape-journal',ignored_signals)


    def test_owned_terminal_precedes_overlay_device_and_sourceguard_restore(self):
        calls=[]
        overlay=SimpleNamespace(restore=lambda:calls.append('overlay'))
        swap=SimpleNamespace(restore=lambda:calls.append('device'))
        guard=SimpleNamespace(restore=lambda:calls.append('guard'))
        common=lambda:calls.append('common')
        with self.assertRaisesRegex(RuntimeError,'terminal'):
            native.restore_sources(False,[overlay],swap,common,guard)
        self.assertEqual(calls,[])
        native.restore_sources(True,[overlay],swap,common,guard)
        self.assertEqual(calls,['overlay','device','common','guard'])
        calls=[]
        overlay.restore=lambda:(_ for _ in ()).throw(RuntimeError('identity uncertain'))
        with self.assertRaisesRegex(RuntimeError,'uncertain'):
            native.restore_sources(True,[overlay],swap,common,guard)
        self.assertEqual(calls,[])
        # Combined stage always runs the frozen B2 subrecipe before B3 and hashes
        # both trees plus both product appends, without requiring a future plan.
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);snapshot=root/'snapshot';snapshot.mkdir();(snapshot/'product.mk').write_bytes(b'base')
            order=[]
            def b2_stage(plan,destination):
                order.append('b2');group=destination/'rc1m-batch2';group.mkdir();(group/'old.cpp').write_bytes(b'public old source');
                (destination/'product.mk').write_bytes((destination/'product.mk').read_bytes()+b' B2')
            def c2_stage(archive,platform,destination):
                order.append('codec');destination.mkdir();(destination/'new.cpp').write_bytes(b'public new source')
            def health_stage(destination,platform):
                order.append('health');destination.mkdir();(destination/'health.cpp').write_bytes(b'public health source')
            fixture={'batch2_runner':'unused','batch2_runner_sha256':'a'*64,'stage_inputs':{'codec2':{'archive':'archive','platform_root':'platform'},'health':{}},'product_file':'product.mk','device_append':' B3','device_relative':'device/public','interface_patch':{'after_sha256':'b'*64}}
            codec=SimpleNamespace(stage=c2_stage);health=SimpleNamespace(stage=health_stage)
            payload=(codec,{}, {'hardware-interfaces/configstore/API.h':b'public interface','Android.bp':b'public recipe'},health)
            with mock.patch.object(native,'pinned_module',return_value=SimpleNamespace(stage_sources=b2_stage)),mock.patch.object(native,'load_batch2_recipe',return_value={}),mock.patch.object(native,'source_payloads',return_value=payload),mock.patch.object(native,'helper',return_value=SimpleNamespace(audit=lambda *args:order.append('audit'))):
                staged=native.stage_sources(fixture,snapshot,root/'overlay',verify_expected=False)
            self.assertEqual(order,['b2','codec','health','audit'])
            self.assertEqual((snapshot/'product.mk').read_bytes(),b'base B2 B3')
            self.assertIn('device/public/rc1m-batch2/old.cpp',staged)
            self.assertIn('device/public/rc1m-batch3/codec2-source/new.cpp',staged)
            self.assertIn('hardware/interfaces/configstore/API.h',staged)
            self.assertEqual(staged['hardware/interfaces/current.txt'],'b'*64)

    def test_embedded_native_notice_and_source_loader_preserve_full_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);notice=root/'NOTICE.html.gz';data=gzip.compress(b'<html>Full native source notices</html>');notice.write_bytes(data)
            apex=root/'storage.apex'
            with zipfile.ZipFile(apex,'w') as output:output.writestr('assets/NOTICE.html.gz',data)
            result=native.storage_notice(apex,notice)
            self.assertEqual(result['status'],'EMBEDDED_NATIVE_NOTICE_PASS')
            notice.write_bytes(gzip.compress(b'<html>different source</html>'))
            with self.assertRaisesRegex(ValueError,'differs'):native.storage_notice(apex,notice)
            (root/'staged').mkdir();(root/'staged/LICENSE').write_bytes(b'Full staged license')
            base=SimpleNamespace(source_license_loader=lambda *a:lambda n:(_ for _ in ()).throw(FileNotFoundError(n)))
            prior={'old/LICENSE':{'data':b'Full prior public license','provenance':{'kind':'completed-previous-source'}}}
            read=native.source_license_loader({'root':str(root),'stage_digest':'a'*64},{'staged/LICENSE':native.sha(root/'staged/LICENSE')},base,prior)
            self.assertEqual(read('old/LICENSE')['data'],b'Full prior public license')
            self.assertEqual(read('staged/LICENSE')['data'],b'Full staged license')
            (root/'staged/LICENSE').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'changed'):read('staged/LICENSE')
            meta=root/'tinyalsa.meta_lic';meta.write_bytes(b'public B1 retained metadata')
            receipt=root/'b1.json';native.save(receipt,{'kind':'los-native-batch1','status':'PASS','restored_shared_sources':True,
                'files':{'out/public/tinyalsa/meta_lic':{'path':str(meta),'sha256':native.sha(meta)}},
                'outputs':{'vendor/lib64/a9-audio/libtinyalsav2.so':{'producer_metadata':str(meta),'producer_metadata_sha256':native.sha(meta)}}})
            roots,texts=native.prior_forest({'predecessor':{'receipt':str(receipt)}})
            self.assertEqual(roots[0]['original'],'out/public/tinyalsa/meta_lic');self.assertEqual(texts,{})
            native.save(receipt,{'kind':'los-native-batch2','status':'FAIL','restored_shared_sources':True})
            with self.assertRaisesRegex(ValueError,'completed typed B1'):native.prior_forest({'predecessor':{'receipt':str(receipt)}})

    def test_layout_orchestration_compiles_only_and_binds_actual_headers_objects(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);stage=root/'stage';stage.mkdir();out=root/'out';out.mkdir()
            public=root/'layout-public';public.mkdir();old=public/'public-old';old.mkdir();new=out/'generated';new.mkdir()
            (old/'Example.h').write_bytes(b'old public header');(new/'Example.h').write_bytes(b'new generated header')
            compiler=root/'fixture-compiler';compiler.write_bytes(b'never executed')
            sysroot=public/'sysroot';sysroot.mkdir();(sysroot/'stddef.h').write_bytes(b'qualified system header')
            manifest=root/'sysroot.json';native.save(manifest,{'files':{'stddef.h':native.sha(sysroot/'stddef.h')}})
            native.save(stage/'layout-contract.json',{'types':[{'name':'Example','include':'Example.h'}]})
            (stage/'layout-probe.cpp').write_bytes(b'compile-only probe')
            (stage/'layout_checker.py').write_bytes(b'fixture module not imported')
            native.save(stage/'selection.json',{'records':{'actual':'generation'}})
            controls={str(old/'Example.h'):native.sha(old/'Example.h'),str(manifest):native.sha(manifest)}
            layout={}
            for key,name in [('checker','layout_checker.py'),('contract','layout-contract.json'),('probe','layout-probe.cpp')]:
                controls[str(stage/name)]=native.sha(stage/name);layout[key]={'path':str(stage/name),'sha256':native.sha(stage/name)}
            layout.update(compiler={'path':str(compiler),'sha256':native.sha(compiler)},sysroot={'root':str(sysroot),'manifest':str(manifest),'sha256':native.sha(manifest)},
                common_flags=['--sysroot='+str(sysroot),'-target','aarch64-linux-android','-std=c++17'],
                reference_include_dirs=[str(old)],candidate_include_dirs=[str(new)],
                reference_headers={'Example':{'path':str(old/'Example.h'),'sha256':native.sha(old/'Example.h'),'revision':'b'*40}},
                candidate_headers={'Example':{'path':str(new/'Example.h')}})
            plan={'root':str(root),'out_dir':'out','controls':controls,'tools':{str(compiler):native.sha(compiler)},'abi':{'layout_plan':layout},'source_plan_sha256':'c'*64,'stage_digest':'d'*64,'container_image':'e'*64}
            mount_manifest=root/'public-layout-manifest.json';native.save(mount_manifest,{'files':native.directory_files(public)})
            controls[str(mount_manifest)]=native.sha(mount_manifest)
            plan['abi']['layout_source']={'root':str(public),'manifest':str(mount_manifest),'sha256':native.sha(mount_manifest)}
            self.assertEqual(native.verify_layout_source(plan)['files'],2)
            (public/'unexpected').write_bytes(b'extra')
            with self.assertRaisesRegex(ValueError,'exact manifest'):native.verify_layout_source(plan)
            (public/'unexpected').unlink()
            commands=[]
            def compile_fixture(argv,**kwargs):
                self.assertIn('-c',argv);self.assertNotIn('-shared',argv);commands.append(argv)
                Path(argv[argv.index('-o')+1]).write_bytes(('fixture object '+str(len(commands))).encode())
            def headers(contract,reference,candidate):
                self.assertEqual(reference['Example']['data'],b'old public header')
                self.assertEqual(candidate['Example']['data'],b'new generated header')
                self.assertEqual(len(candidate['Example']['provenance']['native_build_receipt_sha256']),64)
                return {'status':'FROZEN_HEADER_FIELDS_PASS','headers':[]}
            def compare(contract,proof,oldobj,newobj,oldreceipt,newreceipt):
                self.assertEqual(oldreceipt['toolchain_sha256'],newreceipt['toolchain_sha256'])
                self.assertEqual(oldreceipt['abi_flags_sha256'],newreceipt['abi_flags_sha256'])
                self.assertEqual(oldreceipt['object_sha256'],hashlib.sha256(oldobj).hexdigest())
                self.assertEqual(newreceipt['object_sha256'],hashlib.sha256(newobj).hexdigest())
                return {'status':'SOURCE_COMPILED_LAYOUT_AND_ENUM_DATA_PASS'}
            checker=SimpleNamespace(probe_source=lambda c:b'compile-only probe',check_headers=headers,header_set_sha256=lambda p,s:'f'*64,compare=compare)
            with mock.patch.object(native,'pinned_module',return_value=checker),mock.patch.object(native.sp,'run',side_effect=compile_fixture):
                result=native.compile_layout(plan,stage)
            self.assertEqual(len(commands),2)
            self.assertEqual(result['status'],'SOURCE_COMPILED_LAYOUT_AND_ENUM_DATA_PASS')
            self.assertTrue((stage/'layout/reference-compile.json').is_file())
            self.assertTrue((stage/'layout/candidate-compile.json').is_file())


if __name__=='__main__':
    unittest.main()

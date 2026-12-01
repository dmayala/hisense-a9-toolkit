# SPDX-License-Identifier: Apache-2.0
import copy
import json
from pathlib import Path
import tempfile
import unittest
import contextlib
import io
import os
import shutil
import subprocess as sp
import sys
from unittest.mock import patch
import xml.etree.ElementTree as ET

import artifacts as a
import release_inputs as r
import coordinator_release as controller
import package


class ReleaseInputs(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
    def file(self,name,data):
        p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
        return {'path':str(p),'sha256':a.sha(p),'bytes':len(data)}
    def record(self,name,data):return self.file(name,json.dumps(data).encode())
    def build_fixture(self):
        m=ET.Element('manifest')
        pins={**r.COUPLED,**{'fixture/'+str(i):'a'*40 for i in range(1238)}}
        for name,rev in pins.items():ET.SubElement(m,'project',path=name,revision=rev)
        source=self.file('source.xml',ET.tostring(m))
        platforms=self.record('platforms.json',[{'path':n,'revision':v,'restored':True} for n,v in r.COUPLED.items()])
        rows={n:self.file(n,n.encode()) for n in ('system','target_files','otatools','sepolicy_analyze')}
        build={'inputs':{'toolkit':'db564561a3788229081f12c583f747795e413e75',
            'device':'4f65b45006475917ad31ed45c45b934001a45e7f',
            'variant':'user','gapps':False,'signing_identity_changed':False,'out_dir':'out-rc1-user',
            'executor':'ninja-strict-nfs-canary-v1','prebuild_target':'A9Parts','source_manifest_sha256':source['sha256']},
            'artifacts':rows,'system':rows['system']['path'],'system_sha256':rows['system']['sha256']}
        plan={'system_build':self.record('build.json',build),'source_manifest':source,
              'platform_sources':platforms,'artifacts':rows,'kernel':{'release':'RC1-G-r8','status':'PENDING'}}
        return plan,build
    def test_r5_receipt_manifest_artifacts_and_security_binding(self):
        plan,build=self.build_fixture()
        self.assertEqual(r.build_inputs(plan),build)
        changed=copy.deepcopy(build);changed['inputs']['gapps']=True
        bad=copy.deepcopy(plan);bad['system_build']=self.record('bad.json',changed)
        with self.assertRaisesRegex(ValueError,'vanilla user'):r.build_inputs(bad)
        Path(plan['artifacts']['target_files']['path']).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'artifact differs'):r.build_inputs(plan)
    def test_missing_or_changed_coupled_manifest_fails(self):
        plan,build=self.build_fixture()
        p=Path(plan['source_manifest']['path']);p.write_text(p.read_text().replace(r.COUPLED['frameworks/base'],'f'*40))
        with self.assertRaisesRegex(ValueError,'manifest differs'):r.build_inputs(plan)
        plan['source_manifest']['sha256']=a.sha(p)
        build['inputs']['source_manifest_sha256']=a.sha(p)
        plan['system_build']=self.record('build2.json',build)
        with self.assertRaisesRegex(ValueError,'coupled source'):r.build_inputs(plan)
    def test_pending_kernel_cannot_read_r7_or_proceed(self):
        with patch.object(r,'record',side_effect=AssertionError('must not read historical receipts')):
            with self.assertRaisesRegex(ValueError,'no r7 fallback'):
                r.kernel_inputs({'kernel':{'release':'RC1-G-r8','status':'PENDING'}})
    def test_every_controller_phase_stops_before_native_tools_with_pending_kernel(self):
        pins=self.root/'pins.json'
        pins.write_text(json.dumps({n:{'path':str(self.root/n),'commit':'a'*40}
                                   for n in ('toolkit','device')}))
        (self.root/'r5-release-inputs.json').write_text(json.dumps({'kernel':{'release':'RC1-G-r8','status':'PENDING'}}))
        (self.root/'SCRIPT-SHA256SUMS').write_text(a.sha(self.root/'r5-release-inputs.json')+'  r5-release-inputs.json\n')
        def git(root,*args):return 'a'*40 if args[0]=='rev-parse' else ''
        with patch.object(controller,'HERE',self.root),patch.object(controller,'git',side_effect=git), \
             patch.object(controller,'tools',side_effect=AssertionError('native extraction started')) as native:
            for phase in ('assemble','prepare','check','public','ota','all'):
                with self.subTest(phase=phase),patch('sys.argv',['controller',phase,'--pins',str(pins),
                        '--out',str(self.root/'must-not-exist')]),contextlib.redirect_stderr(io.StringIO()) as error:
                    with self.assertRaises(SystemExit) as caught:controller.main()
                    self.assertEqual(caught.exception.code,2)
                    self.assertIn('no r7 fallback',error.getvalue())
            native.assert_not_called()
            self.assertFalse((self.root/'must-not-exist').exists())
    def kernel_fixture(self):
        files={n:(n+' payload').encode() for n in ('Image','Image.gz','a9-rc1g.dtb','recovery_dtbo.img','kernel.config','Module.symvers')}
        files.update({'modules/m'+str(i)+'.ko':str(i).encode() for i in range(103)})
        runs=[]
        for i in range(2):
            attempt=self.root/('run'+str(i));inv={}
            for n,data in files.items():
                p=attempt/'package'/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);inv[n]=a.sha(p)
            runs.append({'attempt':str(attempt),'artifacts':inv,'tuple_compatible':True,'release_policy_pass':True,
                'functional_parity_pass':True,'video_power_policy_pass':True,'gnu_build_id':'id','Image_build_id_notes':['note']})
        build={n:True for n in ('reproducible','tuple_compatible','release_policy_pass','gnu_build_id_equal','functional_parity_pass','video_power_policy_pass')}
        build.update(module_count=103,differences={},runs=runs)
        boot=self.file('swap/boot-rc1g.img',b'boot');vendor=self.file('swap/vendor-rc1g.img',b'vendor')
        swap={'module_count':103,'free_blocks_zeroed':True,'compiled_trial_deadline_default_seconds':0,
            'kernel_Image_gz_sha256':inv['Image.gz'],'recovery_dtbo_sha256':inv['recovery_dtbo.img'],
            'boot_sha256':boot['sha256'],'vendor_sha256':vendor['sha256']}
        slot={'status':'READY','release':'RC1-G-r8','build_result':self.record('g.json',build),
              'swap_result':self.record('swap/result.json',swap),'boot':boot,'vendor':vendor}
        blobs=[files['Image.gz'],b'ramdisk',b'',files['recovery_dtbo.img'],files['a9-rc1g.dtb']]
        return {'kernel':slot},build,blobs
    def test_two_pass_swap_pairing_dtb_and_module_tamper_controls(self):
        plan,build,blobs=self.kernel_fixture()
        with patch.object(r.plain_boot,'unpack',return_value=(4096,blobs)),patch.object(a,'DTBO',build['runs'][0]['artifacts']['recovery_dtbo.img']):
            _,_,modules=r.kernel_inputs(plan);self.assertEqual(len(modules),103)
            blobs[4]=b'wrong DT'
            with self.assertRaisesRegex(ValueError,'component differs'):r.kernel_inputs(plan)
            blobs[4]=b'a9-rc1g.dtb payload'
            p=Path(build['runs'][1]['attempt'])/'package/modules/m3.ko';p.write_bytes(b'changed module')
            with self.assertRaisesRegex(ValueError,'artifact differs'):r.kernel_inputs(plan)
    def test_kernel_partial_or_nonreproducible_receipt_fails(self):
        _,build,_=self.kernel_fixture()
        for key in ('reproducible','functional_parity_pass','video_power_policy_pass'):
            bad=copy.deepcopy(build);bad[key]=False
            with self.assertRaisesRegex(ValueError,'gates incomplete'):r.check_build(bad)
        bad=copy.deepcopy(build);bad['runs']=bad['runs'][:1]
        with self.assertRaisesRegex(ValueError,'two-run'):r.check_build(bad)
    def test_container_ota_import_binding_survives_without_host_environment(self):
        stage=self.root/'recipe';stage.mkdir()
        for name in ('package.py','artifacts.py'):
            shutil.copyfile(Path(package.__file__).with_name(name),stage/name)
        env=dict(os.environ);env.pop('A9_RELEASE_TOOLKIT',None)
        broken=sp.run([sys.executable,'-B',str(stage/'package.py'),'--help'],env=env,capture_output=True,text=True)
        self.assertNotEqual(broken.returncode,0)
        self.assertIn('require integration-inputs.json',broken.stderr)
        package.stage_ota_recipe(stage)
        fixed=sp.run([sys.executable,'-B',str(stage/'package.py'),'--help'],env=env,capture_output=True,text=True)
        self.assertEqual(fixed.returncode,0,fixed.stderr)

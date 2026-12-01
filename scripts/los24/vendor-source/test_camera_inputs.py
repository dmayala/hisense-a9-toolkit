# SPDX-License-Identifier: Apache-2.0
import hashlib,json,tempfile,unittest
from pathlib import Path
import inventory,camera_inputs as camera,camera_native

class Camera(unittest.TestCase):
    def test_transport_uses_platform_binder_and_unchanged_platform_defaults(self):
        source=Path(__file__).parent/'camera-source'
        cpp=(source/'service.cpp').read_text();bp=(source/'Android.bp').read_text()
        pins=json.loads((source/'source-pins.json').read_text())
        self.assertEqual(hashlib.sha256(cpp.encode()).hexdigest(),pins['patched_sha256'])
        self.assertIn('initWithDriver("/dev/binder")',cpp)
        self.assertNotIn('initWithDriver("/dev/vndbinder")',cpp)
        self.assertIn('defaultPassthroughServiceImplementation<ICameraProvider>',cpp)
        self.assertIn('defaults: ["camera_service_defaults"]',bp)
        self.assertIn('installable: false',bp)
        p={'root':'/source','out_dir':'out','lunch':'product-user','jobs':8,'metadata':'out/meta','payload':'out/provider'}
        script=camera_native.build_script(p,Path('/output'))
        self.assertIn('m -j8 '+' '.join(camera_native.targets(p)),script)
        self.assertNotIn('a9_rc1m_wifi_table_smoke',script)
    def test_missing_restoration_and_old_transport_metadata_cannot_supply_new_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);payloads=root/'native-outputs';payloads.mkdir()
            def write(path,value):path.write_text(json.dumps(value));return {'path':str(path),'sha256':inventory.sha(path)}
            los={'status':'PASS','inputs':{'source_manifest_sha256':'manifest'}};baseline=write(root/'baseline.json',los)
            control=root/'source';control.write_text('public source')
            plan={'schema':1,'kind':'los-native-camera-plan','controls':{str(control):inventory.sha(control)},'source_commit':'source','container_image':'image','baseline_completion':baseline['path']}
            pp=write(root/'plan.json',plan);receipt=root/'native-build.json'
            profile={'camera_native':{'plan':pp,'receipt':str(receipt)}}
            catalog={'files':{camera.TARGET:{'module':camera.MODULE,'bucket':'LOS','producer_kinds':['los']}}}
            self.assertEqual(camera.resolve(profile,los,catalog)[0],{})
            files={}
            for name,path in [('payload',payloads/'android.hardware.camera.provider@2.4-service.a9'),('metadata',payloads/'meta_lic'),('notice',root/'NOTICE.xml.gz')]:
                path.write_text('module_name: '+json.dumps(camera.MODULE)+'\n' if name=='metadata' else name)
                files[name]={'path':str(path),'sha256':inventory.sha(path)}
            proof={'schema':1,'kind':'los-native-camera','status':'PASS','restored_shared_sources':True,'materialized':False,'plan_sha256':pp['sha256'],'controls':plan['controls'],'source_commit':'source','container_image':'image','module':camera.MODULE,'shipped_target':camera.TARGET,'source_manifest_sha256':'manifest','baseline_completion_sha256':baseline['sha256'],'files':files}
            write(receipt,proof);rows,_=camera.resolve(profile,los,catalog);self.assertEqual(set(rows),{camera.TARGET})
            proof['restored_shared_sources']=False;write(receipt,proof)
            with self.assertRaisesRegex(ValueError,'restored'):camera.resolve(profile,los,catalog)
            proof['restored_shared_sources']=True;(payloads/'meta_lic').write_text('module_name: "android.hardware.camera.provider@2.4-service_64"\n');proof['files']['metadata']['sha256']=inventory.sha(payloads/'meta_lic');write(receipt,proof)
            with self.assertRaisesRegex(ValueError,'metadata module'):camera.resolve(profile,los,catalog)
if __name__=='__main__':unittest.main()

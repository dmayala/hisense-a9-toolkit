# SPDX-License-Identifier: Apache-2.0
import hashlib,json,tempfile,unittest
from pathlib import Path
import inventory,gralloc_inputs as gralloc,gralloc_native

class Gralloc(unittest.TestCase):
    def test_published_core_pins_and_exact_hardware_case(self):
        root=Path(__file__).parent/'gralloc-source';pins=json.loads((root/'source-pins.json').read_text())
        for name,row in pins['files'].items():self.assertEqual(inventory.sha(root/name),row['sha256'])
        for name,digest in pins['patches'].items():self.assertEqual(inventory.sha(root/'patches'/name),digest)
        src=(root/'dumb_driver.c').read_text();test=(root/'layout-probe.cpp').read_text()
        self.assertIn('.init = vkms_camera_init',src)
        self.assertIn('BO_USE_CAMERA_WRITE',src)
        self.assertIn('.bo_export = drv_prime_bo_export',src)
        self.assertIn('0x20930ull',test)
        self.assertIn('cros_gralloc_convert_format(1)',test)
        contexts=(root.parent/'integration/etc/selinux/vendor_service_contexts').read_text()
        self.assertEqual(contexts.count('mapper/minigbm'),1)
        self.assertIn('mapper/minigbm u:object_r:hal_graphics_mapper_service:s0',contexts)
        self.assertEqual(sum(line.startswith('vendor.lineage.') for line in contexts.splitlines()),19)
        p={'root':'/source','out_dir':'out','lunch':'product-user','jobs':8,'metadata':'out/meta','payload':'out/core','probe':'out/probe'}
        script=gralloc_native.build_script(p,Path('/output'))
        self.assertIn('m -j8 '+' '.join(gralloc_native.targets(p)),script)
    def test_missing_restoration_and_old_core_metadata_cannot_supply_new_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);payloads=root/'native-outputs';payloads.mkdir()
            def write(path,value):path.write_text(json.dumps(value));return {'path':str(path),'sha256':inventory.sha(path)}
            los={'status':'PASS','inputs':{'source_manifest_sha256':'manifest'}};baseline=write(root/'baseline.json',los)
            control=root/'source';control.write_text('public source')
            plan={'schema':1,'kind':'los-native-gralloc-plan','controls':{str(control):inventory.sha(control)},'source_commit':'source','container_image':'image','baseline_completion':baseline['path']}
            pp=write(root/'plan.json',plan);receipt=root/'native-build.json'
            profile={'gralloc_native':{'plan':pp,'receipt':str(receipt)}}
            catalog={'files':{gralloc.TARGET:{'module':gralloc.MODULE,'bucket':'LOS','producer_kinds':['los']}}}
            self.assertEqual(gralloc.resolve(profile,los,catalog)[0],{})
            files={}
            for name,path in [('payload',payloads/'libminigbm_gralloc.so'),('metadata',payloads/'meta_lic'),('probe',payloads/'probe'),('notice',root/'NOTICE.xml.gz')]:
                path.write_text('module_name: '+json.dumps(gralloc.MODULE)+'\n' if name=='metadata' else name)
                files[name]={'path':str(path),'sha256':inventory.sha(path)}
            proof={'schema':1,'kind':'los-native-gralloc','status':'PASS','restored_shared_sources':True,'materialized':False,'plan_sha256':pp['sha256'],'controls':plan['controls'],'source_commit':'source','container_image':'image','module':gralloc.MODULE,'shipped_target':gralloc.TARGET,'source_manifest_sha256':'manifest','baseline_completion_sha256':baseline['sha256'],'files':files}
            write(receipt,proof);rows,_=gralloc.resolve(profile,los,catalog);self.assertEqual(set(rows),{gralloc.TARGET})
            proof['restored_shared_sources']=False;write(receipt,proof)
            with self.assertRaisesRegex(ValueError,'restored'):gralloc.resolve(profile,los,catalog)
            proof['restored_shared_sources']=True;(payloads/'meta_lic').write_text('module_name: "libminigbm_gralloc"\n');proof['files']['metadata']['sha256']=inventory.sha(payloads/'meta_lic');write(receipt,proof)
            with self.assertRaisesRegex(ValueError,'metadata module'):gralloc.resolve(profile,los,catalog)
if __name__=='__main__':unittest.main()

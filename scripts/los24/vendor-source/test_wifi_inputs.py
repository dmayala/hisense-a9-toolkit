# SPDX-License-Identifier: Apache-2.0
import hashlib,json
from pathlib import Path
import tempfile,unittest
import inventory,wifi_inputs as wifi,wifi_native
class Wifi(unittest.TestCase):
    def test_own_source_module_has_generic_backend_and_never_installs_global_duplicate(self):
        root=Path(__file__).parent/'wifi-source';bp=(root/'Android.bp').read_text()
        self.assertIn('name: "a9_rc1m_wifi_hal"',bp);self.assertEqual(bp.count('installable: false'),2)
        self.assertIn('stem: "libwifi-hal"',bp);self.assertIn('"wifi_hal.cpp"',bp)
        self.assertNotIn('wifi_hal_fallback',bp);self.assertNotIn('generated_kernel_headers',bp)
        pins=json.loads((root/'source-pins.json').read_text())['files']
        self.assertIn('include/hardware_legacy/wifi.h',pins)
        for name,row in pins.items():self.assertEqual(inventory.sha(root/name),row['sha256'])
        p={'root':'/source','out_dir':'out','lunch':'product-user','jobs':8,'metadata':'out/meta','payload':'out/libwifi-hal.so'}
        script=wifi_native.build_script(p,Path('/output'))
        self.assertIn('m nothing',script);self.assertIn('-k 0',script);self.assertIn('m -j8 '+' '.join(wifi_native.build_targets(p)),script)
        self.assertNotIn('m -j8 '+wifi_native.MODULE,script)
        self.assertEqual(wifi_native.build_targets(p)[1],wifi_native.probe_path(p))
        self.assertNotIn('systemimage',script);self.assertNotIn('BOARD_WLAN_DEVICE',script)
    def test_missing_restoration_and_old_fallback_metadata_cannot_supply_new_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);payloads=root/'native-outputs';payloads.mkdir()
            def write(path,value):path.write_text(json.dumps(value));return {'path':str(path),'sha256':inventory.sha(path)}
            los={'status':'PASS','inputs':{'source_manifest_sha256':'manifest'}};baseline=write(root/'baseline.json',los)
            control=root/'source';control.write_text('public source')
            plan={'schema':1,'kind':'los-native-wifi-plan','controls':{str(control):inventory.sha(control)},'source_commit':'source','container_image':'image','baseline_completion':baseline['path']}
            pp=write(root/'plan.json',plan);receipt=root/'native-build.json'
            profile={'wifi_native':{'plan':pp,'receipt':str(receipt)}}
            catalog={'files':{wifi.TARGET:{'module':wifi.MODULE,'bucket':'LOS','producer_kinds':['los']}}}
            self.assertEqual(wifi.resolve(profile,los,catalog)[0],{})
            files={}
            for name,path in [('payload',payloads/'libwifi-hal.so'),('metadata',payloads/'meta_lic'),('probe',payloads/'probe'),('notice',root/'NOTICE.xml.gz')]:
                path.write_text('module_name: '+json.dumps(wifi.MODULE)+'\n' if name=='metadata' else name)
                files[name]={'path':str(path),'sha256':inventory.sha(path)}
            proof={'schema':1,'kind':'los-native-wifi','status':'PASS','restored_shared_sources':True,'materialized':False,'plan_sha256':pp['sha256'],'controls':plan['controls'],'source_commit':'source','container_image':'image','module':wifi.MODULE,'shipped_target':wifi.TARGET,'source_manifest_sha256':'manifest','baseline_completion_sha256':baseline['sha256'],'files':files}
            write(receipt,proof);rows,_=wifi.resolve(profile,los,catalog);self.assertEqual(set(rows),{wifi.TARGET})
            proof['restored_shared_sources']=False;write(receipt,proof)
            with self.assertRaisesRegex(ValueError,'restored'):wifi.resolve(profile,los,catalog)
            proof['restored_shared_sources']=True;(payloads/'meta_lic').write_text('module_name: "libwifi-hal"\n');proof['files']['metadata']['sha256']=inventory.sha(payloads/'meta_lic');write(receipt,proof)
            with self.assertRaisesRegex(ValueError,'metadata module'):wifi.resolve(profile,los,catalog)
if __name__=='__main__':unittest.main()

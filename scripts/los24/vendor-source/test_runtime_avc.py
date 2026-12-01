# SPDX-License-Identifier: Apache-2.0
"""Focused source/ownership regressions; no compiler, image or device work."""
from pathlib import Path
import subprocess,tempfile,unittest
import assemble,repo_bundle
H=Path(__file__).resolve().parent
R=H.parents[2]
class RuntimeAvc(unittest.TestCase):
    def test_all_rows_have_a_disposition_and_unknown_paths_stay_held(self):
        data=assemble.load(H/'BOOT8-R4-AVC-TRIAGE.json')
        self.assertEqual([r['id'] for r in data['rows']],list(range(1,72)))
        self.assertEqual(data['complete_rows'],70)
        self.assertEqual({r['id'] for r in data['rows'] if r['status']=='held-for-resolved-path'},{2,3,6,10,11})
        self.assertEqual(data['rows'][70]['status'],'insufficient-evidence')
        self.assertFalse(data['build_run'])
    def test_property_ownership_and_actual_repo_intake(self):
        catalog=assemble.load(H/'producer-catalog.json');self.assertEqual(len(repo_bundle.source_records()),133)
        data=assemble.generated({'producer':catalog['files']['vendor/build.prop']['generated']})
        for name in ('ro.debuggable','ro.secure','ro.adb.secure','ro.force.debuggable','rild.libpath','persist.bluetooth.system_audio_hal.enabled'):
            self.assertNotIn((name+'=').encode(),data)
        self.assertIn(b'ro.vendor.build.type=user\n',data)
        self.assertNotIn(b'persist.sys.usb.config=',data)
    def test_mesa_labels_and_policy_are_bounded(self):
        pc=(H/'integration/etc/selinux/vendor_property_contexts').read_text()
        for name,typ in [('debug.mesa.','a9ml_mesa_system_option_prop'),('mesa.','a9ml_mesa_system_option_prop'),('vendor.mesa.','a9ml_mesa_vendor_option_prop')]:
            self.assertIn(name+' u:object_r:'+typ+':s0 prefix string',pc)
        self.assertIn('vendor.mesa.gallium.hud.toggle.signal u:object_r:a9ml_mesa_hud_prop:s0 exact string',pc)
        delta=(R/'scripts/mainline/android/sepolicy/boot8-r4-runtime.cil').read_text()
        self.assertTrue((H/'integration/etc/selinux/vendor_sepolicy.cil').read_text().endswith(delta))
        allows=[s for s in delta.splitlines() if s.startswith('(allow ')]
        self.assertFalse(any('default_prop' in s or 'sysfs_202504 ' in s or 'sys_ptrace' in s or 'noatsecure' in s for s in allows))
        self.assertFalse(any('property_service' in s for s in allows))
        self.assertEqual(sum(s.startswith('(dontaudit init_202504 ') for s in delta.splitlines()),4)
    def test_camera_diagnostics_preserve_nodes_without_ls_terminal_probe(self):
        source=(H/'integration/bin/a9-camera-load').read_text();self.assertNotIn('ls -l',source)
        block=source[source.index('# Shell-only node diagnostics:'):]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'media0').touch();(root/'video1').touch()
            result=subprocess.run(['sh','-c',block.replace('/dev/',str(root)+'/')],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(set(result.stdout.splitlines()),{'A9_CAMERA_NODE '+str(root/'media0'),'A9_CAMERA_NODE '+str(root/'video1')})
    def test_init_sources_keep_platform_roots_and_existing_hardware_gates(self):
        init=H/'integration/etc/init';fp=(init/'init.a9-fingerprint.rc').read_text()
        self.assertNotIn('mkdir /data/vendor_de/0 ',fp);self.assertNotIn('mkdir /data/vendor_de/fsfp_dump ',fp)
        self.assertIn('mkdir /data/vendor_de/0/fpdata ',fp)
        eink=(init/'init.a9ml-eink.rc').read_text();self.assertEqual(eink.count('readproc'),1)
        self.assertIn('group root system graphics readproc',eink.split('service a9ml_eink_open')[0])
        self.assertNotIn('prefer_hw_codecs',(init/'init.a9ml-video.rc').read_text())
        self.assertNotIn('setprop persist.bluetooth.system_audio_hal.enabled',(init/'init.a9-audio-output.rc').read_text())
        self.assertNotIn('vendor.a9ml.wifi.android.ap',(init/'init.a9ml-wifi-android.rc').read_text())
        self.assertIn('conv=nocreat,notrunc',(H/'integration/etc/a9-wifi/session/tools/coordinator-target.sh').read_text())
if __name__=='__main__':unittest.main()

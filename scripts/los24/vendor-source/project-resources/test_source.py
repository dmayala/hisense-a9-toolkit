#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Four source-only checks; no Java, D8, aapt, signing or native execution."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('resource_stage', HERE / 'stage.py')
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)
A = '{http://schemas.android.com/apk/res/android}'

class SourceChecks(unittest.TestCase):
    def test_exact_legacy_sources_and_staging(self):
        inputs = json.loads((HERE / 'source-inputs.json').read_text())
        for row in inputs['inputs']:
            if 'staged_path' in row:
                self.assertEqual(stage.digest(HERE / 'payload' / row['staged_path']), row['sha256'])
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'source'
            self.assertEqual(stage.stage(out)['files'], stage.check())
            with self.assertRaises(ValueError):
                stage.stage(out)

    def test_overlay_contract(self):
        for name, package, target, target_name, resource in [
            ('jack', 'com.hisense.a9.jack.overlay', 'android', None,
             'config_useDevInputEventForAudioJack'),
            ('wifi', 'com.hisense.a9.wifi.overlay', 'com.android.wifi.resources',
             'WifiCustomization', 'config_wifiSwPnoEnabled')]:
            root = ET.parse(HERE / 'payload' / name / 'AndroidManifest.xml').getroot()
            self.assertEqual(root.attrib['package'], package)
            overlay = root.find('overlay')
            self.assertEqual(overlay.attrib, {A+'targetPackage': target,
                             A+'isStatic': 'true', A+'priority': '100',
                             **({A+'targetName': target_name} if target_name else {})})
            self.assertEqual(root.find('application').attrib[A+'hasCode'], 'false')
            values = ET.parse(HERE / 'payload' / name / 'res/values/config.xml').getroot()
            self.assertEqual([(x.tag, x.attrib['name'], x.text) for x in values],
                             [('bool', resource, 'true')])

    def test_prefs_behavior_source_preserved(self):
        # Hash identity above is the proof of no Java behavior edit. These locate
        # the important contract; they do not claim execution of Java or DEX.
        source = (HERE / 'payload/aod/Preferences.java').read_text()
        for fragment in ['package a9.aod;', 'public final class Preferences',
                         'public static void main(String[] args) throws Exception',
                         'String mode = "overlay";', 'System.out.println(mode);',
                         'builder.setEntityResolver(', 'map.removeChild(node)',
                         'value.setAttribute("name", "aod_mode")',
                         'value.setTextContent("overlay")',
                         'new StreamResult(System.out)', 'aod_mode is not a string']:
            self.assertIn(fragment, source)

    def test_native_plan_and_licenses(self):
        bp = (HERE / 'payload/Android.bp').read_text()
        for fragment in ['compile_dex: true', 'installable: false',
                         'src: ":a9_batch2_prefs_code"', 'filename: "prefs.jar"',
                         'sub_dir: "a9-aod"', 'java_version: "1.8"',
                         'license_text: ["licenses/LICENSE-APACHE-2.0", "NOTICE"]']:
            self.assertIn(fragment, bp)
        self.assertEqual(bp.count('certificate: "testkey"'), 2)
        self.assertEqual(bp.count('vendor: true'), 3)
        plan = json.loads((HERE / 'native-plan.json').read_text())
        self.assertEqual(plan['targets'], ['a9_batch2_prefs', 'A9Jack', 'A9Wifi'])
        self.assertEqual(len(plan['outputs']), 3)
        authority = json.loads((HERE / 'license-authority.json').read_text())
        self.assertEqual({'/'+x['path'] for x in plan['outputs']},
                         {x['path'] for x in authority['rows']})
        for row in authority['rows']:
            self.assertEqual(row['bucket'], 'project-apache')
            self.assertEqual(row['spdx'], 'Apache-2.0')
        self.assertFalse(plan['native_executed'])

if __name__ == '__main__':
    unittest.main(verbosity=2)

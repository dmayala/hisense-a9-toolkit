# SPDX-License-Identifier: Apache-2.0
"""Five source-only parser/rule/pruning groups; no compiler/Soong invocation."""
from pathlib import Path
import tempfile
import unittest
import visibility_audit as audit


class VisibilityTests(unittest.TestCase):
    def test_literal_variables_concat_and_unknown_function_stays_expression(self):
        text='''base=["libbase"]
cc_defaults { name: "defaults", shared_libs: base + ["liblog"], cflags: select(foo("x"), {default: ["-DX"]}), }
cc_binary { name: "service", defaults: ["defaults"], target: { android: { static_libs: ["libstatic"], }, }, }
'''
        rows=audit.parse(text)
        self.assertEqual(rows[0]['properties']['shared_libs'],['libbase','liblog'])
        self.assertIn(('static_libs','libstatic','target.android.static_libs'),audit.dependencies(rows[1]['properties']))
        self.assertEqual(rows[0]['properties']['cflags'],{'expression':'select(...)'})

    def test_exact_and_subpackage_rules_never_treat_device_as_vendor(self):
        package='device/hisense/hlte556n/codec2'
        self.assertFalse(audit.allowed(['//vendor:__subpackages__'],'external/libchrome',package))
        self.assertTrue(audit.allowed(['//'+package+':__pkg__'],'external/libchrome',package))
        self.assertFalse(audit.allowed(['//'+package+':__pkg__'],'external/libchrome',package+'/child'))
        self.assertTrue(audit.allowed(['//'+package+':__subpackages__'],'external/libchrome',package+'/child'))

    def test_find_ignore_prunes_entire_evidence_subtree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'Android.bp').write_text('cc_binary {name:"real",}')
            evidence=root/'evidence';evidence.mkdir();(evidence/'.find-ignore').write_text('');(evidence/'Android.bp').write_text('cc_binary {name:"not-active",}')
            rows,pruned=audit.staged(root,'device/example')
            self.assertEqual([r['properties']['name'] for r in rows],['real']);self.assertEqual(pruned,['evidence'])

    def test_override_applies_exact_context_and_rejects_changed_source(self):
        source=b'visibility: [\n    "//external/original",\n]\n'
        patch=b'--- a/Android.bp\n+++ b/Android.bp\n@@ -1,3 +1,4 @@\n visibility: [\n     "//external/original",\n+    "//device/example:__pkg__",\n ]\n'
        self.assertIn(b'//device/example:__pkg__',audit.apply_patch(source,patch))
        with self.assertRaises(ValueError):audit.apply_patch(source.replace(b'original',b'changed'),patch)

    def test_default_visibility_is_distinct_from_defaults_visibility(self):
        definition='external/private'
        props=audit.parse('package {default_visibility:["//visibility:private"],} cc_defaults {name:"d",defaults_visibility:["//device/example:__pkg__"],} cc_library {name:"l",visibility:[":__subpackages__"],}')
        self.assertTrue(audit.allowed(props[1]['properties']['defaults_visibility'],definition,'device/example'))
        self.assertFalse(audit.allowed(props[2]['properties']['visibility'],definition,'device/example'))
        self.assertEqual(audit.dependencies({'defaults':['d'],'header_libs':['h']}),[('defaults','d','defaults'),('header_libs','h','header_libs')])

if __name__=='__main__':unittest.main(verbosity=2)

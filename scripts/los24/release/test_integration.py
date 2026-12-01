#!/usr/bin/env python3
"""Focused integration checks; no native image/compiler/container operations."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import artifacts
import coordinator_release as continuation
import parts_properties


class IntegrationChecks(unittest.TestCase):
    def test_parts_exact_public_labels_preserve_internal_namespace(self):
        original = 'ro.vendor.a9ml. u:object_r:a9ml_prop:s0\n'
        contexts, cil = parts_properties.render(original, '; selected vendor policy\n')
        self.assertIn(original, contexts)
        self.assertEqual(len(contexts.splitlines()), 3)
        parts_properties.verify(contexts, cil)
        self.assertNotIn('(allow platform_app_202504 a9ml_prop ', cil)
        self.assertNotIn('(allow platform_app_202504 a9ml_eink_capability_prop (property_service', cil)
        self.assertNotIn('(typeattributeset vendor_internal_property_type', cil)
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            parts_properties.render(original+'ro.vendor.a9ml.eink.dyn_fast u:object_r:a9ml_prop:s0 exact string\n', '')
        root = artifacts.KIT/'scripts/mainline/android/sepolicy'
        parts_properties.verify((root/'property_contexts').read_text(), (root/'a9ml.cil').read_text())

    def test_compile_receives_rendered_cil_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = b'; original runtime vendor CIL\n'
            changed = original+parts_properties.CIL.encode()
            observed = []
            class Policy:
                @staticmethod
                def collect(sr, vr):
                    return {'etc/selinux/vendor_sepolicy.cil': vr('etc/selinux/vendor_sepolicy.cil')}
                @staticmethod
                def compile_policy(inputs, out, compiler, **kwargs):
                    observed.append((inputs, kwargs))
                    out.mkdir(); (out/'policy').write_bytes(b'compiled-final')
                    return b'compiled-final', []
            class Counter:
                permissive_count = staticmethod(lambda binary: 0)
            with patch.object(artifacts, 'load', side_effect=[Policy, Counter]), \
                 patch.object(artifacts, 'image_read', return_value=b'selector\n'):
                result = artifacts.policy_payload(root/'system', root/'vendor', root/'policy', root/'secilc',
                    vendor_changes={'etc/selinux/vendor_sepolicy.cil': changed})
            self.assertEqual(observed, [({'etc/selinux/vendor_sepolicy.cil': changed},
                                        {'enforcing': False, 'check_neverallows': True})])
            self.assertEqual(result['etc/selinux/precompiled_sepolicy'], b'compiled-final')
            self.assertEqual(original, b'; original runtime vendor CIL\n')

    def test_continuation_pins_r4_and_accepted_r7(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = {}
            for name in ('system', 'target_files', 'otatools', 'sepolicy_analyze'):
                path = root/name; path.write_bytes(name.encode())
                rows[name] = {'path': str(path), 'sha256': artifacts.sha(path)}
            build = {'inputs': {'toolkit': continuation.R4_TOOLKIT, 'device': continuation.R4_DEVICE,
                'variant': 'user', 'gapps': False, 'signing_identity_changed': False,
                'out_dir': 'out-rc1-user', 'executor': 'ninja-strict-nfs-canary-v1'},
                'artifacts': rows, 'system': rows['system']['path'], 'system_sha256': rows['system']['sha256']}
            runtime = {'source_commit': continuation.R7_SOURCE, 'outputs': {}}
            images = {}
            for name in ('boot', 'vendor'):
                path = root/'attempt'/(name+'-rc1a.img'); path.parent.mkdir(exist_ok=True)
                path.write_bytes(name.encode()); images[name] = artifacts.sha(path)
                runtime['outputs'][str(path.relative_to(root))] = images[name]
            record = root/'system-build.json'; artifacts.save(record, build)
            result = root/'result.json'; artifacts.save(result, runtime)
            with patch.object(continuation, 'R7_IMAGES', images):
                actual, selected = continuation.inputs(record, result)
                self.assertEqual(actual, build)
                self.assertEqual(set(selected), {'boot', 'vendor'})
                build['inputs']['gapps'] = True; artifacts.save(record, build)
                with self.assertRaisesRegex(ValueError, 'selected r4'):
                    continuation.inputs(record, result)
                build['inputs']['gapps'] = False; artifacts.save(record, build)
                Path(rows['system']['path']).write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'artifact differs'):
                    continuation.inputs(record, result)


if __name__ == '__main__':
    unittest.main()

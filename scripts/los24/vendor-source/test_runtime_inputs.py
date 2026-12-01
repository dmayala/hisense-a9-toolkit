# SPDX-License-Identifier: Apache-2.0
"""Two focused checks for finite metadata and retrospective native inputs."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import inventory
import runtime_inputs as runtime


def selection(specs=None):
    reference, catalog = {'files': {}}, {'files': {}}
    for target, spec in (specs or runtime.SPEC).items():
        row = {'bucket': 'LOS', 'producer_kinds': ['los'], 'module': spec['module'],
               'native_output_aliases': [target.replace('vendor/', 'VENDOR/', 1)],
               'reason': 'required current runtime dependency'}
        if 'metadata_from' in spec:
            template = spec['metadata_from'].removeprefix('vendor/')
            reference['files'][template] = dict(runtime.metadata_for(target), sha256='f'*64, size=10)
            reference['files'][str(Path(target.removeprefix('vendor/')).parent)] = {'kind': 'directory'}
            row['addition'] = {'kind': 'runtime-dependency', 'metadata_from': spec['metadata_from']}
        catalog['files'][target] = row
    return reference, catalog


class RuntimeInputs(unittest.TestCase):
    def test_addition_subsets_copy_exact_labels_and_refuse_unknown_or_privileged_metadata(self):
        reference, catalog = selection()
        rows = runtime.additions(reference, catalog)
        self.assertEqual(len(rows), 10)
        self.assertNotIn('lib64/a9-audio/libxml2.so', rows)
        camera = 'vendor/lib64/a9-camera/libui.so'
        only = {'files': {camera: catalog['files'][camera]}}
        self.assertEqual(runtime.additions(reference, only), {camera.removeprefix('vendor/'): runtime.metadata_for(camera)})
        bad = copy.deepcopy(only)
        bad['files']['vendor/lib64/unrelated.so'] = bad['files'].pop(camera)
        with self.assertRaisesRegex(ValueError, 'catalog policy'):
            runtime.additions(reference, bad)
        reference['files'][runtime.SPEC[camera]['metadata_from'].removeprefix('vendor/')]['mode'] = '4755'
        with self.assertRaisesRegex(ValueError, '0644'):
            runtime.additions(reference, only)

    def test_current_seal_original_log_and_subset_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def write(path, data):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(data if isinstance(data, str) else json.dumps(data))
                return {'path': str(path), 'sha256': inventory.sha(path)}
            build = root/'build'
            manifest = write(root/'source.xml', '<manifest/>')
            source_plan = write(root/'source-plan.json', {})
            baseline = write(root/'r5.json', {})
            inputs = {'source_plan': source_plan['path'], 'r5_completion': baseline['path'],
                      'r5_completion_sha256': baseline['sha256'], 'targets': ['native target'], 'outputs': []}
            plan = write(root/'inputs.json', inputs)
            completion = write(root/'completion.json', {
                'status': 'PASS', 'kind': 'los-native-supplement', 'shared_sources_restored': True,
                'materialized': False, 'source_manifest_sha256': manifest['sha256'],
                'plan_sha256': plan['sha256'], 'source_plan_sha256': source_plan['sha256'],
                'r5_completion_sha256': baseline['sha256'], 'targets': inputs['targets'], 'installed_rows': []})
            proof = {'schema': 1, 'native_build_completion': completion,
                     'native_build_inputs': plan, 'source_manifest': manifest, 'files': {}}
            specs, producers, modules, log = copy.deepcopy(runtime.SPEC), copy.deepcopy(runtime.PRODUCERS), {}, []
            for target, spec in specs.items():
                module = spec['module']
                project, variant, _ = producers[module]
                parent = build/'soong/.intermediates'/project/module/variant
                if module not in modules:
                    payload = write(parent/(module+'.so'), 'fixture '+module)
                    # No direct license_texts requirement: the AOSP notice path owns that work.
                    metadata = write(parent/'meta_lic', 'module_name: '+json.dumps(module)+'\nprojects: '+json.dumps(project)+'\n')
                    lines = []
                    for stage in ('link', 'strip', 'copy'):
                        text = '//'+project+':'+module+' '+stage+' '+module+'.so'
                        log.append(text); lines.append({'line': len(log), 'text': text})
                    modules[module] = dict(payload, module=module, metadata=metadata, log_lines=lines)
                    producers[module] = (project, variant, metadata['sha256'])
                spec['sha256'] = modules[module]['sha256']
                proof['files'][target] = copy.deepcopy(modules[module])
            proof['native_build_log'] = write(root/'native.log', '\n'.join(log)+'\n')
            descriptor = root/'descriptor.json'
            profile = {'los': {'build_out': str(build)}, 'runtime_inputs': write(descriptor, proof)}
            los = {'inputs': {'source_manifest_sha256': manifest['sha256']}}
            _, catalog = selection(specs)
            with mock.patch.object(runtime, 'SPEC', specs), mock.patch.object(runtime, 'PRODUCERS', producers):
                rows, records = runtime.resolve(profile, los, catalog)
                self.assertEqual(len(rows), 12)
                self.assertEqual(len({r['producer_root'] for r in rows.values()}), 11)
                self.assertEqual(len(records), 29)
                self.assertTrue(all(r['source_trace']['prior_per_output_seal'] is False for r in rows.values()))
                replacement = 'vendor/lib64/a9-wifi/hal/libxml2.so'
                subset, _ = runtime.resolve(profile, los, {'files': {replacement: catalog['files'][replacement]}})
                self.assertEqual(set(subset), {replacement})
                bad = copy.deepcopy(proof)
                next(iter(bad['files'].values()))['log_lines'].pop()
                profile['runtime_inputs'] = write(descriptor, bad)
                with self.assertRaisesRegex(ValueError, 'log evidence incomplete'):
                    runtime.resolve(profile, los, catalog)
                profile['runtime_inputs'] = write(descriptor, proof)
                Path(next(iter(proof['files'].values()))['path']).write_text('changed bytes')
                with self.assertRaisesRegex(ValueError, 'file changed'):
                    runtime.resolve(profile, los, catalog)


if __name__ == '__main__':
    unittest.main()

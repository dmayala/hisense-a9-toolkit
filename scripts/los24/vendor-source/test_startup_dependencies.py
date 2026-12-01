# SPDX-License-Identifier: Apache-2.0
"""Finite metadata, current-byte identity and historical-log binding fixtures."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import inventory
import startup_dependencies as startup


def selection():
    reference = {'files': {}}
    catalog = {'files': {}}
    for target, spec in startup.SPEC.items():
        template = spec['metadata_from'].removeprefix('vendor/')
        reference['files'][template] = dict(startup.metadata_for(target), sha256='f'*64, size=10)
        reference['files'][str(Path(template).parent)] = {'kind': 'directory'}
        catalog['files'][target] = {
            'bucket': 'LOS', 'producer_kinds': ['los'], 'module': spec['module'],
            'native_output_aliases': [target.replace('vendor/', 'VENDOR/', 1)],
            'addition': {'kind': 'startup-dependency', 'metadata_from': spec['metadata_from']},
            'reason': 'required native startup dependency'}
    return reference, catalog


class StartupDependencies(unittest.TestCase):
    def test_metadata_additions_and_unknown_or_privileged_refusal(self):
        ref, cat = selection()
        rows = startup.additions(ref, cat)
        self.assertEqual(set(rows), {n.removeprefix('vendor/') for n in startup.SPEC})
        self.assertTrue(all(rows[n.removeprefix('vendor/')] == startup.metadata_for(n) for n in startup.SPEC))
        cat['files']['unrelated'] = {'addition': {'kind': 'modern-cas-runtime'}}
        self.assertEqual(startup.additions(ref, cat), rows)
        first = next(iter(startup.SPEC))
        bad = copy.deepcopy(cat)
        bad['files']['vendor/lib64/unknown.so'] = bad['files'].pop(first)
        with self.assertRaises(ValueError):
            startup.additions(ref, bad)
        ref['files'][startup.SPEC[first]['metadata_from'].removeprefix('vendor/')]['uid'] = 1000
        with self.assertRaises(ValueError):
            startup.additions(ref, cat)

    def fixture(self, root):
        def write(path, data):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data) if not isinstance(data, str) else data)
            return {'path': str(path), 'sha256': inventory.sha(path)}
        build = root/'build'
        manifest = write(root/'source.xml', '<manifest/>')
        source_plan = write(root/'source-plan.json', {})
        base = write(root/'baseline.json', {})
        plan = write(root/'inputs.json', {'source_plan': source_plan['path'],
            'r5_completion': base['path'], 'r5_completion_sha256': base['sha256'],
            'targets': ['original target'], 'outputs': []})
        receipt = write(root/'completion.json', {'status': 'PASS', 'kind': 'los-native-supplement',
            'shared_sources_restored': True, 'materialized': False,
            'plan_sha256': plan['sha256'], 'source_manifest_sha256': manifest['sha256'],
            'source_plan_sha256': source_plan['sha256'], 'r5_completion_sha256': base['sha256'],
            'targets': ['original target'], 'installed_rows': [], 'files': {}})
        proof = {'schema': 1, 'native_build_completion': receipt, 'native_build_inputs': plan,
                 'source_manifest': manifest, 'files': {}}
        specs = copy.deepcopy(startup.SPEC)
        producers = copy.deepcopy(startup.PRODUCERS)
        logs = []
        for target, spec in specs.items():
            module = spec['module']
            project, variant, _ = producers[module]
            parent = build/'soong/.intermediates'/project/module/variant
            payload = write(parent/(module+'.so'), 'fixture DSO '+module)
            metadata = write(parent/'meta_lic', '\n'.join([
                'module_name: '+json.dumps(module), 'projects: '+json.dumps(project),
                'license_kinds: "SPDX-license-identifier-Apache-2.0"',
                'license_conditions: "notice"', 'license_texts: "NOTICE"']))
            spec['sha256'] = payload['sha256']
            producers[module] = (project, variant, metadata['sha256'])
            lines = []
            for stage in ('link', 'strip', 'copy'):
                text = '[ 1% 1/3] //'+project+':'+module+' '+stage+' '+module+'.so'
                logs.append(text)
                lines.append({'line': len(logs), 'text': text})
            proof['files'][target] = dict(payload, module=module, metadata=metadata, log_lines=lines)
        proof['native_build_log'] = write(root/'native.log', '\n'.join(logs)+'\n')
        profile = {'los': {'build_out': str(build)},
                   'startup_dependencies': write(root/'descriptor.json', proof)}
        return profile, {'inputs': {'source_manifest_sha256': manifest['sha256']}}, specs, producers, proof

    def test_source_hash_drift_and_independent_producer_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile, los, specs, producers, proof = self.fixture(Path(tmp))
            _, cat = selection()
            with mock.patch.object(startup, 'SPEC', specs), mock.patch.object(startup, 'PRODUCERS', producers):
                rows, records = startup.resolve(profile, los, cat)
                self.assertEqual(len({r['producer_root'] for r in rows.values()}), 3)
                self.assertEqual(len(records), 13)
                self.assertTrue(all(r['source_trace']['prior_per_output_seal'] is False for r in rows.values()))
                self.assertTrue(all(r['source'] == Path(r['source']).name for r in rows.values()))
                Path(next(iter(proof['files'].values()))['path']).write_text('drift')
                with self.assertRaisesRegex(ValueError, 'file changed'):
                    startup.resolve(profile, los, cat)

    def test_exact_log_line_and_complete_stage_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile, los, specs, producers, proof = self.fixture(Path(tmp))
            _, cat = selection()
            descriptor = Path(profile['startup_dependencies']['path'])
            first = next(iter(proof['files'].values()))
            with mock.patch.object(startup, 'SPEC', specs), mock.patch.object(startup, 'PRODUCERS', producers):
                for change in ('wrong-line', 'missing-copy'):
                    bad = copy.deepcopy(proof)
                    row = next(iter(bad['files'].values()))
                    if change == 'wrong-line':
                        row['log_lines'][0]['line'] = first['log_lines'][1]['line']
                    else:
                        row['log_lines'].pop()
                    descriptor.write_text(json.dumps(bad))
                    profile['startup_dependencies']['sha256'] = inventory.sha(descriptor)
                    with self.assertRaisesRegex(ValueError, 'log'):
                        startup.resolve(profile, los, cat)
                Path(proof['native_build_log']['path']).write_text('changed log')
                descriptor.write_text(json.dumps(proof))
                profile['startup_dependencies']['sha256'] = inventory.sha(descriptor)
                with self.assertRaisesRegex(ValueError, 'file changed'):
                    startup.resolve(profile, los, cat)


if __name__ == '__main__':
    unittest.main()

# SPDX-License-Identifier: Apache-2.0
"""Five finite receipt/byte fixture groups; no native tools or build cache."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
import batch1_inputs as batch
import inventory


def save(path, value):
    path.write_text(json.dumps(value, indent=2)+'\n')


class Batch1Inputs(unittest.TestCase):
    def fixture(self, root):
        native = root/'native-build.json'
        binding = root/'binding.json'
        planfile = root/'plan.json'
        source = root/'NOTICE.source'
        source.write_bytes(b'public source license fixture\n')
        tool = root/'tool.fixture'
        tool.write_bytes(b'not executable; tool identity fixture')
        note = root/'license-snapshot'
        note.write_bytes(source.read_bytes())
        aux = root/'native-output'
        aux.write_bytes(b'native-output fixture')
        controls = {str(source): inventory.sha(source)}
        tools = {str(tool): inventory.sha(tool)}
        def file(path):
            return {'path': str(path), 'sha256': inventory.sha(path), 'bytes': path.stat().st_size}
        outputs = {}
        planned = []
        native_files = {'native-target': file(aux)}
        for i, target in enumerate(sorted(batch.TARGETS)):
            payload = root/('payload-'+str(i))
            payload.write_bytes(b'native payload fixture '+str(i).encode())
            meta = root/('meta-'+str(i))
            if target == batch.TINYALSA:
                meta.write_text('module_name: "tinyalsa"\nlicense_conditions: "notice"\n')
            else:
                save(meta, {'scope': 'provenance only', 'native_source': str(aux), 'native_sha256': inventory.sha(aux)})
            module = 'module-'+str(i)
            outputs[target] = {'source': str(payload), 'sha256': inventory.sha(payload),
                               'bytes': payload.stat().st_size, 'module': module,
                               'producer_metadata': str(meta), 'producer_metadata_sha256': inventory.sha(meta),
                               'license_trace': {'status': 'SOURCE_LICENSES_ONLY_FINAL_NOTICE_PENDING', 'notices': [file(note)]}}
            selected = {'destination': target, 'module': module, 'license_notices': [str(source)]}
            if target != batch.AUDIO:
                selected['native_output'] = 'selected-native-'+str(i)
                native_files[selected['native_output']] = file(payload)
            if target == batch.TINYALSA:
                selected['metadata_target'] = 'selected-meta'
                native_files['selected-meta'] = file(meta)
            planned.append(selected)
        generated = root/'generated-plan.json'
        save(generated, {'cache_source_inputs': {'fixture': 'source-only'}})
        controls[str(generated)] = inventory.sha(generated)
        plan = {'schema': 1, 'kind': 'los-native-batch1-plan', 'outputs': planned,
                'native_targets': list(native_files), 'output_root': str(root),
                'patches': [{'patch': 'fixture', 'after_sha256': 'a'*64}], 'container_image': 'b'*64,
                'apex_target': 'native-target', 'apex_member': 'bin/service',
                'generated_plan': str(generated), 'generated_trace_targets': list(native_files),
                'controls': controls, 'tools': tools,
                **{key: str(i)*64 for i, key in enumerate(('base_manifest_sha256', 'source_plan_sha256',
                  'patch_stack_sha256', 'runner_sha256', 'template_sha256'), 1)}}
        save(planfile, plan)
        for target, row in outputs.items():
            if target == batch.AUDIO:
                save(Path(row['producer_metadata']), {'kind': 'apex-extraction-provenance',
                     'apex_sha256': native_files['native-target']['sha256'], 'member': plan['apex_member'],
                     'service_sha256': row['sha256'], 'patches': plan['patches'], 'license_qualified': False})
            elif target in batch.STORES:
                save(Path(row['producer_metadata']), {'kind': 'native-vendor-aconfig-generation',
                     'generated_plan_sha256': inventory.sha(generated), 'files': native_files,
                     'cache_source_inputs': {'fixture': 'source-only'},
                     'license_qualified': False, 'final_cache_coverage_qualified': False})
            row['producer_metadata_sha256'] = inventory.sha(Path(row['producer_metadata']))
        notice = {'status': 'REFUSED', 'reason': 'final relocated payload license closure pending'}
        receipt = {'status': 'PASS', 'kind': 'los-native-batch1', 'restored_shared_sources': True,
                   'materialized': False, 'plan_sha256': inventory.sha(planfile),
                   'files': native_files, 'outputs': outputs, 'notice': notice,
                   'patches': plan['patches'], 'container_image': plan['container_image'],
                   **{key: value for key, value in plan.items() if key.endswith('_sha256') or key in ('controls', 'tools')}}
        save(native, receipt)
        bound = {'schema': 1, 'kind': 'los-native-batch1-binding', 'receipt_sha256': inventory.sha(native),
                 'plan_sha256': inventory.sha(planfile), 'files': outputs, 'notice': notice}
        save(binding, bound)
        profile = {'native_batch1': {'plan': {'path': str(planfile), 'sha256': inventory.sha(planfile)},
                                     'receipt': str(native), 'binding': str(binding)}}
        los = {'inputs': {'source_manifest_sha256': plan['base_manifest_sha256']}}
        catalog = {'files': {name: {'bucket': 'LOS'} for name in batch.TARGETS}}
        return profile, los, catalog

    def rewrite_receipt(self, profile, receipt):
        config = profile['native_batch1']
        path = Path(config['receipt'])
        save(path, receipt)
        binding = json.loads(Path(config['binding']).read_text())
        binding.update(receipt_sha256=inventory.sha(path), files=receipt['outputs'], notice=receipt['notice'])
        save(Path(config['binding']), binding)

    def test_absent_is_pending_without_cache_discovery(self):
        with tempfile.TemporaryDirectory() as d:
            profile, los, catalog = self.fixture(Path(d))
            Path(profile['native_batch1']['receipt']).unlink()
            self.assertEqual(batch.resolve(profile, los, catalog), ({}, {}))
            self.assertEqual(batch.resolve({}, los, catalog), ({}, {}))

    def test_six_products_and_native_grouping_with_notice_pending(self):
        with tempfile.TemporaryDirectory() as d:
            profile, los, catalog = self.fixture(Path(d))
            result, records = batch.resolve(profile, los, catalog)
            self.assertEqual(set(result), batch.TARGETS)
            self.assertNotIn('vendor/etc/NOTICE.xml.gz', result)
            expected = inventory.sha(Path(profile['native_batch1']['receipt']))
            self.assertEqual({row['native_build_receipt_sha256'] for row in result.values()}, {expected})
            self.assertEqual(len(records), 3)
            self.assertTrue(all(row['kind'] == 'los' for row in result.values()))

    def test_typed_completion_source_patch_and_restoration_refusals(self):
        with tempfile.TemporaryDirectory() as d:
            profile, los, catalog = self.fixture(Path(d))
            receipt = json.loads(Path(profile['native_batch1']['receipt']).read_text())
            cases = [('status', 'BUILT_PENDING_RESTORATION'), ('kind', 'source-only-notice-collection'),
                     ('restored_shared_sources', False), ('base_manifest_sha256', 'f'*64),
                     ('patch_stack_sha256', 'f'*64), ('source_plan_sha256', 'f'*64),
                     ('runner_sha256', 'f'*64), ('template_sha256', 'f'*64), ('tools', {}),
                     ('patches', []), ('container_image', 'f'*64)]
            for key, value in cases:
                with self.subTest(field=key):
                    changed = copy.deepcopy(receipt)
                    changed[key] = value
                    self.rewrite_receipt(profile, changed)
                    with self.assertRaises(ValueError):
                        batch.resolve(profile, los, catalog)

    def test_payload_metadata_native_and_notice_mutation_refusals(self):
        for member in ('payload', 'metadata', 'native', 'notice', 'control'):
            with self.subTest(member=member), tempfile.TemporaryDirectory() as d:
                profile, los, catalog = self.fixture(Path(d))
                receipt = json.loads(Path(profile['native_batch1']['receipt']).read_text())
                row = receipt['outputs'][batch.AUDIO]
                path = {'payload': row['source'], 'metadata': row['producer_metadata'],
                        'native': receipt['files']['native-target']['path'],
                        'notice': row['license_trace']['notices'][0]['path'],
                        'control': next(iter(receipt['controls']))}[member]
                Path(path).write_bytes(b'changed')
                with self.assertRaises(ValueError):
                    batch.resolve(profile, los, catalog)

    def test_coverage_scope_licenses_and_plan_binding_refusals(self):
        for case in ('missing', 'extra', 'bucket', 'escape', 'module', 'proprietary', 'notice-credit', 'binding',
                     'direct-native', 'extraction'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                profile, los, catalog = self.fixture(root)
                receipt = json.loads(Path(profile['native_batch1']['receipt']).read_text())
                if case == 'missing':
                    del receipt['outputs'][batch.AUDIO]
                elif case == 'extra':
                    receipt['outputs']['vendor/etc/NOTICE.xml.gz'] = receipt['outputs'][batch.AUDIO]
                elif case == 'bucket':
                    catalog['files'][batch.AUDIO]['bucket'] = 'project'
                elif case == 'escape':
                    receipt['outputs'][batch.AUDIO]['source'] = '/tmp/foreign-batch1-payload'
                elif case == 'module':
                    receipt['outputs'][batch.AUDIO]['module'] = 'unplanned-module'
                elif case == 'proprietary':
                    row = receipt['outputs'][batch.TINYALSA]
                    path = Path(row['producer_metadata'])
                    path.write_text('module_name: "tinyalsa"\nlicense_conditions: "proprietary"\n')
                    row['producer_metadata_sha256'] = inventory.sha(path)
                    receipt['files']['selected-meta'].update(sha256=inventory.sha(path), bytes=path.stat().st_size)
                    for target in batch.STORES:
                        other = receipt['outputs'][target]
                        meta = Path(other['producer_metadata'])
                        data = json.loads(meta.read_text())
                        data['files'] = receipt['files']
                        save(meta, data)
                        other['producer_metadata_sha256'] = inventory.sha(meta)
                elif case == 'notice-credit':
                    receipt['notice']['status'] = 'PASS'
                elif case == 'direct-native':
                    receipt['outputs'][batch.TINYALSA]['sha256'] = 'f'*64
                elif case == 'extraction':
                    row = receipt['outputs'][batch.AUDIO]
                    meta = Path(row['producer_metadata'])
                    data = json.loads(meta.read_text())
                    data['apex_sha256'] = 'f'*64
                    save(meta, data)
                    row['producer_metadata_sha256'] = inventory.sha(meta)
                self.rewrite_receipt(profile, receipt)
                if case == 'binding':
                    path = Path(profile['native_batch1']['binding'])
                    data = json.loads(path.read_text())
                    data['receipt_sha256'] = 'f'*64
                    save(path, data)
                with self.assertRaisesRegex(ValueError, 'licensing' if case == 'proprietary' else ''):
                    batch.resolve(profile, los, catalog)


if __name__ == '__main__':
    unittest.main()

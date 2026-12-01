# SPDX-License-Identifier: Apache-2.0
"""Five focused synthetic completion groups; no build, cache or extraction."""
import copy
import json
from pathlib import Path
import struct
import tempfile
import unittest

import batch2_inputs as batch
import inventory


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n')


def file(path):
    return {'path': str(path), 'sha256': inventory.sha(path), 'bytes': path.stat().st_size}


class Batch2Inputs(unittest.TestCase):
    def fixture(self, root, dynamic=False):
        notice_source = root/'NOTICE.source'
        notice_source.write_bytes(b'project/upstream source license fixture\n')
        note = root/'NOTICE.snapshot'
        note.write_bytes(notice_source.read_bytes())
        tool = root/'tool.fixture'
        tool.write_bytes(b'inert tool identity')
        container = root/'accepted-target-files.fixture'
        container.write_bytes(b'accepted native target files fixture; not a ZIP')
        outputs, planned, files, extraction = {}, [], {}, {}
        for i, target in enumerate(sorted(batch.TARGETS)):
            module = 'module' + str(i)
            payload = root/('payload' + str(i))
            meta = root/('meta' + str(i))
            data = b'native source artifact fixture' + str(i).encode()
            rowplan = {'target': target, 'module': module,
                       'license_notices': [str(notice_source)]}
            if target in batch.ICU:
                data = bytearray(64)
                data[:6] = b'\x7fELF\x02\x01'
                struct.pack_into('<H', data, 18, 183)
                rowplan.update(kind='icu-apex', accepted_target_files=file(container),
                               icu_member='lib64/' + Path(target).name,
                               required_soname=Path(target).name)
            else:
                prefix = 'out/soong/.intermediates/project/' + module + '/'
                rowplan.update(kind='native', source='out/native/' + module,
                               metadata=None if dynamic else prefix+'android_common/meta_lic')
                if dynamic:
                    rowplan['metadata_prefix'] = prefix
            payload.write_bytes(data)
            row = {'source': str(payload), 'sha256': inventory.sha(payload),
                   'bytes': payload.stat().st_size, 'module': module,
                   'producer_metadata': str(meta),
                   'license_trace': {'status': batch.SOURCE_LICENSE_STATUS, 'notices': [file(note)]}}
            if target in batch.ICU:
                trace = {'container_sha256': inventory.sha(container), 'payload_sha256': 'b'*64,
                         'member': rowplan['icu_member'], 'sha256': row['sha256'],
                         'required_soname': rowplan['required_soname'], 'elf_machine': 183}
                extraction[target] = trace
                save(meta, dict(trace, kind='icu-apex-extraction-provenance', target=target,
                                license_qualified=False))
            else:
                meta.write_text('module_name: "' + module + '"\nlicense_conditions: "notice"\n')
                logical_meta = rowplan['metadata'] or rowplan['metadata_prefix']+'android_vendor_arm64_cfi/meta_lic'
                row['native_metadata'] = logical_meta
                row['native_source'] = rowplan['source']
                if dynamic and target in {'vendor/overlay/A9Jack.apk', 'vendor/overlay/A9Wifi.apk'}:
                    name = Path(target).stem
                    rowplan['source_candidates'] = ['out/vendor/overlay/' + name + '.apk', 'out/vendor/overlay/' + name + '/' + name + '.apk']
                    rowplan.pop('source')
                    row['native_source'] = rowplan['source_candidates'][1]
                files[row['native_source']] = file(payload)
                files[logical_meta] = file(meta)
            row['producer_metadata_sha256'] = inventory.sha(meta)
            outputs[target] = row
            planned.append(rowplan)
        identities = {k: str(i)*64 for i, k in enumerate(batch.IDENTITIES, 1)}
        plan = dict(schema=1, kind='los-native-batch2-plan', output_root=str(root),
                    outputs=planned, public_certificate_sha256='a'*64, controls={str(notice_source): inventory.sha(notice_source)},
                    tools={str(tool): inventory.sha(tool)}, **identities)
        planfile = root/'plan.json'
        save(planfile, plan)
        refused = {'status': 'REFUSED', 'reason': 'final NOTICE closure pending'}
        receipt = dict(schema=1, kind='los-native-batch2', status='PASS',
                       restored_shared_sources=True, materialized=False,
                       plan_sha256=inventory.sha(planfile), files=files, outputs=outputs,
                       icu_extraction=extraction, notice=refused,
                       signing={'status': 'PASS', 'tool_sha256': 'c'*64, 'outputs': {t: {'status': 'PASS', 'source': outputs[t]['native_source'], 'sha256': outputs[t]['sha256'], 'certificate_sha256': plan['public_certificate_sha256'], 'verifier_stdout': 'Verified signer certificate fixture'} for t in batch.RROS}},
                       selection={'bridge_sha256': 'd'*64, 'records': {row['module']: {'module': row['module'], 'source': row['native_source'], 'metadata': row['native_metadata']} for target, row in outputs.items() if target not in batch.ICU}},
                       controls=plan['controls'], tools=plan['tools'], **identities)
        profile = {'native_batch2': {'plan': {'path': str(planfile), 'sha256': inventory.sha(planfile)},
                                    'receipt': str(root/'native-build.json'), 'binding': str(root/'binding.json')}}
        self.rewrite(profile, receipt)
        los = {'inputs': {'source_manifest_sha256': plan['base_manifest_sha256']}}
        catalog = {'files': {t: {'bucket': 'LOS' if t in batch.LOS else 'project'} for t in batch.TARGETS}}
        return profile, los, catalog, receipt

    def rewrite(self, profile, receipt):
        cfg = profile['native_batch2']
        save(Path(cfg['receipt']), receipt)
        save(Path(cfg['binding']), {'schema': 1, 'kind': 'los-native-batch2-binding',
             'receipt_sha256': inventory.sha(Path(cfg['receipt'])), 'plan_sha256': receipt['plan_sha256'],
             'files': receipt['outputs'], 'notice': receipt['notice']})

    def test_pending_and_exact_thirteen_positive(self):
        for dynamic in (False, True):
            with self.subTest(dynamic=dynamic), tempfile.TemporaryDirectory() as d:
                p, los, catalog, r = self.fixture(Path(d), dynamic)
                rows, records = batch.resolve(p, los, catalog)
                self.assertEqual(set(rows), batch.TARGETS)
                self.assertEqual(len(records), 3)
                self.assertEqual(sum(x['kind'] == 'project' for x in rows.values()), 9)
                self.assertNotIn('vendor/etc/NOTICE.xml.gz', rows)
                Path(p['native_batch2']['receipt']).unlink()
                Path(p['native_batch2']['plan']['path']).unlink()
                self.assertEqual(batch.resolve(p, los, catalog), ({}, {}))
                self.assertEqual(batch.resolve({}, los, catalog), ({}, {}))

    def test_completion_identity_and_source_trace_refusals(self):
        cases = [('kind', 'source-only'), ('status', 'PENDING'), ('restored_shared_sources', False),
                 ('materialized', True), ('plan_sha256', 'f'*64), ('controls', {}), ('tools', {})]
        cases += [(k, 'f'*64) for k in batch.IDENTITIES]
        for key, value in cases:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as d:
                p, los, cat, r = self.fixture(Path(d))
                r[key] = value
                self.rewrite(p, r)
                with self.assertRaises(ValueError):
                    batch.resolve(p, los, cat)

    def test_file_and_notice_byte_mutation_refusals(self):
        for what in ('payload', 'metadata', 'notice', 'control', 'tool', 'container'):
            with self.subTest(what=what), tempfile.TemporaryDirectory() as d:
                p, los, cat, r = self.fixture(Path(d))
                row = r['outputs'][next(iter(batch.HALS))]
                path = {'payload': row['source'], 'metadata': row['producer_metadata'],
                        'notice': row['license_trace']['notices'][0]['path'],
                        'control': next(iter(r['controls'])), 'tool': next(iter(r['tools'])),
                        'container': str(Path(d)/'accepted-target-files.fixture')}[what]
                Path(path).write_bytes(b'changed')
                with self.assertRaises(ValueError):
                    batch.resolve(p, los, cat)

    def test_scope_native_license_and_binding_refusals(self):
        cases = ('missing', 'extra', 'bucket', 'escape', 'module', 'native-files', 'native-link',
                 'proprietary', 'empty-module', 'notice-pass', 'binding', 'metadata-prefix', 'graph-selection', 'metadata-arch', 'signing-cert', 'signing-source', 'signing-sha', 'signing-tool', 'signing-scope', 'signing-status')
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as d:
                p, los, cat, r = self.fixture(Path(d), dynamic=True)
                target = next(iter(batch.HALS))
                row = r['outputs'][target]
                if case.startswith('signing-'):
                    signed = r['signing']['outputs'][next(iter(batch.RROS))]
                    if case == 'signing-cert': signed['certificate_sha256'] = 'f'*64
                    elif case == 'signing-source': signed['source'] = 'out/foreign'
                    elif case == 'signing-sha': signed['sha256'] = 'f'*64
                    elif case == 'signing-tool': r['signing']['tool_sha256'] = 'not-a-sha256'
                    elif case == 'signing-scope': r['signing']['outputs'].pop(next(iter(batch.RROS)))
                    elif case == 'signing-status': r['signing']['status'] = 'PENDING'
                elif case == 'missing': del r['outputs'][target]
                elif case == 'extra': r['outputs']['vendor/etc/NOTICE.xml.gz'] = copy.deepcopy(row)
                elif case == 'bucket': cat['files'][target]['bucket'] = 'LOS'
                elif case == 'escape': row['source'] = '/tmp/foreign-batch2'
                elif case == 'module': row['module'] = 'wrong'
                elif case == 'native-files': r['files']['unplanned'] = next(iter(r['files'].values()))
                elif case == 'native-link':
                    # Both snapshots individually valid; link to planned source is wrong.
                    logical = next(k for k, v in r['files'].items() if v['path'] == row['source'])
                    r['files'][logical] = file(Path(d)/'tool.fixture')
                elif case in ('proprietary', 'empty-module'):
                    meta = Path(row['producer_metadata'])
                    meta.write_text('module_name: "' + (row['module'] if case == 'proprietary' else '') +
                                    '"\nlicense_conditions: "' + ('proprietary' if case == 'proprietary' else 'notice') + '"\n')
                    row['producer_metadata_sha256'] = inventory.sha(meta)
                    r['files'][row['native_metadata']] = file(meta)
                elif case == 'graph-selection': r['selection']['records'][row['module']]['source'] = 'out/foreign'
                elif case == 'notice-pass': r['notice']['status'] = 'PASS'
                elif case == 'metadata-arch':
                    old = row['native_metadata']
                    row['native_metadata'] = old.replace('android_vendor_arm64_cfi', 'android_arm_armv7-a')
                    r['files'][row['native_metadata']] = r['files'].pop(old)
                    r['selection']['records'][row['module']]['metadata'] = row['native_metadata']
                elif case == 'metadata-prefix':
                    old = row['native_metadata']
                    row['native_metadata'] = 'out/foreign/android_common/meta_lic'
                    r['files'][row['native_metadata']] = r['files'].pop(old)
                self.rewrite(p, r)
                if case == 'binding':
                    path = Path(p['native_batch2']['binding'])
                    b = json.loads(path.read_text()); b['receipt_sha256'] = 'f'*64; save(path, b)
                with self.assertRaises(ValueError): batch.resolve(p, los, cat)

    def test_icu_member_container_elf_and_provenance_refusals(self):
        for case in ('container', 'payload', 'member', 'selfhash', 'machine', 'metadata', 'license-credit', 'elf'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as d:
                p, los, cat, r = self.fixture(Path(d))
                target = next(iter(batch.ICU)); row = r['outputs'][target]
                trace = r['icu_extraction'][target]
                if case in ('container', 'payload', 'member', 'selfhash', 'machine'):
                    key = {'container': 'container_sha256', 'payload': 'payload_sha256',
                           'member': 'member', 'selfhash': 'sha256', 'machine': 'elf_machine'}[case]
                    trace[key] = {'member': 'lib64/wrong.so', 'machine': 62, 'payload': 'bad'}.get(case, 'f'*64)
                elif case in ('metadata', 'license-credit'):
                    meta = Path(row['producer_metadata']); data = json.loads(meta.read_text())
                    data['kind' if case == 'metadata' else 'license_qualified'] = 'wrong' if case == 'metadata' else True
                    save(meta, data); row['producer_metadata_sha256'] = inventory.sha(meta)
                else:
                    payload = Path(row['source']); payload.write_bytes(b'not an ELF')
                    row.update(sha256=inventory.sha(payload), bytes=payload.stat().st_size)
                    trace['sha256'] = row['sha256']
                    meta = Path(row['producer_metadata']); data = json.loads(meta.read_text()); data['sha256'] = row['sha256']
                    save(meta, data); row['producer_metadata_sha256'] = inventory.sha(meta)
                self.rewrite(p, r)
                with self.assertRaises(ValueError): batch.resolve(p, los, cat)

if __name__ == '__main__':
    unittest.main(verbosity=2)

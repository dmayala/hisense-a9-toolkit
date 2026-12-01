# SPDX-License-Identifier: Apache-2.0
import copy
import gzip
import hashlib
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from final_notice import Pending, render, digest

H = '1' * 64
TEXT = 'Fixture license grant.\nPermission to copy this fixture is granted.\n'
T = digest(TEXT.encode())


def fixture():
    catalog = {'files': {'vendor/lib64/a.so': {'bucket': 'LOS'},
                         'vendor/etc/NOTICE.xml.gz': {'bucket': 'LOS'},
                         'vendor/omitted/file': {'bucket': 'omit'}}, 'omit_directories': []}
    payloads = {'vendor/lib64/a.so': {'sha256': H, 'kind': 'los', 'receipt_sha256': H,
                                    'native_metadata': [{'path': 'out/a/meta_lic', 'sha256': H}]}}
    notice = dict(path='project/LICENSE', sha256=T, package='fixture', text=TEXT,
                  provenance={'revision': 'a' * 40, 'path': 'LICENSE'})
    node = dict(path='out/a/meta_lic', sha256=H, notices=[T], static_deps=[],
                provenance={'snapshot_sha256': H})
    claims = {'vendor/lib64/a.so': dict(sha256=H, disposition='texts', notices=[notice], metadata=[node])}
    return catalog, payloads, claims


class FinalNoticeTests(unittest.TestCase):
    def invoke(self, fixture_value):
        with tempfile.TemporaryDirectory() as tmp:
            return render(*fixture_value, Path(tmp) / 'out')

    def test_source_notice_legacy_bytes_keep_original_identity(self):
        from final_notice import source_notice_text
        original = b'Legacy \xa9 holder; valid ' + '© café'.encode('utf-8') + b'\n'
        result = source_notice_text(original)
        self.assertEqual(result['text'], 'Legacy © holder; valid © café\n')
        self.assertEqual(result['source_bytes_sha256'], digest(original))
        self.assertEqual(result['sha256'], digest(result['text'].encode('utf-8')))
        self.assertEqual(result['encoding'], 'utf8-with-legacy-latin1-bytes')
        self.assertNotIn('\ufffd', result['text'])
        valid = 'Unchanged valid © café\n'.encode('utf-8')
        unchanged = source_notice_text(valid)
        self.assertEqual(unchanged['text'].encode('utf-8'), valid)
        self.assertEqual(unchanged['sha256'], unchanged['source_bytes_sha256'])
        self.assertEqual(unchanged['encoding'], 'utf8')

    def test_determinism_complete_coverage_and_uncovered_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp)/'a'; b = Path(tmp)/'b'
            receipt = render(*fixture(), a)
            render(*fixture(), b)
            self.assertEqual((a/'NOTICE.xml.gz').read_bytes(), (b/'NOTICE.xml.gz').read_bytes())
            self.assertEqual((a/'coverage.json').read_bytes(), (b/'coverage.json').read_bytes())
            self.assertEqual(receipt['required_count'], 1)
            xml = ET.fromstring(gzip.decompress((a/'NOTICE.xml.gz').read_bytes()))
            self.assertEqual(xml.find('file-content').text, TEXT)
            self.assertEqual(xml.find('file-name').get('contentId'), hashlib.md5(TEXT.encode()).hexdigest())
        catalog, payloads, claims = fixture(); claims.clear()
        with self.assertRaises(Pending) as raised:
            self.invoke((catalog, payloads, claims))
        self.assertIn('claim:vendor/lib64/a.so', raised.exception.missing)

    def test_uncovered_static_metadata_dependency(self):
        f = fixture(); node = f[2]['vendor/lib64/a.so']['metadata'][0]
        node['static_deps'] = [{'path':'out/static/meta_lic', 'sha256':H}]
        with self.assertRaisesRegex(Pending, 'uncovered source/meta dependency'):
            self.invoke(f)

    def test_payload_and_fulltext_hash_drift(self):
        for change in ('payload', 'text'):
            f = fixture()
            if change == 'payload': f[1]['vendor/lib64/a.so']['sha256'] = '2' * 64
            else: f[2]['vendor/lib64/a.so']['notices'][0]['text'] += 'drift'
            with self.assertRaisesRegex(Pending, 'hash drift'):
                self.invoke(f)

    def test_owner_disposition_cannot_hide_public_or_native_input(self):
        f = fixture(); c = f[2]['vendor/lib64/a.so']; c['disposition'] = 'owner-input'
        with self.assertRaises(Pending): self.invoke(f)
        f = fixture(); f[0]['files']['vendor/lib64/a.so']['bucket'] = 'owner'
        f[1]['vendor/lib64/a.so'].update(kind='owner', native_metadata=[], source_lock_sha256=H)
        c = f[2]['vendor/lib64/a.so']; c.update(disposition='owner-input', notices=[], metadata=[],
             owner_receipt=dict(kind='owner', status='PASS', receipt_sha256=H, source_lock_sha256='2'*64, sha256=H))
        with self.assertRaisesRegex(Pending, 'owner source lock drift'): self.invoke(f)

    def test_duplicate_empty_and_pointer_claims_refuse(self):
        for mode in ('producer', 'notice', 'empty', 'pointer'):
            f = fixture(); c = f[2]['vendor/lib64/a.so']
            if mode == 'producer': f[1]['vendor/lib64/a.so'] = [f[1]['vendor/lib64/a.so']]*2
            elif mode == 'notice': c['notices'] *= 2
            elif mode == 'empty': c['notices'][0]['text'] = ''
            else: c['notices'][0]['text'] = 'LICENSE'
            with self.assertRaises(Pending): self.invoke(f)


if __name__ == '__main__':
    unittest.main()

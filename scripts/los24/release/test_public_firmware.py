"""Pinned public firmware boundary, using synthetic archives and no network."""
import copy
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import re
import tempfile
import unittest
from unittest.mock import patch

import artifacts as a
import distribution_policy
import owner_scope
import public_firmware as fw
import coordinator_exports


def fixture():
    value=copy.deepcopy(fw.pin());payloads={}
    for row in value['files']:
        payloads[row['upstream']]=('synthetic public '+row['upstream']).encode()
        row['bytes']=len(payloads[row['upstream']]);row['sha256']=hashlib.sha256(payloads[row['upstream']]).hexdigest()
    for name in value['licence_members']:payloads[name]=('synthetic full notice '+name+'\n').encode()
    lines=[]
    for driver in dict.fromkeys(r['whence_driver'] for r in value['files']):
        rows=[r for r in value['files'] if r['whence_driver']==driver]
        lines.extend(['-'*74,'Driver: '+driver,*['File: '+p for p in dict.fromkeys(r['upstream'] for r in rows)],
            'Licence: Redistributable. See '+', '.join(rows[0]['licence_members'])])
    payloads['WHENCE']=('\n'.join(lines)+'\n').encode()
    output=io.BytesIO()
    with tarfile.open(fileobj=output,mode='w:xz') as archive:
        for name,data in payloads.items():
            row=tarfile.TarInfo(value['prefix']+name);row.size=len(data);archive.addfile(row,io.BytesIO(data))
    raw=output.getvalue();value['archive_sha256']=hashlib.sha256(raw).hexdigest()
    return value,payloads,raw


class PublicFirmware(unittest.TestCase):
    def test_collector_source_passes_copybara_guards_including_comments(self):
        config=a.KIT/'scripts/release/copy.bara.sky'
        if not config.is_file():self.skipTest('private export policy is outside the public toolkit')
        guards=next(n.value for n in ast.parse(config.read_text()).body
                    if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='GUARDS' for t in n.targets))
        patterns=ast.literal_eval(guards.generators[0].iter)
        source=Path(fw.__file__).read_text()
        for pattern in patterns:
            self.assertIsNone(re.search(pattern,source), 'collector source violates an export guard')
        # Replay the failed NAS-path comment without baking the private value
        # into this test's own public source. Guards inspect comments as text.
        forbidden=next(p for p in patterns if p.startswith('/share/'))
        self.assertIsNotNone(re.search(forbidden,source+'\n# '+forbidden+'\n'))

    def test_export_scanner_private_root_is_runtime_configuration(self):
        with patch.dict(os.environ,{'A9_RELEASE_PRIVATE_ROOT':'/owner-local/scanner-inputs'}):
            self.assertEqual(coordinator_exports.private_root(),Path('/owner-local/scanner-inputs'))
        with patch.dict(os.environ,{},clear=True),patch.object(Path,'home',return_value=Path('/synthetic-home')):
            self.assertEqual(coordinator_exports.private_root(),Path('/synthetic-home/A9'))
            with patch.dict(os.environ,{'A9_RELEASE_PRIVATE_ROOT':''}):
                self.assertEqual(coordinator_exports.private_root(),Path('/synthetic-home/A9'))

    def test_pins_match_independently_recorded_upstream_tar_members(self):
        listing=json.loads((fw.HERE/'notices/public-linux-firmware-members-20250917.json').read_text())
        value=fw.pin()
        self.assertEqual(value['archive_sha256'],listing['archive_sha256'])
        self.assertEqual(value['tag'],listing['tag'])
        def validate(rows):
            for row in rows:
                member=listing['members'][row['upstream']]
                self.assertEqual(row['bytes'],member['bytes'])
                self.assertEqual(row['sha256'],member['sha256'])
                self.assertEqual(set(row['licence_members']),set(member['licence_members']))
        validate(value['files'])
        self.assertEqual(set(value['licence_members']),
            {name for row in value['files'] for name in listing['members'][row['upstream']]['licence_members']})
        # Replay the actual bad pin: both members are60 bytes, so a size-only
        # check or a fixture generated from the pins cannot distinguish them.
        wrong=copy.deepcopy(value['files'])
        row=next(r for r in wrong if r['path'].endswith('/firmware-5.bin'))
        row['upstream']='ath10k/WCN3990/hw1.0/firmware-5.bin'
        with self.assertRaises(AssertionError):validate(wrong)

    def test_three_public_hashes_are_not_owner_inputs_but_stock_sqe_stays_private(self):
        value=fw.pin();self.assertEqual(value['tag'],'20250917')
        self.assertEqual(value['archive_sha256'],'120575b756915a11e736f599316a756b6a29a76d6135ad86208868b21c58fb75')
        self.assertEqual(len(value['files']),3)
        for row in value['files']:
            self.assertEqual(distribution_policy.decision('/'+row['path'])[0],'public-linux-firmware')
            self.assertIsNone(owner_scope.owner_record(row['path'],row['sha256']))
            self.assertNotIn(row['sha256'],owner_scope.denied_hashes())
        self.assertIn('a0e1b583f620fabe32729ce367959d1960638663244d7d0cfc21b9a5215a018b',owner_scope.denied_hashes())
        self.assertEqual(len(owner_scope.catalog()['files']),659)

    def test_fresh_verified_archive_produces_all_aliases_and_whence_notices(self):
        value,payloads,raw=fixture()
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)/'collection'
            with patch.object(fw,'pin',return_value=value),patch.object(fw.urllib.request,'urlopen',return_value=io.BytesIO(raw)) as download:
                receipt=fw.collect(out)
            download.assert_called_once_with(value['url'],timeout=120)
            self.assertTrue(receipt['fresh_upstream_download']);self.assertEqual(receipt['status'],'PASS')
            for row in value['files']:self.assertEqual((out/'files'/row['path']).read_bytes(),payloads[row['upstream']])
            self.assertEqual(set(receipt['texts']),set(value['licence_members'])|{'WHENCE.adreno','WHENCE.ath10k'})
            self.assertNotIn('WHENCE',receipt['texts'])

    def test_bad_archive_hash_is_rejected_before_decoding(self):
        value,_,raw=fixture()
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'bad.tar.xz';path.write_bytes(raw+b'corruption')
            with patch.object(fw.tarfile,'open') as decode:
                with self.assertRaisesRegex(ValueError,'SHA256'):fw.archive_members(path,value)
                decode.assert_not_called()

    def test_upstream_payload_or_whence_licence_mismatch_fails(self):
        value,payloads,raw=fixture()
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'input.tar.xz';path.write_bytes(raw)
            bad=copy.deepcopy(value);bad['files'][0]['sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'exact'):fw.archive_members(path,bad)
        payloads['WHENCE']=payloads['WHENCE'].replace(b'LICENSE.qcom',b'LICENSE.incorrect')
        with self.assertRaisesRegex(ValueError,'licence'):fw.selected_texts(payloads,value)

    def test_member_licence_does_not_match_another_group_in_the_same_stanza(self):
        value,payloads,_=fixture()
        row=next(r for r in value['files'] if r['path'].endswith('/firmware-5.bin'))
        stanza=('Driver: '+row['whence_driver']+'\nFile: '+row['upstream']+
                '\nLicence: Redistributable. See LICENSE.QualcommAtheros_ath10k\n'+
                'File: unrelated/member\nLicence: Redistributable. See LICENSE.qcom and qcom/NOTICE.txt\n').encode()
        with self.assertRaisesRegex(ValueError,'licences'):
            fw.selected_texts({**payloads,'WHENCE':payloads['WHENCE'].split(('Driver: '+row['whence_driver']).encode(),1)[0]+stanza},value)

    def test_imported_full_notices_cover_only_the_exact_public_hashes(self):
        import notice_policy
        value=fw.pin();self.assertEqual(value['licence_status'],'verified-upstream-collection')
        _,texts=notice_policy.text_inputs()
        self.assertEqual(set(value['texts']),{'LICENSE.qcom','qcom/NOTICE.txt','WHENCE.adreno','WHENCE.ath10k'})
        for name,digest in value['texts'].items():
            self.assertEqual(hashlib.sha256(texts['public-linux-firmware/'+name]).hexdigest(),digest)
        for row in value['files']:
            claim=fw.claim('/'+row['path'],row['sha256'])
            self.assertEqual(claim['status'],'covered');self.assertEqual(len(claim['texts']),4)
            with self.assertRaisesRegex(ValueError,'shipping hash'):fw.claim('/'+row['path'],'0'*64)

    def test_accepted_d2_and_owner_public_catalog_agree(self):
        owner=owner_scope.catalog();delta=json.loads((fw.HERE/'notices/owner-delta-h3.json').read_text())
        accepted=owner['accepted_rc1d2'];summary=accepted['summary']
        self.assertEqual(accepted['status'],'PASS');self.assertEqual(accepted,delta['accepted_rc1d2'])
        self.assertEqual(owner['h3_delta_inputs'],74);self.assertEqual(len(delta['files']),74)
        self.assertEqual(summary['fresh_stock_exact'],74);self.assertEqual(summary['full_selection_missing'],0)
        self.assertEqual(summary['full_selection'],owner['selected_owner_inputs'])
        self.assertEqual(summary['combined_individual_installed_exact'],owner['installed_owner_files'])
        self.assertFalse(summary['public_firmware_in_owner_selection'])
        owners={r['path']:r for r in owner['files']}
        for row in delta['files']:
            self.assertIn(row['reference_sha256'],owners[row['path']]['hashes'])
            proof=owners[row['path']]['provenance']['rc1d2']
            self.assertTrue(proof['stock_exact']);self.assertTrue(proof['installed_exact'])
            self.assertNotIn(row['path'],{r['path'] for r in fw.pin()['files']})

    def test_upstream_notice_email_exceptions_are_exact_file_revision_only(self):
        scanner=a.load('firmware_notice_pii',a.KIT/'scripts/release/pii_scan.py')
        scopes=scanner.load_scoped(a.KIT/'scripts/release/scoped-allowlist.json')
        name='scripts/los24/release/notices/texts/public-linux-firmware/qcom/NOTICE.txt'
        data=(a.KIT/name).read_bytes()
        exact=scanner.Scanner([],[],scoped=scopes);exact.scan_bytes(name,data)
        self.assertEqual(exact.findings,[])
        for path,raw in [('unreviewed/NOTICE.txt',data),(name,data+b'\nchanged revision\n')]:
            wrong=scanner.Scanner([],[],scoped=scopes);wrong.scan_bytes(path,raw)
            self.assertTrue(any(row[0]=='email' for row in wrong.findings))

    def test_upstream_version_exception_pins_exact_line_value_path_and_revision(self):
        scanner=a.load('firmware_version_pii',a.KIT/'scripts/release/pii_scan.py')
        scopes=scanner.load_scoped(a.KIT/'scripts/release/scoped-allowlist.json')
        name='scripts/los24/release/notices/texts/public-linux-firmware/WHENCE.ath10k'
        data=(a.KIT/name).read_bytes()
        rows=[r for r in scopes if r['category']=='private-ip' and r['path']==name]
        self.assertEqual(len(rows),1)
        row=rows[0];line=data.decode().splitlines()[row['exported_line_number']-1]
        self.assertEqual(line,row['upstream_line']);self.assertTrue(line.startswith('Version: '))
        version=line.removeprefix('Version: ')
        self.assertEqual(hashlib.sha256(version.encode()).hexdigest(),row['value_sha256'])
        self.assertEqual(a.sha(a.KIT/name),row['file_sha256'])
        self.assertEqual(row['file_sha256'],fw.pin()['texts']['WHENCE.ath10k'])
        plain=scanner.Scanner([],[]);plain.scan_bytes(name,data)
        self.assertEqual([r[0] for r in plain.findings],['private-ip'])
        exact=scanner.Scanner([],[],scoped=scopes);exact.scan_bytes(name,data)
        self.assertEqual(exact.findings,[])
        changed_context=data.replace(line.encode(),('Address: '+version).encode(),1)
        for path,raw in [('unreviewed/WHENCE.ath10k',data),(name,data+b'\nchanged revision\n'),
                         (name,changed_context)]:
            wrong=scanner.Scanner([],[],scoped=scopes);wrong.scan_bytes(path,raw)
            self.assertTrue(any(r[0]=='private-ip' for r in wrong.findings))
        address='.'.join(('192','168','7','9'))
        self.assertFalse(exact.allowed('private-ip',address,'Version: '+address,name,row['file_sha256']))
        self.assertFalse(exact.allowed('email',version,line,name,row['file_sha256']))
        ordinary=scanner.Scanner([],[],scoped=scopes);ordinary.scan_bytes('other.txt',address.encode())
        self.assertTrue(any(r[0]=='private-ip' for r in ordinary.findings))
        denied=scanner.Scanner([],[('deny-version-control',version)],scoped=scopes)
        denied.scan_bytes(name,data)
        self.assertTrue(any(r[0]=='deny-version-control' for r in denied.findings))

    def test_all_public_firmware_notice_texts_have_no_unresolved_pattern_hits(self):
        scanner=a.load('firmware_all_notice_pii',a.KIT/'scripts/release/pii_scan.py')
        scopes=scanner.load_scoped(a.KIT/'scripts/release/scoped-allowlist.json')
        for name,digest in fw.pin()['texts'].items():
            path='scripts/los24/release/notices/texts/public-linux-firmware/'+name
            self.assertEqual(a.sha(a.KIT/path),digest)
            checked=scanner.Scanner([],[],scoped=scopes);checked.scan_bytes(path,(a.KIT/path).read_bytes())
            self.assertEqual(checked.findings,[],name)

    def test_import_reverifies_archive_and_pending_texts_never_grant_pass(self):
        pending=copy.deepcopy(fw.pin());pending['licence_status']='pending-upstream-collection';pending['texts']={}
        with patch.object(fw,'pin',return_value=pending):
            for row in pending['files']:
                self.assertEqual(fw.claim('/'+row['path'],row['sha256'])['status'],'covered-pending-public-linux-firmware')
        value,payloads,raw=fixture();value['licence_status']='pending-upstream-collection';value['texts']={}
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);bundle=root/'bundle';bundle.mkdir();(bundle/'linux-firmware-20250917.tar.xz').write_bytes(raw)
            here=root/'source/scripts/los24/release';(here/'notices').mkdir(parents=True)
            (here/'notices/catalog.json').write_text(json.dumps({'texts':[]}))
            pin=here/'notices/public-linux-firmware.json';pin.write_text(json.dumps(value))
            with patch.object(fw,'HERE',here),patch.object(fw,'PIN',pin):fw.import_bundle(bundle)
            result=json.loads(pin.read_text());self.assertEqual(result['licence_status'],'verified-upstream-collection')
            texts=json.loads((here/'notices/catalog.json').read_text())['texts']
            self.assertEqual(len(texts),4)
            for row in texts:self.assertEqual(a.sha(root/'source'/row['path']),row['sha256'])


if __name__=='__main__':unittest.main()

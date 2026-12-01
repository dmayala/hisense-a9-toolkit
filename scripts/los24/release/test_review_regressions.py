# SPDX-License-Identifier: Apache-2.0
"""Reviewer's seven positive controls, using synthetic values only."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import stat
import struct
import tempfile
import unittest
import zipfile

import artifact_security as security
import artifacts as a
import distribution_policy as policy
import notice_policy
import owner_scope
import plain_boot
import public_filesystem
import public_metadata
import debug_policy
import collect_compliance

STOCK=b'REVIEW_SYNTHETIC_STOCK_PAYLOAD_v1_987654321'
IDENTIFIER=b'REVIEW_SYNTHETIC_UNIT_IDENTIFIER_NOT_REAL'
CATALOG={'files':[{'path':'vendor/fixture','hashes':[hashlib.sha256(STOCK).hexdigest(),owner_scope.EMPTY]}],
         'acquisition':'synthetic review fixture'}
PATTERNS=[('synthetic-unit',IDENTIFIER.lower(),True)]


def fixture_boot(dt_args=b'',entries=None):
    def pad(b): return b+bytes(-len(b)%4)
    args=dt_args+b'\0'
    s=struct.pack('>I',1)+bytes(4)+struct.pack('>I',1)+pad(b'chosen\0')+struct.pack('>III',3,len(args),0)+pad(args)+struct.pack('>III',2,2,9)
    names=b'bootargs\0';off=56
    dtb=struct.pack('>10I',0xd00dfeed,off+len(s)+len(names),off,off+len(s),40,17,16,0,len(names),len(s))+bytes(16)+s+names
    fields=[0]*13;fields[1]=stat.S_IFREG|0o755;fields[4]=1
    ram=gzip.compress(plain_boot.write_cpio(entries or {'init':(fields,b'\x7fELFfixture-selinux_setup')}),mtime=0)
    blobs=[b'fixture-kernel',ram,b'',b'',dtb];header=bytearray(4096)
    header[:8]=b'ANDROID!';struct.pack_into('<I',header,36,4096);struct.pack_into('<I',header,40,2)
    line=b'a9_deadline=0 qcom_pon.beacon=0 enforcing=1 qcom_wdt.a9_guard=0'
    header[64:64+len(line)]=line;body=b''
    for offset,data in zip((8,16,24,1632,1648),blobs):
        struct.pack_into('<I',header,offset,len(data));body+=data+bytes(-len(data)%4096)
    return bytes(header)+body


class ReviewControls(unittest.TestCase):
    def scan(self,root,path,**kwargs):
        work=root/('scan-'+str(len(list(root.glob('scan-*')))));work.mkdir()
        scanner=owner_scope.Scanner(work,value=CATALOG,**kwargs)
        if path.is_dir():scanner.directory(path,path.name)
        else:scanner.file(path)
        return scanner.report()

    def test_1_known_raw_and_zip_tail_refuse_fresh_inventory_excludes_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=root/'raw';raw.write_bytes(STOCK)
            self.assertEqual(self.scan(root,raw)['status'],'FAIL')
            target=root/'tail.zip'
            with zipfile.ZipFile(target,'w') as z:z.writestr('public.txt',b'PUBLIC\n')
            self.assertEqual(self.scan(root,target)['status'],'PASS')
            with target.open('ab') as f:f.write(STOCK)
            with self.assertRaisesRegex(ValueError,'trailing'):self.scan(root,target)
            tree=root/'logical';tree.mkdir();(tree/'allowed').write_bytes(b'PUBLIC\n');(tree/'fixture').write_bytes(STOCK)
            inventory=public_filesystem.logical_inventory(tree,{'fixture'})
            self.assertEqual(set(inventory),{'allowed'})
            # The real allocated-block slack positive control is supplied in
            # native_review_controls.py; it executes the actual fresh builder.

    def test_2_raw_nested_identifier_filename_link_and_final_metadata_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=root/'raw';raw.write_bytes(IDENTIFIER)
            self.assertEqual(self.scan(root,raw,patterns=PATTERNS)['status'],'FAIL')
            archive=root/'identifier.zip'
            with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:z.writestr('config',IDENTIFIER*20)
            self.assertNotIn(IDENTIFIER,archive.read_bytes())
            self.assertEqual(self.scan(root,archive,patterns=PATTERNS)['status'],'FAIL')
            tree=root/'members';tree.mkdir();(tree/IDENTIFIER.decode()).write_bytes(b'public')
            (tree/'link').symlink_to(IDENTIFIER.decode())
            report=self.scan(root,tree,patterns=PATTERNS)
            self.assertEqual(report['status'],'FAIL');self.assertNotIn(IDENTIFIER.decode(),json.dumps(report))
            metadata=root/'owner-restore.json';metadata.write_text(json.dumps({'path':'/owner/'+IDENTIFIER.decode()}))
            archive=root/'final.zip'
            with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:z.write(metadata,metadata.name)
            self.assertEqual(self.scan(root,archive,patterns=PATTERNS)['status'],'FAIL')

    def trees(self,root):
        system=root/'system';vendor=root/'vendor';vendor.mkdir();(system/'system/product/etc').mkdir(parents=True)
        (system/'system/system_ext/etc').mkdir(parents=True)
        (system/'system/build.prop').write_text('ro.build.type=user\nro.build.tags=test-keys\nro.secure=1\nro.adb.secure=1\nro.debuggable=0\n')
        (vendor/'build.prop').write_text('ro.vendor.build.type=user\nro.secure=1\nro.adb.secure=1\nro.debuggable=0\n')
        (system/'system/system_ext/etc/build.prop').write_text('ro.system_ext.build.type=user\n')
        (system/'system/product/etc/build.prop').write_text('ro.product.build.type=user\n')
        return {'system':system,'vendor':vendor}

    def test_3_canonical_product_override_imports_fallback_and_missing_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            trees=self.trees(Path(tmp));system=trees['system']
            self.assertEqual(security.property_defaults(trees)['status'],'PASS')
            product=system/'system/product/etc/build.prop'
            product.write_text('ro.debuggable=1\nro.adb.secure=0\n')
            with self.assertRaisesRegex(ValueError,'insecure'):security.property_defaults(trees)
            product.write_text('import /product/etc/unsafe.prop ro.adb.*\n')
            (product.parent/'unsafe.prop').write_text('ro.adb.secure=0\n')
            with self.assertRaisesRegex(ValueError,'insecure'):security.property_defaults(trees)
            product.unlink();(system/'system/product/build.prop').write_text('ro.product.build.version.sdk=30\n')
            self.assertEqual(security.property_defaults(trees)['status'],'PASS')
            (system/'system/product/build.prop').write_text('ro.product.build.version.sdk=37\n')
            with self.assertRaisesRegex(ValueError,'canonical'):security.property_defaults(trees)
            (system/'system/build.prop').unlink()
            with self.assertRaisesRegex(ValueError,'required'):security.property_defaults(trees)

    def test_4_system_root_ramdisk_and_init_copy_key_locations_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            trees=self.trees(Path(tmp));key=trees['system']/'adb_keys'
            key.write_bytes(b'invalid synthetic placeholder')
            with self.assertRaisesRegex(ValueError,'ADB-key'):security.reject_baked_keys(trees)
            key.unlink();key.symlink_to('/private/renamed-host-key')
            with self.assertRaisesRegex(ValueError,'ADB-key'):security.reject_baked_keys(trees)
            key.unlink();rc=trees['system']/'init.rc';rc.write_text('on boot\n    copy /system/etc/renamed /adb_keys\n')
            with self.assertRaisesRegex(ValueError,'ADB-key'):security.reject_baked_keys(trees)
            rc.unlink();fields=[0]*13;fields[1]=stat.S_IFREG|0o644
            with self.assertRaisesRegex(ValueError,'ramdisk'):security.reject_baked_keys(trees,fixture_boot(entries={'adb_keys':(fields,b'placeholder')}))

    def test_5_dt_trial_flags_conflict_with_secure_primary_in_both_gates(self):
        boot=fixture_boot(b'enforcing=0 a9_deadline=180 qcom_pon.beacon=1 a9ml.deadman=1')
        with self.assertRaisesRegex(ValueError,'argument'):security.validate_boot_arguments(boot)
        self.assertEqual(debug_policy.inventory({},boot)['status'],'FAIL')
        self.assertTrue(security.validate_boot_arguments(fixture_boot(b'a9ml.deadman=0')))

    def test_6_restore_public_schema_drops_acquisition_paths(self):
        value=public_metadata.restore_manifest({'images':{},'inputs':{},'input_paths':{'vendor':'/owner/'+IDENTIFIER.decode()}},'base','inventory',[],{})
        self.assertNotIn('input_paths',json.dumps(value));self.assertNotIn(IDENTIFIER.decode(),json.dumps(value))
        clean=public_metadata.portable({'source':'/home/owner/phone-backup/vendor.img','license':'Apache-2.0'})
        self.assertNotIn('/home/',json.dumps(clean));self.assertEqual(clean['license'],'Apache-2.0')

    def test_7_empty_wifi_apex_decoded_tree_and_partial_inventory_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);vendor=root/'vendor';folder=vendor/'etc/a9-wifi/session/tools';folder.mkdir(parents=True)
            (folder.parent/'manifest.json').write_text(json.dumps({'mode':'autonomous-daily','syscall_tracing':False,'trial_lifetime':False,'post_run_full_trace_audit':False,'files':{}}))
            (folder/'SHA256SUMS').write_text('')
            with self.assertRaisesRegex(ValueError,'inventory'):security.wifi_inventory(vendor)
            with self.assertRaisesRegex(ValueError,'empty'):notice_policy.verify_apex_notices([])
            with self.assertRaisesRegex(ValueError,'empty'):security.require_apex_payloads({},[])
            empty=root/'empty';empty.mkdir()
            with self.assertRaisesRegex(ValueError,'empty'):self.scan(root,empty)
            scanner=owner_scope.Scanner(root,value=CATALOG)
            self.assertEqual(scanner.report()['status'],'FAIL')
            with self.assertRaisesRegex(ValueError,'empty'):security.installed_apex({'system':empty})
            archive=root/'empty.zip'
            with zipfile.ZipFile(archive,'w'):pass
            with self.assertRaisesRegex(ValueError,'empty'):self.scan(root,archive)

    def test_h3_618_exclusive_pending_policy_and_empty_file_rule(self):
        value=json.loads(policy.POLICY.read_text());rows=value['files']
        self.assertEqual(len(rows),618);self.assertEqual(len({r['path'] for r in rows}),618)
        self.assertEqual(value['counts'],{'gpl-via-rc1g':121,'los24-compliance':259,'owner-supplied':74,'project-apache':140,'public-linux-firmware':3,'unclassified':21})
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/'empty';p.write_bytes(b'')
            self.assertEqual(self.scan(root,p)['status'],'PASS')
            scanner=owner_scope.Scanner(root,value=CATALOG);scanner.file(p,'vendor/fixture')
            self.assertEqual(scanner.report()['status'],'FAIL')
        self.assertTrue(all(r['status']=='covered-pending-RC1-G' for r in rows if r['bucket']=='gpl-via-rc1g'))

    def test_h3_owner_delta_binds_d_selection_and_f_extra_sources(self):
        device=a.KIT.parent/'device'
        delta=json.loads((a.KIT/'scripts/los24/release/notices/owner-delta-h3.json').read_text())
        source_map=json.loads((device/'proprietary/rc1h3-owner-inputs.json').read_text())
        selected={line.split(';')[0].strip() for line in (device/'proprietary-files.txt').read_text().splitlines()
                  if line.strip() and not line.lstrip().startswith('#')}
        self.assertEqual(len(delta['files']),74);self.assertEqual(len(selected),659)
        self.assertEqual({r['path'] for r in delta['files']},{r['path'] for r in source_map['files']})
        self.assertTrue({r['path'] for r in delta['files']}<=selected)
        extractor=a.load('h3_d_owner_candidates',device/'extract-files.py')
        for row in source_map['files']:
            self.assertEqual(list(extractor.source_candidates(row['path']))[:len(row['source_candidates'])],row['source_candidates'])
        # F now supplies all already-backed-up compatibility partitions. No
        # new phone capture behavior is needed; this is an offline source path.
        self.assertIn("for partition in ('system', 'product', 'system_ext')",(a.KIT/'scripts/los24/owner-install/unpack-owner.py').read_text())

    def test_h3_compliance_uses_real_metadata_and_preview_never_claims_production(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);meta=root/'meta_lic'
            meta.write_text('module_name: "libfixture"\nlicense_kinds: "SPDX-license-identifier-Apache-2.0"\nlicense_texts: "LICENSE"\ninstalled: "out/vendor/lib64/libfixture.so"\ndeps {\n  file: "out/dep/meta_lic"\n}\n')
            parsed=collect_compliance.metadata(meta)
            self.assertEqual(parsed['module_name'],['libfixture']);self.assertEqual(parsed['deps'],['out/dep/meta_lic'])
            self.assertEqual(parsed['metadata_sha256'],a.sha(meta))
        receipt=json.loads((a.KIT/'scripts/los24/release/notices/los24-compliance.json').read_text())
        self.assertEqual(receipt['status'],'PREVIEW')
        row=next(r for r in policy.policy()['files'] if r['bucket']=='los24-compliance')
        self.assertEqual(policy.claim(row['path'],row['sha256'])['status'],'covered-pending-LOS24-compliance')


if __name__=='__main__':unittest.main()

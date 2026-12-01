"""Five focused H2 groups: public boundary, owner NOTICE scope, r7 retirement."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import artifacts as a
import notice_policy as notices
import owner_scope as owner
import retire_strace

R7 = Path('/home/user/A9-build/los24-rc1/byakuya/assembly-fb2cb8c78ef9/attempts/attempt-heoctw8c/final-tree')


class OwnerScope(unittest.TestCase):
    def test_real_inventory_has_both_forms_and_excludes_stock_aliases(self):
        value = owner.catalog()
        self.assertEqual(len(value['files']), 659)
        rows = {r['path']:r for r in value['files']}
        boot = rows['vendor/bin/hw/android.hardware.boot@1.1-service']
        self.assertIn('26ba1e7e1e60491e4bbc203187bf6590a5206206ea73fbc88531bb556b02196a', boot['hashes'])
        self.assertIn('aaa8de53e4abedf2b785bfc2ba9b23cd08dfcc1c743d1ab02126605fa10f63bb', boot['hashes'])
        digest = a.sha(R7/'lib64/libqtikeymaster4.so')
        self.assertEqual(owner.owner_record('arbitrary/new/name', digest)['status'], 'owner-supplied')
        self.assertNotIn(owner.EMPTY, owner.denied_hashes())

    def test_renamed_compressed_members_fail_and_metadata_hash_strings_pass(self):
        raw, transformed = b'owner source fixture', b'owner transformed fixture'
        digest = lambda b: hashlib.sha256(b).hexdigest()
        value = {'files':[{'path':'vendor/owner','hashes':[digest(raw),digest(transformed)]}], 'acquisition':'fixture'}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); work = root/'work'; work.mkdir()
            target = io.BytesIO()
            with tarfile.open(fileobj=target,mode='w') as tar:
                info=tarfile.TarInfo('unrelated.so');info.size=len(transformed)
                tar.addfile(info,io.BytesIO(transformed))
            archive=root/'public.zip'
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('nested.gz',gzip.compress(target.getvalue()))
                z.writestr('renamed',raw)
                z.writestr('provenance.json',json.dumps({'source_sha256':digest(raw)}))
            scanner=owner.Scanner(work,value=value);scanner.file(archive)
            self.assertEqual(len(scanner.hits),2)
            self.assertEqual(scanner.report()['status'],'FAIL')
            clean=root/'metadata.json';clean.write_text(json.dumps({'source_sha256':digest(raw)}))
            scanner=owner.Scanner(work,value=value);scanner.file(clean)
            self.assertEqual(scanner.report()['status'],'PASS')

    def test_opaque_payload_or_unextracted_filesystem_is_not_a_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);work=root/'work';work.mkdir();p=root/'blob'
            for data in (b'CrAU'+bytes(40), bytes(1080)+b'\x53\xef'+bytes(100), b'PKinvalid'):
                p.write_bytes(data)
                with self.assertRaises(ValueError):owner.Scanner(work).file(p)

    def test_owner_files_do_not_need_our_notice_but_public_files_do(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'etc').mkdir();(root/'bin').mkdir()
            (root/'etc/NOTICE.xml.gz').write_bytes((R7/'etc/NOTICE.xml.gz').read_bytes())
            stock=(R7/'lib64/libqtikeymaster4.so').read_bytes()
            (root/'bin/new-alias').write_bytes(stock)
            (_,report)=notices.vendor_delta(root,{},set())
            row=next(r for r in report['files'] if r['path']=='/vendor/bin/new-alias')
            self.assertEqual(row['status'],'owner-supplied');self.assertFalse(row['redistributed'])
            self.assertNotIn(row['path'],report['unresolved'])
            (root/'bin/public-helper').write_bytes(b'public unqualified helper')
            (_,report)=notices.vendor_delta(root,{},set())
            self.assertIn('/vendor/bin/public-helper',report['unresolved'])
            self.assertEqual(report['status'],'INCOMPLETE')

    def test_strace_retirement_is_atomic_and_preserves_lifetime_and_regulatory_code(self):
        changed={};removed=retire_strace.delta(R7,changed)
        self.assertEqual(removed,[retire_strace.PREFIX+'strace'])
        ctl=changed[retire_strace.PREFIX+'coordinator-target.sh'].decode()
        starter=changed['bin/a9ml-wifi-session.sh'].decode()
        self.assertNotIn('strace',ctl+starter)
        for literal in ('/vendor/bin/a9-wifi-lifetime','reg set','mutable_gate','observe()'):
            self.assertIn(literal,ctl)
        lock=json.loads(changed[retire_strace.PREFIX+'coordinator-tools.lock.json'])
        self.assertEqual([r['name'] for r in lock['tools']],['iw'])
        manifest=json.loads(changed['etc/a9-wifi/session/manifest.json'])
        for member,digest in manifest['files'].items():
            if member in changed:self.assertEqual(hashlib.sha256(changed[member]).hexdigest(),digest)
        for name in ('bin/a9ml-wifi-session.sh',retire_strace.PREFIX+'coordinator-target.sh'):
            with tempfile.NamedTemporaryFile() as f:
                f.write(changed[name]);f.flush();subprocess.run(['bash','-n',f.name],check=True)


if __name__ == '__main__':unittest.main()

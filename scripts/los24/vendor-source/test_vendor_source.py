# SPDX-License-Identifier: Apache-2.0
import base64
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stderr
import io
import sys
sys.dont_write_bytecode=True
import assemble
import inventory
import coordinator_preflight

HERE=Path(__file__).resolve().parent


def metadata(kind='file',data=b'output'):
    result={'kind':kind,'mode':'0755' if kind=='directory' else '0644',
        'uid':0,'gid':2000,'xattrs':{'security.selinux':base64.b64encode(b'u:object_r:vendor_file:s0\0').decode()}}
    if kind=='file':result.update(sha256=hashlib.sha256(data).hexdigest(),size=len(data))
    return result


class VendorSource(unittest.TestCase):
    def test_native_metadata_framing_and_modes_are_not_host_metadata(self):
        text='''debugfs 1.47
debugfs: stat /
Inode: 2 Type: directory Mode: 0755
User: 0 Group: 2000 Links: 2
debugfs: ea_list /
Extended attributes:
  security.selinux (26) = "opaque"
debugfs: stat /bin
Inode: 3 Type: directory Mode: 0750
User: 1000 Group: 1001 Links: 2
debugfs: ea_list /bin
'''
        rows=inventory.parse_batch(text)
        self.assertEqual(inventory.parse_stat(rows['stat','bin'])['uid'],1000)
        self.assertEqual(inventory.parse_stat(rows['stat','bin'])['mode'],'0750')
        with self.assertRaises(ValueError):inventory.parse_stat('Inode: 2')
        with self.assertRaises(ValueError):inventory.safe('../payload')
        with self.assertRaises(ValueError):inventory.parse_batch(text+text)
        self.assertEqual(inventory.safe('bin/['),'bin/[')
        bracket=inventory.parse_batch('debugfs: stat /bin/[\nsymlink metadata\ndebugfs: ea_list /bin/[\n')
        self.assertIn(('stat','bin/['),bracket)
        for unsafe in ('bin/[[','bin/]','etc/[','bin/[x','../bin/[','bin/[;stat /'):
            with self.assertRaises(ValueError):inventory.safe(unsafe)
        common=['preflight','--debugfs','/unused','--mke2fs','/unused','--e2fsck','/unused','--out','/unused']
        for extra,message in ((['--reference-inventory',str(coordinator_preflight.FAILED_REFERENCE_R1)],'r1 failed'),
                              ([],str(coordinator_preflight.REFERENCE_R2))):
            stderr=io.StringIO()
            with mock.patch.object(sys,'argv',common+extra), mock.patch.object(Path,'is_file',return_value=False), \
                 mock.patch.object(assemble,'fresh') as fresh, mock.patch.object(coordinator_preflight.subprocess,'run') as run, \
                 redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as failure:coordinator_preflight.main()
                self.assertEqual(failure.exception.code,2);fresh.assert_not_called();run.assert_not_called()
            self.assertIn(message,stderr.getvalue())

    def test_missing_producer_refuses_staging_and_exact_receipt_allows_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            work=Path(tmp);source=work/'source';source.mkdir();(source/'file').write_bytes(b'output')
            before=metadata();reference={'image_sha256':'synthetic','image_bytes':4096*64,
                'files':{'':metadata('directory'),'file':before}}
            catalog={'files':{'vendor/file':{'reference_sha256':before['sha256'],'producer_kinds':['los']}}}
            first=work/'first';first.mkdir()
            plan=assemble.plan(reference,catalog,{},first,{})
            self.assertEqual(len(plan['missing_producers']),1)
            with self.assertRaises(ValueError):assemble.stage(plan,work/'refused')
            self.assertFalse((work/'refused').exists())
            receipt={'kind':'los','status':'PASS','files':{'vendor/file':{'source':'file','sha256':before['sha256'],'module':'explicit-module'}},
                'provenance':{'source_lock_sha256':'synthetic','recipe_sha256':'synthetic','native_build_receipt_sha256':'synthetic'}}
            path=work/'receipt.json';inventory.save(path,receipt)
            binding={'native':{'root':str(source),'receipt':str(path),'receipt_sha256':inventory.sha(path)}}
            second=work/'second';second.mkdir();plan=assemble.plan(reference,catalog,binding,second,{})
            self.assertEqual(plan['status'],'PASS');assemble.stage(plan,work/'tree')
            self.assertEqual((work/'tree/file').read_bytes(),b'output')
            mountinfo='1 0 8:1 / / rw - ext4 /dev/local rw\n2 1 0:3 / /share/build rw - nfs4 server:/build rw\n'
            self.assertEqual(assemble.filesystem_type('/home/local/staging',mountinfo),'ext4')
            self.assertEqual(assemble.filesystem_type('/share/build/work',mountinfo),'nfs4')
            local=work/'local';output=work/'blocked-output';output.mkdir()
            with mock.patch.dict(assemble.os.environ,{'A9_VENDOR_LOCAL_WORK_ROOT':str(local)}), \
                 mock.patch.object(assemble,'filesystem_type',return_value='nfs4'):
                with self.assertRaisesRegex(ValueError,'local filesystem'):
                    assemble.local_workspace(plan,output)
            self.assertFalse(local.exists())
            # NFS ACL inheritance must stop before image creation/mke2fs;
            # the generated local tree remains identifiable for diagnosis.
            with mock.patch.dict(assemble.os.environ,{'A9_VENDOR_LOCAL_WORK_ROOT':str(local)}), \
                 mock.patch.object(assemble,'filesystem_type',return_value='ext4'), \
                 mock.patch.object(assemble.shutil,'disk_usage',return_value=mock.Mock(free=100*1024**3)), \
                 mock.patch.object(assemble.os,'listxattr',side_effect=lambda path,follow_symlinks: ['system.nfs4_acl'] if Path(path).name=='file' else []), \
                 mock.patch.object(assemble.subprocess,'run') as native:
                with self.assertRaisesRegex(ValueError,'undeclared staged xattr.*system.nfs4_acl'):
                    assemble.build(plan,output,Path('/unused'),Path('/unused'),Path('/unused'))
                native.assert_not_called()
            self.assertFalse((output/'vendor.img').exists())
            owner=assemble.load(output/'local-workspace.json')
            self.assertTrue(Path(owner['source_tree']).is_relative_to(local))
            self.assertTrue((Path(owner['source_tree'])/'file').is_file())
            with mock.patch.object(assemble.os,'listxattr',return_value=['security.selinux']), \
                 mock.patch.object(assemble.os,'getxattr',return_value=b'wrong-host-label'):
                with self.assertRaisesRegex(ValueError,'differs from manifest'):
                    assemble.check_staged_xattrs(plan,work/'tree')
            (source/'file').write_bytes(b'changed')
            with self.assertRaises(ValueError):assemble.stage(plan,work/'changed')

    def test_path_and_symlink_and_metadata_injection_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inside=root/'inside';inside.mkdir();outside=root/'outside';outside.write_text('private')
            (inside/'alias').symlink_to(outside)
            with self.assertRaises(ValueError):assemble.contained(inside,'alias')
            rows={'':metadata('directory'),'alias':dict(metadata('symlink'),target='/outside'),
                'alias/child':metadata()}
            with self.assertRaises(ValueError):assemble.validate_rows(rows)
            rows={'':metadata('directory'),'file':dict(metadata(),uid='0\nsif / mode 0777')}
            with self.assertRaises(ValueError):assemble.validate_rows(rows)
            rows={'':metadata('directory'),'file':dict(metadata(),mode='0644\nrm /file')}
            with self.assertRaises(ValueError):assemble.validate_rows(rows)

    def test_capabilities_and_changed_native_output_need_exact_explanations(self):
        before=metadata();after=dict(before,xattrs=dict(before['xattrs'],**{'security.capability':base64.b64encode(b'capability').decode()}))
        report=assemble.compare({'file':before},{'file':after},{})
        self.assertEqual(report['status'],'FAIL')
        exception={'file':{'before':before,'after':after,'reason':'specific capability change'}}
        self.assertEqual(assemble.compare({'file':before},{'file':after},exception)['status'],'PASS')
        altered=dict(after,gid=2001)
        self.assertEqual(assemble.compare({'file':before},{'file':altered},exception)['status'],'FAIL')
        native={'files':{'vendor/file':{'bucket':'LOS'}}}
        self.assertEqual(assemble.known_differences({'logical_comparison':report},native),{})

    def test_real_catalog_is_exhaustive_and_published_sources_are_exact(self):
        catalog=assemble.load(HERE/'producer-catalog.json')
        self.assertEqual(len(catalog['files']),1436);self.assertEqual(catalog['unexplained_paths'],[])
        firmware=[name for name,row in catalog['files'].items() if row['bucket']=='public-linux-firmware']
        self.assertEqual(len(firmware),3)
        self.assertEqual(catalog['files']['vendor/lib64/libdiag.so']['bucket'],'owner')
        self.assertEqual(catalog['files']['vendor/lib64/libqtikeymaster4.so']['bucket'],'owner')
        for name,row in catalog['files'].items():
            if row['bucket']=='repo':
                path=HERE/'integration'/name.removeprefix('vendor/')
                self.assertEqual(inventory.sha(path),row['source_sha256'])
                self.assertNotIn(path.read_bytes()[:4],(b'\x7fELF',b'PK\x03\x04'))
        properties=catalog['files']['vendor/build.prop']
        data=assemble.generated({'producer':properties['generated']})
        for name in ('ro.debuggable','ro.secure','ro.adb.secure','ro.force.debuggable','rild.libpath','persist.bluetooth.system_audio_hal.enabled'):
            self.assertNotIn((name+'=').encode(),data)
        self.assertIn(b'ro.vendor.build.type=user\n',data)
        self.assertNotIn(b'persist.sys.usb.config=',data)


if __name__=='__main__':unittest.main()

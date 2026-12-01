# SPDX-License-Identifier: Apache-2.0
"""Five source-only groups. No real target archive/readelf/compiler invocation."""
import copy
import importlib.util
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
import zipfile

import inventory
import prepared_abi as prepared


def meta(kind,**kw):
    return dict(kind=kind,mode='0755' if kind=='directory' else '0644',uid=0,gid=0,xattrs={},**kw)


def symbols_module():
    path=Path(__file__).resolve().parents[2]/'mainline/android/check-vendor-symbols.py'
    spec=importlib.util.spec_from_file_location('prepared_source_symbol_fixture',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


class PreparedABI(unittest.TestCase):
    def test_bundled_platform_partitions_and_bound_apex_contexts(self):
        class Mounts:
            def __init__(self):self.mounts={}
            def mount(self,path,tree):self.mounts[path]=tree
        for bundled in (False,True):
            buffer=io.BytesIO()
            with zipfile.ZipFile(buffer,'w') as archive:
                archive.writestr('SYSTEM/build.prop','ro.test=1')
                for split,nested in [('SYSTEM_EXT','SYSTEM/system_ext'),('PRODUCT','SYSTEM/product')]:
                    archive.writestr((nested if bundled else split)+'/lib64/test.so',b'provider')
            with zipfile.ZipFile(io.BytesIO(buffer.getvalue())) as archive:
                fs=Mounts();prepared.mount_platform(fs,archive)
                self.assertEqual(fs.mounts['/system_ext'].read('/lib64/test.so'),b'provider')
                self.assertEqual(fs.mounts['/product'].read('/lib64/test.so'),b'provider')
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,'w') as archive:
            for n in ['SYSTEM/build.prop','SYSTEM_EXT/a','SYSTEM/system_ext/a','PRODUCT/a']:archive.writestr(n,b'x')
        with zipfile.ZipFile(io.BytesIO(buffer.getvalue())) as archive:
            with self.assertRaisesRegex(ValueError,'unique platform'):prepared.mount_platform(Mounts(),archive)
        root='/apex/com.android.hardware.audio/bin/hw/service'
        self.assertEqual(prepared.root_contexts(root,{'path':root},{},{},{},['/apex/com.android.hardware.audio']),[()])
        with self.assertRaisesRegex(ValueError,'unknown Android'):
            prepared.root_contexts(root,{'path':root},{},{},{},['/apex/other'])

    def test_real_bionic_ifunc_columns(self):
        module=symbols_module()
        text=(Path(__file__).parent/'testdata/readelf-bionic-ifunc.txt').read_text()
        defined,strong,weak=module.symbols(text)
        for name in ['memcpy','memset','strlen','memchr']:
            self.assertIn((name,'LIBC'),defined);self.assertIn((name,None),defined)
        imported='1: 0000000000000000 0 <OS specific>: 10 GLOBAL DEFAULT UND memcpy@LIBC (2)\n'
        self.assertEqual(module.symbols(imported)[1],{('memcpy','LIBC')})

    def test_virtual_vendor_uses_qualified_payload_not_reference(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);payload=root/'payload';payload.write_bytes(b'qualified source payload fixture')
            receipt=root/'receipt';receipt.write_text(json.dumps({'kind':'repo','status':'PASS','provenance':{'source_lock_sha256':'a'*64,'recipe_sha256':'b'*64},'files':{'vendor/source':{'source':'payload','sha256':inventory.sha(payload)}}}))
            bindings={'source':{'root':str(root),'receipt':str(receipt),'receipt_sha256':inventory.sha(receipt)}}
            reference={'files':{'':meta('directory'),'source':meta('file',sha256='c'*64),'alias':meta('symlink',target='/vendor/source'),'etc':meta('directory'),'etc/NOTICE.xml.gz':meta('file',sha256='d'*64),'empty':meta('file',sha256=inventory.hashlib.sha256(b'').hexdigest())}}
            catalog={'files':{'vendor/source':{'reference_sha256':'c'*64,'producer_kinds':['repo']},'vendor/etc/NOTICE.xml.gz':{'reference_sha256':'d'*64,'producer_kinds':['repo']},'vendor/empty':{'reference_sha256':inventory.hashlib.sha256(b'').hexdigest(),'bucket':'generated-empty'}}}
            tree=prepared.VendorTree(reference,catalog,bindings)
            self.assertEqual(tree.read('/source'),payload.read_bytes());self.assertEqual(tree.info('/alias'),('link','/vendor/source'));self.assertEqual(tree.read('/empty'),b'');self.assertEqual(set(tree.exclusions),{prepared.NOTICE})
            with self.assertRaises(ValueError):prepared.VendorTree(reference,catalog,dict(bindings,duplicate=bindings['source']))
            payload.write_bytes(b'mutated')
            with self.assertRaises(ValueError):tree.read('/source')

    def test_platform_zip_virtual_paths_symlinks_and_duplicates(self):
        def source(rows):
            raw=io.BytesIO()
            with zipfile.ZipFile(raw,'w') as z:
                for info,data in rows:z.writestr(info,data)
            return zipfile.ZipFile(io.BytesIO(raw.getvalue()))
        link=zipfile.ZipInfo('SYSTEM/lib64/alias');link.external_attr=(stat.S_IFLNK|0o777)<<16
        with source([('SYSTEM/lib64/source',b'public platform source fixture'),(link,b'source')]) as z:
            tree=prepared.ZipPartition(z,'SYSTEM');self.assertEqual(tree.info('/lib64/alias'),('link','source'));self.assertEqual(tree.names('/lib64'),['alias','source'])
        with source([('SYSTEM/../outside',b'x')]) as z:
            with self.assertRaises(ValueError):prepared.ZipPartition(z,'SYSTEM')
        with source([(link,b'source'),('SYSTEM/lib64/alias/child',b'x')]) as z:
            with self.assertRaises(ValueError):prepared.ZipPartition(z,'SYSTEM')

    def test_unknown_private_context_refuses_and_explicit_init_context_is_used(self):
        root='/vendor/lib64/private/libprovider.so';row={'path':root}
        with self.assertRaises(ValueError):prepared.root_contexts(root,row,{}, {}, {})
        configs={'service':{'exe':'/vendor/bin/service','paths':['/vendor/lib64/private']}}
        private={root:[configs['service']]}
        self.assertEqual(prepared.root_contexts(root,row,configs,private,{}),[('/vendor/lib64/private',)])
        with self.assertRaises(ValueError):prepared.root_contexts(root,row,{}, {}, {root:'missing-service'})

    def test_existing_strong_symbol_version_closure_and_weak_semantics(self):
        module=symbols_module();root='/vendor/lib64/libconsumer.so';provider='/vendor/lib64/libprovider.so'
        def row(path,needed,defined=(),strong=(),weak=()):
            return {'path':path,'abi':(2,183),'needed':needed,'runpath':[],'symbols':(set(defined),set(strong),set(weak)),'global_unversioned':set(),'version_definitions':{'V1','V2'}}
        objects={root:row(root,['libprovider.so'],strong=[('symbol','V1')],weak=[('optional',None)]),provider:row(provider,[],defined=[('symbol','V1')])}
        class FS:
            platform_apexes=[]
            def locate(self,path):return (path,None,None,'file') if path in objects else None
        class Audit(module.Audit):
            def elf(self,path):return objects.get(path)
        audit=Audit(FS(),Path('/unused-source-fixture'),[],Path('/never-executed-readelf'))
        result=audit.check_symbols(root,[]);self.assertEqual(result['unresolved_strong'],0);self.assertEqual(result['unresolved_weak'],1)
        objects[root]['symbols']=(set(),{('symbol','V2')},set());audit.failures=[];audit.edges=[]
        self.assertEqual(audit.check_symbols(root,[])['unresolved_strong'],1)
        self.assertEqual(audit.failures[0]['version'],'V2')

    def test_layout_completion_or_frozen_control_failure_is_not_compatibility(self):
        with self.assertRaises(prepared.Pending):prepared.validate({}, {})
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);receipt=root/'receipt.json';receipt.write_text(json.dumps({'status':'PASS','restored_shared_sources':False,'plan_sha256':'a'*64}))
            plan=root/'plan.json';plan.write_text('{}')
            profile={'native_batch3':{'plan':{'path':str(plan),'sha256':inventory.sha(plan)},'receipt':str(receipt)}}
            with self.assertRaisesRegex(ValueError,'restored combined native'):prepared.layout(profile,{})
            profile['native_batch3']['plan']['sha256']='f'*64
            with self.assertRaisesRegex(ValueError,'pinned regular'):prepared.layout(profile,{})

if __name__=='__main__':unittest.main(verbosity=2)

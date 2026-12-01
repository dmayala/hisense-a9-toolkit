# SPDX-License-Identifier: Apache-2.0
import hashlib
import json
from pathlib import Path
import stat
import struct
import subprocess
import tempfile
import unittest
import warnings
import zipfile
import host_tools
import inventory
import los_outputs
from manifest_inputs import ManifestInputs


def git(root,*args):
    return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.DEVNULL).decode().strip()


def project(root):
    repo=root/'prebuilts/vndk/v33';repo.mkdir(parents=True);git(repo,'init','-q')
    (repo/'libtest.so').write_bytes(b'pinned upstream library');git(repo,'add','libtest.so')
    git(repo,'-c','user.name=A9 test','-c','user.email=dmayala@users.noreply.github.com','commit','-qm','fixture')
    revision=git(repo,'rev-parse','HEAD');manifest=root/'manifest.xml'
    manifest.write_text('<manifest><project path="prebuilts/vndk/v33" name="vndk" revision="'+revision+'"/></manifest>')
    return repo,manifest,revision


def elf(deps=()):
    data=bytearray(2048);data[:6]=b'\x7fELF\x02\x01';struct.pack_into('<H',data,18,62)
    struct.pack_into('<Q',data,40,1024);struct.pack_into('<HHH',data,58,64,3,0)
    names=b'\0';entries=[]
    for dep in deps:entries.append((1,len(names)));names+=dep.encode()+b'\0'
    entries.append((0,0));data[64:64+len(names)]=names
    for i,row in enumerate(entries):struct.pack_into('<qQ',data,256+i*16,*row)
    rows=[(0,0,0,0,0,0,0,0,0,0),(0,3,0,0,64,len(names),0,0,1,0),
        (0,6,0,0,256,len(entries)*16,1,0,8,16)]
    for i,row in enumerate(rows):struct.pack_into('<IIQQQQIIQQ',data,1024+i*64,*row)
    return data


def tools_zip(root,extra=None):
    path=root/'otatools.zip'
    with zipfile.ZipFile(path,'w') as z:
        for name in host_tools.TOOLS:z.writestr('bin/'+name,elf(('libtest.so','ld-linux-x86-64.so.2')))
        z.writestr('lib64/libtest.so',elf())
        z.writestr('lib64/ld-linux-x86-64.so.2',elf())
        z.writestr('bin/unrelated',b'not selected')
        if extra:extra(z)
    return {'path':str(path),'sha256':inventory.sha(path)}


class QualifiedInputs(unittest.TestCase):
    def test_manifest_project_commit_blob_and_recorded_file_hash_are_required(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);repo,manifest,revision=project(root)
            inputs=ManifestInputs(root,manifest,inventory.sha(manifest));row=inputs.describe(repo/'libtest.so')
            self.assertEqual(row['project_path'],'prebuilts/vndk/v33');self.assertEqual(row['project_revision'],revision)
            self.assertEqual(row['file_sha256'],inventory.sha(repo/'libtest.so'))
            (repo/'libtest.so').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'input changed'):inputs.verify()
            with self.assertRaisesRegex(ValueError,'pinned Git blob'):ManifestInputs(root,manifest,inventory.sha(manifest)).describe(repo/'libtest.so')
            (repo/'untracked').write_bytes(b'x')
            with self.assertRaisesRegex(ValueError,'tracked pinned'):ManifestInputs(root,manifest,inventory.sha(manifest)).describe(repo/'untracked')
            git(repo,'add','libtest.so');git(repo,'-c','user.name=A9 test','-c','user.email=dmayala@users.noreply.github.com','commit','-qm','changed')
            with self.assertRaisesRegex(ValueError,'revision differs'):ManifestInputs(root,manifest,inventory.sha(manifest)).describe(repo/'libtest.so')

    def test_materialized_lfs_payload_is_bound_to_the_manifest_pointer(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);repo,manifest,_=project(root);payload=b'materialized upstream payload'
            pointer=('version https://git-lfs.github.com/spec/v1\noid sha256:'+hashlib.sha256(payload).hexdigest()+'\nsize '+str(len(payload))+'\n').encode()
            f=repo/'lfs.so';f.write_bytes(pointer);git(repo,'add','lfs.so')
            git(repo,'-c','user.name=A9 test','-c','user.email=dmayala@users.noreply.github.com','commit','-qm','LFS pointer')
            revision=git(repo,'rev-parse','HEAD');manifest.write_text('<manifest><project path="prebuilts/vndk/v33" revision="'+revision+'"/></manifest>')
            f.write_bytes(payload);row=ManifestInputs(root,manifest,inventory.sha(manifest)).describe(f)
            self.assertEqual(row['payload'],'verified Git LFS object');f.write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError,'LFS payload changed'):ManifestInputs(root,manifest,inventory.sha(manifest)).describe(f)

    def test_other_roots_symlink_escapes_and_unpinned_manifest_refuse(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);repo,manifest,revision=project(root);other=root/'private-cache';other.write_bytes(b'old')
            inputs=ManifestInputs(root,manifest,inventory.sha(manifest))
            with self.assertRaisesRegex(ValueError,'outside'):inputs.describe(other)
            (repo/'escape').symlink_to(other)
            with self.assertRaisesRegex(ValueError,'outside'):inputs.describe(repo/'escape')
            with self.assertRaisesRegex(ValueError,'manifest changed'):ManifestInputs(root,manifest,'0'*64)
            manifest.write_text('<manifest><project name="vndk" path="prebuilts/vndk/v33" revision="main"/></manifest>')
            with self.assertRaisesRegex(ValueError,'unpinned'):ManifestInputs(root,manifest,inventory.sha(manifest))

    def test_soong_source_project_input_retains_qualified_root_and_provenance(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);repo,manifest,revision=project(root);build=root/'out'
            meta=build/'soong/.intermediates/libtest/android_vendor_arm64_shared/meta_lic';meta.parent.mkdir(parents=True)
            meta.write_text('license_conditions: "notice"\nbuilt: "prebuilts/vndk/v33/libtest.so"\n')
            (build/'soong/Android-lineage_a9_gsi.mk').write_text('include $(CLEAR_VARS)\nLOCAL_MODULE := libtest\nLOCAL_SOONG_LICENSE_METADATA := '+str(meta)+'\n')
            catalog={'files':{'vendor/lib64/libtest.so':{'bucket':'LOS','module':'libtest'}}}
            refused,missing,_=los_outputs.resolve(root,build,catalog)
            self.assertFalse(refused);self.assertEqual(len(missing),1)
            result,missing,_=los_outputs.resolve(root,build,catalog,manifest=ManifestInputs(root,manifest,inventory.sha(manifest)))
            self.assertFalse(missing);row=result['vendor/lib64/libtest.so'];self.assertEqual(row['producer_root'],str(repo))
            self.assertEqual(row['source'],'libtest.so');self.assertEqual(row['manifest_input']['project_revision'],revision)
            self.assertEqual(row['sha256'],row['manifest_input']['file_sha256'])

    def test_android_apex_link_is_refused_while_actual_built_output_can_be_selected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);build=root/'out';native=build/'obj/libtest.so';native.parent.mkdir(parents=True);native.write_bytes(b'fresh')
            link=build/'system/libtest.so';link.parent.mkdir();link.symlink_to('/apex/not-a-host-input/libtest.so')
            meta=build/'soong/.intermediates/libtest/android_vendor_arm64_shared/meta_lic';meta.parent.mkdir(parents=True)
            meta.write_text('installed: "'+str(link)+'"\nbuilt: "'+str(native)+'"\n')
            (build/'soong/Android-lineage_a9_gsi.mk').write_text('include $(CLEAR_VARS)\nLOCAL_MODULE := libtest\nLOCAL_SOONG_LICENSE_METADATA := '+str(meta)+'\n')
            catalog={'files':{'vendor/lib64/libtest.so':{'bucket':'LOS','module':'libtest'}}}
            result,missing,index=los_outputs.resolve(root,build,catalog)
            self.assertFalse(missing);self.assertEqual(result['vendor/lib64/libtest.so']['source'],'obj/libtest.so')
            self.assertEqual(len(index['refused_candidates']),1)
            self.assertIn('escapes',index['refused_candidates'][0]['reason'])
            native.unlink();result,missing,_=los_outputs.resolve(root,build,catalog)
            self.assertFalse(result);self.assertEqual(len(missing),1)

    def test_otatools_stages_only_two_bins_and_their_dependency_closure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);artifact=tools_zip(root);plan=host_tools.plan(artifact,{})
            self.assertEqual(set(plan['files']),{'bin/checkvintf','bin/host_init_verifier','lib64/libtest.so','lib64/ld-linux-x86-64.so.2'})
            self.assertFalse((root/'tools').exists());tools=host_tools.stage(plan,root/'tools')
            host_tools.verify(plan,root/'tools')
            self.assertTrue(tools['checkvintf'].is_file());self.assertFalse((root/'tools/bin/unrelated').exists())
            self.assertEqual(json.loads((root/'tools/receipt.json').read_text())['archive_sha256'],artifact['sha256'])
            with self.assertRaisesRegex(ValueError,'fresh'):host_tools.stage(plan,root/'tools')
            (root/'tools/lib64/libtest.so').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'dependency changed'):host_tools.verify(plan,root/'tools')

    def test_modified_archive_missing_dependency_and_symlink_member_refuse(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);artifact=tools_zip(root)
            with self.assertRaisesRegex(ValueError,'ZIP hash'):host_tools.plan(dict(artifact,sha256='0'*64),{})
            with warnings.catch_warnings():
                warnings.simplefilter('ignore',UserWarning)
                with zipfile.ZipFile(artifact['path'],'a') as z:z.writestr('bin/checkvintf',elf())
            with self.assertRaisesRegex(ValueError,'duplicate'):host_tools.plan(dict(artifact,sha256=inventory.sha(artifact['path'])),{})
            with zipfile.ZipFile(artifact['path'],'w') as z:
                for name in host_tools.TOOLS:z.writestr('bin/'+name,elf(('libnotpinned.so',)))
            with self.assertRaisesRegex(ValueError,'unpinned'):host_tools.plan(dict(artifact,sha256=inventory.sha(artifact['path'])),{})
            def bad(z):
                entry=zipfile.ZipInfo('lib64/libbad.so');entry.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(entry,b'/private')
            artifact=tools_zip(root,bad)
            with zipfile.ZipFile(artifact['path']) as z:
                with self.assertRaisesRegex(ValueError,'regular'):host_tools.member(z,'lib64/libbad.so')
            self.assertFalse((root/'tools').exists())


if __name__=='__main__':unittest.main()

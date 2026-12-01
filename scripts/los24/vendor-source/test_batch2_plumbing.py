# SPDX-License-Identifier: Apache-2.0
"""Fresh graph selection, source-only license paths and artifact proof fixtures."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
import batch2_artifacts as artifacts
import batch2_graph as graph
import batch2_native as native
import batch2_signing as signing

class Plumbing(unittest.TestCase):
    def fixture(self,root):
        rows=[];blocks=[]
        for n in range(11):
            name='module'+str(n);prefix='out/soong/.intermediates/public/'+name+'/'
            source='out/target/vendor/bin/'+name
            rows.append({'target':'vendor/bin/'+name,'kind':'native','module':name,'source':source,'metadata_prefix':prefix})
            blocks.append('include $(CLEAR_VARS)\nLOCAL_MODULE := '+name+'\nLOCAL_SOONG_LICENSE_METADATA := '+prefix+'android_vendor_arm64_armv8-a/meta_lic\nLOCAL_SOONG_INSTALLED_MODULE := '+source+'\n')
        bridge=root/'bridge';bridge.write_text(''.join(blocks));return {'outputs':rows},bridge,blocks
    def test_unique_fresh_provider_and_finite_source_candidates(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);plan,bridge,blocks=self.fixture(root)
            result=graph.select(plan,bridge);self.assertEqual(len(result['records']),11)
            row=plan['outputs'][0];value=row.pop('source');row['source_candidates']=[value,value+'/other']
            self.assertEqual(graph.select(plan,bridge),result)
            bridge.write_text(bridge.read_text()+blocks[0].replace('armv8-a/meta_lic','armv8-a_cfi/meta_lic'))
            with self.assertRaisesRegex(ValueError,'unique'):graph.select(plan,bridge)
    def test_foreign_metadata_not_a_provider(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);plan,bridge,blocks=self.fixture(root)
            bridge.write_text(''.join(blocks).replace('public/module0/','private-unrelated/module0/'))
            with self.assertRaisesRegex(ValueError,'unique'):graph.select(plan,bridge)
    def test_declared_git_license_symlink_resolves_to_regular_pinned_text(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);project=root/'public';project.mkdir()
            def git(*args):return subprocess.check_output(['git','-C',str(project),'-c','user.name=Fixture','-c','user.email=dmayala@users.noreply.github.com','-c','commit.gpgsign=false',*args],stderr=subprocess.DEVNULL).decode().strip()
            git('init');(project/'COPYING').write_text('Full public license\n');(project/'LICENSE').symlink_to('COPYING');git('add','.');git('commit','-m','source');rev=git('rev-parse','HEAD')
            manifest=root/'manifest.xml';manifest.write_text('<manifest><project path="public" revision="'+rev+'"/></manifest>')
            p={'root':str(root),'manifest':str(manifest),'device_relative':'device/example','stage_digest':'digest'}
            loaded=native.source_license_loader(p,{})('public/LICENSE')
            self.assertEqual(loaded['data'],b'Full public license\n');self.assertEqual(loaded['provenance']['path'],'COPYING')
            with self.assertRaises(ValueError):native.source_license_loader(p,{})('../private/LICENSE')
    def test_apk_certificate_block_is_bounded_and_not_signature_verification(self):
        wrap=lambda b:struct.pack('<I',len(b))+b
        cert=b'synthetic certificate';signed=wrap(b'digest')+wrap(wrap(cert));signer=wrap(signed)+wrap(b'signature')
        value=wrap(wrap(signer));pair=struct.pack('<Q',len(value)+4)+struct.pack('<I',0x7109871a)+value
        size=len(pair)+24;block=struct.pack('<Q',size)+pair+struct.pack('<Q',size)+b'APK Sig Block 42'
        central=len(block);eocd=b'PK\x05\x06'+b'\0'*12+struct.pack('<I',central)+b'\0\0';data=block+eocd
        self.assertEqual(artifacts.apk_signers(data),[hashlib.sha256(cert).hexdigest()])
        with self.assertRaises(ValueError):artifacts.apk_signers(data[:-1])
    def test_signed_result_is_bound_to_two_actual_sources_and_public_certificate(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);cert='a'*64;tool=root/'apksigner';tool.write_bytes(b'host verifier fixture');rows=[];records={}
            for name in ('A9Jack','A9Wifi'):
                payload=root/(name+'.apk');payload.write_bytes(name.encode());rows.append({'target':'vendor/overlay/'+name+'.apk','module':name});records[name]={'source':str(payload)}
            plan={'outputs':rows,'public_certificate_sha256':cert}
            good=lambda *a,**k:SimpleNamespace(returncode=0,stdout='Signer #1 certificate SHA-256 digest: '+cert+'\n')
            self.assertEqual(signing.verify(plan,{'records':records},tool,good)['status'],'PASS')
            real=(Path(__file__).parent/'testdata/apksigner-v3-only.txt').read_text()
            actual_cert='a40da80a59d170caa950cf15c18c454d47a39b26989d8b640ecd745ba71bf5dc'
            plan['public_certificate_sha256']=actual_cert
            for text in (real,real.replace('V3.0 Signer:', 'V3.1 Signer:'),
                         real+'Signer #1 certificate SHA-256 digest: '+actual_cert+'\n'):
                parsed=signing.verify(plan,{'records':records},tool,
                    lambda *a,**k:SimpleNamespace(returncode=0,stdout=text))
                self.assertTrue(all(r['certificate_sha256']==actual_cert for r in parsed['outputs'].values()))
            for text in (real.replace(actual_cert,'f'*64),
                         real+'V3.1 Signer: certificate SHA-256 digest: '+'f'*64+'\n',
                         real.replace('certificate SHA-256 digest:', 'unrecognized digest:')):
                with self.assertRaisesRegex(ValueError,'verification'):
                    signing.verify(plan,{'records':records},tool,
                        lambda *a,**k:SimpleNamespace(returncode=0,stdout=text))
            plan['public_certificate_sha256']=cert
            bad=lambda *a,**k:SimpleNamespace(returncode=1,stdout='Signer #1 certificate SHA-256 digest: '+cert+'\n')
            with self.assertRaisesRegex(ValueError,'verification'):signing.verify(plan,{'records':records},tool,bad)

if __name__=='__main__':unittest.main()

"""Five focused RC1-K groups; synthetic host data, no device/native image tools."""
import base64
from contextlib import contextmanager,redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import subprocess as sp
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import coordinator as c
import space


def public():
    data=bytearray(524);struct.pack_into('<I',data,0,64);struct.pack_into('<I',data,520,65537)
    return base64.b64encode(data)+b'\n'


def lp_text():
    text='Metadata slot count: 2\nHeader flags: none\nPartition table:\n------------------------\n'
    for name,group,begin,sectors in [('system_a','a',2048,4000),('vendor_a','a',6048,2000),
            ('product_a','a',0,0),('system_b','b',8048,4000),('vendor_b','b',12048,2000)]:
        text+=f'  Name: {name}\n  Group: {group}\n  Attributes: readonly\n  Extents:\n'
        if sectors:text+=f'    0 .. {sectors-1} linear super {begin}\n'
        text+='------------------------\n'
    return text+'''Super partition layout:
------------------------
Block device table:
------------------------
  Partition name: super
  First sector: 2048
  Size: 10737418240 bytes
  Flags: none
------------------------
Group table:
------------------------
  Name: a
  Maximum size: 4294967296 bytes
  Flags: none
------------------------
  Name: b
  Maximum size: 4294967296 bytes
  Flags: none
------------------------
'''


class Qualification(unittest.TestCase):
    def test_space_uses_both_slots_metadata_groups_and_alignment(self):
        layout=space.parse(lp_text())
        value=space.budget(layout,{'block_devices':[{'size':'10737418240','alignment':1048576,'alignment_offset':0}]})
        self.assertEqual(value['AVAILABLE_SUPER_BYTES'],4*1024**3)
        self.assertEqual(value['preserved_partitions'],['system_b','vendor_b'])
        self.assertEqual(layout['partitions']['product_a']['bytes'],0)
        for text in (lp_text().replace('system_b','system_b-cow'),lp_text().replace('linear super','zero'),lp_text().replace(' 8048',' 2048')):
            with self.assertRaises(ValueError):space.parse(text)
        layout['groups']['a']=1024*1024
        self.assertEqual(space.budget(layout,{'block_devices':[{'size':10737418240,'alignment':1048576}]})['AVAILABLE_SUPER_BYTES'],1024*1024)

    def test_owner_key_script_preserves_keys_is_idempotent_and_refuses_unsafe_data(self):
        key=public();self.assertEqual(c.normalized_public(key.strip()+b' synthetic-host-comment\n'),key)
        with self.assertRaises(ValueError):c.normalized_public(b'not-a-key')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'data/system_de/0').mkdir(parents=True);(root/'metadata/vold/metadata_encryption/key').mkdir(parents=True)
            (root/'data/misc/adb').mkdir(parents=True);store=root/'data/misc/adb/adb_keys';store.write_text('old-key synthetic-private-comment\n')
            bins=root/'bin';bins.mkdir()
            commands={'id':'echo 0','getprop':'case "$1" in ro.product.device) echo HLTE556N;; twrp.all.users.decrypted) echo "${DECRYPTED:-true}";; *) echo synthetic-twrp;; esac',
                'stat':'case "$*" in *%T*) echo f2fs;; *adb_keys*) echo 1000:2000:640;; *) echo 1000:2000:2750;; esac',
                'chown':':','chcon':':','sync':':','ls':"printf '%s\\n' 'u:object_r:adb_keys_file:s0' 'u:object_r:adb_keys_file:s0'"}
            for name,body in commands.items():p=bins/name;p.write_text('#!/bin/sh\n'+body+'\n');p.chmod(0o700)
            source=(c.HERE/'authorize-key.sh').read_text().replace('/data',str(root/'data')).replace('/metadata/',str(root/'metadata')+'/')
            script=root/'authorize.sh';script.write_text(source)
            env=dict(os.environ,PATH=str(bins)+':'+os.environ['PATH'])
            for _ in range(2):
                result=sp.run(['bash',str(script)],input=key,capture_output=True,env=env)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertNotIn(b'synthetic-private-comment',result.stdout)
            self.assertEqual(store.read_bytes().count(key.strip()),1);self.assertIn('old-key',store.read_text())
            before=store.read_bytes();result=sp.run(['bash',str(script)],input=key,capture_output=True,env=dict(env,DECRYPTED='false'))
            self.assertNotEqual(result.returncode,0);self.assertEqual(store.read_bytes(),before)
            store.unlink();store.symlink_to(root/'outside')
            result=sp.run(['bash',str(script)],input=key,capture_output=True,env=env)
            self.assertNotEqual(result.returncode,0);self.assertFalse((root/'outside').exists())

    def test_runtime_policy_bitmap_counts_zero_nonzero_and_unknown_version(self):
        script=(c.HERE/'verify.sh').read_text();program=script.split("od -An -tu4 -v | awk '",1)[1].split("'\nelse",1)[0]
        for bits,version,expected in [(0,30,'0'),(0x80000001,30,'2'),(0,33,'UNAVAILABLE')]:
            words=[0xf97cff8c,8,int.from_bytes(b'SE L','little'),int.from_bytes(b'inux','little'),version,0,0,0,
                   64,0,0,64,64,1,0,bits,0]
            output=sp.check_output(['awk',program],input=(' '.join(map(str,words))+'\n').encode())
            self.assertEqual(output.strip(),('permissive_domains='+expected).encode())
        for path in c.HERE.glob('*.sh'):sp.run(['bash','-n',str(path)],check=True)
        bluetooth=script.split('if text=$(dumpsys bluetooth_manager',1)[1].split("awk '",1)[1].split("'\nelse",1)[0]
        for text,expected in [('enabled: true\nstate: OFF\n','0'),('enabled: true\nstate: ON\n','1'),('enabled: true\n','UNAVAILABLE')]:
            output=sp.check_output(['awk',bluetooth],input=text.encode())
            self.assertEqual(output.strip(),('bluetooth_on='+expected).encode())

    def test_prepare_binds_final_tuple_and_renders_functional_disabled_services_correctly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);images=root/'images';images.mkdir();rollback=root/'rollback';rollback.mkdir();validation=root/'validation';validation.mkdir()
            hashes={}
            for name in c.BASE:
                (images/(name+'.img')).write_bytes(name.encode()*512);(rollback/(name+'.img')).write_bytes(b'original-'+name.encode())
                hashes[name]=c.sha(images/(name+'.img'))
            helper=root/'lp';raw=bytearray(64);raw[:6]=b'\x7fELF\x02\x01';struct.pack_into('<H',raw,18,183);helper.write_bytes(raw)
            recovery=root/'recovery';recovery.write_bytes(b'accepted-recovery')
            debug={'services':[{'name':'adbd','diagnostic':False,'options':['disabled']},
                               {'name':'console','diagnostic':True,'options':['disabled']}],'errors':[]}
            c.save(validation/'debug-inventory.json',debug)
            c.save(images/'assembly.json',{'images':hashes,'recipe_sha256':'recipe'})
            record={'status':'PASS','notices':'PASS','debug_policy':'PASS','decoded_identifier_scan':'PASS','permissive_domains':0,
                'images':hashes,'recipe_sha256':'recipe','signing_identity_changed':False,'debug_inventory_sha256':c.sha(validation/'debug-inventory.json')}
            c.save(validation/'validation.json',record)
            args=SimpleNamespace(images=images,rollback=rollback,validation=validation/'validation.json',lp_helper=helper,recovery=recovery,out=root/'kit')
            with patch.object(c,'call',return_value=b'exact-image-file'),redirect_stdout(io.StringIO()):c.prepare(args)
            verifier=(args.out/'verify.sh').read_text()
            self.assertIn('expected["adbd"]="allowed"',verifier);self.assertIn('expected["console"]="disabled"',verifier)
            self.assertNotIn('@SERVICE_RULES@',verifier);self.assertNotIn('@FILE_RULES@',verifier)
            self.assertEqual(len((args.out/'images.tsv').read_text().splitlines()),4)
            record['permissive_domains']=1;c.save(args.validation,record);args.out=root/'bad-kit'
            with self.assertRaises(ValueError):c.prepare(args)
            self.assertFalse(args.out.exists())

    def test_exact_host_authentication_requires_untrusted_negative_control(self):
        @contextmanager
        def server(*args,**kwargs):yield ['adb'],{}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);auth=root/'auth.json';c.save(auth,{'public_key_token_sha256':hashlib.sha256(public()).hexdigest(),'host_usb_address':'usb:1-2'})
            args=SimpleNamespace(authorization=auth,private_key=root/'private-key',adb='adb',timeout=60,out=root/'proof.json')
            def command(argv,**kwargs):
                return public() if 'pubkey' in argv else b'2000\nHLTE556N\n_a\n1\n1\n0\nuser\n'
            known={'state':'device','transport':'1','usb':'1-2'};unknown={'state':'unauthorized','transport':'2','usb':'1-2'}
            with patch.object(c,'isolated_server',server),patch.object(c,'call',side_effect=command),patch.object(c,'transport',side_effect=[known,unknown]),redirect_stdout(io.StringIO()):
                c.prove(args)
            self.assertEqual(json.loads(args.out.read_text())['untrusted_host'],'unauthorized')
            args.out=root/'bad-proof.json'
            with patch.object(c,'isolated_server',server),patch.object(c,'call',side_effect=command),patch.object(c,'transport',side_effect=[known,known]):
                with self.assertRaisesRegex(ValueError,'untrusted'):c.prove(args)
            self.assertFalse(args.out.exists())
            with self.assertRaises(ValueError):c.assess(c.parse_snapshot(b'raw arbitrary identifier\n'))


if __name__=='__main__':unittest.main()

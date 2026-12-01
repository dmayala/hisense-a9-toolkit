# SPDX-License-Identifier: Apache-2.0
"""Exact owner source lookup checks; synthetic images, no firmware/device."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import golden_owner as owner
import owner_package


def sha(data):return hashlib.sha256(data).hexdigest()

class StockVenus(unittest.TestCase):
    def test_exact_members_keep_original_bytes_and_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);image=root/'owner-stock.bin';image.write_bytes(b'owner FAT image fixture');video=root/'video';video.mkdir()
            payloads={'venus.b01':b'original signed metadata','venus.mdt':b'original MDT'};lock={n:sha(d) for n,d in payloads.items()};(video/'stock-firmware.lock.json').write_text(json.dumps(lock))
            descriptor={'path':str(image),'sha256':sha(image.read_bytes())};calls=[]
            def copy(command,**kwargs):
                calls.append(command);self.assertEqual(command[1:4],['-o','-i',str(image)]);member=command[4];self.assertIn(member,['::image/'+n for n in payloads]);Path(command[5]).write_bytes(payloads[member.split('/')[-1]])
            with mock.patch.object(owner.subprocess,'run',copy):proof=owner.stock_venus(descriptor,{'mcopy':'fixture'},root/'splits',video)
            self.assertEqual(len(calls),2);self.assertEqual(proof['members'],{'image/'+n:d for n,d in lock.items()});self.assertEqual(json.loads((video/'stock-firmware.lock.json').read_text()),lock)
            for n,d in payloads.items():self.assertEqual((root/'splits'/n).read_bytes(),d)
            image.write_bytes(b'changed source')
            with mock.patch.object(owner.subprocess,'run') as native:
                with self.assertRaisesRegex(ValueError,'image changed'):owner.stock_venus(descriptor,{'mcopy':'fixture'},root/'wrong',video)
                native.assert_not_called()

    def test_different_signed_member_is_not_substituted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);image=root/'owner-stock.bin';image.write_bytes(b'owner FAT image fixture');video=root/'video';video.mkdir();(video/'stock-firmware.lock.json').write_text(json.dumps({'venus.b01':sha(b'expected signed metadata')}))
            def copy(command,**kwargs):Path(command[-1]).write_bytes(b'different signed metadata')
            with mock.patch.object(owner.subprocess,'run',copy):
                with self.assertRaisesRegex(ValueError,'unchanged firmware lock'):owner.stock_venus({'path':str(image),'sha256':sha(image.read_bytes())},{'mcopy':'fixture'},root/'splits',video)

    def test_finite_package_members_and_raw_source_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);image=root/'system.img';image.write_bytes(b'owner ext4 fixture');plan={'schema':1,'images':{'system':{'type':'ext4','path':str(image),'sha256':sha(image.read_bytes()),'members':{'system/lib64/libtest.so':sha(b'original ELF source')}}}};manifest=root/'inputs.json'
            def save():manifest.write_text(json.dumps(plan));return {'path':str(manifest),'sha256':sha(manifest.read_bytes())}
            def cat(command,**kwargs):
                self.assertEqual(command[1:3],['-R','cat /system/lib64/libtest.so']);kwargs['stdout'].write(b'original ELF source')
            with mock.patch.object(owner_package.subprocess,'run',cat):roots,proof=owner_package.extract(save(),{'debugfs':'fixture'},root/'selected')
            self.assertEqual((roots[0]/'system/lib64/libtest.so').read_bytes(),b'original ELF source');self.assertIn('images',proof)
            plan['images']['system']['members']={'userdata/private.so':sha(b'private')}
            with self.assertRaisesRegex(ValueError,'outside finite'):owner_package.verify(save())
            plan['images']['system']['members']={'system/lib64/libtest.so':sha(b'different source')}
            with mock.patch.object(owner_package.subprocess,'run',cat):
                with self.assertRaisesRegex(ValueError,'recorded owner reconstruction'):owner_package.extract(save(),{'debugfs':'fixture'},root/'wrong')

if __name__=='__main__':unittest.main()

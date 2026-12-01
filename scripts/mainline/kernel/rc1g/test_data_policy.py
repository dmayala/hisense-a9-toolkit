# SPDX-License-Identifier: GPL-2.0-only
"""Regressions whose identical placeholder bytes hid changed data semantics."""
import json
from pathlib import Path
import struct
import tempfile
import unittest
import data_policy as policy

HERE=Path(__file__).resolve().parent


def fixture(rows,names,symbols,payloads,kind=1):
    data=bytearray(65536);data[:6]=b'\x7fELF\x02\x01'
    struct.pack_into('<HH',data,16,kind,183);struct.pack_into('<Q',data,40,64000)
    struct.pack_into('<HHH',data,58,64,len(rows),0)
    for i,row in enumerate(rows):struct.pack_into('<IIQQQQIIQQ',data,64000+i*64,*row)
    for offset,value in payloads:data[offset:offset+len(value)]=value
    data[60000:60000+len(names)]=names
    for i,value in enumerate(symbols):struct.pack_into('<IBBHQQ',data,61000+i*24,*value)
    return data


def camss_fixture(target):
    tables=json.loads((HERE/'r7-data-policy.json').read_text())['camss']
    names=b'\0';symbols=[(0,0,0,0,0,0),(0,3,0,1,0,0)];relocations=bytearray();position=0
    for name,row in tables.items():
        n=len(names);names+=name.encode()+b'\0';symbols.append((n,1,0,1,position,row['size']))
        for offset in row['offsets']:relocations+=struct.pack('<QQq',position+offset,(1<<32)|257,sum(r['size'] for r in tables.values())+(0 if target=='csid1' else 6))
        position+=row['size']
    rows=[(0,0,0,0,0,0,0,0,0,0),(0,1,2,0,256,position+12,0,0,8,0),
        (0,4,0,0,40000,len(relocations),4,1,8,24),(0,3,0,0,60000,len(names),0,0,1,0),
        (0,2,0,0,61000,len(symbols)*24,3,0,8,24)]
    return fixture(rows,names,symbols,[(256+position,b'csid1\0csid2\0'),(40000,relocations)])


def touch_fixture():
    names=b'\0_text\0atmel_mxt_ts.c\0clear.6\0'
    symbols=[(0,0,0,0,0,0),(1,0,0,1,0x1000,0),
        (names.index(b'atmel'),4,0,0xfff1,0,0),(names.index(b'clear'),1,0,2,0x1100,8)]
    rows=[(0,0,0,0,0,0,0,0,0,0),(0,1,2,0x1000,128,8,0,0,4,0),
        (0,1,2,0x1100,256,8,0,0,8,0),(0,3,0,0,60000,len(names),0,0,1,0),
        (0,2,0,0,61000,len(symbols)*24,3,0,8,24)]
    p=json.loads((HERE/'r7-data-policy.json').read_text())['touchscreen'];clear=bytes.fromhex(p['clear_hex'])
    raw=bytearray(512);raw[256:264]=clear
    for marker in p['markers']:raw+=marker.encode()+b'\0'
    return fixture(rows,names,symbols,[(256,clear)],kind=2),raw


class NativeDataPolicy(unittest.TestCase):
    def test_identical_camss_placeholders_cannot_hide_wrong_relocation_targets(self):
        good=camss_fixture('csid1');bad=camss_fixture('csid2')
        self.assertEqual(good[256:30000],bad[256:30000])
        with tempfile.TemporaryDirectory() as temporary:
            p=Path(temporary)/'camss.ko';p.write_bytes(good)
            self.assertEqual(len(policy.camss_resources(p)['resource_names']),4)
            p.write_bytes(bad)
            with self.assertRaisesRegex(ValueError,'CSID1 resource changed'):policy.camss_resources(p)

    def test_missing_or_nonpointer_camss_relocation_refuses(self):
        with tempfile.TemporaryDirectory() as temporary:
            p=Path(temporary)/'camss.ko';data=camss_fixture('csid1')
            struct.pack_into('<Q',data,40008,(1<<32)|261);p.write_bytes(data)
            with self.assertRaisesRegex(ValueError,'ABS64'):policy.camss_resources(p)
            data=camss_fixture('csid1');struct.pack_into('<Q',data,40000,1);p.write_bytes(data)
            with self.assertRaisesRegex(ValueError,'CSID1 resource changed'):policy.camss_resources(p)

    def test_touch_clear_table_and_both_recovery_markers_are_image_bound(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);elf=root/'vmlinux';image=root/'Image';data,raw=touch_fixture()
            elf.write_bytes(data);image.write_bytes(raw);self.assertEqual(policy.touchscreen_image(elf,image)['status'],'PASS')
            raw[256]=0;image.write_bytes(raw)
            with self.assertRaisesRegex(ValueError,'vmlinux and Image'):policy.touchscreen_image(elf,image)
            data,raw=touch_fixture();raw=raw[:512];image.write_bytes(raw)
            with self.assertRaisesRegex(ValueError,'recovery missing'):policy.touchscreen_image(elf,image)
            data[256]=0;elf.write_bytes(data)
            with self.assertRaisesRegex(ValueError,'clear table absent'):policy.touchscreen_image(elf,image)


if __name__=='__main__':unittest.main()

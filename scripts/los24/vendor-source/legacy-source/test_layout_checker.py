# SPDX-License-Identifier: Apache-2.0
import copy
import struct
import unittest
from layout_checker import (MAGIC, sha, canonical, declarations, check_headers,
                            probe_source, compare, header_set_sha256)

HEADER=b'class Point { public: int32_t x = 0; int32_t y = 0; binder_status_t readFromParcel(const AParcel*); };'

def fixture():
    item=dict(name='::aidl::test::Point',kind='parcelable',include='aidl/test/Point.h',
              fields=[dict(name='x',type='int32_t'),dict(name='y',type='int32_t')],
              reference=dict(sha256=sha(HEADER),revision='a'*40))
    contract=dict(types=[item])
    old={item['name']:dict(data=HEADER,sha256=sha(HEADER),provenance=dict(revision='a'*40))}
    new={item['name']:dict(data=HEADER,sha256=sha(HEADER),provenance=dict(native_build_receipt_sha256='1'*64))}
    return contract,old,new

def elf(values):
    table=struct.pack('<'+'Q'*len(values),*values); names=b'\x00.shstrtab\x00.a9_layout\x00'
    h=bytearray(64);h[:6]=b'\x7fELF\x02\x01';struct.pack_into('<HH',h,16,1,183)
    strings=64;start=strings+len(names);section=start+len(table)
    struct.pack_into('<Q',h,40,section);struct.pack_into('<HHH',h,58,64,3,1)
    null=bytes(64);st=struct.pack('<IIQQQQIIQQ',1,3,0,0,strings,len(names),0,0,1,0)
    layout=struct.pack('<IIQQQQIIQQ',11,1,0,0,start,len(table),0,0,8,0)
    return bytes(h)+names+table+null+st+layout

def receipts(contract,proof,old,new):
    common=dict(status='PASS',probe_source_sha256=sha(probe_source(contract)),toolchain_sha256='1'*64,
                sysroot_sha256='2'*64,abi_flags_sha256='3'*64)
    return [dict(common,object_sha256=sha(data),checkedheader_set_sha256=header_set_sha256(proof,side))
            for data,side in [(old,'reference'),(new,'candidate')]]

class LayoutTests(unittest.TestCase):
    def test_checked_fields_and_equal_compile_only_tables(self):
        c,o,n=fixture();p=check_headers(c,o,n);data=elf([MAGIC,2,1,0,8,4,2,0,0,4,4,4]);a,b=receipts(c,p,data,data)
        self.assertEqual(compare(c,p,data,data,a,b)['status'],'SOURCE_COMPILED_LAYOUT_AND_ENUM_DATA_PASS')
    def test_changed_field_order_or_virtual_state_refuses(self):
        c,o,n=fixture()
        for value in [HEADER.replace(b'x = 0; int32_t y',b'y = 0; int32_t x'), HEADER.replace(b'class Point {',b'class Point : Base {'),HEADER.replace(b'binder_status_t',b'virtual binder_status_t')]:
            with self.assertRaises(ValueError):declarations(value,c['types'][0])
    def test_changed_size_or_offset_refuses(self):
        c,o,n=fixture();p=check_headers(c,o,n);old=elf([MAGIC,2,1,0,8,4,2,0,0,4,4,4]);new=elf([MAGIC,2,1,0,12,4,2,0,0,4,8,4]);a,b=receipts(c,p,old,new)
        with self.assertRaisesRegex(ValueError,'layout differs'):compare(c,p,old,new,a,b)
        enum_header=b'enum class Mode : int64_t { A = 1L, B = 2L };'
        item=dict(name='::aidl::test::Mode',kind='enum',include='aidl/test/Mode.h',underlying='int64_t',
                  enum_values=[dict(name='A',source_value=1),dict(name='B',source_value=2)],
                  reference=dict(sha256=sha(enum_header),revision='a'*40))
        c=dict(types=[item]);o={item['name']:dict(data=enum_header,sha256=sha(enum_header),provenance=dict(revision='a'*40))}
        n=copy.deepcopy(o);n[item['name']]['provenance']=dict(native_build_receipt_sha256='1'*64)
        p=check_headers(c,o,n);old=elf([MAGIC,2,1,0,8,8,0,2,1,2]);new=elf([MAGIC,2,1,0,8,8,0,2,1,3]);a,b=receipts(c,p,old,new)
        with self.assertRaisesRegex(ValueError,'layout differs'):compare(c,p,old,new,a,b)
        from layout_checker import ALLOWED_VENDOR_MASK_CORRECTION
        d=copy.deepcopy(ALLOWED_VENDOR_MASK_CORRECTION)
        old_header=b'enum class BufferUsage : int64_t { VENDOR_MASK = -268435456L };'
        new_header=b'enum class BufferUsage : int64_t { VENDOR_MASK = 4026531840L };'
        item=dict(name=d['type'],kind='enum',include='aidl/fixture/BufferUsage.h',underlying='int64_t',
                  enum_values=[dict(name='VENDOR_MASK',source_value=4026531840)],
                  reference=dict(sha256=sha(old_header),revision='a'*40))
        c=dict(types=[item],expected_enum_deltas=[d]);o={item['name']:dict(data=old_header,sha256=sha(old_header),provenance=dict(revision='a'*40))}
        n={item['name']:dict(data=new_header,sha256=sha(new_header),provenance=dict(native_build_receipt_sha256='1'*64))}
        p=check_headers(c,o,n);old=elf([MAGIC,2,1,0,8,8,0,1,d['old_bits']]);new=elf([MAGIC,2,1,0,8,8,0,1,d['new_bits']]);a,b=receipts(c,p,old,new)
        result=compare(c,p,old,new,a,b);self.assertEqual(result['observed_enum_deltas'],[d])
        bad=copy.deepcopy(c);bad['expected_enum_deltas'][0]['new_bits']+=1
        with self.assertRaisesRegex(ValueError,'unapproved enum source delta'):compare(bad,dict(p,contract_sha256=sha(canonical(bad))),old,new,*receipts(bad,p,old,new))

    def test_changed_toolchain_or_unbound_headers_refuses(self):
        c,o,n=fixture();p=check_headers(c,o,n);data=elf([MAGIC,2,1,0,8,4,2,0,0,4,4,4]);a,b=receipts(c,p,data,data)
        for field in ['toolchain_sha256','checkedheader_set_sha256']:
            changed=dict(b);changed[field]='4'*64
            with self.assertRaises(ValueError):compare(c,p,data,data,a,changed)
    def test_wrong_reference_hash_or_nonobject_refuses(self):
        c,o,n=fixture();p=check_headers(c,o,n);data=elf([MAGIC,2,1,0,8,4,2,0,0,4,4,4]);a,b=receipts(c,p,data,b'not an ELF object')
        with self.assertRaises(ValueError):compare(c,p,data,b'not an ELF object',a,b)
        bad=copy.deepcopy(o);key=next(iter(bad));bad[key]['sha256']='4'*64
        with self.assertRaises(ValueError):check_headers(c,bad,n)

if __name__=='__main__':unittest.main()

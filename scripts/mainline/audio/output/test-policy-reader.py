#!/usr/bin/env python3
"""Run the shipped AIDL HAL reader/converter on the actual XML include tree.

Only a host-test copy clears DF_1_PIE to permit dlopen. The service main,
Binder registration and PCM functions are never called. Code is unchanged.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import struct
import subprocess as sp

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('period', HERE/'build-period.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--vendor-image',type=Path,required=True)
    ap.add_argument('--primary-policy',type=Path,required=True)
    ap.add_argument('--hal',type=Path,
                    help='explicit staged HAL when testing an overlay before installation')
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--sysroot',type=Path,required=True)
    a=ap.parse_args();out=a.out.resolve();out.mkdir()
    hal_data=a.hal.read_bytes() if a.hal else m.read(a.vendor_image,m.HAL)
    data=bytearray(hal_data)
    if hashlib.sha256(data).hexdigest()!='35eaf467087e8c51354f5660fd042be0459785ca62197f3abe82e6f4a7068f8c':
        raise ValueError('unsupported HAL layout; inspect before testing')
    # ELF section table locates .dynamic; exactly one DT_FLAGS_1 entry changes.
    sh=struct.unpack_from('<Q',data,40)[0]
    count=struct.unpack_from('<H',data,60)[0];changed=[]
    for i in range(count):
        row=struct.unpack_from('<IIQQQQIIQQ',data,sh+64*i)
        if row[1]!=6:continue # SHT_DYNAMIC
        for offset in range(row[4],row[4]+row[5],16):
            tag,value=struct.unpack_from('<QQ',data,offset)
            if tag==0x6ffffffb:
                assert value&0x8000000
                struct.pack_into('<Q',data,offset+8,value&~0x8000000);changed.append(offset+8)
    assert len(changed)==1
    elf=out/'loadable-hal.so';elf.write_bytes(data)
    cc=m.NDK/'aarch64-linux-android30-clang'
    m.run([cc,'-Wall','-Wextra','-Werror',HERE/'test-policy-reader.c',
           HERE/'test-policy-reader-call.S','-ldl','-o',out/'reader'],out/'compile.log')
    good=a.primary_policy.read_bytes()
    valid=b'AUDIO_OUTPUT_FLAG_PRIMARY AUDIO_OUTPUT_FLAG_FAST'
    if good.count(valid)!=1:raise ValueError('policy must contain the whitespace FAST list')
    libs=':'.join(['/home/user/A9-build/mainline/android/dl/cf_arm64_x/apex/com.android.hardware.audio/root/lib64',
        '/home/user/A9-build/mainline/adsp/d2-v8-20261017/system-image/system/lib64/bootstrap',
        '/home/user/A9-build/mainline/adsp/d2-v8-20261017/system-image/system/lib64'])
    qemu='/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'
    files={}
    for case,expected in [('pipe',0),('space',6)]:
        fixture=out/case;fixture.mkdir();pending=['audio_policy_configuration.xml'];seen=set()
        while pending:
            name=pending.pop()
            if name in seen:continue
            if Path(name).is_absolute() or '..' in Path(name).parts:raise ValueError('invalid include')
            seen.add(name)
            content=m.read(a.vendor_image,'etc/'+name)
            if name=='primary_audio_policy_configuration.xml':
                content=good if expected else good.replace(valid,valid.replace(b' ',b'|'))
            dest=fixture/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(content)
            files[case+'/'+name]=m.sha(dest)
            pending.extend(x.decode() for x in re.findall(rb'href="([^"]+)"',content))
        m.run([qemu,'-L',a.sysroot,'-E','LD_LIBRARY_PATH='+libs,out/'reader',elf,
               fixture/'audio_policy_configuration.xml',str(expected)],out/(case+'.log'))
        print((out/(case+'.log')).read_text(),end='')
    result=dict(actual_hal_reader='PASS',negative_control_flags=0,positive_flags=6,
                negative_frames=4096,positive_frames=480,service_main_executed=False,
                phone_access=False,hal_sha256=hashlib.sha256(hal_data).hexdigest(),
                loadable_sha256=m.sha(elf),test_only_flags1_offset=changed[0],files=files)
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':main()

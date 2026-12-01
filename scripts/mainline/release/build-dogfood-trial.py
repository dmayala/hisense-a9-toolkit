#!/usr/bin/env python3
"""Build plain trial boot from a frozen dev7 boot, without phone I/O or vendor edits.

The caller applies the existing Magisk packer to this same plain image for A.
Only boot-header cmdline and trial shim/helper CPIO members change for B.
"""
import argparse
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import subprocess as sp

HERE=Path(__file__).resolve().parent
import os
# Static musl cross gcc. Override with A9_MUSL_CC; build one with
# nix-build '<nixpkgs>' -A pkgsCross.aarch64-multiplatform-musl.stdenv.cc
CC=Path(os.environ.get('A9_MUSL_CC',
    '/nix/store/00sy1wdgz3h4bgpsjp2g7a8v0j9b1vqr-aarch64-unknown-linux-musl-gcc-wrapper-16.2.0/bin/aarch64-unknown-linux-musl-gcc'))
FIELDS=(8,16,24,1632,1648)


def sha(data): return hashlib.sha256(data).hexdigest()


def commandline(raw, seconds):
    if not 30<=seconds<=240:
        raise ValueError('trial deadline must be 30..240 seconds')
    tokens=(raw[64:576].split(b'\0')[0]+b' '+raw[608:1632].split(b'\0')[0]).decode().split()
    critical=[f'a9_deadline={seconds}','qcom_pon.beacon=2',
        'androidboot.init_fatal_reboot_target=bootloader','panic=5',
        'qcom_scm.download_mode=0','pstore.kmsg_bytes=262144',
        'qcom_ice.use_wrapped_keys=1','enforcing=1']
    drop=tuple(t.partition('=')[0]+'=' for t in critical)+('a9_deadline_selftest=',)
    tokens=critical+[t for t in tokens if not t.startswith(drop)]
    one=[]
    while tokens and len(' '.join(one+[tokens[0]]))<511:
        one.append(tokens.pop(0))
    if not all(t in one for t in critical) or len(' '.join(tokens))>=1024:
        raise ValueError('critical trial arguments do not fit primary header')
    result=bytearray(raw)
    result[64:576]=(' '.join(one)+' ').encode().ljust(512,b'\0')
    result[608:1632]=' '.join(tokens).encode().ljust(1024,b'\0')
    return result


def new_entry(name, data, ino):
    name=name.encode()+b'\0'
    values=[ino,0o100755,0,0,1,0,len(data),0,0,0,0,len(name),0]
    entry=b'070701'+b''.join(f'{n:08x}'.encode() for n in values)+name
    entry+=b'\0'*(-len(entry)%4);entry+=data
    return entry+b'\0'*(-len(entry)%4)


def ramdisk(raw, shim, helper):
    output=bytearray();pos=0;replaced=0;inos=[]
    while raw[pos:pos+6]==b'070701':
        header=bytearray(raw[pos:pos+110]);h=[int(header[6+i*8:14+i*8],16) for i in range(13)]
        inos.append(h[0]);name=raw[pos+110:pos+109+h[11]].decode()
        start=(pos+110+h[11]+3)&~3;end=(start+h[6]+3)&~3
        if name=='a9-trial-complete':raise ValueError('input already has trial helper')
        if name=='TRAILER!!!':
            output+=new_entry('a9-trial-complete',helper,max(inos)+1)
            output+=raw[pos:];break
        if name=='init':
            header[54:62]=f'{len(shim):08x}'.encode()
            output+=header+raw[pos+110:start]+shim
            output+=b'\0'*(-len(output)%4);replaced+=1
        else:output+=raw[pos:end]
        pos=end
    else:raise ValueError('invalid CPIO')
    if replaced!=1:raise ValueError('exactly one plain ramdisk init required')
    return bytes(output)


def build(source, out, work, seconds=240):
    raw=Path(source).read_bytes()
    if raw[:8]!=b'ANDROID!' or struct.unpack_from('<I',raw,40)[0]!=2:
        raise ValueError('Android v2 boot required')
    if out.exists() or work.exists():raise ValueError('fresh output/work required')
    work.mkdir(parents=True);out.parent.mkdir(parents=True,exist_ok=True)
    flags=['-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-parameter']
    src=HERE.parent/'boot-deadline'
    for name,file,extra in [('init-trial','ramdisk-init.c',['-DA9_TRIAL']),
                            ('a9-trial-complete','trial-complete.c',[])]:
        cmd=[str(CC),*flags,*extra,str(src/file),'-o',str(work/name)]
        sp.run(cmd,check=True)
        (work/(name+'-command.json')).write_text(json.dumps(cmd,indent=2)+'\n')
    page=struct.unpack_from('<I',raw,36)[0];pos=page;parts=[]
    for f in FIELDS:
        n=struct.unpack_from('<I',raw,f)[0];parts.append(raw[pos:pos+n]);pos+=(n+page-1)//page*page
    shim=(work/'init-trial').read_bytes();helper=(work/'a9-trial-complete').read_bytes()
    parts[1]=gzip.compress(ramdisk(gzip.decompress(parts[1]),shim,helper),mtime=0)
    header=commandline(raw[:page],seconds);body=bytearray();digest=hashlib.sha1()
    for f,data in zip(FIELDS,parts):
        struct.pack_into('<I',header,f,len(data))
        if f==1632:struct.pack_into('<Q',header,1636,page+len(body))
        body+=data+b'\0'*(-len(data)%page)
        digest.update(data);digest.update(struct.pack('<I',len(data)))
    header[576:608]=digest.digest()+b'\0'*12
    result=bytes(header+body);out.write_bytes(result)
    receipt=dict(host_only=True,hardware_tested=False,deadline_seconds=seconds,
        source_boot_sha256=sha(raw),sha256=sha(result),
        kernel_sha256=sha(parts[0]),kernel_unchanged=True,
        cancel='trial ramdisk watcher: sys.boot_completed=1 -> existing kernel boot_completed=1; kernel also requires USB configured',
        ramdisk_replaced=['init'],ramdisk_added=['a9-trial-complete'],
        shim_sha256=sha(shim),helper_sha256=sha(helper))
    out.with_suffix('.json').write_text(json.dumps(receipt,indent=2)+'\n')
    out.with_suffix('.img.sha256').write_text(receipt['sha256']+'  '+out.name+'\n')
    return receipt


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--boot',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--work',type=Path,required=True)
    ap.add_argument('--seconds',type=int,default=240)
    a=ap.parse_args();print(json.dumps(build(a.boot,a.out,a.work,a.seconds),indent=2))

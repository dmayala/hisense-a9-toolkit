#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: tiny real ext4 roundtrip before the full source assembly.

Synthetic text, hardlinks, a symlink, distinct numeric ownership, SELinux raw
xattrs and a raw capability. No real owner/native payload or device operation.
"""
import argparse
import base64
from pathlib import Path
import struct
import sys
sys.dont_write_bytecode=True
import assemble
import inventory


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('debugfs','mke2fs','e2fsck','out'):p.add_argument('--'+name,type=Path,required=True)
    args=p.parse_args();out=assemble.fresh(args.out,host=True)
    inputs=out/'synthetic-inputs';inputs.mkdir();text=inputs/'text';text.write_bytes(b'synthetic vendor roundtrip\n')
    digest=inventory.sha(text)
    receipt=out/'synthetic-repo-receipt.json'
    inventory.save(receipt,{'schema':1,'kind':'repo','status':'PASS',
        'provenance':{'source_lock_sha256':inventory.sha(Path(__file__)),'recipe_sha256':inventory.sha(Path(__file__))},
        'files':{'vendor/alias':{'source':'text','sha256':digest},'vendor/plain':{'source':'text','sha256':digest}}})
    bindings={'synthetic':{'root':str(inputs),'receipt':str(receipt),'receipt_sha256':inventory.sha(receipt)}}
    records=assemble.bundle_records(bindings)
    label=base64.b64encode(b'u:object_r:vendor_file:s0\0').decode()
    capability=base64.b64encode(struct.pack('<IIIII',0x02000001,1<<13,0,0,0)).decode()
    regular={'kind':'file','mode':'0640','uid':1001,'gid':1002,'xattrs':{'security.selinux':label,'security.capability':capability},
        'sha256':digest,'size':text.stat().st_size,'hardlink_to':'alias'}
    rows={'':{'kind':'directory','mode':'0755','uid':0,'gid':0,'xattrs':{'security.selinux':label},'producer':{'kind':'directory'}},
        'alias':dict(regular,producer=records['vendor/alias'][0]),
        'plain':dict(regular,producer=records['vendor/plain'][0]),
        'link':{'kind':'symlink','mode':'0777','uid':1003,'gid':1004,'xattrs':{'security.selinux':label},
            'target':'plain','producer':{'kind':'symlink'}}}
    manifest={'schema':1,'status':'PASS','files':rows,'bindings':bindings,
        'filesystem':{'type':'ext4','bytes':16*1024**2,'block_size':4096,'epoch':1794009600,
            'uuid':'94c1a900-0000-5000-8000-000000000002'}}
    inventory.save(out/'synthetic-manifest.json',manifest)
    build=assemble.fresh(out/'build')
    assemble.build(manifest,build,args.debugfs,args.mke2fs,args.e2fsck)
    inventory.save(out/'smoke.json',{'status':'PASS','scope':'synthetic native ext4 roundtrip only; no real vendor/producer/boot qualification',
        'image_sha256':inventory.sha(build/'vendor.img'),'capabilities_ownership_labels_symlink_hardlink':'exact readback',
        'device_access':False})
    print('Synthetic native ext4 roundtrip PASS; full vendor execution remains separate.')


if __name__=='__main__':main()

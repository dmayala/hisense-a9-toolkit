#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: completed reference accounting plus real synthetic ext4.

Does not repeat the reference capture, build native vendor modules, or touch a
phone. Both results are required before the full source assembly invocation.
"""
import argparse
from pathlib import Path
import subprocess
import sys
sys.dont_write_bytecode=True
import assemble
import inventory

HERE=Path(__file__).resolve().parent
REFERENCE_R2=Path('/share/build/rc1m-vendor-reference-r2/inventory.json')
FAILED_REFERENCE_R1=Path('/share/build/rc1m-vendor-reference-r1/inventory.json')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reference-inventory',type=Path,default=REFERENCE_R2)
    for name in ('debugfs','mke2fs','e2fsck','out'):
        p.add_argument('--'+name,type=Path,required=True)
    args=p.parse_args()
    if args.reference_inventory.resolve()==FAILED_REFERENCE_R1:
        p.error('r1 failed and must be preserved; select the fresh r2 reference capture')
    if not args.reference_inventory.is_file():
        p.error('reference inventory incomplete: '+str(args.reference_inventory)+
            '; wait for the selected capture, do not duplicate it or reuse the failed r1 directory')
    out=assemble.fresh(args.out,host=True)
    subprocess.run([sys.executable,'-B',str(HERE/'reference_diff.py'),'--reference-inventory',str(args.reference_inventory),
        '--out',str(out/'reference-diff')],check=True)
    subprocess.run([sys.executable,'-B',str(HERE/'native_smoke.py'),'--debugfs',str(args.debugfs),
        '--mke2fs',str(args.mke2fs),'--e2fsck',str(args.e2fsck),'--out',str(out/'native-smoke')],check=True)
    inventory.save(out/'preflight.json',{'status':'PASS','scope':'pinned reference inode accounting and synthetic native filesystem roundtrip only',
        'full_vendor_image_built':False,'hardware_tested':False,'source_component_sha256':assemble.source_identity()})
    print('Reference accounting and native synthetic roundtrip PASS; qualified producer bundles are next.')


if __name__=='__main__':main()

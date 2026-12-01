#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Account for every pinned reference inode before native materialization.

Zero unexplained rows means every inode has an explicit source-producer
decision. It does not mean its producer output exists or has passed a build.
"""
import argparse
from pathlib import Path
import sys
sys.dont_write_bytecode=True
import assemble
import inventory
import modern_cas

HERE=Path(__file__).resolve().parent


def account(reference,catalog):
    rows={};errors=[];seen=set();additions=modern_cas.additions(reference,catalog)
    for name,metadata in reference['files'].items():
        row={'reference':metadata}
        if metadata['kind']=='directory':row['producer']={'kind':'manifest-directory','path':name}
        elif metadata['kind']=='symlink':row['producer']={'kind':'manifest-symlink','target':metadata['target']}
        else:
            target='vendor/'+name;seen.add(target);claim=catalog['files'].get(target)
            if not claim:
                errors.append({'path':name,'reason':'not in producer catalog'})
            elif claim['reference_sha256']!=metadata['sha256']:
                errors.append({'path':name,'reason':'catalog differs from pinned reference content'})
            row['producer']=claim
        rows[name]=row
    for name in sorted(set(catalog['files'])-seen-{'vendor/'+n for n in additions}):errors.append({'path':name,'reason':'catalog path absent from selected image'})
    return {'schema':1,'status':'PASS' if not errors else 'FAIL',
        'scope':'reference path/content/metadata accounting only; native producer materialization not asserted',
        'reference_image_sha256':reference['image_sha256'],'rows':rows,
        'qualified_additions':{'vendor/'+n:metadata for n,metadata in additions.items()},
        'unexplained_rows':errors,'counts':catalog['counts'],'source_vendor_image_built':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reference-inventory',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args();out=assemble.fresh(args.out,host=True)
    reference=assemble.load(args.reference_inventory)
    if reference['image_sha256']!=inventory.REFERENCE_SHA256:p.error('exact selected r7 reference required')
    result=account(reference,assemble.load(HERE/'producer-catalog.json'))
    inventory.save(out/'reference-diff.json',result)
    print('Reference producer accounting '+result['status']+': '+str(len(result['rows']))+' inode rows; '+str(len(result['unexplained_rows']))+' unexplained. Native materialization remains separate.')
    return 0 if result['status']=='PASS' else 1


if __name__=='__main__':sys.exit(main())

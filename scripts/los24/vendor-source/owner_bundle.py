#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: bind proved installed owner files and four exact aliases.

Reads only the finite selected paths/aliases below an owner-installed output
root. No image, source-cache search, phone operation or new extraction attempt.
"""
import argparse
from pathlib import Path
import sys
sys.dont_write_bytecode=True
import assemble
import inventory

HERE=Path(__file__).resolve().parent


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('installed-root','extraction-receipt','device-inventory','out'):
        p.add_argument('--'+name,type=Path,required=True)
    args=p.parse_args();out=assemble.fresh(args.out,host=True)
    proof=assemble.load(args.extraction_receipt)
    if proof.get('status')!='PASS':p.error('accepted successful installed-owner extraction proof required; preserve original evidence through any schema adapter')
    catalog=assemble.load(HERE/'producer-catalog.json');files={};missing=[]
    for name,row in catalog['files'].items():
        if row['bucket']!='owner':continue
        candidates=[]
        for source in sorted({name,*row['source_aliases']}):
            path=assemble.contained(args.installed_root,source)
            if path.is_file() and inventory.sha(path)==row['reference_sha256']:
                candidates.append(source)
        if not candidates:missing.append(name);continue
        files[name]={'source':candidates[0],'sha256':row['reference_sha256'],
            'reconstruction':'exact installed bytes from selected owner output or declared equal-content alias'}
    if missing:
        inventory.save(out/'missing.json',missing)
        p.error('installed owner outputs missing; no image/cache fallback')
    if len(files)!=661:p.error('exact installed owner plus four-alias closure required')
    inventory.save(out/'receipt.json',{'schema':1,'kind':'owner','status':'PASS','files':files,
        'provenance':{'source_lock_sha256':inventory.sha(args.device_inventory),
            'recipe_sha256':inventory.sha(Path(__file__)),
            'owner_extraction_receipt_sha256':inventory.sha(args.extraction_receipt)},
        'scope':'finite installed-owner path/alias binding, not a new extraction or native rebuild',
        'owner_identity':'builder declaration; never publish this completed owner bundle'})
    inventory.save(out/'binding.json',{'owner':{'root':str(args.installed_root.resolve()),
        'receipt':str(out/'receipt.json'),'receipt_sha256':inventory.sha(out/'receipt.json')}})
    print('Owner producer bundle PASS: 661 installed paths, including four exact aliases; no new owner extraction attempt.')


if __name__=='__main__':main()

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bind a finite native/owner output map to actual producer evidence.

This adapter hashes existing producer outputs; it does not build them or turn
a historical cache into a source build. The coordinator must supply the actual
fresh build/extraction receipt and its source lock, not invent substitute proof.
"""
import argparse
from pathlib import Path
import sys
sys.dont_write_bytecode=True
import assemble
import inventory


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kind',choices=sorted(assemble.KINDS-{'repo'}),required=True)
    for name in ('root','mapping','source-lock','recipe','evidence','out'):
        p.add_argument('--'+name,type=Path,required=True)
    args=p.parse_args();out=assemble.fresh(args.out,host=True)
    evidence=assemble.load(args.evidence)
    if evidence.get('status')!='PASS':p.error('actual successful producer/extraction receipt required; use its honest format adapter if necessary')
    files={}
    for target,row in assemble.load(args.mapping).items():
        inventory.safe(target)
        if not target.startswith('vendor/'):p.error('installed vendor targets only')
        source=assemble.contained(args.root,row['source'])
        if not source.is_file():p.error('mapped producer output absent')
        if args.kind=='los' and not row.get('module'):p.error('every LOS output requires its actual producing module')
        files[target]=dict(row,sha256=inventory.sha(source))
    if not files:p.error('empty producer mapping')
    proof={'source_lock_sha256':inventory.sha(args.source_lock),'recipe_sha256':inventory.sha(args.recipe),
        ('owner_extraction_receipt_sha256' if args.kind=='owner' else 'native_build_receipt_sha256'):inventory.sha(args.evidence)}
    inventory.save(out/'receipt.json',{'schema':1,'status':'PASS','kind':args.kind,
        'files':files,'provenance':proof,'qualification':'output/receipt binding only; native source acquisition/input-trace proof remains the supplied producer evidence responsibility'})
    inventory.save(out/'binding.json',{args.kind:{'root':str(args.root.resolve()),
        'receipt':str(out/'receipt.json'),'receipt_sha256':inventory.sha(out/'receipt.json')}})
    print('Bound '+str(len(files))+' '+args.kind+' outputs to supplied producer evidence; no build or device operation.')


if __name__=='__main__':main()

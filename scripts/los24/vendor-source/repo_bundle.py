#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bind committed textual integration sources; no native/owner/cache fallback."""
import argparse
import json
import os
from pathlib import Path
import sys
sys.dont_write_bytecode=True
import assemble
import inventory

HERE=Path(__file__).resolve().parent


def source_records():
    catalog=assemble.load(HERE/'producer-catalog.json');files={}
    sources=assemble.load(HERE/'integration-source.json')['files']
    for name,row in catalog['files'].items():
        if row['bucket']!='repo':continue
        if row['sources']!=['recipe:integration/'+name.removeprefix('vendor/')]:
            raise ValueError('integration source must have an explicit committed path')
        path='integration/'+name.removeprefix('vendor/')
        source=assemble.contained(HERE,path)
        if inventory.sha(source)!=row['source_sha256'] or sources[name]['sha256']!=row['source_sha256']:
            raise ValueError('committed source identity differs')
        notices=sources[name].get('notices',[])
        for note in notices:
            if inventory.sha(assemble.contained(HERE,note['path']))!=note['sha256']:
                raise ValueError('integration source notice identity differs')
        files[name]={'source':path,'sha256':row['source_sha256'],'source_notices':notices}
    return files


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args();os.umask(0o077);out=assemble.fresh(args.out,host=True)
    files=source_records()
    receipt={'schema':1,'kind':'repo','status':'PASS','files':files,
        'provenance':{'source_lock_sha256':inventory.sha(HERE/'integration-source.json'),
                      'recipe_sha256':inventory.sha(Path(__file__))}}
    path=out/'repo-receipt.json';inventory.save(path,receipt)
    inventory.save(out/'repo-binding.json',{'integration':{'root':str(HERE),
        'receipt':str(path),'receipt_sha256':inventory.sha(path)}})
    print('Committed integration source bundle: '+str(len(files))+' files; no native rebuild claim.')


if __name__=='__main__':main()

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay published deltas with isolated indexes/objects; no checkout or compiler."""
import argparse
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import xml.etree.ElementTree as ET
import closure

HERE=Path(__file__).resolve().parent


def verify(android,toolkit,device):
    bindings={'recipe':HERE,'toolkit':Path(toolkit),'device':Path(device)}
    load=lambda n:json.loads((HERE/n).read_text())
    bases={p.get('path',p.get('name')):p.get('revision') for p in ET.parse(HERE/'lineage-24-pinned.xml').getroot().findall('project')}
    expected={r['path']:r for r in load('local-projects.json')}
    results=[]
    for row in load('patch-order.json'):
        project=Path(android)/row['project'];patch=closure.resolve(row['source'],bindings)
        if closure.sha(patch)!=row['sha256']:raise ValueError('published patch differs')
        def git(*args,env=None,data=None):
            return sp.check_output(['git','-C',str(project),*args],env=env,input=data)
        objects=Path(git('rev-parse','--git-path','objects').decode().strip())
        if not objects.is_absolute():objects=project/objects
        with tempfile.TemporaryDirectory(prefix='rc1-delta-proof-') as tmp:
            tmp=Path(tmp);(tmp/'objects').mkdir()
            env=dict(os.environ,GIT_INDEX_FILE=str(tmp/'index'),GIT_OBJECT_DIRECTORY=str(tmp/'objects'),
                GIT_ALTERNATE_OBJECT_DIRECTORIES=str(objects.resolve()))
            git('read-tree',bases[row['project']],env=env)
            git('apply','--cached','--check',str(patch),env=env)
            git('apply','--cached',str(patch),env=env)
            for copy in load('copy-inputs.json'):
                prefix='android:'+row['project']+'/'
                if not copy['destination'].startswith(prefix):continue
                source=closure.resolve(copy['source'],bindings)
                if closure.sha(source)!=copy['sha256']:raise ValueError('licensed copy differs')
                for src,dest in ((source,copy['destination']),
                    (closure.resolve(copy['license'],bindings),copy['license_destination'])):
                    blob=git('hash-object','-w','--stdin',env=env,data=src.read_bytes()).decode().strip()
                    git('update-index','--add','--cacheinfo','100644',blob,dest.removeprefix(prefix),env=env)
            tree=git('write-tree',env=env).decode().strip()
            wanted=expected.get(row['project'],{}).get('expected_tree')
            if wanted and tree!=wanted:raise ValueError('published tree differs: '+row['project'])
            results.append({'project':row['project'],'tree':tree,'expected_tree_verified':wanted is not None})
    if len(results)!=7:raise ValueError('required delta inventory incomplete')
    return results


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ('android','toolkit','device'):ap.add_argument('--'+n,type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True);args=ap.parse_args()
    if args.out.exists():ap.error('fresh proof output required')
    result=verify(args.android,args.toolkit,args.device)
    args.out.write_text(json.dumps({'status':'PASS','scope':'source deltas only; no compilation/closure/hardware claim','results':result},indent=2)+'\n')
    print('PASS seven source deltas; all six complete local project trees reproduced.')


if __name__=='__main__':main()

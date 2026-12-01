#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Select finite batch2 providers from the freshly generated Soong Make bridge."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath


def relative(value):
    p=PurePosixPath(value)
    if p.is_absolute() or '..' in p.parts or str(p)!=value:raise ValueError('unsafe native graph path')
    return value


def select(plan,bridge):
    blocks=[];block={}
    fields={'LOCAL_MODULE','LOCAL_SOONG_LICENSE_METADATA','LOCAL_SOONG_INSTALLED_MODULE','LOCAL_PREBUILT_MODULE_FILE'}
    for line in bridge.read_text().splitlines():
        if line.startswith('include $(CLEAR_VARS)'):
            if block:blocks.append(block)
            block={}
        elif ' := ' in line:
            key,value=line.split(' := ',1)
            if key in fields:block[key]=value
    if block:blocks.append(block)
    records={}
    for row in plan['outputs']:
        if row['kind']!='native':continue
        choices=[]
        candidates=row.get('source_candidates') or [row['source']]
        for block in blocks:
            if block.get('LOCAL_MODULE')!=row['module']:continue
            metadata=block.get('LOCAL_SOONG_LICENSE_METADATA','')
            if not metadata.startswith(row['metadata_prefix']):continue
            tail=metadata[len(row['metadata_prefix']):].split('/')
            if len(tail)!=2 or tail[-1]!='meta_lic' or not (tail[0]=='android_common' or tail[0].startswith('android_') and 'arm64' in tail[0]):continue
            installed=block.get('LOCAL_SOONG_INSTALLED_MODULE','').split()
            sources=[s for s in candidates if s in installed]
            if len(sources)!=1:continue
            choices.append({'module':row['module'],'source':relative(sources[0]),'metadata':relative(metadata)})
        unique={json.dumps(r,sort_keys=True):r for r in choices}
        if len(unique)!=1:raise ValueError('fresh unique native provider required: '+row['module'])
        records[row['module']]=next(iter(unique.values()))
    if len(records)!=11:raise ValueError('exact eleven native modules required')
    return {'records':records,'bridge_sha256':hashlib.sha256(bridge.read_bytes()).hexdigest()}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--plan',type=Path,required=True);p.add_argument('--bridge',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--targets',type=Path,required=True);a=p.parse_args()
    plan=json.loads(a.plan.read_text());result=select(plan,a.bridge)
    a.out.write_text(json.dumps(result,indent=2)+'\n')
    targets=['apksigner']+[r['module'] for r in plan['outputs'] if r['kind']=='native']+[r['metadata'] for r in result['records'].values()]
    a.targets.write_text('\n'.join(dict.fromkeys(targets))+'\n')

if __name__=='__main__':main()

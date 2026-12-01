#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Coordinator-only standalone helper compilation, never a legacy image recipe.

--check only validates pinned files and the finite command plan. No container,
shared LOS output/source, lock, network, target execution or owner input is used.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
sys.dont_write_bytecode=True
import assemble
import inventory


def validate(plan):
    root=Path(plan['source_root']).resolve()
    head=subprocess.check_output(['git','--no-optional-locks','-C',str(root),'rev-parse','HEAD'],text=True).strip()
    if head!=plan['source_commit'] or subprocess.check_output(['git','--no-optional-locks','-C',str(root),'status','--porcelain']):
        raise ValueError('freeze a clean helper source commit')
    recipe=assemble.load(root/'scripts/los24/vendor-source/helper-recipes.json')
    if inventory.sha(root/'scripts/los24/vendor-source/helper-recipes.json')!=plan['recipe_sha256']:
        raise ValueError('helper recipe changed')
    if not plan['targets'] or not set(plan['targets'])<=set(recipe['files']):raise ValueError('helper selection differs')
    recipe=dict(recipe,files={n:recipe['files'][n] for n in plan['targets']})
    catalog=assemble.load(root/'scripts/los24/vendor-source/producer-catalog.json')
    for target in plan['targets']:
        if catalog['files'][target]['bucket']!='project':raise ValueError('helper not in project source selection')
    for relative,digest in plan['source_files'].items():
        if inventory.sha(assemble.contained(root,relative))!=digest:raise ValueError('helper source/header changed: '+relative)
    for row in plan['tools'].values():
        if not Path(row['path']).resolve().is_relative_to('/nix/store') or inventory.sha(Path(row['path']))!=row['sha256']:
            raise ValueError('pinned immutable toolchain file changed')
    for key in {x['compiler'] for x in recipe['files'].values()}|{'strip'}:
        if key not in plan['tools']:raise ValueError('helper compiler/strip tool absent')
    return root,recipe


def routes(source,destination):
    lines=['struct route_ctl { const char *name; const char *value; };']
    for route in ET.parse(source).getroot():
        lines.append('static const struct route_ctl route_'+route.get('name').replace('-','_')+'[] = {')
        lines.extend('    {'+json.dumps(c.get('name'))+', '+json.dumps(c.get('value'))+'},' for c in route)
        lines.append('};')
    destination.write_text('\n'.join(lines)+'\n')


def argv(row,root,output,generated,tools):
    flags=[]
    for flag in row['flags']:
        flags.append('-Wl,--version-script='+str(assemble.contained(root,flag.split(':',1)[1])) if flag.startswith('@version:') else flag)
    result=[tools[row['compiler']]['path'],*flags]
    if row['static']:result.append('-static')
    result.extend(['-ffile-prefix-map='+str(root)+'=.', '-fdebug-prefix-map='+str(output.parent)+'=.'])
    if row.get('routes'):result.append('-I'+str(generated))
    result.extend(str(assemble.contained(root,s)) for s in row['sources'])
    return [*result,*row['link'],'-o',str(output)]


def run_owned(command,log,environment):
    child=None
    try:
        with log.open('w') as stream:
            child=subprocess.Popen(command,stdout=stream,stderr=subprocess.STDOUT,env=environment,start_new_session=True)
            inventory.save(log.with_suffix('.process.json'),{'pid':child.pid,'pgid':child.pid,'cleanup_owner':'invoking coordinator; compiler group only'})
            if child.wait()!=0:raise ValueError('native compile/link failed; see '+str(log))
    finally:
        previous={s:signal.signal(s,signal.SIG_IGN) for s in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP)}
        try:
            if child and child.poll() is None:
                os.killpg(child.pid,signal.SIGTERM)
                try:child.wait(timeout=15)
                except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait()
        finally:
            for sig,value in previous.items():signal.signal(sig,value)


def check_elf(path,static):
    data=path.read_bytes()
    if data[:6]!=b'\x7fELF\x02\x01' or struct.unpack_from('<H',data,18)[0]!=183:
        raise ValueError('helper is not AArch64 ELF64')
    offset=struct.unpack_from('<Q',data,32)[0];size,count=struct.unpack_from('<HH',data,54)
    if size<56 or offset+size*count>len(data):raise ValueError('invalid helper program headers')
    if static and any(struct.unpack_from('<I',data,offset+i*size)[0]==3 for i in range(count)):
        raise ValueError('static helper unexpectedly needs a dynamic interpreter')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,required=True);parser.add_argument('--plan-sha256',required=True)
    parser.add_argument('--out',type=Path,required=True);parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    if inventory.sha(args.plan)!=args.plan_sha256:parser.error('helper plan changed')
    plan=assemble.load(args.plan);root,recipe=validate(plan);out=args.out.absolute()
    if out.exists() or any(p.is_symlink() for p in (out,*out.parents)):parser.error('fresh helper output without symlink ancestors required')
    if not out.is_relative_to(Path.home()/'A9-build/los24-rc1/kenpachi'):parser.error('new local Kenpachi helper output required')
    if args.check:
        print(json.dumps({'status':'PASS','targets':len(recipe['files']),'source_files':len(plan['source_files']),
            'tools':len(plan['tools']),'shared_build_lock_needed':False,'output_consumed':False,
            'scope':'Read-only frozen-source/toolchain/recipe validation; no compiler or target executed.'},indent=2));return 0
    if shutil.disk_usage(out.parent).free<16*1024**3:raise ValueError('retain 15 GiB plus helper build budget')
    os.umask(0o077);out.mkdir();generated=out/'generated';generated.mkdir();(out/'tmp').mkdir();payloads=out/'payloads';payloads.mkdir()
    def interrupted(sig,frame):raise KeyboardInterrupt('coordinator signal '+str(sig))
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):signal.signal(sig,interrupted)
    environment={'PATH':'/run/current-system/sw/bin:/usr/bin:/bin','LANG':'C','LC_ALL':'C',
        'TMPDIR':str(out/'tmp'),'SOURCE_DATE_EPOCH':'1794009600'}
    commands=[];files={}
    for target,row in recipe['files'].items():
        output=payloads/target;output.parent.mkdir(parents=True,exist_ok=True)
        if row.get('routes'):routes(assemble.contained(root,row['routes']),generated/'routes.h')
        command=argv(row,root,output,generated,plan['tools']);commands.append({'target':target,'argv':command})
        run_owned(command,out/(Path(target).name+'.compile.log'),environment)
        if row['strip']:run_owned([plan['tools']['strip']['path'],'--strip-unneeded',str(output)],out/(output.name+'.strip.log'),environment)
        check_elf(output,row['static']);files[target]={'source':target,'sha256':inventory.sha(output),'module':'published project helper '+target}
    validate(plan)
    native=out/'native-build.json';inventory.save(native,{'status':'PASS','kind':'project-standalone-native-build',
        'source_commit':plan['source_commit'],'source_lock_sha256':args.plan_sha256,'recipe_sha256':plan['recipe_sha256'],
        'source_files':plan['source_files'],'tools':plan['tools'],'commands':commands,'files':files,
        'target_executed':False,'shared_sources_modified':False,'hardware_qualified':False,
        'qualification':str(len(files))+' native compiler/link outputs only; not final vendor hardware qualification.'})
    receipt=out/'receipt.json';inventory.save(receipt,{'schema':1,'status':'PASS','kind':'project','files':files,
        'provenance':{'source_lock_sha256':args.plan_sha256,'recipe_sha256':plan['recipe_sha256'],
            'native_build_receipt_sha256':inventory.sha(native)}})
    inventory.save(out/'binding.json',{'project':{'root':str(payloads),'receipt':str(receipt),'receipt_sha256':inventory.sha(receipt)}})
    print('Standalone helper build PASS22; partial project binding only. No target/device execution.');return 0

if __name__=='__main__':sys.exit(main())

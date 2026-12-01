#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bind policy bucket 2 to LOS24's own producing-module compliance metadata.

Default is read-only Python preview. --native invokes the build's textnotice
and listshare tools (COORDINATOR ONLY). Final mode requires completed r4 output.
Old retained bytes differing from module outputs are a materialization task,
never evidence that a similarly named LOS module produced those old bytes.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess as sp

HERE=Path(__file__).resolve().parent
SKIP={'obj','gen','unstripped','before_final_validations','before_common_part','local','relocated','stripped','include',
      'classes','javac','dex','kotlin','turbine','resources','res','aar','jarjar','javadoc','kapt'}


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def metadata(path):
    """Read the actual text protobuf scalar fields and annotated dependency paths.

    Native tools remain authoritative for notice/source-sharing resolution.
    JSON-style quoted protobuf scalars here need no protobuf compiler/runtime.
    """
    text=path.read_text();result={}
    for key,value in re.findall(r'^([a-z_]+):\s*("(?:[^"\\]|\\.)*")',text,re.M):
        result.setdefault(key,[]).append(json.loads(value))
    result['deps']=re.findall(r'^\s+file:\s*"([^"\n]+)"',text,re.M)
    result['metadata_sha256']=sha(path);result['metadata_path']=str(path)
    return result


def index(root,wanted):
    # The generated Soong -> Make bridge directly binds module, architecture,
    # output and metadata. Read one sequential file, not millions of out dirs.
    exact=root/'soong/Android-lineage_a9_gsi.mk'
    files=[exact] if exact.is_file() else sorted((root/'soong').glob('Android-*.mk'))
    if not files:raise ValueError('generated Soong Android-*.mk module index absent')
    by_name={};seen=set();block={}
    source=root.parent
    def consume():
        name=block.get('LOCAL_MODULE','');meta=block.get('LOCAL_SOONG_LICENSE_METADATA','')
        outputs=[block.get(k,'') for k in ('LOCAL_PREBUILT_MODULE_FILE','LOCAL_SOONG_INSTALLED_MODULE')]
        keys={name,*[Path(x).name for x in outputs if x]}
        if not keys.intersection(wanted) or not meta or meta in seen:return
        variants=[v for v in Path(meta).parts if v.startswith('android_')]
        if not any(v=='android_common' or 'arm64' in v for v in variants):return
        seen.add(meta);path=source/meta
        if path.is_file():record=metadata(path)
        else:record={'module_name':[name],'metadata_path':str(path),'metadata_sha256':None,
                     'installed':[block['LOCAL_SOONG_INSTALLED_MODULE']] if block.get('LOCAL_SOONG_INSTALLED_MODULE') else [],
                     'built':[block['LOCAL_PREBUILT_MODULE_FILE']] if block.get('LOCAL_PREBUILT_MODULE_FILE') else [],
                     'pending_metadata_build':True}
        record['generated_module_index']=[str(f) for f in files]
        keys.update(Path(n).name for k in ('built','installed') for n in record.get(k,[]))
        for key in keys:by_name.setdefault(key,[]).append(record)
    selected={'LOCAL_MODULE','LOCAL_SOONG_LICENSE_METADATA','LOCAL_PREBUILT_MODULE_FILE','LOCAL_SOONG_INSTALLED_MODULE'}
    for path in files:
        with path.open() as stream:
            for line in stream:
                if line.startswith('include $(CLEAR_VARS)'):
                    consume();block={}
                elif line.startswith('LOCAL_') and ' := ' in line:
                    key,value=line.rstrip('\n').split(' := ',1)
                    if key in selected:block[key]=value
        consume();block={}
    return by_name,len(seen)


def choose(row, by_name):
    name=Path(row['path']).name;choices=by_name.get(name,[])+by_name.get(row['module_hint'],[])
    unique={r['metadata_path']:r for r in choices}
    def rank(record):
        paths=[p for k in ('built','installed') for p in record.get(k,[]) if Path(p).name==name]
        vendor=any('/vendor/' in p for p in record.get('installed',[]))
        return (bool(paths),vendor,bool(record.get('installed')), '_shared' in record['metadata_path'],
                'android_arm64' in record['metadata_path'],record['metadata_path'])
    return max(unique.values(),key=rank) if unique else None


def command(argv,log,source):
    print('COORDINATOR-RUN: '+shlex.join(list(map(str,argv))),flush=True)
    with log.open('wb') as stream:sp.run(list(map(str,argv)),cwd=source,check=True,stdout=stream,stderr=sp.STDOUT)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,default=Path('/share/build/los24'))
    p.add_argument('--build-out',type=Path,required=True)
    p.add_argument('--policy',type=Path,default=HERE/'notices/distribution-policy.json')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--mode',choices=['preview','final'],default='preview')
    p.add_argument('--system-build',type=Path,default=Path('/share/build/los24-rc1/toshiro/system-build.json'))
    p.add_argument('--native',action='store_true')
    p.add_argument('--shipping-vendor',type=Path,help='freshly extracted final candidate vendor; required for final producer binding')
    args=p.parse_args();source=args.source.resolve();build=args.build_out.resolve()
    if args.out.exists():p.error('retain old evidence; use a fresh --out')
    if not build.is_relative_to(source):p.error('build output must belong to the selected AOSP checkout')
    build_record=None
    if args.mode=='final':
        if not args.system_build.is_file():p.error('r4 is not complete; do not interrupt or restart it')
        build_record=json.loads(args.system_build.read_text())
        if build.name!='out-rc1-user' or build_record['inputs'].get('variant')!='user':p.error('final requires the completed r4 user output')
        if sha(build_record['artifacts']['system']['path'])!=build_record['artifacts']['system']['sha256']:p.error('completed r4 SYSTEM differs')
        if not args.native:p.error('final requires native textnotice/listshare resolution')
        if args.shipping_vendor is None or not args.shipping_vendor.is_dir():p.error('final requires --shipping-vendor from the final candidate, not old H2 hashes')
    args.out.mkdir(parents=True)
    policy=json.loads(args.policy.read_text());wanted=[r for r in policy['files'] if r['bucket']=='los24-compliance']
    print('Indexing target compliance metadata, read-only: '+str(build),flush=True)
    names={r['module_hint'] for r in wanted}|{Path(r['path']).name for r in wanted}
    names|={n.removesuffix('.so') for n in names}
    names|={n+'_vendor' for n in list(names)}
    by_name,count=index(build,names);bindings=[];metas=set();errors=[]
    for row in wanted:
        row=dict(row)
        if args.shipping_vendor is not None:
            candidate=args.shipping_vendor/row['path'].removeprefix('/vendor/')
            if not candidate.is_file():
                bindings.append({'path':row['path'],'status':'pending-module-build','reason':'selected final vendor member absent'})
                continue
            row['sha256']=sha(candidate)
        record=choose(row,by_name)
        result={'path':row['path'],'retained_sha256':row['sha256'],'module_hint':row['module_hint']}
        if record is None:
            result.update(status='pending-module-build',reason='no target producing-module compliance metadata in selected out')
        else:
            result.update(module=record.get('module_name',[]),metadata=record)
            outputs=[source/n for key in ('installed','built') for n in record.get(key,[]) if Path(n).name==Path(row['path']).name]
            outputs=[n for n in outputs if n.is_file()]
            result['producer_outputs']=[{'path':str(n),'sha256':sha(n)} for n in outputs]
            matches=[r for r in result['producer_outputs'] if r['sha256']==row['sha256']]
            result['status']='producer-byte-match' if matches else 'pending-materialization'
            result['action']='retain exact matching producer' if matches else 'build/select declared module output, preserve required packaging transforms, then revalidate full runtime/linker'
            if any(c in record.get('license_conditions',[]) for c in ('proprietary','not_allowed')):
                result['status']='blocked-private-module';errors.append(row['path']+': native compliance disallows public redistribution')
            metas.add(record['metadata_path'])
        bindings.append(result)
    commands=[]
    tools=build/'host/linux-x86/bin'
    # One native graph resolution for exactly the selected module roots. Do
    # not hand-roll Android's static/dynamic notice propagation semantics.
    response=args.out/'metadata.rsp'
    response.write_text('\n'.join(shlex.quote(str(Path(n).relative_to(source))) for n in sorted(metas))+'\n')
    if metas:
        for tool,output in [('textnotice','LOS24-NOTICE.txt'),('listshare','LOS24-SOURCE-SHARING.txt')]:
            argv=[tools/tool,'-o',args.out/output,'@'+str(response.resolve())]
            commands.append(shlex.join(list(map(str,argv))))
            if args.native:
                if not (tools/tool).is_file():errors.append('missing build host tool: '+tool)
                else:
                    try:command(argv,args.out/(tool+'.log'),source)
                    except sp.CalledProcessError:errors.append(tool+': resolution failed; see native log')
    else:errors.append('no compliance roots resolved')
    pending=[r['path'] for r in bindings if r['status']!='producer-byte-match']
    result={'status':'PASS' if args.mode=='final' and not errors and not pending else 'PREVIEW' if args.mode=='preview' else 'INCOMPLETE',
        'mode':args.mode,'policy_sha256':sha(args.policy),'build_out':str(build),'metadata_records_indexed':count,
        'system_build_sha256':sha(args.system_build) if build_record else None,
        'bindings':bindings,'pending_materialization':pending,'errors':errors,'coordinator_commands':commands,
        'native_notice_sha256':sha(args.out/'LOS24-NOTICE.txt') if (args.out/'LOS24-NOTICE.txt').exists() else None,
        'native_share_sha256':sha(args.out/'LOS24-SOURCE-SHARING.txt') if (args.out/'LOS24-SOURCE-SHARING.txt').exists() else None}
    (args.out/'compliance.json').write_text(json.dumps(result,indent=2)+'\n')
    (args.out/'materialization-plan.json').write_text(json.dumps({'scope':'candidate LOS24 module outputs; validate ABI/linker/packaging before shipping',
        'files':[{'path':r['path'],'module':r.get('module'), 'metadata_path':r.get('metadata',{}).get('metadata_path'),
                  'producer_outputs':r.get('producer_outputs',[]),'status':r['status'],'action':r.get('action','build the declared producing module and compliance metadata')}
                 for r in bindings]},indent=2)+'\n')
    print(json.dumps({'status':result['status'],'indexed':count,'bound':sum('module' in r for r in bindings),
        'rows':len(bindings),'pending_materialization':len(pending),'errors':errors},indent=2))
    if args.mode=='final' and result['status']!='PASS':raise SystemExit(1)


if __name__=='__main__':main()

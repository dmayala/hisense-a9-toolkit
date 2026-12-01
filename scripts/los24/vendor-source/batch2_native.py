#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Coordinator-only batch2 native build. Default checks take no lock or container."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import shlex
import shutil
import signal
import subprocess as sp
import sys
import tarfile
import zipfile
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
SIGNALS=(signal.SIGTERM,signal.SIGINT,signal.SIGHUP)


def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def save(p,v):Path(p).write_text(json.dumps(v,indent=2)+'\n')
def load(p):return json.loads(Path(p).read_text())
def module(path,name):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def relative(value):
    p=PurePosixPath(value)
    if p.is_absolute() or '..' in p.parts or str(p)!=value:raise ValueError('unsafe staged path')
    return value

def verify(p):
    if p['kind']!='los-native-batch2-plan' or p['schema']!=1:raise ValueError('batch2 plan schema')
    if sha(__file__)!=p['runner_sha256']:raise ValueError('runner differs')
    for file,digest in {**p['controls'],**p['tools']}.items():
        if sha(file)!=digest:raise ValueError('frozen source/control differs: '+file)
    if len(p['outputs'])!=13 or len({r['target'] for r in p['outputs']})!=13:raise ValueError('exact thirteen outputs required')
    if len([r for r in p['outputs'] if r['kind']=='native'])!=11:raise ValueError('eleven native modules required')
    for r in p['outputs']:
        relative(r['target'])
        if r['kind']=='native':
            for name in r.get('source_candidates') or [r['source']]:
                if not relative(name).startswith(p['out_dir']+'/'):raise ValueError('foreign native output')
            if not relative(r['metadata_prefix'].rstrip('/')).startswith(p['out_dir']+'/soong/.intermediates/'):raise ValueError('foreign metadata prefix')
    for name in p['stage_files']:relative(name)
    if stage_digest(p['stage_files'])!=p['stage_digest']:raise ValueError('stage digest differs')
    for name in ('out','cidfile'):
        if Path(p[name]).exists() or Path(p[name]).is_symlink():raise ValueError('fresh '+name+' required')
    if Path(p['cidfile']).resolve().is_relative_to(Path(p['build_mount']).resolve()):raise ValueError('local CID outside build mount required')
    if not Path(p['out']).resolve().is_relative_to(Path(p['build_mount']).resolve()):raise ValueError('build output mount differs')
    prior=load(p['predecessor']['receipt'])
    if sha(p['predecessor']['receipt'])!=p['predecessor']['sha256'] or prior.get('status')!='PASS' or prior.get('restored_shared_sources') is not True:raise ValueError('restored predecessor completion required')
    old=module(p['previous_runner'],'batch1_owned_source_helpers')
    template=old.load_module(p['template'],p['template_sha256'],'batch2_reviewed_container')
    guard=old.load_module(p['source_preflight'],p['controls'][p['source_preflight']],'batch2_source_guard')
    selection=load(p['source_plan']);guard.validate_plan(selection,Path(p['manifest']))
    if sha(p['manifest'])!=p['base_manifest_sha256'] or sha(p['source_plan'])!=p['source_plan_sha256']:raise ValueError('manifest/source selection differs')
    if selection['root']!=p['root']:raise ValueError('source root differs')
    # Pure immutable source/dependency verification; no source switches or output writes.
    h=module(HERE/'platform-hals/stage.py','batch2_hal_stage');h.load_payload(p['repositories']);h.verify_platform(p['root'])
    module(HERE/'project-resources/stage.py','batch2_resources_stage').check()
    return old,template,guard,selection

def stage_digest(files):return hashlib.sha256(json.dumps(files,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def stage_sources(p,snapshot):
    h=module(HERE/'platform-hals/stage.py','batch2_hal_stage_runtime')
    h.stage(p['repositories'],snapshot/'rc1m-batch2/platform-hals')
    module(HERE/'project-resources/stage.py','batch2_resources_stage_runtime').stage(snapshot/'rc1m-batch2/project-resources')
    extra=snapshot/'rc1m-batch2/platform-extra';extra.mkdir()
    shutil.copyfile(HERE/'platform-extra/Android.bp',extra/'Android.bp')
    shutil.copytree(HERE/'platform-extra/notices',extra/'notices')
    mk=snapshot/p['product_file'];mk.write_bytes(mk.read_bytes()+p['device_append'].encode())
    observed={x.relative_to(snapshot).as_posix():sha(x) for x in (snapshot/'rc1m-batch2').rglob('*') if x.is_file()}
    observed[p['product_file']]=sha(mk)
    if observed!=p['stage_files']:raise ValueError('staged source/recipe differs')
    return observed

def build_script(p,stage):
    q=shlex.quote
    return '''#!/usr/bin/env bash
set -euo pipefail
cd '''+q(p['root'])+'''
unset WITH_ADB_INSECURE A9_RELEASE_KEYS NINJA_ARGS NINJA_EXTRA_ARGS SISO_EXPERIMENTS LD_PRELOAD LD_LIBRARY_PATH
export A9_WITH_GAPPS=false OUT_DIR='''+q(p['out_dir'])+''' SOONG_NINJA=ninja
export NINJA_EXTRA_ARGS='-w missingoutfile=err -w oldoutput=err -w outputdir=err'
python3 '''+q(str(stage/'clock_preflight.py'))+''' --out '''+q(str(stage/'clock-canary'))+'''
source build/envsetup.sh
lunch '''+q(p['lunch'])+'''
certificate="$(get_build_var DEFAULT_SYSTEM_DEV_CERTIFICATE)"
if [[ "$certificate" != 'build/make/target/product/security/testkey' ]]; then
  echo 'Unexpected default app certificate; public testkey required' >&2
  exit 1
fi
# First generate the exact staged graph; then build modules and their actual metadata.
m nothing
python3 '''+q(str(stage/'batch2_graph.py'))+''' --plan '''+q(str(stage/'build-inputs.json'))+''' --bridge '''+q(p['out_dir']+'/soong/Android-lineage_a9_gsi.mk')+''' --out '''+q(str(stage/'selection.json'))+''' --targets '''+q(str(stage/'m-targets.txt'))+'''
python3 '''+q(str(stage/'clock_preflight.py'))+''' --measure-only --out '''+q(str(stage/'clock-before-build'))+'''
mapfile -t native_targets < '''+q(str(stage/'m-targets.txt'))+'''
m -j'''+str(p['jobs'])+''' "${native_targets[@]}"
python3 '''+q(str(stage/'batch2_signing.py'))+''' --plan '''+q(str(stage/'build-inputs.json'))+''' --selection '''+q(str(stage/'selection.json'))+''' --tool '''+q(p['out_dir']+'/host/linux-x86/bin/apksigner')+''' --out '''+q(str(stage/'signatures.json'))+'''
'''

def extract_icu(p,out,old):
    expected=p['accepted_target_files'];archive=Path(expected['path'])
    if sha(archive)!=expected['sha256'] or archive.stat().st_size!=expected['bytes']:raise ValueError('accepted target_files changed')
    work=out/'icu-extraction';work.mkdir();apex=work/'com.android.i18n.apex';payload=work/'apex_payload.img'
    def extract(zip_path,name,destination,limit):
        with zipfile.ZipFile(zip_path) as z:
            entries=[i for i in z.infolist() if i.filename==name]
            if len(entries)!=1 or not 0<entries[0].file_size<=limit:raise ValueError('unique bounded ZIP member required')
            with z.open(entries[0]) as src,destination.open('xb') as dst:shutil.copyfileobj(src,dst)
    extract(archive,'SYSTEM/apex/com.android.i18n.apex',apex,256*1024**2)
    extract(apex,'apex_payload.img',payload,256*1024**2)
    inspect=module(HERE/'platform-extra/inspect_elf.py','batch2_icu_elf').inspect
    result={};traces={}
    for row in p['outputs']:
        if row['kind']!='icu-apex':continue
        dest=work/Path(row['target']).name
        member=row['icu_member']
        if member not in ('lib64/libicui18n.so','lib64/libicuuc.so'):raise ValueError('ICU member scope differs')
        with (work/(dest.name+'.log')).open('w') as log:
            sp.run([p['debugfs']['path'],'-R','dump -p /'+member+' '+str(dest),str(payload)],stdout=log,stderr=sp.STDOUT,check=True)
        if not dest.is_file() or dest.is_symlink():raise ValueError('ICU extraction failed')
        info=inspect(dest.read_bytes(),row['required_soname'])
        trace=dict(container_sha256=expected['sha256'],payload_sha256=sha(payload),member=member,sha256=sha(dest),required_soname=row['required_soname'],elf_machine=183)
        metadata=work/(dest.name+'.json');save(metadata,dict(kind='icu-apex-extraction-provenance',target=row['target'],**trace,license_qualified=False,apex_sha256=sha(apex),elf=info))
        result[row['target']]=(dest,metadata);traces[row['target']]=trace
    if sha(archive)!=expected['sha256']:raise ValueError('accepted target_files changed during extraction')
    return result,traces

def source_license_loader(p,staged_files):
    import xml.etree.ElementTree as ET
    projects={e.get('path') or e.get('name'):e.get('revision') for e in ET.parse(p['manifest']).getroot().findall('project')}
    def read(name):
        relative(name)
        prefix=p['device_relative']+'/'
        if name.startswith(prefix) and name[len(prefix):] in staged_files:
            file=Path(p['root'])/name;data=file.read_bytes()
            if hashlib.sha256(data).hexdigest()!=staged_files[name[len(prefix):]]:raise ValueError('staged notice changed')
            return {'data':data,'provenance':{'kind':'published-stage','stage_digest':p['stage_digest'],'path':name}}
        matches=[k for k in projects if name.startswith(k+'/')]
        if not matches:raise FileNotFoundError(name)
        project=max(matches,key=len);rev=projects[project];part=name[len(project)+1:];seen=set()
        for _ in range(8):
            if part in seen:raise ValueError('license Git symlink cycle')
            seen.add(part)
            entry=sp.check_output(['git','-C',str(Path(p['root'])/project),'ls-tree',rev,'--',part],text=True).strip()
            if not entry:raise FileNotFoundError(name)
            mode,kind,oid=entry.split('\t',1)[0].split();data=sp.check_output(['git','-C',str(Path(p['root'])/project),'cat-file','blob',oid])
            if kind!='blob':raise ValueError('license source not a blob')
            if mode in ('100644','100755'):return {'data':data,'provenance':{'kind':'manifest-git','project':project,'revision':rev,'path':part,'blob':oid,'declared_path':name}}
            if mode!='120000':raise ValueError('nonregular license source')
            part=posixpath.normpath(posixpath.join(posixpath.dirname(part),data.decode()))
            relative(part)
        raise ValueError('license Git symlink depth exceeded')
    return read

def execute(p,plan_sha,old,template,guard,selection):
    root=Path(p['root']);out=Path(p['out']);out.mkdir();stage=out/'source-stage';stage.mkdir();save(stage/'build-inputs.json',p)
    source_guard=guard.SourceGuard(selection,p['manifest'],out/'platform-sources.json')
    device=root/p['device_relative'];snapshot=stage/'device';backup=out/'shared-device-before-build'
    swap=old.DeviceSwap(device,snapshot,backup);terminal=True;patched=False;common=root/'vendor/lineage/config/common.mk';before=None;selected=None
    owner=p['owner'];receipt=None
    for sig in SIGNALS:signal.signal(sig,template.stop_signal)
    with (root/'.build-lock').open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if lock.read().strip()!='free':raise RuntimeError('existing lock owned; never break')
        lock.seek(0);lock.truncate();lock.write(owner+'\n');lock.flush()
        try:
            source_guard.select()
            if shutil.disk_usage(p['toolkit']).free<15*1024**3:raise RuntimeError('retain 15GiB local free')
            archive=stage/'device.tar'
            with archive.open('wb') as f:sp.run(['git','-C',selection['device_source'],'archive',selection['device_commit']],stdout=f,check=True)
            snapshot.mkdir()
            with tarfile.open(archive) as f:f.extractall(snapshot,filter='data')
            staged_files=stage_sources(p,snapshot)
            release_patch=Path(selection['toolkit_source'])/'scripts/los24/release/lineage-common.patch'
            before=common.read_bytes();sp.run(['git','-C',str(root/'vendor/lineage'),'apply','--check',str(release_patch)],check=True)
            with old.no_signals():
                sp.run(['git','-C',str(root/'vendor/lineage'),'apply',str(release_patch)],check=True);patched=True;selected=common.read_bytes()
            swap.install();guard.api_contract(root,p['manifest'],Path(selection['device_source']),device_tree=device)
            for src,name in [(Path(selection['toolkit_source'])/'scripts/los24/release/clock_preflight.py','clock_preflight.py'),(HERE/'batch2_graph.py','batch2_graph.py'),(HERE/'batch2_signing.py','batch2_signing.py')]:shutil.copyfile(src,stage/name)
            script=stage/'build-extra.sh';script.write_text(build_script(p,stage))
            image=sp.check_output(['sudo','podman','image','inspect','--format','{{.Id}}',p['container_tag']],text=True).strip().removeprefix('sha256:')
            if image!=p['container_image']:raise ValueError('pinned local image differs')
            cid=Path(p['cidfile']);cid.parent.mkdir(parents=True,exist_ok=False);label=os.urandom(16).hex();name=owner+'-'+label
            if sp.run(['sudo','podman','container','exists',name]).returncode!=1:raise RuntimeError('owned container name not fresh')
            argv=['sudo','podman','run','--rm','--pull=never','--network=none','--name',name,'--label','a9.owner='+label,'--cidfile',str(cid),'--user',str(os.getuid())+':'+str(os.getgid()),'--memory',p['memory'],'--memory-swap','-1','--cpu-shares','128','--blkio-weight','10','-v',p['build_mount']+':'+p['build_mount'],'-e','HOME='+p['container_home'],'-w',str(root),image,'bash',str(script)]
            save(out/'container-argv.json',argv)
            try:template.native_container(argv,out/'native-build.log',cid,name,label)
            except template.CleanupUncertain:terminal=False;raise
            selection_record=load(stage/'selection.json');signing=load(stage/'signatures.json');files={}
            for record in selection_record['records'].values():
                for key in ('source','metadata'):
                    rel=record[key];files[rel]=old.copy_output(root/rel,out/'native-outputs'/rel)
            icu,traces=extract_icu(p,out,old);outputs={};notice_exports={};artifact_checks={}
            for r in p['outputs']:
                if r['kind']=='native':
                    record=selection_record['records'][r['module']];payload=Path(files[record['source']]['path']);metadata=Path(files[record['metadata']]['path'])
                else:payload,metadata=icu[r['target']];record={}
                result=old.copy_output(payload,out/'payloads'/r['target'])
                if r['target'].endswith('.apk'):
                    signed=signing['outputs'][r['target']]
                    if signed['status']!='PASS' or signed['source']!=record['source'] or signed['sha256']!=result['sha256'] or signed['certificate_sha256']!=p['public_certificate_sha256']:raise ValueError('copied RRO differs from verified signed artifact')
                artifact_checks[r['target']]=module(HERE/'batch2_artifacts.py','batch2_artifacts_check').verify(Path(result['path']),r['target'],p['public_certificate_sha256'])
                notices=[]
                for n in r['license_notices']:
                    if sha(n)!=p['controls'][n]:raise ValueError('published source notice changed')
                    if n not in notice_exports:notice_exports[n]=old.copy_output(n,out/'license-inputs'/(str(len(notice_exports))+'-'+Path(n).name))
                    notices.append(notice_exports[n])
                outputs[r['target']]=dict(source=result['path'],sha256=result['sha256'],bytes=result['bytes'],module=r['module'],native_source=record.get('source'),native_metadata=record.get('metadata'),producer_metadata=str(metadata),producer_metadata_sha256=sha(metadata),license_trace={'status':'SOURCE_LICENSES_ONLY_FINAL_NOTICE_PENDING','notices':notices})
            roots=list(p['notice_roots'])+[{'original':r['metadata'],'path':files[r['metadata']]['path'],'sha256':files[r['metadata']]['sha256']} for r in selection_record['records'].values()]
            graph=module(HERE/'notice_graph.py','batch2_notice_graph').snapshot(root,out/'notice-graph',roots,source_license_loader(p,staged_files))
            receipt=dict(schema=1,status='BUILT_PENDING_RESTORATION',kind='los-native-batch2',restored_shared_sources=False,materialized=False,plan_sha256=plan_sha,base_manifest_sha256=p['base_manifest_sha256'],source_plan_sha256=p['source_plan_sha256'],stage_digest=p['stage_digest'],runner_sha256=sha(__file__),template_sha256=p['template_sha256'],container_image=image,controls=p['controls'],tools=p['tools'],selection=selection_record,files=files,outputs=outputs,icu_extraction=traces,artifact_checks=artifact_checks,signing=signing,notice={'status':'REFUSED','reason':'final per-destination producer/license closure pending'},notice_graph={'status':graph['status'],'path':str(out/'notice-graph/graph.json'),'sha256':sha(out/'notice-graph/graph.json'),'nodes':len(graph['nodes']),'missing':graph['missing']})
            save(out/'native-build.json',receipt)
        finally:
            for sig in SIGNALS:signal.signal(sig,signal.SIG_IGN)
            if not terminal:raise RuntimeError('owned container terminal unproved; retain source/lock owner')
            swap.restore()
            if patched:
                if common.read_bytes()!=selected:raise RuntimeError('selected Lineage file changed; retain owner')
                common.write_bytes(before)
            source_guard.restore()
            lock.seek(0)
            if lock.read().strip()!=owner:raise RuntimeError('owner changed; retain marker')
            lock.seek(0);lock.truncate();lock.write('free\n');lock.flush()
    receipt['status']='PASS';receipt['restored_shared_sources']=True;save(out/'native-build.json',receipt)
    save(out/'binding.json',{'schema':1,'kind':'los-native-batch2-binding','receipt_sha256':sha(out/'native-build.json'),'plan_sha256':plan_sha,'files':outputs,'notice':receipt['notice']})
    print('Batch2 native PASS13; sources restored; final NOTICE remains refused.')

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--plan',type=Path,required=True);a.add_argument('--plan-sha256',required=True);a.add_argument('--execute',action='store_true');a.add_argument('--check',action='store_true');args=a.parse_args()
    if args.execute and args.check:a.error('choose check or execute')
    if sha(args.plan)!=args.plan_sha256:a.error('plan hash differs')
    p=load(args.plan);old,template,guard,selection=verify(p)
    if not args.execute:print('Batch2 read-only source/control check PASS13; no lock/container/output');return
    execute(p,args.plan_sha256,old,template,guard,selection)

if __name__=='__main__':main()

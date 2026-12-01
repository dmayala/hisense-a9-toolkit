#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Coordinator-only isolated Wi-Fi legacy backend build; --check is read-only.

Use the accepted container cleanup, SourceGuard and DeviceSwap lifecycles.
Never widen the clock gate, break a LOS lock, or alter the global WLAN selection.
"""
import argparse,fcntl,hashlib,importlib.util,json,os,shlex,shutil,signal
import subprocess as sp
import sys,tarfile
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
MODULE='a9_rc1m_wifi_hal'
PROBE='a9_rc1m_wifi_table_smoke'
TARGET='vendor/lib64/a9-wifi/hal/libwifi-hal.so'

def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def save(path,value):Path(path).write_text(json.dumps(value,indent=2)+'\n')
def load(path):return json.loads(Path(path).read_text())
def module(path,name):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def stop_signal(signum,frame):raise KeyboardInterrupt('coordinator signal '+str(signum))

class CleanupUncertain(RuntimeError):pass

def native_container(argv,log,cidfile,name,label):
 """Stop/wait for this invocation's container and CLI before restoring sources."""
 process=None
 try:
  with log.open('w') as stream:
   process=sp.Popen(argv,stdout=stream,stderr=sp.STDOUT,start_new_session=True)
   save(log.with_suffix('.process.json'),{'pid':process.pid,'pgid':process.pid,'cleanup_owner':'invoking coordinator runner','container':name,'container_cidfile':str(cidfile)})
   rc=process.wait()
   if rc:raise RuntimeError('supplemental build failed rc='+str(rc)+'; see '+str(log))
 finally:
  old={s:signal.signal(s,signal.SIG_IGN) for s in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP)}
  cleanup_error=None
  try:
   try:
    exists=sp.run(['sudo','podman','container','exists',name])
    if exists.returncode==0:
     actual=sp.check_output(['sudo','podman','inspect','--format','{{index .Config.Labels "a9.owner"}}',name],text=True).strip()
     if actual!=label:raise CleanupUncertain('container ownership label changed; do not stop a different owner')
     sp.run(['sudo','podman','stop','--time','30',name],check=True)
     terminal=sp.run(['sudo','podman','container','exists',name])
     if terminal.returncode==0:
      state=sp.check_output(['sudo','podman','inspect','--format','{{.State.Running}}',name],text=True).strip()
      if state!='false':raise CleanupUncertain('owned container still running')
     elif terminal.returncode!=1:raise CleanupUncertain('cannot prove owned container terminal')
    elif exists.returncode!=1:raise CleanupUncertain('cannot inspect owned container')
   except BaseException as exc:cleanup_error=exc
   # Even if container cleanup fails, reap the CLI before returning uncertainty.
   if process and process.poll() is None:
    os.killpg(process.pid,signal.SIGTERM)
    try:process.wait(timeout=35)
    except sp.TimeoutExpired:
     os.killpg(process.pid,signal.SIGKILL);process.wait()
   if cleanup_error:raise CleanupUncertain(str(cleanup_error)) from cleanup_error
  finally:
   for sig,value in old.items():signal.signal(sig,value)

def verify(p,kind='los-native-wifi-plan',stage_prefix='rc1m-wifi/'):
    if p.get('schema')!=1 or p.get('kind')!=kind:raise ValueError('Wi-Fi plan identity')
    for name,digest in p['controls'].items():
        if sha(name)!=digest:raise ValueError('Wi-Fi frozen control changed: '+name)
    source=Path(p['source_root'])
    if sp.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()!=p['source_commit'] or sp.check_output(['git','-C',str(source),'status','--porcelain']):raise ValueError('freeze clean Wi-Fi source')
    for n,r in p['stage_files'].items():
        rel=Path(n)
        if rel.is_absolute() or '..' in rel.parts or not n.startswith(stage_prefix) or sha(r['path'])!=r['sha256']:raise ValueError('Wi-Fi stage source changed')
    if [n for n in p['stage_files'] if n.endswith(('.bp','.mk'))]!=[stage_prefix+'Android.bp']:raise ValueError('unexpected staged build definition')
    for key in ('out','cidfile'):
        path=Path(p[key])
        if path.exists() or path.is_symlink():raise ValueError('fresh '+key+' required')
    if Path(p['cidfile']).resolve().is_relative_to('/share/build'):raise ValueError('local CID required')
    if not Path(p['out']).resolve().is_relative_to('/share/build'):raise ValueError('native output must be on build mount')
    guard=module(HERE/'wifi-source/source_guard.py','wifi_source_guard');selection=load(p['source_plan']);guard.validate_plan(selection,Path(p['manifest']))
    guard.check_sources(selection,Path(p['manifest']),allow_before=True,clean=False)
    complete=load(p['baseline_completion'])
    if (complete.get('inputs')!=p['baseline_inputs'] or complete['inputs']['source_manifest_sha256']!=sha(p['manifest'])
            or complete['build_output_directory']!=str(Path(p['root'])/p['out_dir'])
            or not {'system','target_files','otatools','sepolicy_analyze'}<=set(complete.get('artifacts',{}))):raise ValueError('Wi-Fi native baseline differs')
    return guard,selection


def probe_path(p):
    return (p['out_dir']+'/soong/.intermediates/device/hisense/hlte556n/rc1m-wifi/'
            +PROBE+'/android_vendor_arm64_armv8-a/'+PROBE)

def build_targets(p):
    # cc.Module.maybeInstall hides installable:false modules from Make. Their
    # concrete Soong output rules remain available; never request module phony
    # names or make these private payloads globally installable to expose them.
    return [p['payload'],probe_path(p),p['metadata'],
            p['out_dir']+'/soong/compliance-metadata/lineage_a9_gsi/compliance-metadata.db']


def build_script(p,stage,targets=None):
    q=shlex.quote
    return '''#!/usr/bin/env bash
set -euo pipefail
cd '''+q(p['root'])+'''
unset WITH_ADB_INSECURE A9_RELEASE_KEYS NINJA_ARGS NINJA_EXTRA_ARGS SISO_EXPERIMENTS LD_PRELOAD LD_LIBRARY_PATH
export A9_WITH_GAPPS=false OUT_DIR='''+q(p['out_dir'])+''' SOONG_NINJA=ninja
export NINJA_EXTRA_ARGS='-w missingoutfile=err -w oldoutput=err -w outputdir=err -k 0'
python3 '''+q(str(stage/'clock_preflight.py'))+''' --out '''+q(str(stage/'clock-canary'))+'''
source build/envsetup.sh
lunch '''+q(p['lunch'])+'''
m nothing
python3 '''+q(str(stage/'clock_preflight.py'))+''' --measure-only --out '''+q(str(stage/'clock-before-build'))+'''
m -j'''+str(p['jobs'])+' '+' '.join(q(target) for target in (build_targets(p) if targets is None else targets))+'''
python3 '''+q(str(stage/'aosp_vendor_selection.py'))+''' --plan '''+q(str(stage/'build-inputs.json'))+''' --database '''+q(p['out_dir']+'/soong/compliance-metadata/lineage_a9_gsi/compliance-metadata.db')+''' --out '''+q(str(stage/'aosp-notice'))+'\n'


def collect(p,out):
    root=Path(p['root']);outputs={}
    for name,path in (('payload',p['payload']),('metadata',p['metadata'])):
        source=(root/path).resolve()
        if not source.is_relative_to(root/p['out_dir']) or not source.is_file():raise ValueError('Wi-Fi native output absent: '+name)
        dest=out/'native-outputs'/Path(path).name;dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(source,dest);assert sha(dest)==sha(source)
        outputs[name]={'path':str(dest),'sha256':sha(dest),'bytes':dest.stat().st_size}
    parent=root/p['out_dir']/'soong/.intermediates/device/hisense/hlte556n/rc1m-wifi'/PROBE
    probes=[f for f in parent.glob('android_vendor_arm64_armv8-a*/'+PROBE) if f.is_file()]
    if len(probes)!=1:raise ValueError('unique Wi-Fi table smoke output required')
    dest=out/'native-outputs'/PROBE;shutil.copyfile(probes[0],dest)
    outputs['probe']={'path':str(dest),'sha256':sha(dest),'bytes':dest.stat().st_size}
    notice=out/'source-stage/aosp-notice/NOTICE.xml.gz'
    outputs['notice']={'path':str(notice),'sha256':sha(notice)}
    return outputs


def execute(p,plan_sha,guard,selection,recipe=None):
    recipe=recipe or {}
    root=Path(p['root']);out=Path(p['out']);out.mkdir();stage=out/'source-stage';stage.mkdir();save(stage/'build-inputs.json',p)
    old=module(HERE/'audio-source/batch1_native.py','wifi_owned_source_helpers')
    source_guard=guard.SourceGuard(selection,p['manifest'],out/'platform-sources.json')
    device=root/'device/hisense/hlte556n';snapshot=stage/'device';swap=old.DeviceSwap(device,snapshot,out/'shared-device-before-build')
    common=root/'vendor/lineage/config/common.mk';before=None;selected=None;patched=False;terminal=True;receipt=None
    for sig in old.SIGNALS:signal.signal(sig,stop_signal)
    owner=recipe.get('owner_prefix','rc1m-wifi-native-')+Path(p['out']).name
    with (root/'.build-lock').open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if lock.read().strip()!='free':raise RuntimeError('LOS lock owned; never break it')
        lock.seek(0);lock.truncate();lock.write(owner+'\n');lock.flush()
        try:
            source_guard.select()
            if shutil.disk_usage(p['source_root']).free<15*1024**3:raise RuntimeError('retain local 15GiB floor')
            archive=stage/'device.tar'
            with archive.open('wb') as f:sp.run(['git','-C',selection['device_source'],'archive',selection['device_commit']],stdout=f,check=True)
            snapshot.mkdir()
            with tarfile.open(archive) as f:f.extractall(snapshot,filter='data')
            for n,r in p['stage_files'].items():
                dest=snapshot/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(r['path'],dest)
                if sha(dest)!=r['sha256']:raise ValueError('staged Wi-Fi source changed')
            patch=Path(selection['toolkit_source'])/'scripts/los24/release/lineage-common.patch'
            before=common.read_bytes();sp.run(['git','-C',str(root/'vendor/lineage'),'apply','--check',str(patch)],check=True)
            with old.no_signals():
                sp.run(['git','-C',str(root/'vendor/lineage'),'apply',str(patch)],check=True);patched=True;selected=common.read_bytes()
            swap.install();guard.api_contract(root,p['manifest'],Path(selection['device_source']),device_tree=device)
            shutil.copyfile(Path(selection['toolkit_source'])/'scripts/los24/release/clock_preflight.py',stage/'clock_preflight.py')
            shutil.copyfile(HERE/'aosp_vendor_selection.py',stage/'aosp_vendor_selection.py')
            script=stage/'build-native.sh';script.write_text(recipe.get('build_script',build_script)(p,stage))
            image=sp.check_output(['sudo','podman','image','inspect','--format','{{.Id}}',p['container_tag']],text=True).strip().removeprefix('sha256:')
            if image!=p['container_image']:raise ValueError('pinned offline container differs')
            cid=Path(p['cidfile']);cid.parent.mkdir(parents=True,exist_ok=False);label=os.urandom(16).hex();name=owner+'-'+label
            if sp.run(['sudo','podman','container','exists',name]).returncode!=1:raise RuntimeError('owned container name not fresh')
            argv=['sudo','podman','run','--rm','--pull=never','--network=none','--name',name,'--label','a9.owner='+label,'--cidfile',str(cid),'--user',str(os.getuid())+':'+str(os.getgid()),'--memory',p['memory'],'--memory-swap','-1','--cpu-shares','128','--blkio-weight','10','-v',p['build_mount']+':'+p['build_mount'],'-e','HOME='+p['container_home'],'-w',str(root),image,'bash',str(script)]
            save(out/'container-argv.json',argv)
            try:native_container(argv,out/'native-build.log',cid,name,label)
            except CleanupUncertain:terminal=False;raise
            outputs=recipe.get('collect',collect)(p,out)
            receipt={'schema':1,'kind':recipe.get('kind','los-native-wifi'),'status':'BUILT_PENDING_RESTORATION','restored_shared_sources':False,'plan_sha256':plan_sha,'source_commit':p['source_commit'],'source_manifest_sha256':sha(p['manifest']),'baseline_completion_sha256':sha(p['baseline_completion']),'container_image':image,'controls':p['controls'],'files':outputs,'shipped_target':recipe.get('target',TARGET),'module':recipe.get('module',MODULE),'test_probe_shipped':False,'materialized':False}
            save(out/'native-build.json',receipt)
        finally:
            for sig in old.SIGNALS:signal.signal(sig,signal.SIG_IGN)
            if not terminal:raise RuntimeError('owned container terminal unproved; retain sources/owner for reconciliation')
            swap.restore()
            if patched:
                if common.read_bytes()!=selected:raise RuntimeError('Lineage source changed while locked; retain owner')
                common.write_bytes(before)
            source_guard.restore();lock.seek(0)
            if lock.read().strip()!=owner:raise RuntimeError('LOS lock owner changed; retain marker')
            lock.seek(0);lock.truncate();lock.write('free\n');lock.flush()
    receipt.update(status='PASS',restored_shared_sources=True);save(out/'native-build.json',receipt)
    print(recipe.get('message','Wi-Fi native build PASS; shared sources restored; one library plus non-shipped table smoke, NOTICE report'))


def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--plan',type=Path,required=True);a.add_argument('--plan-sha256',required=True);a.add_argument('--execute',action='store_true');args=a.parse_args()
    if sha(args.plan)!=args.plan_sha256:a.error('Wi-Fi plan changed')
    p=load(args.plan);guard,selection=verify(p)
    if (Path(p['root'])/'.build-lock').read_text().strip()!='free':a.error('LOS lock not free; do not break it')
    if not args.execute:print('Wi-Fi native read-only PASS: one library + pure table probe, local CID, offline container, unchanged source restoration; no output consumed');return
    execute(p,args.plan_sha256,guard,selection)
if __name__=='__main__':main()

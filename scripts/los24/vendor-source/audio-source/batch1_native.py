#!/usr/bin/env python3
"""Coordinator-only six-output native batch. Default/--check never takes a lock.

All site paths live in the hash-pinned private plan; import unchanged reviewed
native_container and SourceGuard implementations. No NOTICE closure is claimed.
"""
import argparse, contextlib, fcntl, hashlib, importlib.util, json, os, re, shlex
import shutil, signal, subprocess as sp, sys, tarfile, zipfile
from pathlib import Path
sys.dont_write_bytecode = True
TEMPLATE_SHA = 'cd487b5c9e84fec892012bc7478ea42689a4ef1d2670bf355f3e51281277d828'
SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
DESTINATIONS = {'vendor/bin/hw/android.hardware.audio.service-aidl.a9',
 'vendor/lib64/a9-audio/libtinyalsav2.so', *['vendor/etc/aconfig/'+n for n in ('flag.info','flag.map','flag.val','package.map')]}

def sha(path):
 with Path(path).open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def save(path,obj): Path(path).write_text(json.dumps(obj,indent=2)+'\n')
def load_module(path,digest,name):
 if sha(path)!=digest: raise ValueError('import hash differs: '+str(path))
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
@contextlib.contextmanager
def no_signals():
 old={s:signal.signal(s,signal.SIG_IGN) for s in SIGNALS}
 try: yield
 finally:
  for s,h in old.items(): signal.signal(s,h)
def safe_relative(value):
 p=Path(value)
 if p.is_absolute() or '..' in p.parts or str(p)!=value: raise ValueError('unsafe relative path: '+value)
 return p

def contract(p):
 if p['schema']!=1 or p['kind']!='los-native-batch1-plan': raise ValueError('plan schema')
 if p['template_sha256']!=TEMPLATE_SHA: raise ValueError('reviewed template pin')
 if {r['destination'] for r in p['outputs']}!=DESTINATIONS or len(p['outputs'])!=6: raise ValueError('exact six outputs required')
 if len(p['patches'])!=2 or len({r['path'] for r in p['patches']})!=2: raise ValueError('exact two patches required')
 if p['notice']!={'status':'REFUSED','reason':'final relocated payload license closure pending'}: raise ValueError('NOTICE must remain separately refused')
 if p['output_root']!=p['out']: raise ValueError('output root differs')
 if Path(p['out']).exists() or Path(p['out']).is_symlink(): raise ValueError('fresh output required')
 if Path(p['cidfile']).exists() or Path(p['cidfile']).is_symlink(): raise ValueError('fresh local cidfile required')
 if not 1<=p['jobs']<=16: raise ValueError('jobs')
 for target in p['targets']:
  safe_relative(target)
  if not target.startswith(p['out_dir']+'/') or 'NOTICE' in target: raise ValueError('foreign/NOTICE target')
 if len(p['targets'])!=len(set(p['targets'])) or p['native_targets']!=p['targets']: raise ValueError('duplicate/different targets')
 if p['patch_stack_sha256']!=hashlib.sha256(json.dumps(p['patches'],sort_keys=True,separators=(',',':')).encode()).hexdigest(): raise ValueError('patch stack identity differs')
 for row in p['patches']:
  safe_relative(row['path']);safe_relative(row['project'])
  if not row['path'].startswith(row['project']+'/'): raise ValueError('patch project scope')
 for row in p['outputs']:
  safe_relative(row['destination'])
  if row.get('target',row['destination'])!=row['destination']: raise ValueError('target/destination alias differs')
  if not row['license_notices'] or any(n not in p['controls'] for n in row['license_notices']): raise ValueError('missing published license inputs')
 for key in ('root','out','cidfile','build_mount','container_home'):
  if not Path(p[key]).is_absolute() or '\n' in p[key]: raise ValueError('absolute site path required')
 if Path(p['cidfile']).is_relative_to(p['build_mount']): raise ValueError('CID must be local outside NFS build mount')
 if not Path(p['root']).is_relative_to(p['build_mount']) or not Path(p['out']).is_relative_to(p['build_mount']): raise ValueError('build mount containment')
 return True

class PatchStack:
 """Only two owned source paths; reverse before SourceGuard.restore or retain owner."""
 def __init__(self,root,rows,journal,git): self.root=Path(root);self.rows=rows;self.journal=Path(journal);self.git=git;self.owned=[]
 def apply(self):
  for r in self.rows:
   path=self.root/r['path']
   if self.git(self.root/r['project'],'rev-parse','HEAD')!=r['revision']: raise ValueError('patch base HEAD differs')
   if path.is_symlink() or sha(path)!=r['before_sha256'] or sha(r['patch'])!=r['patch_sha256']: raise ValueError('patch source/digest differs')
   argv=['patch','--batch','--fuzz=0','-p1','-i',r['patch']]
   sp.run(argv+['--dry-run'],cwd=self.root,check=True,capture_output=True)
   with no_signals():
    self.owned.append(r);save(self.journal,dict(status='APPLYING',owned=self.owned))
    sp.run(argv,cwd=self.root,check=True,capture_output=True)
    if sha(path)!=r['after_sha256']: raise ValueError('patch output differs')
    save(self.journal,dict(status='PATCHED',owned=self.owned))
 def restore(self):
  for r in reversed(self.owned):
   path=self.root/r['path']
   if path.is_symlink(): raise RuntimeError('patch source identity changed; retain owner')
   current=sha(path)
   if current==r['before_sha256']: continue
   if current!=r['after_sha256'] or sha(r['patch'])!=r['patch_sha256']: raise RuntimeError('owned patch source changed; retain owner')
   with no_signals():
    sp.run(['patch','--batch','--fuzz=0','-R','-p1','-i',r['patch']],cwd=self.root,check=True,capture_output=True)
    if sha(path)!=r['before_sha256']: raise RuntimeError('patch reversal differs; retain owner')
  save(self.journal,dict(status='RESTORED',owned=self.owned))

class DeviceSwap:
 """Journal ownership in memory before installing the snapshot; restore either state."""
 def __init__(self,device,snapshot,backup):
  self.device=Path(device);self.snapshot=Path(snapshot);self.backup=Path(backup)
  self.backed_up=False;self.original=None;self.selected=None
 @staticmethod
 def identity(path):
  st=path.lstat();return (st.st_dev,st.st_ino)
 @staticmethod
 def present(path): return path.exists() or path.is_symlink()
 def install(self):
  if self.present(self.backup) or self.device.is_symlink() or self.snapshot.is_symlink(): raise RuntimeError('device backup/snapshot not fresh')
  self.original=self.identity(self.device);self.selected=self.identity(self.snapshot)
  with no_signals():
   self.device.rename(self.backup);self.backed_up=True
   self.snapshot.rename(self.device)
 def restore(self):
  if not self.backed_up: return
  if not self.present(self.backup) or self.identity(self.backup)!=self.original: raise RuntimeError('original device backup identity changed; retain owner')
  if self.present(self.device):
   if self.device.is_symlink() or self.identity(self.device)!=self.selected or self.present(self.snapshot): raise RuntimeError('installed device identity changed; retain owner')
   self.device.rename(self.snapshot)
  # An install failure after the first rename leaves device absent; restore backup.
  self.backup.rename(self.device)
  if self.identity(self.device)!=self.original: raise RuntimeError('device restore identity differs; retain owner')
  self.backed_up=False

def copy_output(source,dest):
 source=Path(source);dest=Path(dest)
 if not source.is_file() or source.is_symlink(): raise ValueError('missing/symlink output: '+str(source))
 dest.parent.mkdir(parents=True,exist_ok=True);digest=sha(source);shutil.copyfile(source,dest)
 if sha(dest)!=digest: raise RuntimeError('copy changed')
 return dict(path=str(dest),sha256=digest,bytes=dest.stat().st_size)

def extract_service(p,apex,out):
 """Called only after owned container terminal, by actual coordinator execution."""
 tool=Path(p['debugfs']['path']).resolve()
 if sha(tool)!=p['debugfs']['sha256']: raise ValueError('debugfs identity differs')
 work=out/'audio-extraction';work.mkdir();payload=work/'apex_payload.img';dest=work/'android.hardware.audio.service-aidl.a9'
 with zipfile.ZipFile(apex) as z:
  rows=[i for i in z.infolist() if i.filename=='apex_payload.img']
  if len(rows)!=1 or rows[0].file_size<=0 or rows[0].file_size>p['max_apex_payload_bytes']: raise ValueError('APEX payload member missing/oversize')
  with z.open(rows[0]) as src,payload.open('xb') as sink: shutil.copyfileobj(src,sink)
 if payload.stat().st_size!=rows[0].file_size: raise ValueError('payload length')
 if not re.fullmatch(r'[A-Za-z0-9_./-]+',str(dest)): raise ValueError('unsafe debugfs destination')
 member=p['apex_member']
 if member!='bin/hw/android.hardware.audio.service-aidl.example': raise ValueError('APEX member scope')
 with (work/'debugfs.log').open('w') as log:
  sp.run([str(tool),'-R','dump -p /'+member+' '+str(dest),str(payload)],stdout=log,stderr=sp.STDOUT,check=True)
 if not dest.is_file() or dest.is_symlink() or dest.stat().st_size<64: raise ValueError('debugfs did not produce service')
 with dest.open('rb') as f: header=f.read(20)
 if header[:6]!=b'\x7fELF\x02\x01' or int.from_bytes(header[18:20],'little')!=183: raise ValueError('service is not ELF64 little-endian AArch64')
 metadata=work/'extraction-provenance.json'
 save(metadata,dict(kind='apex-extraction-provenance',apex_sha256=sha(apex),payload_sha256=sha(payload),member=member,debugfs=p['debugfs'],service_sha256=sha(dest),patches=p['patches'],license_qualified=False,license_trace=p['audio_license_trace']))
 return dest,metadata

def shell_script(p,clock,stage):
 q=shlex.quote
 return '''#!/usr/bin/env bash
set -euo pipefail
cd '''+q(p['root'])+'''
unset WITH_ADB_INSECURE A9_RELEASE_KEYS NINJA_ARGS NINJA_EXTRA_ARGS SISO_EXPERIMENTS LD_PRELOAD LD_LIBRARY_PATH
export A9_WITH_GAPPS=false OUT_DIR='''+q(p['out_dir'])+''' SOONG_NINJA=ninja
export NINJA_EXTRA_ARGS='-w missingoutfile=err -w oldoutput=err -w outputdir=err'
python3 '''+q(str(clock))+''' --out '''+q(str(stage/'clock-canary'))+'''
source build/envsetup.sh
lunch '''+q(p['lunch'])+'''
python3 '''+q(str(clock))+''' --measure-only --out '''+q(str(stage/'clock-before-build'))+'''
mapfile -t native_targets < '''+q(str(stage/'m-targets.txt'))+'''
m -j'''+str(p['jobs'])+''' "${native_targets[@]}"
'''

def validate_inputs(p):
 contract(p)
 if sha(__file__)!=p['runner_sha256']: raise ValueError('runner identity differs')
 for path,digest in {**p['controls'],**p['tools']}.items():
  if sha(path)!=digest: raise ValueError('frozen control changed: '+path)
 template=load_module(p['template'],TEMPLATE_SHA,'reviewed_native_template')
 guard=load_module(p['source_preflight'],p['controls'][p['source_preflight']],'reviewed_source_preflight')
 selection=json.loads(Path(p['source_plan']).read_text());manifest=Path(p['manifest']);guard.validate_plan(selection,manifest)
 if selection['root']!=p['root']: raise ValueError('sourceguard root differs')
 complete=json.loads(Path(p['r5_completion']).read_text())
 if complete['inputs']['source_manifest_sha256']!=sha(manifest) or complete['build_output_directory']!=str(Path(p['root'])/p['out_dir']): raise ValueError('completed r5 differs')
 if sha(p['preserved_audio_apex']['path'])!=p['preserved_audio_apex']['sha256']: raise ValueError('accepted shipped APEX changed')
 if sha(manifest)!=p['base_manifest_sha256'] or sha(p['source_plan'])!=p['source_plan_sha256']: raise ValueError('manifest/source plan differs')
 generated=json.loads(Path(p['generated_plan']).read_text())
 known={x['build'].split(':',1)[0][6:] for x in generated['native_edges']}
 if not set(p['store_targets'])<=known: raise ValueError('stores lack prepared native edges')
 for r in p['patches']:
  if selection['projects'][r['project']]!=r['revision'] or sha(r['patch'])!=r['patch_sha256']: raise ValueError('published patch selection differs')
 for change in selection['switches']:
  if template.git(Path(p['root'])/change['path'],'rev-parse','HEAD') not in {change['before'],change['revision']}: raise ValueError('platform HEAD moved')
 for key in ('device','toolkit'):
  if template.git(selection[key+'_source'],'rev-parse','HEAD')!=selection[key+'_commit']: raise ValueError('frozen clone moved')
 api=guard.api_contract(p['root'],manifest,Path(selection['device_source']))
 if (Path(p['root'])/'.build-lock').read_text().strip()!='free': raise ValueError('lock has owner; never break')
 if sha(Path(p['debugfs']['path']).resolve())!=p['debugfs']['sha256']: raise ValueError('debugfs changed')
 return template,guard,selection,api

def restore_sources(terminal,stack,source_guard):
 if not terminal: raise RuntimeError('container terminal unproved; retain owner')
 stack.restore()
 source_guard.restore()

def execute(p,plan_path,plan_sha,template,guard,selection):
 root=Path(p['root']);out=Path(p['out']);build=root/p['out_dir'];out.mkdir();stage=out/'source-stage';stage.mkdir();save(out/'build-inputs.json',p)
 source_guard=guard.SourceGuard(selection,p['manifest'],out/'platform-sources.json');stack=PatchStack(root,p['patches'],out/'audio-patches.json',template.git)
 device=root/p['device_relative'];backup=out/'shared-device-before-build';snapshot=stage/'device';common=root/'vendor/lineage/config/common.mk';release_patch=Path(selection['toolkit_source'])/'scripts/los24/release/lineage-common.patch'
 device_swap=DeviceSwap(device,snapshot,backup);patched=False;terminal=True;common_before=None;common_selected=None;owner=p['owner'];image=None
 for s in SIGNALS: signal.signal(s,template.stop_signal)
 with (root/'.build-lock').open('r+') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  if lock.read().strip()!='free': raise RuntimeError('lock has owner; never break')
  lock.seek(0);lock.truncate();lock.write(owner+'\n');lock.flush()
  try:
   source_guard.select()
   if shutil.disk_usage(selection['toolkit_source']).free<15*1024**3: raise RuntimeError('need >=15GiB free')
   # Selected source, including generated-cache inputs, must match published trace.
   generated=json.loads(Path(p['generated_plan']).read_text())
   for rel,row in generated['cache_source_inputs'].items():
    if template.git(root/row['project'],'rev-parse','HEAD')!=row['manifest_revision'] or sha(root/rel)!=row['sha256_observed']: raise ValueError('aconfig selected source differs: '+rel)
   stack.apply()
   archive=stage/'device.tar'
   with archive.open('wb') as stream: sp.run(['git','-C',selection['device_source'],'archive',selection['device_commit']],stdout=stream,check=True)
   snapshot.mkdir()
   with tarfile.open(archive) as f: f.extractall(snapshot,filter='data')
   common_before=common.read_bytes()
   sp.run(['git','-C',str(root/'vendor/lineage'),'apply','--check',str(release_patch)],check=True)
   with no_signals():
    sp.run(['git','-C',str(root/'vendor/lineage'),'apply',str(release_patch)],check=True);patched=True;common_selected=common.read_bytes()
   device_swap.install()
   guard.api_contract(root,p['manifest'],Path(selection['device_source']),device_tree=device)
   shutil.copyfile(p['manifest'],out/'source-manifest.xml');clock=stage/'clock_preflight.py';shutil.copyfile(Path(selection['toolkit_source'])/'scripts/los24/release/clock_preflight.py',clock)
   (stage/'m-targets.txt').write_text('\n'.join(p['targets'])+'\n');script=stage/'build-extra.sh';script.write_text(shell_script(p,clock,stage))
   image=sp.check_output(['sudo','podman','image','inspect','--format','{{.Id}}',p['container_tag']],text=True).strip().removeprefix('sha256:')
   if image!=p['container_image']: raise ValueError('local container image differs')
   save(out/'container-image.json',dict(tag=p['container_tag'],id='sha256:'+image,network='none',pull='never'))
   cidfile=Path(p['cidfile']);cidfile.parent.mkdir(parents=True,exist_ok=False);label=os.urandom(16).hex();name=owner+'-'+label
   if sp.run(['sudo','podman','container','exists',name]).returncode!=1: raise RuntimeError('container name not fresh')
   argv=['sudo','podman','run','--rm','--pull=never','--network=none','--name',name,'--label','a9.owner='+label,'--cidfile',str(cidfile),'--user',str(os.getuid())+':'+str(os.getgid()),'--memory',p['memory'],'--memory-swap','-1','--cpu-shares','128','--blkio-weight','10','-v',p['build_mount']+':'+p['build_mount'],'-e','HOME='+p['container_home'],'-w',str(root),image,'bash',str(script)]
   save(out/'container-argv.json',argv)
   try: template.native_container(argv,out/'native-build.log',cidfile,name,label)
   except template.CleanupUncertain:
    terminal=False;raise
   files={}
   for rel in p['targets']:
    source=(root/rel).resolve()
    if not source.is_relative_to(build.resolve()): raise RuntimeError('native source escapes output')
    files[rel]=copy_output(source,out/'native-outputs'/rel)
   for r in p['patches']:
    if sha(root/r['path'])!=r['after_sha256']: raise RuntimeError('source changed during build')
   apex=Path(files[p['apex_target']]['path']);service,extraction_meta=extract_service(p,apex,out)
   output_rows={}
   notice_exports={}
   for index,notice in enumerate(sorted({n for row in p['outputs'] for n in row['license_notices']})):
    if sha(notice)!=p['controls'][notice]: raise ValueError('license source changed')
    notice_exports[notice]=copy_output(notice,out/'license-inputs'/(str(index)+'-'+Path(notice).name))
   for row in p['outputs']:
    dest=row['destination']
    source=service if row['kind']=='apex-service' else Path(files[row['native_output']]['path'])
    result=copy_output(source,out/'six-outputs'/dest)
    metadata=extraction_meta if row['kind']=='apex-service' else (Path(files[row['metadata_target']]['path']) if row.get('metadata_target') else out/'aconfig-provenance.json')
    if row['kind']=='aconfig-store' and not metadata.exists():
     save(metadata,dict(kind='native-vendor-aconfig-generation',generated_plan_sha256=sha(p['generated_plan']),files={k:v for k,v in files.items() if k in p['generated_trace_targets']},cache_source_inputs=generated['cache_source_inputs'],license_qualified=False,final_cache_coverage_qualified=False))
    output_rows[dest]=dict(source=result['path'],sha256=result['sha256'],bytes=result['bytes'],module=row['module'],producer_metadata=str(metadata),producer_metadata_sha256=sha(metadata),license_trace=dict(status='SOURCE_LICENSES_ONLY_FINAL_NOTICE_PENDING',notices=[notice_exports[n] for n in row['license_notices']]))
   receipt=dict(status='BUILT_PENDING_RESTORATION',kind='los-native-batch1',restored_shared_sources=False,plan_sha256=plan_sha,base_manifest_sha256=p['base_manifest_sha256'],source_plan_sha256=sha(p['source_plan']),patch_stack_sha256=p['patch_stack_sha256'],patches=p['patches'],runner_sha256=sha(__file__),template_sha256=TEMPLATE_SHA,container_image=image,controls=p['controls'],tools=p['tools'],files=files,outputs=output_rows,notice=p['notice'],materialized=False,qualification='Native producer evidence only; final cache coverage/license closure, ABI, packaging and hardware remain unqualified',preserved_shipped_audio_apex=p['preserved_audio_apex'])
   save(out/'native-build.json',receipt)
  finally:
   for s in SIGNALS: signal.signal(s,signal.SIG_IGN)
   if not terminal: raise RuntimeError('container terminal unproved; retain sources and owner for coordinator')
   device_swap.restore()
   if patched:
    if common.read_bytes()!=common_selected: raise RuntimeError('Lineage source changed; retain owner')
    common.write_bytes(common_before)
   restore_sources(terminal,stack,source_guard)  # Reverse patches before original clean-source restoration.
   lock.seek(0)
   if lock.read().strip()!=owner: raise RuntimeError('owner marker changed')
   lock.seek(0);lock.truncate();lock.write('free\n');lock.flush()
 if sha(p['preserved_audio_apex']['path'])!=p['preserved_audio_apex']['sha256']: raise ValueError('accepted shipped APEX changed')
 receipt=json.loads((out/'native-build.json').read_text());receipt['status']='PASS';receipt['restored_shared_sources']=True;save(out/'native-build.json',receipt)
 save(out/'batch1-binding.json',dict(schema=1,kind='los-native-batch1-binding',receipt_sha256=sha(out/'native-build.json'),plan_sha256=plan_sha,files=receipt['outputs'],notice=p['notice']))
 print('Native batch produced six outputs and restored sources; NOTICE and final assembly remain refused/unqualified.')

def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--plan',type=Path,required=True);ap.add_argument('--plan-sha256',required=True);mode=ap.add_mutually_exclusive_group();mode.add_argument('--execute',action='store_true');mode.add_argument('--check',action='store_true');a=ap.parse_args()
 if sha(a.plan)!=a.plan_sha256: ap.error('private plan hash differs')
 p=json.loads(a.plan.read_text());template,guard,selection,api=validate_inputs(p)
 if not a.execute:
  print(json.dumps(dict(status='PASS',scope='READ ONLY contract/controls/HEAD/API check; no lock/container/source switch/output creation',outputs=6,m_invocations=1,api=api,notice=p['notice']),indent=2));return
 execute(p,a.plan,a.plan_sha256,template,guard,selection)
if __name__=='__main__': main()

#!/usr/bin/env python3
"""COORDINATOR: fresh export, source-alias preflight, two clean r9 builds, swap.

No device, network, push or shared source edit. Pinned local nixpkgs and
installed Copybara avoid network evaluation/fetches. Missing closures refuse;
no prior native objects/headers enter either clean build.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess as sp
import sys
HERE=Path(__file__).resolve().parent
CLONE=Path('/home/user/A9-wt/toshiro-rc1g-r9')
UPSTREAM=Path('/home/user/A9-build/mainline/linux-7.2.10-gpu')
R7=Path('/home/user/A9-build/los24-rc1/byakuya/assembly-fb2cb8c78ef9/attempts/attempt-heoctw8c')
def sha(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(cmd,log,env):
 print('START '+str(log),flush=True)
 with log.open('wb') as f:
  process=sp.Popen(list(map(str,cmd)),cwd=CLONE,env=env,stdout=f,stderr=sp.STDOUT,start_new_session=True)
  print('OWNED_PROCESS_GROUP '+str(process.pid),flush=True)
  try:rc=process.wait()
  except BaseException:
   os.killpg(process.pid,signal.SIGTERM)
   try:process.wait(timeout=45)
   except sp.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait()
   raise
 if rc:raise RuntimeError('rc='+str(rc)+'; inspect '+str(log))
 print('PASS '+str(log),flush=True)
def predecessor(pins):
 for name,digest in pins['predecessor_records'].items():
  if sha(name)!=digest:raise ValueError('retained r6 diagnostic record changed: '+name)
 r=json.loads(Path(pins['predecessor_build_result']).read_text())
 if not all(r.get(k) is True for k in ('reproducible','gnu_build_id_equal','tuple_compatible','release_policy_pass','functional_parity_pass')) or r.get('module_count')!=103 or r.get('differences'):
  raise ValueError('expected completed r6 native diagnostic result')
 completed=json.loads(Path(pins['predecessor_completion']).read_text())
 if completed.get('source_commit')!=pins['predecessor_source_commit'] or completed.get('ABL_checked') is not True or completed.get('build_result_sha256')!=sha(pins['predecessor_build_result']):
  raise ValueError('r6 completion differs from the tested tuple')
 log=Path(pins['predecessor_hw_log']).read_text()
 if 'op=venus_pm_acquire_core phase=end rc=-110' not in log:raise ValueError('different predecessor hardware failure')
 return {'build_result':pins['predecessor_build_result'],'completion':pins['predecessor_completion'],
  'hardware_log':pins['predecessor_hw_log'],
  'scope':'completed r6 and hardware regression diagnostics only; no native objects/headers reused; r7 must prove VCODEC0 HW_CTRL_TRIGGER'}
def export_kernel(out,pins,env):
 dest=out/'export/kernel';dest.mkdir(parents=True)
 (dest/'source-revision.txt').write_text(pins['toolkit_commit']+'\n')
 config=(CLONE/'scripts/release/copy.bara.sky').read_text()
 config,count=re.subn(r'^A9 = .+$','A9 = '+json.dumps(CLONE.as_uri()),config,flags=re.M)
 if count!=1:raise ValueError('Copybara origin override ambiguous')
 (dest/'copy.bara.sky').write_text(config)
 shutil.copyfile(CLONE/'scripts/release/licenses.bara.sky',dest/'licenses.bara.sky')
 run([pins['copybara']['path'],'migrate',dest/'copy.bara.sky','kernel_dryrun',pins['toolkit_commit'],
      '--folder-dir',dest/'tree','--force','--ignore-noop','--output-root',dest/'cb'],out/'export.log',env)
 run(['bash',CLONE/'scripts/release/pii-scan.sh','--root',dest/'tree','--out',dest/'scan','--gate',
      '--reviewed-binaries',CLONE/'scripts/release/reviewed-binaries.txt'],out/'export-scan.log',env)
 return dest/'tree'
def main():
 signal.signal(signal.SIGTERM,lambda n,f:sys.exit(128+n))
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--out',type=Path,required=True);ap.add_argument('--jobs',type=int,default=12)
 a=ap.parse_args();out=a.out.resolve()
 if out.exists() or not out.is_relative_to('/share/build') or any(c.isspace() for c in str(out)) or not 1<=a.jobs<=32:ap.error('fresh /share/build out, no whitespace, jobs1..32 required')
 pins=json.loads((HERE/'rc1g-inputs-r9.json').read_text())
 if sha(__file__)!=pins['runner_sha256']:raise ValueError('coordinator runner changed')
 if sp.check_output(['git','-C',str(CLONE),'rev-parse','HEAD'],text=True).strip()!=pins['toolkit_commit'] or sp.check_output(['git','-C',str(CLONE),'status','--porcelain']):raise ValueError('pinned clean source clone required')
 for rel,digest in pins['source_files'].items():
  if sha(CLONE/rel)!=digest:raise ValueError('source/control recipe changed: '+rel)
 for path,digest in pins['host_files'].items():
  if sha(path)!=digest:raise ValueError('installed offline host tool changed: '+path)
 previous=predecessor(pins)
 if sha(pins['r8_parent_completion'])!=pins['r8_parent_completion_sha256']:
  raise ValueError('pinned completed r8 parent changed')
 parent=json.loads(Path(pins['r8_parent_completion']).read_text())
 if parent.get('source_commit')!=pins['r8_parent_commit'] or parent.get('ABL_checked') is not True:
  raise ValueError('r9 must extend the completed aef56dca r8 source tuple')
 if not Path(pins['nixpkgs_source']).is_dir():raise ValueError('pinned installed nixpkgs source missing; no download allowed')
 # A local NAR hash verifies the exact public nixpkgs tree before evaluation.
 actual=sp.check_output(['nix','--extra-experimental-features','nix-command','hash','path','--sri',pins['nixpkgs_source']],text=True).strip()
 if actual!=pins['nixpkgs_nar_sha256']:raise ValueError('installed nixpkgs source differs from public toolchain pin')
 if shutil.disk_usage(out.parent).free<40*1024**3 or shutil.disk_usage(HERE).free<20*1024**3:raise ValueError('40GiB output space and 20GiB host reserve required')
 os.umask(0o077);out.mkdir()
 env=dict(os.environ,A9_RELEASE_PRIVATE_ROOT='/home/user/A9',PYTHONDONTWRITEBYTECODE='1',
          NIX_CONFIG='substituters =\nbuilders =\nmax-jobs = 0\n')
 (out/'inputs.json').write_text(json.dumps(pins,indent=2)+'\n')
 try:
  export=export_kernel(out,pins,env);recipe=export/'scripts/mainline/kernel/rc1g'
  text=(recipe/'toolchain.nix').read_text()
  if sha(recipe/'toolchain.nix')!=pins['toolchain_recipe_sha256']:raise ValueError('public toolchain recipe changed')
  text,count=re.subn(r'source = builtins\.fetchTarball \{.*?\n  \};','source = '+pins['nixpkgs_source']+';',text,flags=re.S)
  if count!=1:raise ValueError('offline source substitution ambiguous')
  offline=out/'offline-toolchain.nix';offline.write_text(text)
  # Same public recipe and verified nixpkgs bytes; only the fetch mechanism is
  # replaced by its installed immutable store path. No substitute/build fallback.
  def shell(command,log):
   run(['nix-shell','--pure','--option','substituters','','--option','builders','','--option','max-jobs','0',
        offline,'--run',shlex.join(list(map(str,command)))],out/log,env)
  # Source-only baseline for the C fixture tests; never an object/header input.
  shell(['env','A9_R9_BASELINE_SOURCE='+pins['r8_baseline_source'],
         'python3','-B','-m','unittest','discover','-s',recipe,'-v'],'host-tests.log')
  shell(['python3',recipe/'build.py','--export-root',export,'--upstream',UPSTREAM,'--work-dir',out/'build','--jobs',a.jobs],'two-builds.log')
  shell(['python3',recipe/'swap.py','--build-result',out/'build/result.json','--boot',R7/'boot-rc1a.img',
         '--vendor',R7/'vendor-rc1a.img','--out',out/'variant'],'swap.log')
  abl_env=dict(env,PYTHONPATH=pins['unicorn_site'])
  run([pins['abl_python'],CLONE/'scripts/abl-check.py',out/'variant/boot-rc1g.img','boot',
       '--dtbo',out/'variant/recovery_dtbo.img','--json'],out/'abl-check.log',abl_env)
  result={'source_commit':pins['toolkit_commit'],'release_policy':'compiled-default-zero-paired-tuple',
    'preceding_r6':previous,'r8_parent_commit':pins['r8_parent_commit'],
    'r9_scope':'encoder PM + emerg stage diagnostics + bark panic + unplugged QG/OCV + vendor misc parent',
    'host_tests':str(out/'host-tests.log'),'export_source_revision':pins['toolkit_commit'],
    'build_result':str(out/'build/result.json'),'build_result_sha256':sha(out/'build/result.json'),
    'variant':str(out/'variant/result.json'),'ABL_checked':True,'device_tested':False,
    'functional_parity_required':True,'data_policy_required':True,'offline_nixpkgs_source':pins['nixpkgs_source'],
    'offline_toolchain_sha256':sha(offline),'cleanup_owner':'coordinator invocation; owned process groups recorded; preserve outputs, no mount/device owner'}
  (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print('RC1-G R9 HOST PIPELINE COMPLETE '+str(out/'result.json'),flush=True)
 except BaseException as e:
  (out/'failure.json').write_text(json.dumps({'error':str(e),'type':type(e).__name__,'source_commit':pins['toolkit_commit'],
    'cleanup_owner':'coordinator invocation; inspect owned process groups; preserve outputs'},indent=2)+'\n');raise
if __name__=='__main__':sys.exit(main())

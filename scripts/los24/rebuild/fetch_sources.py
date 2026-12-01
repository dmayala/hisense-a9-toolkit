#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: resume this source plan, fetch upstreams, audit ALL pins.

Only caller-owned work is modified. No private/shared source cache, force-sync,
reset, cleaning, device or build command. Failed Android sync does not skip the
independent upstreams or the complete public-pin audit.
"""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess as sp
import tempfile
import sys
sys.dont_write_bytecode=True
import audit_pins

HERE=Path(__file__).resolve().parent


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(command,log,cwd=None):
    with log.open('w') as stream:
        result=sp.run(list(map(str,command)),cwd=cwd,env=audit_pins.environment(),stdout=stream,stderr=sp.STDOUT)
    if result.returncode:raise ValueError('command failed '+str(result.returncode)+'; see '+str(log))


def checkout(path,url,commit,logs,name):
    """Reuse an existing exact public checkout; never re-clone or force-reset."""
    path=Path(path)
    if not path.exists():
        path.mkdir(parents=True)
        run(['git','init',path],logs/(name+'-init.log'))
        run(['git','-C',path,'remote','add','origin',url],logs/(name+'-remote.log'))
    if path.is_symlink() or not (path/'.git').is_dir():raise ValueError('ordinary owned Git checkout required: '+str(path))
    code,origin,_=audit_pins.git(['-C',path,'remote','get-url','origin'])
    if code or origin.strip().rstrip('/')!=url.rstrip('/'):raise ValueError('existing upstream remote differs: '+name)
    if (path/'.git/objects/info/alternates').exists():raise ValueError('private object alternates forbidden')
    code,dirty,_=audit_pins.git(['-C',path,'status','--porcelain'])
    if code or dirty:raise ValueError('preserve dirty source checkout: '+name)
    code,head,_=audit_pins.git(['-C',path,'rev-parse','HEAD'])
    if code==0 and head.strip()==commit:return
    if code==0:raise ValueError('existing source HEAD differs; no reset performed: '+name)
    run(['git','-C',path,'fetch','--depth=1','--no-tags','origin',commit],logs/(name+'-fetch.log'))
    run(['git','-C',path,'checkout','--detach',commit],logs/(name+'-checkout.log'))
    if audit_pins.git(['-C',path,'rev-parse','HEAD'])[1].strip()!=commit:raise ValueError('source checkout pin differs')


def fetch(work,recipe,jobs):
    manifest=json.loads((recipe/'manifest.json').read_text());lineage=manifest['lineage_manifest']
    if sha(recipe/lineage['path'])!=lineage['sha256']:raise ValueError('pinned XML differs')
    marker=json.loads((work/'workspace.json').read_text())
    if marker['manifest_sha256']!=sha(recipe/'manifest.json'):raise ValueError('run source-plan --resume-existing to migrate this owned plan first')
    history=work/'fetch-logs';history.mkdir(exist_ok=True)
    logs=Path(tempfile.mkdtemp(prefix='attempt-',dir=history));errors=[]
    def stage(name,operation):
        print('START '+name,flush=True)
        try:operation();print('PASS '+name,flush=True)
        except (ValueError,OSError) as error:errors.append({'stage':name,'error':str(error)});print('FAIL '+name+': '+str(error),flush=True)
    tool=lineage['repo_tool']
    stage('repo-tool',lambda:checkout(work/'repo-tool',tool['url'],tool['commit'],logs,'repo-tool'))
    def android():
        if any(row['stage']=='repo-tool' for row in errors):raise ValueError('pinned repo tool unavailable')
        root=work/'android';root.mkdir(exist_ok=True)
        if root.is_symlink():raise ValueError('ordinary Android source directory required')
        command=[sys.executable,'-B',work/'repo-tool/repo']
        run([*command,'init','-u',lineage['repository'],'-b',lineage['manifest_commit'],
            '--repo-url',tool['url'],'--repo-rev',tool['commit']],logs/'android-init.log',root)
        target=root/'.repo/manifests/rc1-pinned.xml'
        target.write_bytes((recipe/lineage['path']).read_bytes())
        run([*command,'init','-m','rc1-pinned.xml','--repo-rev',tool['commit']],logs/'android-select.log',root)
        run([*command,'sync','-c','--no-clone-bundle','-j'+str(jobs)],logs/'android-sync.log',root)
    stage('android-sync',android)
    # Always try each independent upstream, even if Android sync fails again.
    (work/'upstream').mkdir(exist_ok=True)
    for name,row in manifest['upstream'].items():
        if 'url' in row and 'commit' in row:
            stage('upstream:'+name,lambda name=name,row=row:checkout(work/'upstream'/name,row['url'],row['commit'],logs,name))
    try:
        audit=audit_pins.audit(recipe,manifest,work/'public-pin-audit',jobs)
        if audit['status']!='PASS':errors.append({'stage':'public-pin-audit','error':'unreachable or incomplete public pins; inspect result.json'})
    except (ValueError,OSError) as error:errors.append({'stage':'public-pin-audit','error':str(error)})
    result={'status':'FAIL' if errors else 'PASS','errors':errors,'manifest_sha256':sha(recipe/'manifest.json'),
        'pinned_manifest_sha256':lineage['sha256'],'full_tuple_proved':False,
        'logs':str(logs),'scope':'resumed public source acquisition and every-pin reachability only; no native build'}
    (logs/'fetch-result.json').write_text(json.dumps(result,indent=2)+'\n')
    (work/'fetch-result.json').write_text(json.dumps(result,indent=2)+'\n')
    print('Source fetch '+result['status']+'; full tuple remains unproved.',flush=True)
    return 1 if errors else 0


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--work',type=Path,required=True)
    p.add_argument('--recipe',type=Path,default=HERE);p.add_argument('--jobs',type=int,default=8)
    args=p.parse_args()
    if not 1<=args.jobs<=16:p.error('jobs must be1..16')
    work=args.work.resolve()
    if not (work/'workspace.json').is_file():p.error('source-plan workspace required')
    # A lock only for this outsider workspace, never the shared Android build.
    with (work/'.source-fetch.lock').open('a+') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:p.error('this source fetch already has an owner; do not duplicate it')
        return fetch(work,args.recipe.resolve(),args.jobs)


if __name__=='__main__':sys.exit(main())

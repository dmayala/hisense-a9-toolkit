#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: anonymous public reachability of EVERY declared Git pin.

No local source/cache is evidence of public reachability. Advertised commits
or a fresh SHA fetch from the declared URL qualify. Transport errors remain
incomplete, never a claim that a pin is private. Per-pin receipts are resumable.
"""
import concurrent.futures
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET


def environment():
    env={k:v for k,v in os.environ.items() if not k.startswith(('GIT_CONFIG_','GIT_ALTERNATE_')) and
        k not in ('GIT_OBJECT_DIRECTORY','GIT_DIR','GIT_WORK_TREE','GIT_INDEX_FILE')}
    env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null',GIT_TERMINAL_PROMPT='0',
        PYTHONDONTWRITEBYTECODE='1',USE_CCACHE='0')
    return env


def git(command,cwd=None):
    try:
        result=sp.run(['git',*map(str,command)],cwd=cwd,env=environment(),text=True,
            stdout=sp.PIPE,stderr=sp.PIPE,timeout=180)
        return result.returncode,result.stdout,result.stderr
    except sp.TimeoutExpired:return 124,'','public Git request timed out'


def pins(recipe,manifest):
    root=ET.parse(recipe/manifest['lineage_manifest']['path']).getroot()
    remotes={r.get('name'):r.get('fetch') for r in root.findall('remote')};default=root.find('default')
    rows=[]
    for project in root.findall('project'):
        remote=project.get('remote',default.get('remote'))
        rows.append({'id':'android:'+project.get('path',project.get('name')),
            'url':remotes[remote].rstrip('/')+'/'+project.get('name'),
            'commit':project.get('revision'),'ref':project.get('upstream')})
    lineage=manifest['lineage_manifest']
    rows.extend([{'id':'lineage-manifest','url':lineage['repository'],'commit':lineage['manifest_commit'],'ref':'refs/heads/lineage-24.0'},
        {'id':'repo-tool','url':lineage['repo_tool']['url'],'commit':lineage['repo_tool']['commit'],'ref':'refs/heads/stable'}])
    for name,row in manifest['upstream'].items():
        if 'url' in row and 'commit' in row:
            rows.append({'id':'upstream:'+name,'url':row['url'],'commit':row['commit'],
                'ref':'refs/tags/'+row['tag'] if row.get('tag') else None})
        elif 'nixpkgs_commit' in row:
            rows.append({'id':'upstream:'+name,'url':row['repository'],'commit':row['nixpkgs_commit'],'ref':None})
    for row in rows:
        url=urlsplit(row['url'])
        if url.scheme!='https' or url.username or url.password or url.query or url.fragment:
            raise ValueError('anonymous declared HTTPS remote required')
        if not re.fullmatch('[0-9a-f]{40}',row['commit'] or ''):raise ValueError('full Git commit pin required')
    return rows


def check(row,out):
    key=hashlib.sha256((row['url']+'\0'+row['commit']).encode()).hexdigest()
    directory=out/key;directory.mkdir(exist_ok=True)
    receipt=directory/'receipt.json'
    if receipt.is_file():
        prior=json.loads(receipt.read_text())
        if prior.get('url')==row['url'] and prior.get('commit')==row['commit'] and prior.get('status')=='PUBLIC':
            return dict(prior,id=row['id'],reused_public_receipt=True)
    reference=row.get('ref');patterns=[]
    if reference:
        patterns=[reference,reference+'^{}'] if reference.startswith('refs/') else [
            'refs/heads/'+reference,'refs/tags/'+reference,'refs/tags/'+reference+'^{}']
    rc,stdout,stderr=git(['ls-remote',row['url'],*patterns],cwd=directory)
    (directory/'ls-remote.log').write_text(stdout+'\n'+stderr)
    status='INCOMPLETE';method=None
    if rc==0:
        advertised=[line.split() for line in stdout.splitlines() if len(line.split())==2]
        if any(oid==row['commit'] and (ref.startswith('refs/heads/') or ref.endswith('^{}')) for oid,ref in advertised):
            status='PUBLIC';method='declared remote advertised commit/peeled tag'
        else:
            # A new isolated object store, no alternates, no shared/local source.
            objects=directory/'sha-fetch.git'
            if not objects.exists():
                init=git(['init','--bare',objects],cwd=directory)
                if init[0]:raise ValueError('cannot create isolated SHA audit object store')
            rc,stdout,stderr=git(['--git-dir='+str(objects),'fetch','--filter=blob:none','--depth=1',
                '--no-tags',row['url'],row['commit']],cwd=directory)
            (directory/'sha-fetch.log').write_text(stdout+'\n'+stderr)
            if rc==0:
                code,kind,_=git(['--git-dir='+str(objects),'cat-file','-t',row['commit']],cwd=directory)
                if code==0 and kind.strip()=='commit':status='PUBLIC';method='fresh anonymous declared-remote fetch by SHA'
                else:status='INVALID_PIN_TYPE'
            elif any(value in stderr.lower() for value in ('not our ref','couldn\'t find remote ref','unadvertised object','not a valid object')):
                status='UNREACHABLE'
    value=dict(row,status=status,method=method,queried_ref=reference,git_exit_status=rc,checked_at_utc=datetime.now(timezone.utc).isoformat(),
        qualification='public Git reachability only; not a build or full source closure proof')
    receipt.write_text(json.dumps(value,indent=2)+'\n')
    return value


def audit(recipe,manifest,out,jobs=8):
    out.mkdir(parents=True,exist_ok=True);rows=pins(recipe,manifest)
    (out/'requests.json').write_text(json.dumps(rows,indent=2)+'\n')
    # Deduplicate repeated project/remotes/revisions before parallel operations.
    unique={(r['url'],r['commit']):r for r in rows}
    def inspect(row):
        try:return check(row,out)
        except (ValueError,OSError) as error:return dict(row,status='INCOMPLETE',error=str(error))
    values=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for i,value in enumerate(pool.map(inspect,unique.values()),1):
            values.append(value)
            if i%100==0:print('Public Git pins checked '+str(i)+'/'+str(len(unique)),flush=True)
    by_pin={(r['url'],r['commit']):r for r in values}
    results=[dict(by_pin[r['url'],r['commit']],**r) for r in rows]
    report={'status':'PASS' if all(r['status']=='PUBLIC' for r in results) else 'FAIL',
        'checked':len(results),'projects':results,
        'non_public_pins':[r for r in results if r['status'] in ('UNREACHABLE','INVALID_PIN_TYPE')],
        'incomplete':[r for r in results if r['status']=='INCOMPLETE'],
        'source_manifest_sha256':hashlib.sha256((recipe/'manifest.json').read_bytes()).hexdigest()}
    (out/'result.json').write_text(json.dumps(report,indent=2)+'\n')
    print('Public pin audit '+report['status']+': '+str(len(results))+' pins; '+
        str(len(report['non_public_pins']))+' unreachable/invalid, '+str(len(report['incomplete']))+' incomplete',flush=True)
    return report

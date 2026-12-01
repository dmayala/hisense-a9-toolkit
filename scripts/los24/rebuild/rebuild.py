#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pinned RC1-L source-rebuild entry point. Current full-tuple closure is FAIL.

Audit is read-only. Source planning/application uses only fresh caller-owned
workspaces; it never invokes the historical shared build/controller defaults.
No image, compiler, phone, push or publication operation runs implicitly.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys
sys.dont_write_bytecode = True
import xml.etree.ElementTree as ET
import closure
import source_check

HERE = Path(__file__).resolve().parent


def load(name): return json.loads((HERE/name).read_text())
def save(p,data): p.write_text(json.dumps(data,indent=2)+'\n')


def roots(exports):
    result = {name:(exports/name/'tree').resolve() for name in load('reference-exports.json')}
    result['recipe']=HERE
    return result


def source_plan(work, manifest, resume=False):
    m=manifest['lineage_manifest'];current={'manifest_sha256':closure.sha(HERE/'manifest.json'),
        'pinned_manifest_sha256':closure.sha(HERE/m['path'])}
    if work.exists():
        if not resume:raise ValueError('new workspace required; preserve existing work or explicitly resume its source plan')
        previous=json.loads((work/'workspace.json').read_text())
        identities=[current,*manifest.get('workspace_migrations',[])]
        if not any(all(previous.get(k)==row.get(k) for k in current) for row in identities):
            raise ValueError('existing workspace is not an accepted source-plan identity')
        history=work/('workspace-before-'+previous['manifest_sha256'][:12]+'.json')
        if not history.exists():save(history,previous)
        old=work/'fetch-sources.sh'
        if old.is_file():
            preserved=work/('fetch-sources-before-'+closure.sha(old)[:12]+'.sh')
            if not preserved.exists():preserved.write_bytes(old.read_bytes())
    else:
        if resume:raise ValueError('resume requires the existing source-plan workspace')
        work.mkdir(parents=True)
    lines=['#!/usr/bin/env bash','set -euo pipefail','export USE_CCACHE=0',
        '# Resume the owned public source plan; no private cache or force reset.',
        shlex.join(['exec','python3','-B',str(HERE/'fetch_sources.py'),'--work',str(work),'--recipe',str(HERE)])]
    (work/'fetch-sources.sh').write_text('\n'.join(lines)+'\n')
    save(work/'workspace.json',dict(current,scope='resumable public source acquisition; every Git pin audited; no tuple proof'))
    return work/'fetch-sources.sh'


def apply_sources(work, exports, manifest):
    marker=json.loads((work/'workspace.json').read_text())
    if marker['manifest_sha256']!=closure.sha(HERE/'manifest.json'):
        raise ValueError('workspace belongs to a different source manifest')
    acquisition=json.loads((work/'fetch-result.json').read_text())
    if acquisition.get('status')!='PASS' or acquisition.get('manifest_sha256')!=marker['manifest_sha256']:
        raise ValueError('complete public acquisition/reachability PASS required before patch application')
    android=work/'android'
    if not android.is_dir() or android.is_symlink():raise ValueError('fresh prepared Android checkout required')
    bindings=roots(exports)
    for name, expected in manifest['required_device_updates'].items():
        if closure.sha(bindings['device']/name)!=expected:
            raise ValueError('device source update not integrated; freeze new public exports: '+name)
    pinned=ET.parse(HERE/manifest['lineage_manifest']['path']).getroot()
    by_path={p.get('path',p.get('name')):p for p in pinned.findall('project')}
    for row in load('local-projects.json'):
        project=android/row['path']
        actual=sp.check_output(['git','-C',str(project),'rev-parse','HEAD'],text=True).strip()
        if actual!=by_path[row['path']].get('revision') or sp.check_output(['git','-C',str(project),'status','--porcelain']):
            raise ValueError('expected clean public project base: '+row['path'])
    dest=android/'device/hisense/hlte556n'
    if dest.exists():raise ValueError('device destination exists; preserve it and use fresh sources')
    shutil.copytree(bindings['device'],dest,symlinks=True)
    # Stage the source module, not a privately retained static helper.
    helper=android/'device/hisense/rc1_owner_installer'
    helper.mkdir(parents=True)
    for name in ('Android.bp','owner-lp.cpp'):
        shutil.copyfile(closure.resolve('toolkit:scripts/los24/owner-install/'+name,bindings),helper/name)
    records=[]
    for row in load('patch-order.json'):
        patch=closure.resolve(row['source'],bindings)
        if closure.sha(patch)!=row['sha256']:raise ValueError('published patch hash differs')
        if row['project']=='toolkit':
            records.append(dict(row,result='requires fresh toolkit source integration; not an Android patch'))
            continue
        project=android/row['project']
        command=['git','-C',str(project),'apply','--recount']
        if sp.run([*command,'--check',str(patch)],stdout=sp.DEVNULL,stderr=sp.DEVNULL).returncode==0:
            sp.run([*command,str(patch)],check=True);status='applied'
        elif sp.run([*command,'--check','--reverse',str(patch)],stdout=sp.DEVNULL,stderr=sp.DEVNULL).returncode==0:
            status='verified already present'
        else:
            save(work/'patch-result.json',records+[dict(row,result='CONFLICT; stopped, do not skip/relabel')])
            raise ValueError('patch order conflict: '+row['source'])
        records.append(dict(row,result=status))
    for row in load('copy-inputs.json'):
        source=closure.resolve(row['source'],bindings)
        if closure.sha(source)!=row['sha256']:raise ValueError('licensed source input differs')
        target=work/row['destination'].replace('android:','android/',1)
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
        licence=closure.resolve(row['license'],bindings)
        licence_target=work/row['license_destination'].replace('android:','android/',1)
        licence_target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(licence,licence_target)
    trees = source_check.check(android)
    save(work/'prepared-source-trees.json', trees)
    save(work/'prepared-api-contract.json', {'apis':source_check.check_api(android, dest),
        'scope':'source/AIDL check only; compile A9Parts before full build'})
    save(work/'patch-result.json',records)
    print('Source patches/module inputs prepared; compilation and full closure remain unproved.')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest='action',required=True)
    audit=sub.add_parser('audit');audit.add_argument('--exports',type=Path,required=True);audit.add_argument('--out',type=Path,required=True)
    plan=sub.add_parser('source-plan');plan.add_argument('--work',type=Path,required=True)
    plan.add_argument('--resume-existing',action='store_true',help='reuse this source plan after an explicitly recorded manifest migration; no re-clone/reset')
    apply=sub.add_parser('apply-sources');apply.add_argument('--work',type=Path,required=True);apply.add_argument('--exports',type=Path,required=True)
    check=sub.add_parser('check-reads');check.add_argument('--events',type=Path,required=True);check.add_argument('--bindings',type=Path,required=True);check.add_argument('--out',type=Path,required=True)
    args=ap.parse_args();manifest=load('manifest.json')
    if closure.sha(HERE/manifest['lineage_manifest']['path'])!=manifest['lineage_manifest']['sha256']:
        ap.error('pinned project manifest changed')
    if args.action=='audit':
        report=closure.audit(roots(args.exports.resolve()),manifest,HERE)
        if args.out.exists():ap.error('preserve previous audit; choose new output')
        save(args.out,report)
        print('RC1-L closure FAIL: '+str(len(report['violations']))+' violations; R3/R17 remain OPEN')
        return 1
    if args.action=='source-plan':
        script=source_plan(args.work.resolve(),manifest,args.resume_existing)
        print('COORDINATOR-RUN: bash '+str(script));return 0
    if args.action=='apply-sources':apply_sources(args.work.resolve(),args.exports.resolve(),manifest);return 0
    selected=json.loads(args.bindings.read_text())
    if set(selected)-{'exports','upstream','owner','fresh_work'}:ap.error('unknown input root category')
    if set(selected.get('exports',{})) != set(load('reference-exports.json')):
        ap.error('all five frozen public exports are required')
    allowed={}
    for category in ('exports','upstream'):
        for name,row in selected.get(category,{}).items():
            if not row.get('expected_tree_sha256'):ap.error('pinned input tree identity required: '+name)
            if category=='exports':
                expected=load('reference-exports.json').get(name)
                if not expected or row['expected_tree_sha256']!=expected['tree_sha256']:
                    ap.error('export is not the frozen public input: '+name)
            else:
                source=manifest['upstream'].get(name)
                if source is None:ap.error('upstream component is not in the pinned manifest: '+name)
                pin=source.get('commit',source.get('archive',{}).get('sha256',source.get('nixpkgs_commit')))
                if not pin or row.get('source_pin')!=pin:
                    ap.error('upstream receipt does not bind the committed source pin: '+name)
            path=Path(row['path']).resolve()
            if not path.is_dir():ap.error('input tree is missing: '+name)
            actual,_=closure.tree_identity(path)
            if actual!=row['expected_tree_sha256']:ap.error('input tree changed: '+name)
            allowed[category+':'+name]=path
    if selected.get('owner'):allowed['owner']=Path(selected['owner']).resolve()
    broad = {Path(p) for p in ('/','/home','/share','/share/build','/tmp','/nix','/nix/store','/usr')}
    work = Path(selected['fresh_work']).resolve()
    if work in broad or any(p in broad for p in allowed.values()):
        ap.error('broad host roots cannot be an approved source or output namespace')
    if any(work == p or work.is_relative_to(p) or p.is_relative_to(work) for p in allowed.values()):
        ap.error('fresh outputs and immutable inputs must not overlap')
    events=json.loads(args.events.read_text())
    required={s['id'] for s in manifest['stages']}
    if set(events.get('stages',[]))!=required or not events.get('collector_complete'):
        ap.error('complete access collection for every stage required; a hand-written/partial list is not closure proof')
    report=closure.check_accesses(events.get('events',[]),allowed,Path(selected['fresh_work']))
    report.update(full_rebuild_proved=False,qualification='boundary check only; producer/native/ABI/two-run/final tuple receipts remain mandatory')
    if args.out.exists():ap.error('preserve previous read audit')
    save(args.out,report)
    print('Read-boundary '+report['status']+'; this does not close full rebuild R3/R17')
    return 0 if report['status']=='PASS' else 1


if __name__=='__main__':sys.exit(main())

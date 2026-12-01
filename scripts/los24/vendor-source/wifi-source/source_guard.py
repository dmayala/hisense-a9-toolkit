# SPDX-License-Identifier: Apache-2.0
#!/usr/bin/env python3
"""Offline source/API gate. CLI reads only; SourceGuard is coordinator-only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib,json,os,re,subprocess as sp
from pathlib import Path
import xml.etree.ElementTree as ET
HERE=Path(__file__).resolve().parent
ENV=dict(os.environ,GIT_OPTIONAL_LOCKS='0')
DEVICE='device/hisense/hlte556n'
SWITCHES={'frameworks/base','frameworks/native'}


def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def git(path,*args):
    return sp.check_output(['git','-C',str(path),*args],env=ENV,text=True,stderr=sp.PIPE).strip()


def revisions(path):
    rows={}
    for item in ET.parse(path).getroot().findall('project'):
        name=item.get('path',item.get('name'));rev=item.get('revision','')
        if name in rows or not re.fullmatch('[0-9a-f]{40}',rev):raise ValueError('duplicate/unpinned project: '+str(name))
        rows[name]=rev
    return rows


def no_comments(text):
    return re.sub(r'//[^\n]*|/\*.*?\*/','',text,flags=re.S)


def required_apis(sources):
    result={}
    for name,text in sources.items():
        text=no_comments(text)
        for match in re.finditer(r'\.((?:eink[A-Z]|getEink|requestEink)[A-Za-z0-9_]*)\b',text):
            used=match[1];method='get'+used[0].upper()+used[1:] if used.startswith('eink') else used
            result.setdefault(method,[]).append(name)
    if not result:raise ValueError('A9Parts API inventory empty; unsupported/missing consumer sources')
    return {k:sorted(set(v)) for k,v in result.items()}


def compare_api(aidl,required):
    declarations={m[2]:(m[1],m[3].strip()) for m in re.finditer(r'\b(\w+)\s+(\w+)\s*\(([^;{}]*)\)\s*;',no_comments(aidl))}
    errors=[]
    for name in required:
        if name not in declarations:errors.append('missing IWindowManager.'+name)
        elif name=='getEinkRefreshFocusedUid' and declarations[name]!=('int',''):
            errors.append('IWindowManager.getEinkRefreshFocusedUid must return int with no arguments')
    if errors:raise ValueError('; '.join(errors))
    return {k:{'return_type':declarations[k][0],'parameters':declarations[k][1],'callers':v} for k,v in required.items()}


def api_contract(root,manifest,device_source,device_tree=None):
    pins=revisions(manifest);framework=pins['frameworks/base']
    device_pin=pins.get(DEVICE) or git(device_source,'rev-parse','HEAD')
    aidl=git(Path(root)/'frameworks/base','show',framework+':core/java/android/view/IWindowManager.aidl')
    names=git(device_source,'ls-tree','-r','--name-only',device_pin,'--','parts/src').splitlines()
    sources={}
    for name in names:
        if not name.endswith(('.kt','.java')):continue
        text=git(device_source,'show',device_pin+':'+name)
        if device_tree is not None and (Path(device_tree)/name).read_text().strip()!=text:
            raise ValueError('actual staged device source differs: '+name)
        sources[name]=text
    apis=compare_api(aidl,required_apis(sources))
    return {'status':'PASS','framework':framework,'device':device_pin,'apis':apis,
            'scope':'bounded source/AIDL contract, not Kotlin compilation; compile A9Parts next'}


def validate_plan(plan,manifest):
    if plan.get('schema')!=1 or sha(manifest)!=plan['manifest_sha256']:raise ValueError('source manifest/plan identity differs')
    expected={**plan['projects'],DEVICE:plan['device_commit']}
    if revisions(manifest)!=expected:raise ValueError('manifest omits/changes a required source project')
    if {s['path'] for s in plan['switches']}!=SWITCHES:raise ValueError('unexpected coordinator switch scope')


def tracked_clean(path,lfs):
    result=sp.run(['git','-C',str(path),'diff','--name-only','--ignore-submodules=all','HEAD','--'],env=ENV,text=True,capture_output=True)
    if result.returncode:raise ValueError('cannot inspect tracked source: '+str(path))
    changed=result.stdout.splitlines();allowed={r['path']:r for r in lfs}
    for name in changed:
        row=allowed.get(name)
        if row is None:raise ValueError('tracked source changes: '+str(path)+'/'+name)
        pointer=git(path,'show','HEAD:'+name)
        if 'oid sha256:'+row['sha256'] not in pointer or 'size '+str(row['size']) not in pointer:
            raise ValueError('LFS pointer differs: '+str(path))
        if (path/name).stat().st_size!=row['size'] or sha(path/name)!=row['sha256']:
            raise ValueError('materialized LFS source changed: '+str(path))


def check_sources(plan,manifest,allow_before=False,clean=False):
    validate_plan(plan,manifest);root=Path(plan['root']);changes={r['path']:r for r in plan['switches']}
    def one(item):
        name,want=item;path=root/name;head=git(path,'rev-parse','HEAD')
        allowed={want}
        if allow_before and name in changes:allowed.add(changes[name]['before'])
        if head not in allowed:raise ValueError('wrong source HEAD: '+name+' '+head+' expected '+want)
        if head!=want:git(path,'cat-file','-e',want+'^{commit}')
        if clean:tracked_clean(path,[r for r in plan['materialized_lfs'] if r['project']==name])
    with ThreadPoolExecutor(max_workers=6) as pool:list(pool.map(one,plan['projects'].items()))
    for key in ('device','toolkit'):
        path=Path(plan[key+'_source'])
        if git(path,'rev-parse','HEAD')!=plan[key+'_commit']:raise ValueError('frozen '+key+' clone changed')
        if clean:tracked_clean(path,[])
    if sha(Path(plan['toolkit_source'])/'scripts/los24/release/lineage-common.patch')!=plan['lineage_release_patch_sha256']:
        raise ValueError('release package patch changed')
    return {'status':'PASS','projects':len(plan['projects']),'allow_before':allow_before,'tracked_sources_checked':clean,
            'device_snapshot':plan['device_commit'],'materialized_lfs_objects':len(plan['materialized_lfs'])}


class SourceGuard:
    """Call select/restore only INSIDE the existing shared coordinator lock."""
    def __init__(self,plan,manifest,journal):
        self.plan=plan;self.manifest=Path(manifest);self.journal=Path(journal);self.rows=[]
    def save(self):self.journal.write_text(json.dumps(self.rows,indent=2)+'\n')
    def select(self):
        check_sources(self.plan,self.manifest,allow_before=True,clean=True)
        api_contract(self.plan['root'],self.manifest,Path(self.plan['device_source']))
        for item in self.plan['switches']:
            path=Path(self.plan['root'])/item['path'];head=git(path,'rev-parse','HEAD');branch=git(path,'branch','--show-current')
            row={**item,'original_head':head,'original_branch':branch,'changed':head!=item['revision'],'restored':False}
            self.rows.append(row);self.save()
            if row['changed']:git(path,'switch','--detach',item['revision'])
        check_sources(self.plan,self.manifest,clean=False)
    def restore(self):
        for row in reversed(self.rows):
            path=Path(self.plan['root'])/row['path'];head=git(path,'rev-parse','HEAD')
            if row['changed']:
                if head not in (row['revision'],row['original_head']):raise RuntimeError('source owner changed; retain lock/journal for coordinator')
                tracked_clean(path,[])
                branch=row['original_branch']
                if branch and git(path,'rev-parse','refs/heads/'+branch)!=row['original_head']:
                    raise RuntimeError('original branch moved; coordinator reconciliation required')
                if branch:git(path,'switch',branch)
                else:git(path,'switch','--detach',row['original_head'])
                if git(path,'rev-parse','HEAD')!=row['original_head']:raise RuntimeError('source restoration differs')
            row['restored']=True;self.save()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',type=Path,default=HERE/'corrected-source-manifest.xml')
    p.add_argument('--plan',type=Path,default=HERE/'source-plan.json');p.add_argument('--api-only',action='store_true')
    p.add_argument('--check-heads',action='store_true');p.add_argument('--allow-before',action='store_true');p.add_argument('--tracked-clean',action='store_true')
    args=p.parse_args();plan=json.loads(args.plan.read_text())
    result={'api':api_contract(plan['root'],args.manifest,Path(plan['device_source']))}
    if not args.api_only:validate_plan(plan,args.manifest)
    if args.check_heads:result['sources']=check_sources(plan,args.manifest,args.allow_before,args.tracked_clean)
    print(json.dumps(result,indent=2));return 0


if __name__=='__main__':
    try:raise SystemExit(main())
    except (OSError,ValueError,RuntimeError,KeyError,sp.CalledProcessError) as exc:raise SystemExit('SOURCE PREFLIGHT FAIL: '+str(exc))

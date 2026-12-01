# SPDX-License-Identifier: Apache-2.0
"""Source-only Blueprint visibility leads; Soong bootstrap remains authoritative.

Reads staged sources respecting .find-ignore; public definition bytes are read
from exact manifest Git revisions after working files provide location leads.
Generated/unresolved/ambiguous names remain explicit unresolved, never PASS.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

DEPENDENCIES=('defaults','header_libs','static_libs','whole_static_libs','shared_libs','runtime_libs','required','export_header_lib_headers','export_static_lib_headers','export_shared_lib_headers')
TOKEN=re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[A-Za-z_][A-Za-z_0-9.]*|[^\s]',re.S)



def apply_patch(data,patch):
    original=data.decode().splitlines(True);lines=patch.decode().splitlines(True);result=[];cursor=0;at=0
    while at<len(lines):
        match=re.match(r'@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@',lines[at])
        if not match:at+=1;continue
        start=int(match[1])-1
        if start<cursor:raise ValueError('overlapping provider patch')
        result.extend(original[cursor:start]);cursor=start;at+=1
        while at<len(lines) and not lines[at].startswith(('@@','--- ','diff --git')):
            line=lines[at]
            if line.startswith((' ','-')):
                if cursor>=len(original) or original[cursor]!=line[1:]:raise ValueError('provider patch context differs')
                if line.startswith(' '):result.append(original[cursor])
                cursor+=1
            elif line.startswith('+'):result.append(line[1:])
            elif not line.startswith('\\'):raise ValueError('unsupported provider patch line')
            at+=1
    result.extend(original[cursor:]);return ''.join(result).encode()


def parse(text):
    tokens=[x.group() for x in TOKEN.finditer(text) if not x.group().startswith(('//','/*'))]
    result=[];variables={};i=0
    def value(at):
        item,at=atom(at)
        while at<len(tokens) and tokens[at]=='+':
            other,at=atom(at+1)
            item=item+other if isinstance(item,type(other)) and isinstance(item,(str,list)) else {'expression':'concatenation'}
        return item,at
    def atom(at):
        token=tokens[at]
        if token=='{':
            out={};at+=1
            while tokens[at]!='}':
                key=tokens[at];at+=1
                if tokens[at]!=':':raise ValueError('unsupported Blueprint object syntax')
                item,at=value(at+1);out[key]=item
                if tokens[at]==',':at+=1
            return out,at+1
        if token=='[':
            out=[];at+=1
            while tokens[at]!=']':
                item,at=value(at);out.append(item)
                if tokens[at]==',':at+=1
            return out,at+1
        if token.startswith('"'):return json.loads(token),at+1
        if token in ('true','false'):return token=='true',at+1
        if at+1<len(tokens) and tokens[at+1]=='(':
            cursor=at+2;depth=1
            while cursor<len(tokens) and depth:
                depth+=int(tokens[cursor]=='(')-int(tokens[cursor]==')');cursor+=1
            if depth:raise ValueError('unterminated Blueprint expression')
            return {'expression':token+'(...)'},cursor
        return variables.get(token,{'expression':token}),at+1
    while i<len(tokens)-1:
        if re.fullmatch('[A-Za-z_][A-Za-z_0-9]*',tokens[i]) and tokens[i+1]=='{':
            kind=tokens[i];obj,i=value(i+1);result.append(dict(kind=kind,properties=obj))
        elif re.fullmatch('[A-Za-z_][A-Za-z_0-9]*',tokens[i]) and tokens[i+1]=='=':
            name=tokens[i];variables[name],i=value(i+2)
        else:i+=1
    return result


def strings(value):
    if isinstance(value,str):return [value]
    if isinstance(value,list):return [x for item in value for x in strings(item)]
    return []


def dependencies(obj,context=''):
    result=[]
    for key,value in obj.items():
        path=context+'.'+key if context else key
        if key in DEPENDENCIES:
            result.extend((key,name,path) for name in strings(value))
        if isinstance(value,dict) and 'expression' not in value:result.extend(dependencies(value,path))
    return result


def allowed(rules,definition,consumer):
    if not rules:return None
    for rule in rules:
        if rule in ('//visibility:public','//visibility:legacy_public'):return True
        if rule=='//visibility:private' and consumer==definition:return True
        if rule=='//visibility:override':continue
        if rule.startswith(':'):package=definition;scope=rule[1:]
        elif rule.startswith('//'):
            raw=rule[2:];package,sep,scope=raw.partition(':')
            if not sep:scope='__pkg__'
        else:return None
        if scope=='__pkg__' and consumer==package:return True
        if scope=='__subpackages__' and (consumer==package or consumer.startswith(package+'/')):return True
        # Soong's //vendor:__subpackages__ is a deliberate vendor carve-out;
        # a device package is not part of that subtree.
    return False


def staged(root,logical):
    result=[];pruned=[]
    for directory,dirs,files in os.walk(root):
        if '.find-ignore' in files:
            pruned.append(str(Path(directory).relative_to(root)));dirs[:]=[];continue
        dirs[:]=[d for d in dirs if d not in ('.git','__pycache__')]
        if 'Android.bp' in files:
            path=Path(directory)/'Android.bp';relative=path.relative_to(root).as_posix();package=(Path(logical)/relative).parent.as_posix()
            for module in parse(path.read_text()):module.update(path=str(path),package=package,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),origin='staged');result.append(module)
    return result,pruned


class Definitions:
    def __init__(self,root,manifest,module_paths=None,overrides=None):
        self.root=Path(root);self.projects={x.attrib.get('path',x.attrib['name']):x.attrib['revision'] for x in ET.parse(manifest).getroot().findall('project')};self.by_name={};self.by_file={};self.checked=set();self.unresolved={};self.parse_errors=[];self.leads=None;self.overrides={}
        if overrides:
            source=Path(overrides);data=json.loads(source.read_text())
            self.overrides={r['relative']:dict(r,patch_path=str(source.parent/r['patch'])) for r in data['patches']}
        if module_paths:
            self.leads={}
            paths=Path(module_paths).read_text().splitlines()
            def scan(path):
                if path.startswith('/') or '..' in Path(path).parts:return path,[]
                try:text=(self.root/path).read_text()
                except OSError:return path,[]
                return path,re.findall(r'\bname\s*:\s*"([^"]+)"',text)
            with ThreadPoolExecutor(max_workers=16) as pool:
                for path,names in pool.map(scan,paths):
                    for name in names:self.leads.setdefault(name,set()).add(path)
    def blob(self,path):
        project=next((p for p in sorted(self.projects,key=len,reverse=True) if path==p or path.startswith(p+'/')),None)
        if project is None:raise ValueError('definition outside manifest project: '+path)
        relative=path[len(project)+1:];revision=self.projects[project];root=self.root/project
        data=subprocess.check_output(['git','-C',str(root),'show',revision+':'+relative],stderr=subprocess.DEVNULL)
        override=self.overrides.get(path)
        if override:
            if override['revision']!=revision or hashlib.sha256(data).hexdigest()!=override['before_sha256']:raise ValueError('provider override base identity differs')
            patch=Path(override['patch_path']).read_bytes()
            if hashlib.sha256(patch).hexdigest()!=override['sha256']:raise ValueError('provider override patch identity differs')
            data=apply_patch(data,patch)
            if hashlib.sha256(data).hexdigest()!=override['after_sha256']:raise ValueError('provider override result identity differs')
        return data,project,revision
    def add_file(self,path):
        if path in self.by_file:return
        try:data,project,revision=self.blob(path)
        except (ValueError,subprocess.CalledProcessError):self.by_file[path]=[];return
        try:modules=parse(data.decode())
        except (ValueError,IndexError) as error:
            self.by_file[path]=[];self.parse_errors.append({'path':path,'revision':revision,'sha256':hashlib.sha256(data).hexdigest(),'reason':str(error)});return
        self.by_file[path]=modules
        for row in modules:
            row.update(path=path,package=str(Path(path).parent),sha256=hashlib.sha256(data).hexdigest(),revision=revision,project=project,origin='public-Git')
            name=row['properties'].get('name')
            if isinstance(name,str):self.by_name.setdefault(name,[]).append(row)
    def locate(self,names):
        wanted=set(names)-self.checked;self.checked|=wanted
        if not wanted:return
        if self.leads is not None:
            for path in sorted({p for n in wanted for p in self.leads.get(n,())}):self.add_file(path)
            return
        pattern=r'name\s*:\s*"(?:'+'|'.join(re.escape(n) for n in sorted(wanted))+r')"'
        run=subprocess.run(['rg','-l','-U',pattern,str(self.root),'-g','Android.bp','-g','!out*/**'],text=True,capture_output=True)
        if run.returncode not in (0,1):raise ValueError('public definition location search failed')
        for path in run.stdout.splitlines():self.add_file(Path(path).relative_to(self.root).as_posix())
    def namespace(self,package):
        for parent in [Path(package),*Path(package).parents]:
            bp=(parent/'Android.bp').as_posix();self.add_file(bp)
            for row in self.by_file.get(bp,[]):
                if row['kind']=='soong_namespace':return parent.as_posix(),strings(row['properties'].get('imports',[]))
        return '',[]
    def visibility(self,row,is_default=False):
        key='defaults_visibility' if is_default else 'visibility';direct=row['properties'].get(key)
        if direct is not None:return strings(direct),'explicit '+key
        if is_default:return ['//visibility:public'],'implicit public defaults_visibility'
        package=Path(row['package'])
        for parent in [package,*package.parents]:
            bp=(parent/'Android.bp').as_posix();self.add_file(bp)
            for candidate in self.by_file.get(bp,[]):
                if candidate['kind']=='package' and 'default_visibility' in candidate['properties']:
                    return strings(candidate['properties']['default_visibility']),'package '+bp
        return ['//visibility:legacy_public'],'implicit legacy public'


def audit(stage_root,overlay_root,platform_root,manifest,module_paths=None,overrides=None):
    modules,pruned=staged(Path(stage_root),'device/hisense/hlte556n')
    if overlay_root:
        overlay,extra=staged(Path(overlay_root),'hardware/interfaces/configstore');modules+=overlay;pruned+=extra
    defs=Definitions(platform_root,manifest,module_paths,overrides);local={}
    for row in modules:
        name=row['properties'].get('name')
        if isinstance(name,str):local.setdefault(name,[]).append(row)
    namespaces={r['package']:strings(r['properties'].get('imports',[])) for r in modules if r['kind']=='soong_namespace'}
    def consumer_namespace(package):
        for parent in [Path(package),*Path(package).parents]:
            if parent.as_posix() in namespaces:return parent.as_posix(),namespaces[parent.as_posix()]
        return '',[]
    queue=[]
    for consumer in modules:
        if isinstance(consumer['properties'].get('name'),str):queue.append((consumer,consumer,[]))
    edges=[];seen=set();unresolved=[]
    while queue:
        names={name for _,owner,_ in queue for _,name,_ in dependencies(owner['properties'])};defs.locate(names)
        pending=queue;queue=[]
        for consumer,owner,via in pending:
            for relation,name,property_path in dependencies(owner['properties']):
                key=(consumer['package'],consumer['properties']['name'],owner['properties']['name'],relation,name)
                if key in seen:continue
                seen.add(key)
                choices=local.get(name,[]) or defs.by_name.get(name,[])
                namespace,imports=consumer_namespace(consumer['package'])
                visible={'',namespace,*imports}
                scoped=[]
                for choice in choices:
                    definition_namespace,_=consumer_namespace(choice['package']) if choice['origin']=='staged' else defs.namespace(choice['package'])
                    if definition_namespace in visible:scoped.append(choice)
                choices=scoped
                if len(choices)!=1:
                    unresolved.append(dict(consumer=consumer['properties']['name'],package=consumer['package'],dependency=name,relation=relation,via=via,reason='generated/unknown definition' if not choices else 'multiple definitions require namespace-qualified Soong resolution',definitions=[r['path'] for r in choices]));continue
                definition=choices[0];is_default=relation=='defaults'
                if definition['origin']=='staged':rules=strings(definition['properties'].get('defaults_visibility' if is_default else 'visibility',[])) or ['//visibility:public'];rule_origin='staged declaration/default'
                else:rules,rule_origin=defs.visibility(definition,is_default)
                permitted=allowed(rules,definition['package'],consumer['package'])
                edge=dict(consumer=consumer['properties']['name'],consumer_package=consumer['package'],consumer_namespace=namespace,namespace_imports=imports,consumer_bp=consumer['path'],dependency=name,relation=relation,property=property_path,via=via,definition_bp=definition['path'],definition_module=definition['properties']['name'],definition_revision=definition.get('revision'),definition_sha256=definition['sha256'],visibility=rules,visibility_origin=rule_origin,status='ALLOWED_SOURCE_RULE' if permitted else 'BLOCKED_SOURCE_RULE' if permitted is False else 'UNRESOLVED_RULE',needed_grant='//'+consumer['package']+':__pkg__',vendor_available=definition['properties'].get('vendor_available'),vendor=definition['properties'].get('vendor'))
                edges.append(edge)
                if is_default:queue.append((consumer,definition,via+[name]))
    return dict(status='SOURCE_REVIEW_ONLY_SOONG_AUTHORITATIVE',blueprint_files=sorted({m['path'] for m in modules}),staged_modules=len([m for m in modules if isinstance(m['properties'].get('name'),str)]),pruned=pruned,dependencies=edges,blocked=[e for e in edges if e['status']=='BLOCKED_SOURCE_RULE'],unresolved=unresolved+[e for e in edges if e['status']=='UNRESOLVED_RULE'],unresolved_source_syntax=defs.parse_errors,staged_namespaces=namespaces,provider_overrides=[{k:v for k,v in row.items() if k!='patch_path'} for row in defs.overrides.values()],scope='Literal source visibility/defaults leads only; generated declarations, namespace resolution and variant availability require authoritative Soong bootstrap. No native build or PASS compatibility claim.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('stage-root','platform-root','manifest','out'):p.add_argument('--'+name,required=True,type=Path)
    p.add_argument('--overlay-root',type=Path);p.add_argument('--module-paths',type=Path);p.add_argument('--provider-overrides',type=Path);a=p.parse_args();result=audit(a.stage_root,a.overlay_root,a.platform_root,a.manifest,a.module_paths,a.provider_overrides);a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:len(result[k]) for k in ('blueprint_files','dependencies','blocked','unresolved')}))

if __name__=='__main__':main()

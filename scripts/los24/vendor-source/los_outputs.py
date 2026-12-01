#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Resolve completed LOS outputs through its actual Soong producer metadata.

Call only after the outer materializer accepts the matching completed user
build record. No directory-wide binary/hash search or retained CF fallback.
"""
import json
from pathlib import Path
import re
import sys
import zipfile
sys.dont_write_bytecode=True
import assemble
import inventory


def output_path(source,build,value,manifest=None):
    path=Path(value)
    path=(path if path.is_absolute() else source/path).resolve()
    if not path.is_relative_to(build.resolve()):
        if manifest is None:raise ValueError('native output/metadata escapes completed build root')
        manifest.describe(path)
    return path


def metadata(path):
    text=path.read_text();result={}
    for key,value in re.findall(r'^([a-z_]+):\s*("(?:[^"\\]|\\.)*")',text,re.M):
        result.setdefault(key,[]).append(json.loads(value))
    if set(result.get('license_conditions',[]))&{'proprietary','not_allowed'}:
        raise ValueError('native producer licensing blocks public source materialization')
    return result


def index(source,build,wanted):
    bridge=build/'soong/Android-lineage_a9_gsi.mk'
    if not bridge.is_file():return bridge,[]
    fields={'LOCAL_MODULE','LOCAL_SOONG_LICENSE_METADATA','LOCAL_PREBUILT_MODULE_FILE','LOCAL_SOONG_INSTALLED_MODULE'}
    blocks=[];block={}
    with bridge.open() as stream:
        for line in stream:
            if line.startswith('include $(CLEAR_VARS)'):
                if block:blocks.append(block)
                block={}
            elif ' := ' in line:
                key,value=line.rstrip('\n').split(' := ',1)
                if key in fields:block[key]=value
    if block:blocks.append(block)
    records=[];seen=set()
    for block in blocks:
        module=block.get('LOCAL_MODULE');name=block.get('LOCAL_SOONG_LICENSE_METADATA')
        if not module or not name:continue
        keys={module,*[Path(block[k]).name for k in ('LOCAL_PREBUILT_MODULE_FILE','LOCAL_SOONG_INSTALLED_MODULE') if block.get(k)]}
        if not keys&wanted:continue
        path=output_path(source,build,name)
        if str(path) in seen or not path.is_file():continue
        if not any(part=='android_common' or part.startswith('android_') and 'arm64' in part for part in path.parts):continue
        seen.add(str(path));data=metadata(path)
        for field,key in (('installed','LOCAL_SOONG_INSTALLED_MODULE'),('built','LOCAL_PREBUILT_MODULE_FILE')):
            if block.get(key):data.setdefault(field,[]).append(block[key])
        records.append({'module':module,'metadata':str(path),'metadata_sha256':inventory.sha(path),'data':data})
    return bridge,records


def resolve(source,build,catalog,overrides=None,manifest=None):
    targets={name:row for name,row in catalog['files'].items() if row['bucket'] in ('LOS','project')}
    aliases={}
    for name,row in targets.items():
        aliases[name]={Path(name).name,row.get('module') or Path(name).name.removesuffix('.so'),
            *[Path(v).name for v in row.get('native_output_aliases',[])]}
        if name in (overrides or {}):aliases[name].add(overrides[name])
    bridge,records=index(source,build,set().union(*aliases.values()))
    result={};missing=[];rejected=[]
    for name,row in targets.items():
        choices=[];names=aliases[name];override=(overrides or {}).get(name)
        for record in records:
            if override and record['module']!=override:continue
            if record['module'] not in names and not any(Path(v).name in names for key in ('installed','built') for v in record['data'].get(key,[])):continue
            for installed,field in ((True,'installed'),(False,'built')):
                for value in dict.fromkeys(record['data'].get(field,[])):
                    if Path(value).name not in names:continue
                    try:path=output_path(source,build,value,manifest)
                    except ValueError as error:
                        rejected.append({'target':name,'module':record['module'],'field':field,'value':value,'reason':str(error)})
                        continue
                    if not path.is_file():continue
                    rank=(installed,path.is_relative_to(build.resolve()) and '/vendor/' in '/'+path.relative_to(build).as_posix(),
                        record['module']==(override or row.get('module')),'_shared' in record['metadata'])
                    choices.append((rank,path,record))
        if not choices:
            missing.append({'path':name,'reason':'completed LOS producer output/metadata absent','module_candidates':sorted(names),'bucket':row['bucket']});continue
        best=max(c[0] for c in choices)
        choices={(str(path),record['metadata']):(path,record) for rank,path,record in choices if rank==best}
        if len(choices)!=1:
            missing.append({'path':name,'reason':'ambiguous completed native producer; explicit module override required','candidates':len(choices)});continue
        path,record=next(iter(choices.values()))
        origin=manifest.describe(path) if not path.is_relative_to(build.resolve()) else None
        digest=inventory.sha(path)
        if origin and digest!=origin['file_sha256']:raise ValueError('qualified manifest file changed')
        root=Path(origin['root']) if origin else build
        result[name]={'source':path.relative_to(root).as_posix(),'producer_root':str(root),'sha256':digest,
            'module':record['module'],'producer_metadata':record['metadata'],'producer_metadata_sha256':record['metadata_sha256'],
            'kind':'los' if row['bucket']=='LOS' else 'project',**({'manifest_input':origin} if origin else {})}
    if manifest:manifest.verify()
    return result,missing,{'bridge':str(bridge),'sha256':inventory.sha(bridge) if bridge.is_file() else None,'records':len(records),'refused_candidates':rejected}


def packaged(archive,catalog,targets):
    """Exact installed paths from the completed native target-files artifact.

    Product-generated NOTICE/configuration files need not have a Soong module
    stanza. The completed target-files packaging producer is evidence for
    these exact installed paths, never for a basename or a retained CF alias.
    """
    result={}
    with zipfile.ZipFile(archive) as source:
        names=source.namelist()
        if len(names)!=len(set(names)):raise ValueError('duplicate native target-files member')
        available=set(names)
        for name in targets:
            row=catalog['files'][name]
            choices={name.replace('vendor/','VENDOR/',1),*row.get('native_output_aliases',[])}&available
            choices={v for v in choices if v.startswith('VENDOR/') and '..' not in Path(v).parts}
            if len(choices)>1:
                exact=name.replace('vendor/','VENDOR/',1)
                if exact in choices:choices={exact}
                else:raise ValueError('ambiguous exact target-files aliases: '+name)
            if not choices:continue
            member=next(iter(choices));info=source.getinfo(member)
            if info.is_dir() or (info.external_attr>>16)&0o170000 not in (0,0o100000):
                raise ValueError('native installed producer must be a regular file')
            import hashlib
            result[name]={'member':member,'sha256':hashlib.sha256(source.read(member)).hexdigest(),
                'module':'native target-files installed product: '+member,
                'kind':'los' if row['bucket']=='LOS' else 'project'}
    return result

# SPDX-License-Identifier: Apache-2.0
"""Hash-qualified, dependency-closed host verifiers from the completed otatools ZIP."""
import hashlib
import json
from pathlib import Path
import re
import stat
import struct
import zipfile
import inventory

TOOLS=('checkvintf','host_init_verifier')
NAME=re.compile(r'[A-Za-z0-9_.+\-]+')


def needed(data):
    if len(data)<64 or data[:6]!=b'\x7fELF\x02\x01' or struct.unpack_from('<H',data,18)[0]!=62:
        raise ValueError('qualified host verifier/dependency must be x86_64 ELF64 little-endian')
    off=struct.unpack_from('<Q',data,40)[0];size,count,index=struct.unpack_from('<HHH',data,58)
    if size!=64 or not count or off+size*count>len(data):raise ValueError('invalid host ELF sections')
    rows=[struct.unpack_from('<IIQQQQIIQQ',data,off+i*size) for i in range(count)];result=[]
    for row in rows:
        if row[1]!=6:continue
        if row[9]!=16 or not 0<row[6]<len(rows):raise ValueError('invalid host ELF dynamic table')
        table=rows[row[6]];strings=data[table[4]:table[4]+table[5]]
        for at in range(row[4],row[4]+row[5],16):
            tag,value=struct.unpack_from('<qQ',data,at)
            if tag!=1:continue
            end=strings.find(b'\0',value)
            if end<0:raise ValueError('unterminated host dependency')
            name=strings[value:end].decode()
            if not NAME.fullmatch(name):raise ValueError('host dependency must be a plain library name')
            result.append(name)
    return sorted(set(result))


def member(archive,name):
    info=archive.getinfo(name)
    if (info.external_attr>>16)&0o170000 not in (0,stat.S_IFREG) or info.is_dir() or info.file_size>128*1024**2:
        raise ValueError('host tool ZIP member must be a bounded regular file: '+name)
    return archive.read(info)


def plan(artifact,runtime):
    path=Path(artifact['path'])
    if inventory.sha(path)!=artifact['sha256']:raise ValueError('completed otatools ZIP hash differs')
    files={};queue=['bin/'+name for name in TOOLS];pending_runtime=[]
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist()
        if len(names)!=len(set(names)):raise ValueError('duplicate otatools ZIP member')
        available=set(names)
        while queue:
            name=queue.pop()
            if name in files:continue
            if name not in available:raise ValueError('required verifier missing from otatools: '+name)
            data=member(archive,name);dependencies=needed(data)
            files[name]={'origin':'otatools','member':name,'sha256':hashlib.sha256(data).hexdigest(),
                'bytes':len(data),'needed':dependencies}
            for dep in dependencies:
                if 'lib64/'+dep in available:queue.append('lib64/'+dep)
                else:pending_runtime.append(dep)
        # Host libc/loader are not shipped in Android's otatools archive.
        # Only explicitly pinned existing host-runtime files are admissible.
        pending_runtime.append('ld-linux-x86-64.so.2')
        while pending_runtime:
            name=pending_runtime.pop();target='lib64/'+name
            if target in files:continue
            row=runtime.get(name)
            if not row:raise ValueError('unpinned host runtime dependency: '+name)
            source=Path(row['path']).resolve()
            if not str(source).startswith('/nix/store/') or not source.is_file() or inventory.sha(source)!=row['sha256']:
                raise ValueError('pinned host runtime changed: '+name)
            data=source.read_bytes();dependencies=needed(data)
            files[target]={'origin':'pinned-host-runtime','source':str(source),'sha256':row['sha256'],
                'bytes':len(data),'needed':dependencies}
            for dep in dependencies:
                if 'lib64/'+dep in files:continue
                if 'lib64/'+dep in available:
                    # Runtime components must not pull unrelated archive libraries.
                    raise ValueError('host runtime unexpectedly depends on an Android host library')
                pending_runtime.append(dep)
    return {'schema':1,'archive':str(path),'archive_sha256':artifact['sha256'],'files':dict(sorted(files.items())),
        'executables':{name:'bin/'+name for name in TOOLS},'loader':'lib64/ld-linux-x86-64.so.2',
        'scope':'only two requested verifiers, their transitive ZIP dependencies and explicitly pinned host C runtime'}


def stage(plan,out):
    out=Path(out)
    if out.exists():raise ValueError('fresh qualified host tools directory required')
    if inventory.sha(plan['archive'])!=plan['archive_sha256']:raise ValueError('otatools ZIP changed before staging')
    # Validate every source before creating the tools directory.
    with zipfile.ZipFile(plan['archive']) as archive:
        selected={}
        for name,row in plan['files'].items():
            if not re.fullmatch(r'(bin|lib64)/[A-Za-z0-9_.+\-]+',name):raise ValueError('unsafe qualified host tool destination')
            data=member(archive,row['member']) if row['origin']=='otatools' else Path(row['source']).read_bytes()
            if hashlib.sha256(data).hexdigest()!=row['sha256'] or len(data)!=row['bytes'] or needed(data)!=row['needed']:
                raise ValueError('qualified host tool source changed: '+name)
            selected[name]=data
    out.mkdir()
    for name,data in selected.items():
        target=out/name;target.parent.mkdir(exist_ok=True)
        with target.open('xb') as stream:stream.write(data)
        target.chmod(0o755)
        if inventory.sha(target)!=plan['files'][name]['sha256']:raise ValueError('host tool staged hash differs')
    inventory.save(out/'receipt.json',dict(plan,status='PASS'))
    return {**{name:out/path for name,path in plan['executables'].items()},
        'host_loader':out/plan['loader'],'host_library_dir':out/'lib64'}


def verify(plan,out):
    out=Path(out)
    if any(p.is_symlink() for p in out.rglob('*')):raise ValueError('qualified host tools contain a symlink')
    expected=set(plan['files'])|{'receipt.json'}
    actual={p.relative_to(out).as_posix() for p in out.rglob('*') if not p.is_dir()}
    if actual!=expected:raise ValueError('qualified host tools directory gained or lost files')
    for name,row in plan['files'].items():
        path=out/name
        if path.is_symlink() or inventory.sha(path)!=row['sha256']:raise ValueError('staged host dependency changed: '+name)
    receipt=json.loads((out/'receipt.json').read_text())
    if receipt!=dict(plan,status='PASS'):raise ValueError('qualified host tools receipt changed')

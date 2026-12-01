# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: construct ext4 from allowed logical bytes, never image-copy.

Only stat/SELinux metadata is read from the private source image. No private
block, inode table, journal, tail slack or outside-filesystem padding is copied.
"""
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess as sp

import artifacts as a


def safe_name(name):
    if not name or name.startswith('/') or '..' in Path(name).parts or not re.fullmatch(r'[A-Za-z0-9_@.+,=:/-]+',name):
        raise ValueError('unsupported filesystem member syntax')
    return name


def logical_inventory(tree, removed=(), changes=None):
    tree=Path(tree); removed=set(removed); changes=changes or {}; result={}
    for p in sorted(tree.rglob('*')):
        name=safe_name(str(p.relative_to(tree)))
        if name in removed: continue
        mode=p.lstat().st_mode
        if stat.S_ISLNK(mode): result[name]={'kind':'symlink','target':str(p.readlink())}
        elif stat.S_ISDIR(mode): result[name]={'kind':'directory'}
        elif stat.S_ISREG(mode): result[name]={'kind':'file','sha256':a.sha(p) if name not in changes else __import__('hashlib').sha256(changes[name]).hexdigest()}
        else: raise ValueError('unsupported special node in public filesystem')
    for name,data in changes.items():
        safe_name(name)
        result[name]={'kind':'file','sha256':__import__('hashlib').sha256(data).hexdigest()}
    if not any(row['kind']=='file' for row in result.values()): raise ValueError('allowed public file inventory empty')
    return result


def inode_metadata(source,name):
    safe_name(name) if name else None
    def debug(command):
        return sp.check_output(['debugfs','-R',command,str(source)],stderr=sp.DEVNULL,text=True)
    text=debug('stat /'+name)
    if 'Inode:' not in text: raise ValueError('source inode metadata absent')
    result={k:re.search(pattern,text).group(1) for k,pattern in {
        'mode':r'Mode:\s+([0-7]+)','uid':r'User:\s+(\d+)','gid':r'Group:\s+(\d+)'
    }.items()}
    kind=re.search(r'Type:\s+(\S+)',text)[1]
    result['kind']=kind
    attrs=debug('ea_list /'+name)
    names=re.findall(r'^\s+([\w.]+) \(\d+\)',attrs,re.M)
    if set(names)-{'security.selinux'}: raise ValueError('unsupported public inode attributes')
    result['label']=None
    if 'security.selinux' in names:
        value=debug('ea_get /'+name+' security.selinux')
        result['label']=re.search(r'security.selinux \(\d+\) = "([^"\\]+)\\000"',value)[1]
    for field in ('atime','mtime','ctime','crtime'):
        m=re.search(r'\b'+field+r':\s+0x([0-9a-f]+)(?::([0-9a-f]+))?',text)
        result[field]=m[1]; result[field+'_extra']=m[2] or '00000000'
    return result


def build(source, extracted, target, changes, removed, work, tools):
    source=Path(source); extracted=Path(extracted); target=Path(target); work=Path(work)
    if target.exists() or target.resolve()==source.resolve(): raise ValueError('fresh output required')
    allowed=logical_inventory(extracted,removed,changes)
    tree=work/'allowed-tree'; tree.mkdir()
    metadata={}
    for name,row in allowed.items():
        p=tree/name; p.parent.mkdir(parents=True,exist_ok=True)
        if row['kind']=='directory': p.mkdir(exist_ok=True)
        elif row['kind']=='symlink': p.symlink_to(row['target'])
        else:
            with p.open('xb') as dest:
                if name in changes: dest.write(changes[name])
                else:
                    with (extracted/name).open('rb') as src: shutil.copyfileobj(src,dest,1024*1024)
        template=name if (extracted/name).exists() or (extracted/name).is_symlink() else 'etc/NOTICE.xml.gz'
        metadata[name]=inode_metadata(source,template)
    metadata['']=inode_metadata(source,'')
    # Read geometry only. truncate creates zero/new sparse extents; no private
    # image is ever a source for cp/reflink/dd or mke2fs data population.
    with source.open('rb') as stream:
        stream.seek(1024); sb=stream.read(1024)
    if sb[56:58]!=b'\x53\xef': raise ValueError('ext4 geometry required')
    blocksize=1024<<struct.unpack_from('<I',sb,24)[0]
    blocks=struct.unpack_from('<I',sb,4)[0]
    if struct.unpack_from('<I',sb,96)[0]&0x80: blocks+=struct.unpack_from('<I',sb,336)[0]<<32
    if blocksize not in (1024,2048,4096) or blocks*blocksize>source.stat().st_size:
        raise ValueError('invalid ext4 geometry')
    with target.open('xb') as stream: stream.truncate(blocks*blocksize)
    a.run(['mke2fs','-q','-t','ext4','-F','-b',str(blocksize),'-m','0','-O','^has_journal',
           '-E','lazy_itable_init=0,lazy_journal_init=0','-d',tree,target],work/'mke2fs.log')
    commands=[]
    types={'file':0o100000,'directory':0o40000,'symlink':0o120000}
    for i,(name,meta) in enumerate(metadata.items()):
        kind=allowed[name]['kind'] if name else 'directory'
        commands.extend([f'sif /{name} mode 0{types[kind]|int(meta["mode"],8):o}',
                         f'sif /{name} uid {meta["uid"]}',f'sif /{name} gid {meta["gid"]}'])
        if meta['label']:
            label=work/('label-'+str(i)); label.write_bytes(meta['label'].encode()+b'\0')
            commands.append(f'ea_set -f {label} /{name} security.selinux')
        for field in ('atime','mtime','ctime','crtime'):
            commands.extend([f'sif /{name} {field} @{int(meta[field],16)}',
                             f'sif /{name} {field}_extra 0x{meta[field+"_extra"]}'])
    batch=work/'metadata.debugfs';batch.write_text('\n'.join(commands)+'\n')
    a.run([tools/'debugfs_static','-w','-f',batch,target],work/'metadata.log')
    a.run(['e2fsck','-fn',target],work/'fresh-fsck.log')
    checked=work/'fresh-readback'; checked.mkdir()
    a.run([tools/'debugfs_static','-R','rdump / '+str(checked),target],work/'readback.log')
    actual=logical_inventory(checked)
    # mke2fs creates an empty lost+found if the source tree did not have one.
    if 'lost+found' not in allowed and actual.get('lost+found')=={'kind':'directory'}: actual.pop('lost+found')
    if actual!=allowed: raise ValueError('fresh public filesystem inventory/readback differs')
    for name,expected in metadata.items():
        actual_meta=inode_metadata(target,name)
        # ext4's inode type is checked separately through the logical inventory.
        if any(actual_meta[k]!=v for k,v in expected.items() if k!='kind'):
            raise ValueError('fresh public filesystem metadata differs: '+name)
    a.save(work/'allowed-inventory.json',{'schema':1,'construction':'new zeroed ext4 from allowed logical inventory',
        'private_blocks_copied':False,'files':allowed,'image_sha256':a.sha(target)})
    return allowed

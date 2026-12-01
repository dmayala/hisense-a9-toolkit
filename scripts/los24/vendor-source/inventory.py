#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: read-only ext4 reference inventory, never a build input tree."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
sys.dont_write_bytecode = True

REFERENCE_SHA256 = 'f1ed101dabb9438e1303c20d32893e1c3efc741cd426010b55d5d18dbb3f8be1'
SAFE = re.compile(r'[A-Za-z0-9_./@+,=:%-]+\Z')


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True)+'\n')


def safe(name):
    # Toybox's test applet is the sole literal '[' member in this tree.
    if name in ('', 'bin/['): return name
    if not SAFE.fullmatch(name) or name.startswith('/') or '..' in name.split('/'):
        raise ValueError('unsafe filesystem member; explicit support required')
    return name


def run(command, log):
    with log.open('wb') as stream:
        subprocess.run(list(map(str, command)), stdout=stream, stderr=subprocess.STDOUT, check=True)
    text = log.read_text(errors='replace')
    if any(s.lower() in text.lower() for s in ('File not found', 'Permission denied', 'short read',
            'error while', 'Could not', 'Command not found', 'Usage:')):
        raise ValueError('native image operation failed; inspect private log')
    return text


def parse_batch(text):
    sections = re.split(r'^debugfs:\s+(stat|ea_list) /([^\n]*)\n', text, flags=re.M)
    if len(sections) < 4: raise ValueError('debugfs command framing absent')
    result = {}
    for i in range(1, len(sections), 3):
        command, name, output = sections[i:i+3]
        safe(name)
        key = (command, name)
        if key in result: raise ValueError('duplicate debugfs record')
        result[key] = output
    return result


def parse_stat(text):
    patterns = {'inode':r'Inode:\s+(\d+)', 'native_kind':r'Type:\s+(\S+)',
                'mode':r'Mode:\s+([0-7]+)', 'uid':r'User:\s+(\d+)', 'gid':r'Group:\s+(\d+)',
                'links':r'Links:\s+(\d+)'}
    row = {}
    for key, pattern in patterns.items():
        match = re.search(pattern, text)
        if not match: raise ValueError('incomplete inode metadata: '+key)
        row[key] = match[1] if key in ('native_kind','mode') else int(match[1])
    return row


def inventory(image, out, debugfs, expected=None):
    image = Path(image).resolve(); out = Path(out)
    if expected and sha(image) != expected: raise ValueError('selected reference hash differs')
    with image.open('rb') as stream:
        stream.seek(1080)
        if stream.read(2) != b'\x53\xef': raise ValueError('raw ext4 input required')
    out.mkdir(parents=True, exist_ok=False)
    tree = out/'comparison-only-tree'; tree.mkdir()
    run([debugfs, '-R', 'rdump / '+str(tree), image], out/'rdump.private.log')
    logical = {'': {'kind':'directory'}}
    for path in sorted(tree.rglob('*')):
        name = safe(path.relative_to(tree).as_posix()); mode = path.lstat().st_mode
        if stat.S_ISLNK(mode): row = {'kind':'symlink','target':os.readlink(path)}
        elif stat.S_ISDIR(mode): row = {'kind':'directory'}
        elif stat.S_ISREG(mode): row = {'kind':'file','sha256':sha(path),'size':path.stat().st_size}
        else: raise ValueError('unsupported special inode; do not omit it')
        logical[name] = row
    if not any(r['kind']=='file' for r in logical.values()): raise ValueError('empty image inventory')
    batch = out/'read-metadata.debugfs'
    batch.write_text(''.join('stat /'+n+'\nea_list /'+n+'\n' for n in logical))
    sections = parse_batch(run([debugfs,'-f',batch,image],out/'metadata.private.log'))
    if set(sections) != {(c,n) for n in logical for c in ('stat','ea_list')}:
        raise ValueError('incomplete image metadata command inventory')
    attrdir = out/'attributes'; attrdir.mkdir(); commands=[]; attrs={}
    for i,(name,row) in enumerate(logical.items()):
        meta = parse_stat(sections['stat',name]); row.update(meta)
        expected_kind = {'file':'regular','directory':'directory','symlink':'symlink'}[row['kind']]
        if meta['native_kind'] != expected_kind: raise ValueError('rdump/inode type differs')
        names = re.findall(r'^\s+([\w.]+) \((\d+)\)',sections['ea_list',name],re.M)
        row['xattrs']={}
        for j,(attribute,length) in enumerate(names):
            if attribute not in ('security.selinux','security.capability'):
                raise ValueError('unsupported inode attribute; do not discard it: '+attribute)
            dest=attrdir/(str(i)+'-'+str(j));attrs[name,attribute]=(dest,int(length))
            commands.append(f'ea_get -f {dest} /{name} {attribute}')
    if commands:
        batch=out/'read-xattrs.debugfs';batch.write_text('\n'.join(commands)+'\n')
        run([debugfs,'-f',batch,image],out/'xattrs.private.log')
    for (name,attribute),(path,length) in attrs.items():
        value=path.read_bytes()
        if len(value)!=length: raise ValueError('incomplete raw xattr')
        logical[name]['xattrs'][attribute]=base64.b64encode(value).decode()
    inode_groups={}
    for name,row in logical.items():
        if row['kind']=='file':inode_groups.setdefault(row['inode'],[]).append(name)
    for group in inode_groups.values():
        if len(group)>1:
            for name in group:logical[name]['hardlink_to']=min(group)
    result={'schema':1,'scope':'comparison only; never a producer or assembly input root',
            'image_sha256':sha(image),'image_bytes':image.stat().st_size,
            'debugfs_sha256':sha(Path(debugfs).resolve()),'files':logical}
    save(out/'inventory.json',result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--debugfs',type=Path,required=True)
    args=parser.parse_args();os.umask(0o077)
    if not args.out.resolve().is_relative_to('/share/build'):
        parser.error('reference inventory requires a NEW /share/build directory')
    result=inventory(args.reference,args.out,args.debugfs,REFERENCE_SHA256)
    print('Reference inventory complete: '+str(len(result['files']))+' entries. Comparison only.')


if __name__=='__main__': main()

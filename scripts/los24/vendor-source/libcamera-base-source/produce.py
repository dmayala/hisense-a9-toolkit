#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Finite existing native producer selection; coordinator creates new binding."""
import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath
import struct

HERE = Path(__file__).resolve().parent

def sha(data):
    return hashlib.sha256(data).hexdigest()

def read(root, name):
    path = PurePosixPath(name)
    if not name or path.is_absolute() or any(x in ('', '.', '..') for x in name.split('/')):
        raise ValueError('unsafe relative path')
    root = Path(root).resolve(strict=True)
    source = root.joinpath(*path.parts)
    if source.is_symlink() or not source.is_file() or not source.resolve(strict=True).is_relative_to(root):
        raise ValueError('source must be contained regular file: ' + name)
    return source.read_bytes()

def normalized(rows):
    result=[]
    for row in rows:
        value=dict(row)
        if 'original_path' in value:
            digest=sha(value.pop('original_path').encode())
            if value.get('original_path_sha256',digest)!=digest:
                raise ValueError('original source path digest conflicts')
            value['original_path_sha256']=digest
        result.append(value)
    return result


def portable_recipe(data):
    text=data.decode()
    text=re.sub(r'^W=.*$', 'W=${A9_CAMERA_ANDROID_OUT:?set A9_CAMERA_ANDROID_OUT}', text, count=1, flags=re.M)
    text=re.sub(r'^NDK=.*$', 'NDK=${ANDROID_NDK_HOME:?set ANDROID_NDK_HOME}', text, count=1, flags=re.M)
    return text.encode()


def verify(binding_root):
    plan = json.loads((HERE/'producer-plan.json').read_text())
    for row in plan['files']:
        data = read(HERE, row['published_copy'])
        if sha(data) != row['sha256'] or len(data) != row['bytes']:
            raise ValueError('published source/evidence mismatch')
    portable = plan['portable_recipe']
    if sha(read(HERE, portable['path'])) != portable['sha256']:
        raise ValueError('portable recipe mismatch')
    receipt = json.loads(read(binding_root, 'receipt.json'))
    if receipt.get('kind') != 'foss' or receipt.get('status') != 'PASS':
        raise ValueError('accepted FOSS source receipt required')
    row = receipt['files'][plan['accepted_sibling']['target']]
    if row['component'] != 'libcamera' or row['sha256'] != plan['accepted_sibling']['sha256']:
        raise ValueError('accepted sibling identity mismatch')
    for group in ['source_archives', 'producer_evidence', 'native_recipes', 'notice_files']:
        if normalized(row[group]) != plan[group]:
            raise ValueError('accepted component closure mismatch: ' + group)
        for member in plan[group]:
            if sha(read(binding_root, member['path'])) != member['sha256']:
                raise ValueError('accepted component input changed: ' + member['path'])
    original_recipe=read(binding_root,plan['native_recipes'][0]['path'])
    if portable_recipe(original_recipe)!=read(HERE,plan['portable_recipe']['path']):
        raise ValueError('portable public recipe differs beyond explicit workspace/NDK locations')
    manifest = read(binding_root, 'evidence/libcamera/0-SHA256SUMS').decode().splitlines()
    matches = [line.split() for line in manifest if len(line.split()) == 2 and line.split()[1] == plan['manifest_row']]
    if matches != [[plan['selected_native_sha256'], plan['manifest_row']]]:
        raise ValueError('native manifest does not name unique exact base output')
    if read(binding_root, 'evidence/libcamera/1-.patched').decode().strip() != plan['patch_stack_digest']:
        raise ValueError('native patch-stack mismatch')
    patches = sorted((HERE/'public-recipe/libcamera/patches').glob('*.patch'))
    if sha(b''.join(p.read_bytes() for p in patches)) != plan['patch_stack_digest']:
        raise ValueError('published patch-stack mismatch')
    ninja = read(binding_root, 'evidence/libcamera/4-build.ninja').decode()
    if 'build src/libcamera/base/libcamera-base.so: cpp_LINKER ' not in ninja or '-Wl,-soname,libcamera-base.so' not in ninja:
        raise ValueError('base shared-library native producer missing')
    sibling = next(line for line in ninja.splitlines() if line.startswith('build src/libcamera/libcamera.so: cpp_LINKER '))
    if 'src/libcamera/base/libcamera-base.so.p/libcamera-base.so.symbols' not in sibling:
        raise ValueError('accepted sibling/base source pair missing')
    return plan

def produce(binding_root, artifact, output):
    plan = verify(binding_root)
    artifact = Path(artifact)
    if artifact.is_symlink() or not artifact.is_file():
        raise ValueError('native candidate must be a regular file')
    data = artifact.read_bytes()
    if sha(data) != plan['selected_native_sha256']:
        raise ValueError('native candidate differs from exact producer output')
    if len(data) < 64 or data[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<HH', data, 16) != (3, 183):
        raise ValueError('native output is not Android AArch64 ELF64 shared object')
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb') as stream:
        stream.write(data)
    return {'status':'EXACT_NATIVE_COMPONENT_SELECTED_NOT_NEW_BINDING', 'target':plan['target'], 'sha256':sha(data), 'source_component':'libcamera', 'native_rebuilt':False, 'qualified_binding_created':False}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--binding-root', type=Path, required=True)
    p.add_argument('--artifact', type=Path)
    p.add_argument('--out', type=Path)
    args = p.parse_args()
    if (args.artifact is None) != (args.out is None):
        p.error('--artifact and --out must be supplied together')
    result = produce(args.binding_root,args.artifact,args.out) if args.artifact else {'status':'FINITE_SOURCE_NATIVE_SELECTION_VERIFIED','target':verify(args.binding_root)['target'],'artifact_read':False,'native_rebuilt':False}
    print(json.dumps(result,indent=2,sort_keys=True))

if __name__ == '__main__':
    main()

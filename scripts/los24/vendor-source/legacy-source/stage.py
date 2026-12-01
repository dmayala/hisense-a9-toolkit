#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage hash-pinned public legacy sources, without compilers/network/LOS writes.

--out is an explicitly fresh private directory. The coordinator separately owns
copying its hardware-interfaces/configstore overlay into the selected source tree.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess

HERE = Path(__file__).resolve().parent

def relative(value):
    p = PurePosixPath(value)
    if not value or p.is_absolute() or any(x in ('', '.', '..') for x in value.split('/')):
        raise ValueError('unsafe relative path: ' + value)
    return p

def digest(data):
    return hashlib.sha256(data).hexdigest()

def source(root, row):
    project = root / relative(row['project'])
    rev = row['revision']
    if not re.fullmatch('[0-9a-f]{40}', rev):
        raise ValueError('full source revision required')
    path = str(relative(row['path']))
    entry = subprocess.check_output(['git', '-C', str(project), 'ls-tree', rev, '--', path], text=True)
    if not entry.startswith(('100644 blob ', '100755 blob ')) or len(entry.splitlines()) != 1:
        raise ValueError('regular immutable source blob required: ' + path)
    data = subprocess.check_output(['git', '-C', str(project), 'cat-file', 'blob', rev + ':' + path])
    if len(data) != row['bytes'] or digest(data) != row['sha256']:
        raise ValueError('source hash/size mismatch: ' + path)
    return data

def payload(root, exported=False):
    plan = json.loads((HERE / 'source-stage-map.json').read_text())
    files = {}
    for row in plan['files']:
        target = str(relative(row['stage']))
        if target in files:
            raise ValueError('duplicate source stage path')
        if exported:
            candidate = Path(root) / relative(target)
            if candidate.is_symlink() or not candidate.is_file() or not candidate.resolve().is_relative_to(Path(root).resolve()):
                raise ValueError('regular contained exported source required')
            data = candidate.read_bytes()
            if len(data) != row['bytes'] or digest(data) != row['sha256']:
                raise ValueError('export hash/size mismatch')
            files[target] = data
        else:
            files[target] = source(Path(root), row)
    for row in plan['recipes']:
        target = str(relative(row['stage']))
        data = (HERE / 'recipes' / target).read_bytes()
        if target in files or digest(data) != row['sha256']:
            raise ValueError('recipe hash or stage collision: ' + target)
        files[target] = data
    # Fixed public stable NativeHandle field contract used by both AIDL v1 wrappers.
    api = 'evidence/frozen/common/aidl/aidl_api/android.hardware.common/'
    def fields(version):
        s = files[api + str(version) + '/android/hardware/common/NativeHandle.aidl'].decode()
        s = re.sub(r'//[^\n]*|/\*.*?\*/', '', s, flags=re.S)
        return re.sub(r'\s+', '', s)
    if fields(1) != fields(2):
        raise ValueError('frozen NativeHandle V1/V2 field contract differs')
    if any(name.startswith('protobuf/') for name in files):
        raise ValueError('obsolete private-namespace protobuf source must not be staged')
    return plan, files

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-root', type=Path, required=True)
    p.add_argument('--out', type=Path)
    p.add_argument('--verified-export', action='store_true', help='source-root is a prior stage export; verify every file hash')
    a = p.parse_args()
    plan, files = payload(a.source_root, a.verified_export)
    if a.out:
        if a.out.exists() or a.out.is_symlink():
            raise ValueError('fresh output directory required')
        a.out.mkdir(parents=True)
        for name, data in files.items():
            dst = a.out / relative(name)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
    print(json.dumps(dict(status='STAGED_NOT_BUILT' if a.out else 'CHECKED_NOT_BUILT',
                         files=len(files), bytes=sum(map(len,files.values())),
                         source_map_sha256=digest((HERE/'source-stage-map.json').read_bytes()),
                         modules=plan['modules'], native_abi_verified=False), indent=2))

if __name__ == '__main__':
    main()

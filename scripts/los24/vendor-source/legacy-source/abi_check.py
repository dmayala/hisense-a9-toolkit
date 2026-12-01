#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Inspect explicit new native files and verify complete dependency contexts.

No filesystem discovery or execution of native files. Each context must include
all objects in its linker namespace and the callers; missing dependencies and
strong symbol versions refuse. Inputs must be receipt-bound by the coordinator.
This establishes link compatibility, not C++ object layout/runtime qualification.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

def exports_for(symbol):
    if '@@' in symbol:
        name, version = symbol.split('@@', 1)
        return {name, name + '@' + version}
    return {symbol}

def verify(objects):
    if not objects:
        raise ValueError('empty dependency context')
    sonames = [o['soname'] for o in objects if o['soname']]
    if len(set(sonames)) != len(sonames):
        raise ValueError('ambiguous SONAME in one linker namespace')
    providers = set(sonames)
    exports = set()
    for obj in objects:
        if obj['machine'] != 183 or obj['class'] != 64:
            raise ValueError('AArch64 ELF64 required')
        for symbol in obj['exports']:
            exports.update(exports_for(symbol))
    failures = []
    for obj in objects:
        for needed in obj['needed']:
            if needed not in providers:
                failures.append(obj['path'] + ': missing dependency ' + needed)
        for required in obj['strong_undefined']:
            if required not in exports:
                failures.append(obj['path'] + ': unresolved strong symbol ' + required)
    if failures:
        raise ValueError('\n'.join(failures))
    return dict(status='NATIVE_LINK_CLOSURE_PASS', objects=len(objects),
                cpp_layout_verified=False, runtime_qualified=False)

def inspect(path, readelf):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('explicit regular native file required')
    data = path.read_bytes()
    if len(data) < 20 or data[:6] != b'\x7fELF\x02\x01':
        raise ValueError('ELF64 little-endian required')
    machine = int.from_bytes(data[18:20], 'little')
    dynamic = subprocess.check_output([str(readelf), '--dynamic', '--wide', str(path)], text=True)
    symbols = subprocess.check_output([str(readelf), '--dyn-syms', '--wide', str(path)], text=True)
    soname = re.findall(r'\(SONAME\).*?\[([^\]]+)\]', dynamic)
    if len(soname) > 1:
        raise ValueError('multiple SONAMEs')
    out = dict(path=str(path), sha256=hashlib.sha256(data).hexdigest(), machine=machine,
               soname=soname[0] if soname else None,
               needed=re.findall(r'\(NEEDED\).*?\[([^\]]+)\]', dynamic), exports=[], strong_undefined=[])
    out['class'] = 64
    count = 0
    for line in symbols.splitlines():
        m = re.match(r'\s*\d+:\s+\S+\s+\d+\s+\S+\s+(GLOBAL|WEAK|LOCAL)\s+(\S+)\s+(\S+)\s+(\S+)', line)
        if not m:
            continue
        count += 1
        binding, visibility, index, name = m.groups()
        if index == 'UND' and binding == 'GLOBAL':
            out['strong_undefined'].append(name.replace('@@', '@'))
        elif index != 'UND' and binding in ('GLOBAL', 'WEAK') and visibility in ('DEFAULT', 'PROTECTED'):
            out['exports'].append(name)
    if not count:
        raise ValueError('no parsed dynamic symbols')
    return out

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--contexts', type=Path, required=True,
                   help='JSON mapping of namespace names to explicit regular ELF paths')
    p.add_argument('--readelf', type=Path, required=True)
    a = p.parse_args()
    result = {}
    for namespace, paths in json.loads(a.contexts.read_text()).items():
        objects = [inspect(path, a.readelf) for path in paths]
        result[namespace] = dict(result=verify(objects), objects=objects)
    if not result:
        raise ValueError('no contexts')
    print(json.dumps(result, indent=2, sort_keys=True))

if __name__ == '__main__':
    main()

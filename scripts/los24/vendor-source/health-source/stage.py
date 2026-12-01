#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage hash-pinned public health sources only; no build, network or LOS lock."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess

HERE = Path(__file__).resolve().parent

def sha(data):
    return hashlib.sha256(data).hexdigest()

def relative(value):
    path = PurePosixPath(value)
    if path.is_absolute() or not value or any(p in ('', '.', '..') for p in value.split('/')):
        raise ValueError('unsafe path')
    return path

def regular(root, value):
    root = Path(root).resolve(strict=True)
    path = root.joinpath(*relative(value).parts)
    if path.is_symlink() or not path.is_file() or not path.resolve(strict=True).is_relative_to(root):
        raise ValueError('expected contained regular source: ' + value)
    return path.read_bytes()

def checked(data, row):
    if len(data) != row['bytes'] or sha(data) != row['sha256']:
        raise ValueError('source hash/size mismatch: ' + row['path'])
    return data

def health_transform(data):
    s = data.decode()
    start = s.index('// Health HAL implementation for cuttlefish.')
    end = s.index('}  // namespace aidl::android::hardware::health', start)
    replacement = '''// Source equivalent of A9 patch-health.py: retain BatteryMonitor telemetry.
// Base Health has an empty UpdateHealthInfo hook and implements every getter.
class HealthImpl : public Health {
 public:
  using Health::Health;
  virtual ~HealthImpl() {}
};

'''
    return (s[:start] + replacement + s[end:]).encode()

def verify(platform_root=None):
    plan = json.loads((HERE / 'source-stage-map.json').read_text())
    for path, expected in plan['recipe_sha256'].items():
        if sha(regular(HERE, path)) != expected:
            raise ValueError('recipe hash mismatch: ' + path)
    if platform_root is not None:
        for key, repo in plan['repositories'].items():
            if key in ('cuttlefish-history', 'toolkit'):
                continue
            root = Path(platform_root) / repo['path']
            if not (root / '.git').exists():
                continue  # Plain exports are verified per declared regular file below.
            tree = subprocess.check_output(['git', '-C', str(root), 'rev-parse', repo['revision'] + '^{tree}'], text=True).strip()
            if tree != repo['tree']:
                raise ValueError('platform tree mismatch: ' + key)
    for row in plan['files']:
        if 'published_copy' in row:
            checked(regular(HERE, row['published_copy']), row)
        if platform_root is not None and row['repository'] not in ('cuttlefish-history', 'toolkit'):
            root = Path(platform_root) / plan['repositories'][row['repository']]['path']
            if not (root / '.git').exists():
                checked(regular(root, row['path']), row)
                continue
            spec = row['revision'] + ':' + str(relative(row['path']))
            entry = subprocess.check_output(['git', '-C', str(root), 'ls-tree', row['revision'], '--', row['path']], text=True)
            if not entry.startswith(('100644 blob ', '100755 blob ')):
                raise ValueError('not a regular Git source: ' + spec)
            checked(subprocess.check_output(['git', '-C', str(root), 'cat-file', 'blob', spec]), row)
    patched = health_transform(regular(HERE, 'upstream/health-aidl.cpp'))
    if patched != regular(HERE, 'health-aidl.cpp') or sha(patched) != plan['health_source_sha256']:
        raise ValueError('health source transform mismatch')
    return plan

def stage(destination, platform_root=None):
    plan = verify(platform_root)
    payload = {'Android.bp': regular(HERE, 'Android.bp'), 'health-aidl.cpp': regular(HERE, 'health-aidl.cpp')}
    for row in plan['files']:
        if 'stage' in row:
            target = str(relative(row['stage']))
            if target in payload:
                raise ValueError('duplicate staged file')
            payload[target] = checked(regular(HERE, row['published_copy']), row)
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ValueError('stage destination must be fresh')
    destination.mkdir(parents=True)
    for name, data in payload.items():
        out = destination / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    return {'status': 'STAGED_NOT_BUILT', 'files': {k: sha(v) for k, v in sorted(payload.items())}, 'native_executed': False}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--platform-root', type=Path)
    p.add_argument('--out', type=Path)
    args = p.parse_args()
    result = stage(args.out, args.platform_root) if args.out else {'status': 'SOURCE_VERIFIED_NOT_BUILT', 'files': len(verify(args.platform_root)['files'])}
    print(json.dumps(result, sort_keys=True, indent=2))

if __name__ == '__main__':
    main()

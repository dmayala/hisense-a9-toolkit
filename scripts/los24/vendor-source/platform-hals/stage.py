#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Verify and stage six A9 HALs; never compile, fetch, or run historical recipes.

The coordinator chooses the destination and owns any LOS lock/source restoration.
No destination is inferred from a legacy cache or this script's location.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess

HERE = Path(__file__).resolve().parent


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_relative(value):
    path = PurePosixPath(value)
    if not value or path.is_absolute() or any(p in ('..', '.') for p in value.split('/')):
        raise ValueError('unsafe relative source/stage path')
    return path


def source_bytes(root, row):
    """Read an immutable regular Git blob, or a hash-checked public export file."""
    path = str(safe_relative(row['path']))
    revision = row['revision']
    if not re.fullmatch(r'[0-9a-f]{40}', revision):
        raise ValueError('source revision must be a full Git object ID')
    root = Path(root).resolve(strict=True)
    if (root / '.git').exists():
        spec = revision + ':' + path
        kind = subprocess.check_output(['git', '-C', str(root), 'cat-file', '-t', spec], text=True).strip()
        entry = subprocess.check_output(['git', '-C', str(root), 'ls-tree', revision, '--', path], text=True)
        if kind != 'blob' or not entry.startswith(('100644 blob ', '100755 blob ')):
            raise ValueError('source must be a regular Git blob: ' + path)
        data = subprocess.check_output(['git', '-C', str(root), 'cat-file', 'blob', spec])
    else:
        source = root.joinpath(*PurePosixPath(path).parts)
        if source.is_symlink() or not source.is_file() or not source.resolve(strict=True).is_relative_to(root):
            raise ValueError('export source must be a regular contained file: ' + path)
        data = source.read_bytes()
    if len(data) != row['bytes'] or digest(data) != row['sha256']:
        raise ValueError('source hash/size mismatch: ' + path)
    return data


def load_payload(repositories, plan=None):
    plan = plan or json.loads((HERE / 'source-stage-map.json').read_text())
    files = {}
    for row in plan['files']:
        target = str(safe_relative(row['stage']))
        if target in files or target == 'Android.bp':
            raise ValueError('duplicate/reserved stage path')
        files[target] = source_bytes(repositories[row['repository']], row)
    blueprint = (HERE / 'Android.bp.in').read_bytes()
    if digest(blueprint) != plan['blueprint_sha256']:
        raise ValueError('blueprint hash mismatch')
    files['Android.bp'] = blueprint
    expected = {src for module in plan['modules'] for src in module['srcs']}
    if not expected <= set(files):
        raise ValueError('module compile sources missing from stage')
    return files


def verify_platform(platform_root, dependencies=None):
    dependencies = dependencies or json.loads((HERE / 'platform-dependencies.json').read_text())
    for row in dependencies['files']:
        source_bytes(Path(platform_root) / row['project'], row)
    return len(dependencies['files'])


def stage(repositories, destination, plan=None):
    """Write one fresh explicit directory after validating every source and recipe.

    Caller restores/removes this directory only after its owned build is terminal.
    The helper takes no locks and does not modify the product or parent directory.
    """
    files = load_payload(repositories, plan)
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ValueError('stage destination must be fresh')
    destination.mkdir(parents=True)
    for relative, data in files.items():
        target = destination.joinpath(*PurePosixPath(relative).parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return {'status': 'STAGED_NOT_BUILT', 'files': len(files),
            'payload_sha256': {p: digest(b) for p, b in sorted(files.items())},
            'target_executed': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--toolkit', type=Path, required=True)
    parser.add_argument('--h3-toolkit', type=Path, required=True)
    parser.add_argument('--platform-root', type=Path)
    parser.add_argument('--out', type=Path, help='fresh explicit directory; omit for read-only verification')
    args = parser.parse_args()
    repositories = {'toolkit': args.toolkit, 'h3-toolkit': args.h3_toolkit}
    payload = load_payload(repositories)
    dependency_count = verify_platform(args.platform_root) if args.platform_root else None
    result = stage(repositories, args.out) if args.out else {'status': 'CHECKED_NOT_BUILT', 'files': len(payload)}
    result['platform_inputs_verified'] = dependency_count
    result['modules'] = [m['name'] for m in json.loads((HERE / 'source-stage-map.json').read_text())['modules']]
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()

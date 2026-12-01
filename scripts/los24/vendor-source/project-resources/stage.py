#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage source files only. No compiler, signing, build-tree discovery or device IO."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def check():
    expected = json.loads((HERE / 'payload-sha256.json').read_text())
    actual = {p.relative_to(HERE / 'payload').as_posix(): digest(p)
              for p in sorted((HERE / 'payload').rglob('*')) if p.is_file()}
    if actual != expected:
        raise ValueError('source payload does not match published hashes')
    return actual

def stage(out):
    hashes = check()
    # Existing destination is never merged/overwritten. Coordinator owns removal.
    if out.exists():
        raise ValueError('fresh destination required')
    shutil.copytree(HERE / 'payload', out)
    return {'source_only': True, 'native_executed': False,
            'destination': str(out.resolve()), 'files': hashes}

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    if a.check and a.out is None:
        print(json.dumps({'source_only': True, 'files': check()}, indent=2))
    elif a.out is not None and not a.check:
        print(json.dumps(stage(a.out), indent=2))
    else:
        ap.error('use --check or --out FRESH_DIRECTORY')

if __name__ == '__main__':
    main()

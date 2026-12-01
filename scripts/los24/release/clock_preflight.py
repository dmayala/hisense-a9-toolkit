#!/usr/bin/env python3
"""Coordinator-only NFS/Ninja canary. Does not start an Android build."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import time

GIB = 1024**3
STRICT = ['-o', 'usesphonyoutputs=yes', '-w', 'dupbuild=err',
          '-w', 'missingdepfile=err', '-w', 'missingoutfile=err',
          '-w', 'oldoutput=err', '-w', 'outputdir=err']


def measure(directory):
    """Bracket fresh server-assigned mtimes with real client wall time."""
    samples = []
    for index in range(3):
        path = directory/('clock-'+str(index))
        before = time.time_ns()
        with path.open('xb') as stream:
            stream.write(b'new NFS file; no utime or clock interposition\n')
            stream.flush()
            os.fsync(stream.fileno())
            mtime = os.fstat(stream.fileno()).st_mtime_ns
        after = time.time_ns()
        samples.append({'lower_seconds': (mtime-after)/1e9,
                        'upper_seconds': (mtime-before)/1e9,
                        'round_trip_seconds': (after-before)/1e9})
    # Slow/inconsistent observations cannot establish a useful skew bound.
    if any(s['round_trip_seconds'] > 2 for s in samples):
        raise RuntimeError('NFS clock measurement took >2s; cannot bound skew: '+json.dumps(samples))
    if (max(s['lower_seconds'] for s in samples) -
            min(s['upper_seconds'] for s in samples)) > 1:
        raise RuntimeError('NFS clock measurements disagree by >1s: '+json.dumps(samples))
    if any(s['lower_seconds'] < -1 or s['upper_seconds'] > 30 for s in samples):
        raise RuntimeError('NFS skew outside supported [-1,+30] seconds; fix clocks first: '+json.dumps(samples))
    return samples


def canary(ninja, directory):
    graph = directory/'build.ninja'
    graph.write_text('rule copy\n  command = cat input > output\n'
                     'rule absent\n  command = /bin/true\n'
                     'build output: copy input\nbuild never-created: absent\n')
    source, output = directory/'input', directory/'output'
    source.write_bytes(b'first\n')
    records = []

    def run(target, failure=False):
        command = [str(ninja), *STRICT, '-f', 'build.ninja', target]
        result = sp.run(command, cwd=directory, text=True, stdout=sp.PIPE,
                        stderr=sp.STDOUT, timeout=30)
        records.append({'argv': command, 'returncode': result.returncode,
                        'output': result.stdout})
        if (result.returncode != 0) != failure:
            raise RuntimeError('Ninja canary unexpected result: '+result.stdout)
        return result.stdout

    run('output')
    if output.read_bytes() != b'first\n':
        raise RuntimeError('Ninja initial output mismatch')
    # Ensure an actual timestamp dependency change, not merely a size change.
    deadline = time.monotonic()+3
    while True:
        source.write_bytes(b'second\n')
        if source.stat().st_mtime_ns > output.stat().st_mtime_ns:
            break
        if time.monotonic() > deadline:
            raise RuntimeError('NFS input mtime did not advance within 3s')
        time.sleep(0.05)
    run('output')
    if output.read_bytes() != b'second\n':
        raise RuntimeError('Ninja failed to rebuild changed NFS input')
    if 'no work to do' not in run('output'):
        raise RuntimeError('Ninja failed no-op incremental check')
    missing = run('never-created', failure=True)
    if 'output file missing' not in missing or (directory/'never-created').exists():
        raise RuntimeError('Ninja failed strict missing-output check: '+missing)
    return records


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, default=Path('/share/build/los24'))
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--measure-only', action='store_true')
    a = ap.parse_args()
    if any(os.environ.get(name) for name in ('LD_PRELOAD', 'FAKETIME', 'FAKETIME_TIMESTAMP_FILE')):
        ap.error('clock preflight requires an uninterposed real clock')
    if a.out.exists():
        ap.error('preflight output exists; retain it and use a fresh path')
    a.out.mkdir(parents=True)
    report = {'passed': False, 'backend': 'ninja', 'wall_clock_modified': False}
    try:
        free = shutil.disk_usage(a.root).free
        report['share_free_bytes'] = free
        if free < 200*GIB:
            raise RuntimeError('need >=200 GiB free on build share for full build and exports')
        report['skew_samples'] = measure(a.out)
        if not a.measure_only:
            ninja = a.root/'prebuilts/build-tools/linux-x86/bin/ninja'
            report['ninja_sha256'] = hashlib.sha256(ninja.read_bytes()).hexdigest()
            report['canary'] = canary(ninja, a.out)
        report['passed'] = True
    except Exception as error:
        report['error'] = str(error)
        raise
    finally:
        (a.out/'preflight.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps(report, indent=2), flush=True)


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Five isolated Copybara dry exports plus the existing PII/blob gates. No pushes."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess as sp


def private_root():
    return Path(os.environ.get('A9_RELEASE_PRIVATE_ROOT') or Path.home()/'A9')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--pins', type=Path, default=Path(__file__).with_name('integration-inputs.json'))
    ap.add_argument('--private-root', type=Path, default=private_root(),
                    help='owner-local scanner inputs; defaults to A9_RELEASE_PRIVATE_ROOT or ~/A9')
    ap.add_argument('--out', type=Path, default=Path.home()/'A9-build/public-release/dry-rc1h3')
    args = ap.parse_args()
    os.umask(0o077)
    pins = json.loads(args.pins.read_text())
    for item in pins.values():
        actual = sp.check_output(['git', '-C', item['path'], 'rev-parse', 'HEAD'], text=True).strip()
        dirty = sp.check_output(['git', '-C', item['path'], 'status', '--porcelain'], text=True).strip()
        if actual != item['commit'] or dirty:
            ap.error('integration source changed; freeze before exporting')
    args.out.mkdir(parents=True, exist_ok=True)
    prior = args.out/'integration-inputs.json'
    if prior.exists() and json.loads(prior.read_text()) != pins:
        ap.error('keep previous export evidence and choose a new --out')
    prior.write_text(json.dumps(pins, indent=2)+'\n')
    env = dict(os.environ, A9_RELEASE_PRIVATE_ROOT=str(args.private_root.resolve()))
    kit = Path(pins['toolkit']['path'])
    result = {}
    for name in ('toolkit', 'kernel', 'device', 'twrp', 'patcher'):
        command = ['bash', str(kit/'scripts/release/export.sh'), name, '--out', str(args.out)]
        if name in ('toolkit', 'kernel', 'device'):
            selected = pins['device' if name == 'device' else 'toolkit']
            command += ['--source', selected['path'], '--ref', selected['commit']]
        print('COORDINATOR-RUN: '+shlex.join(command), flush=True)
        with (args.out/(name+'-command.log')).open('wb') as log:
            run = sp.run(command, stdout=log, stderr=sp.STDOUT, env=env)
        folder = args.out/name
        scan = folder/'scan.log'
        source = folder/'source-revision.txt'
        rows = [line for line in scan.read_text().splitlines() if line.startswith('GATE:')] if scan.exists() else []
        result[name] = {'returncode': run.returncode, 'gate': rows,
                        'source': source.read_text().strip() if source.exists() else None}
        (args.out/'results.json').write_text(json.dumps(result, indent=2)+'\n')
        print(name+': '+str(run.returncode)+' '+', '.join(rows), flush=True)
    if any(item['returncode'] or not any(row.startswith('GATE: PASS') for row in item['gate']) for item in result.values()):
        raise SystemExit(1)


if __name__ == '__main__':
    main()

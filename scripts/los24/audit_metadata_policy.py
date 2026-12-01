#!/usr/bin/env python3
"""Query the compiled exact img35/vendor policy; never load it into a kernel.

Requires SETools Python bindings (e.g. nix-shell -p setools). The operation
ledger refers to the rendered initializer, which shares metadata/persist code
with mount-only. Mount-only has no journal type or initializer postconditions.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path

import setools

HERE = Path(__file__).resolve().parent


def query(path, requirements):
    p = setools.SELinuxPolicy(str(path))
    rows = copy.deepcopy(requirements)
    cache = {}
    for row in rows:
        s, t, c = row['source'], row['target'], row['tclass']
        if s not in cache:
            rules = setools.TERuleQuery(p, ruletype=['allow'], source=s).results()
            cache[s] = [(r, {str(t) for t in r.target.expand()}) for r in rules]
        rs = [r for r, ts in cache[s] if t in ts and str(r.tclass) == c]
        # Conditional allow rules require an enabled condition. This tuple has
        # none in the matches; refuse to count one silently if that changes.
        rs = [r for r in rs if not r.conditional] if any(getattr(r, 'conditional', None) for r in rs) else rs
        got = set().union(*(set(r.perms) for r in rs))
        row.update(missing=sorted(set(row['perms'])-got), rules=[str(r) for r in rs])
    extras = []
    ioctl_rows = [('a9ml_rootsh', 'metadata_block_device', 'blk_file', [0x125d]),
                  ('a9ml_rootsh', 'block_device', 'blk_file', [0x125d, 0x125e]),
                  ('a9ml_rootsh', 'dm_device', 'chr_file', [0xfd0c])]
    if any(r['ref'].startswith('R46 QSEECom') for r in rows):
        ioctl_rows += [(s, 'ion_device', 'chr_file', [0x4900, 0x4908])
                       for s in ('hal_keymaster_default', 'tee', 'hal_gatekeeper_default')]
    for source, target, cls, values in ioctl_rows:
        if target == 'dm_device' and not any(r['target'] == 'a9_initialize_metadata_file' for r in rows):
            continue  # mount-only never executes dmctl table
        rules = list(setools.TERuleQuery(p, ruletype=['allowxperm'], source=source,
                                         target=target, tclass=[cls]).results())
        got = set().union(*(set(r.perms) for r in rules))
        extras.append(dict(operation='BLKROSET/BLKROGET, DM_TABLE_STATUS or ION allocation/query', source=source, target=target,
                           tclass=cls, required=[hex(v) for v in values],
                           missing=[hex(v) for v in values if v not in got], rules=[str(r) for r in rules]))
    transition = None
    if any(r['target'] == 'a9_initialize_metadata_file' for r in rows):
        rules = setools.TERuleQuery(p, ruletype=['type_transition'], source='a9ml_rootsh',
                                    target='metadata_file', tclass=['dir']).results()
        transition = [str(r) for r in rules if str(r.default) == 'a9_initialize_metadata_file'
                      and r.filename == 'a9-los24-initialize']
        if not transition:
            raise ValueError('initializer exclusive-claim named type transition absent')
    permissive = sorted(str(t) for t in p.types() if t.ispermissive)
    if set(permissive)-{'su', 'backuptool'}:
        raise ValueError('unexpected permissive domain: '+str(permissive))
    return dict(policy=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest(), rows=rows,
                xperms=extras, journal_transition=transition, permissive=permissive,
                missing_rows=sum(bool(r['missing']) for r in rows+extras))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--bundle', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--allow-missing', action='store_true', help='record baseline gaps without success exit')
    a = ap.parse_args()
    requirements = json.loads((HERE/'metadata-policy-operations.json').read_text())
    results = {}
    for profile, directory in [('initialize', 'initializer-policy-check'), ('mount-only', 'system-policy-check')]:
        rows = requirements
        if profile == 'mount-only':
            rows = [r for r in rows if r['target'] != 'a9_initialize_metadata_file'
                    and not r['ref'].startswith('initialize-marker.c:')
                    and 'sysfs_dm' != r['target']
                    and not (r['target'] in {'metadata_block_device', 'userdata_block_device'}
                             and r['perms'] == ['getattr'])  # initializer's stat/-b identity proof
                    and not (r['target'] == 'dm_device' and r['source'] == 'a9ml_rootsh')]
        results[profile] = query(a.bundle/directory/'policy', rows)
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out/'audit.json').write_text(json.dumps(results, indent=2)+'\n')
    lines = ['# Compiled policy operation ledger', '',
             'Initializer references are relative to bundle evidence/initialize; common metadata/persist operations also run in mount-only.', '',
             '| Required operation / source line | Source | Target:class | Required permissions | Missing |',
             '|---|---|---|---|---|']
    for r in results['initialize']['rows']:
        lines.append('| '+r['ref']+' | '+r['source']+' | '+r['target']+':'+r['tclass']+' | '+
                     ' '.join(r['perms'])+' | '+(' '.join(r['missing']) or 'none')+' |')
    (a.out/'operations.md').write_text('\n'.join(lines)+'\n')
    summary = {k:dict(sha256=v['sha256'], rows=len(v['rows']), missing_rows=v['missing_rows'],
                      permissive=v['permissive'], journal_transition=v['journal_transition']) for k,v in results.items()}
    print(json.dumps(summary, indent=2))
    if any(v['missing_rows'] for v in results.values()) and not a.allow_missing:
        raise SystemExit(1)


if __name__ == '__main__':
    main()

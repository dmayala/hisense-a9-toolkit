#!/usr/bin/env python3
"""Offline matchpathcon audit of exact SYSTEM/vendor context tables.

Also records the complete /dev regex inventories and their differences against
mainline A16. A context table describes possible names, not live node existence.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess as sp

import make_a_ram as common
import persistent_plan as plan

DAILY_SYSTEM = Path('/home/user/A9-build/roms/a9-los23.2-dozeoff-gapps-20260603-hwcguard-v8.img')
TABLES = ('system/etc/selinux/plat_file_contexts',
          'system/system_ext/etc/selinux/system_ext_file_contexts',
          'system/product/etc/selinux/product_file_contexts')


def tables(system, vendor):
    records = []
    for image, path in [(system, p) for p in TABLES] + [(vendor, 'etc/selinux/vendor_file_contexts')]:
        data = common.read(image, path)
        records.append(dict(path=path, sha256=hashlib.sha256(data).hexdigest(),
                            text=data.decode()))
    return records


def dev_rules(records):
    return sorted({' '.join(line.split()) for record in records for line in record['text'].splitlines()
                   if line.startswith('/dev')})


def lookup(tool, contexts, paths):
    # -N avoids validating Android contexts against the host's unrelated policy;
    # actual type/permission existence is checked against compiled Android policy.
    r = sp.run([str(tool), '-N', '-n', '-f', str(contexts), *paths],
               capture_output=True, text=True, check=True)
    labels = r.stdout.splitlines()
    if len(labels) != len(paths):
        raise ValueError('matchpathcon row count differs: '+r.stderr)
    return dict(zip(paths, labels))


def check(bundle, out, tool, daily_system=DAILY_SYSTEM, daily_vendor=common.SOURCE/'vendor.img'):
    _, manifest = plan.bundle(bundle, ready=False)
    system = Path(manifest['system']['path'])
    required = json.loads((Path(__file__).with_name('crypto-device-paths.json')).read_text())
    paths = [r['path'] for r in required]
    out.mkdir(parents=True, exist_ok=False)
    daily = tables(daily_system, daily_vendor)
    f = out/'daily_file_contexts'; f.write_text('\n'.join(r['text'] for r in daily))
    baseline = lookup(tool, f, paths)
    results = {}
    for profile, name in [('initialize', plan.INIT_NAME), ('mount-only', plan.A_IMAGES['vendor_a'])]:
        records = tables(system, bundle/name)
        contexts = out/(profile+'_file_contexts')
        contexts.write_text('\n'.join(r['text'] for r in records))
        labels = lookup(tool, contexts, paths)
        rows = [dict(r, daily=baseline[r['path']], actual=labels[r['path']],
                     passed=labels[r['path']] == 'u:object_r:'+r['type']+':s0') for r in required]
        perms = common.read(bundle/name, 'etc/ueventd.rc').decode()
        ion = [line.split() for line in perms.splitlines() if line.split() and line.split()[0] == '/dev/ion']
        qsee = [line.split() for line in perms.splitlines() if line.split() and line.split()[0] == '/dev/qseecom']
        if ion != [['/dev/ion', '0664', 'system', 'system']] or qsee != [['/dev/qseecom', '0660', 'system', 'drmrpc']]:
            raise ValueError('compatibility node DAC differs: '+profile)
        dev = dev_rules(records); old = dev_rules(daily)
        results[profile] = dict(rows=rows, missing=sum(not r['passed'] for r in rows),
            context_inputs=[{k:v for k,v in r.items() if k!='text'} for r in records],
            all_dev_rules=dev, mainline_only_rules=sorted(set(old)-set(dev)),
            los24_only_rules=sorted(set(dev)-set(old)), ion_permissions=ion, qsee_permissions=qsee)
    result = dict(matchpathcon=str(tool), tool_sha256=common.sha(tool),
        daily_system=dict(path=str(daily_system), sha256=common.sha(daily_system)),
        daily_vendor=dict(path=str(daily_vendor), sha256=common.sha(daily_vendor)),
        daily_context_inputs=[{k:v for k,v in r.items() if k!='text'} for r in daily],
        all_mainline_dev_rules=dev_rules(daily), profiles=results,
        limitations='Static source/literal/template inventory; optional or legacy fallback names do not prove opens or node existence. Dynamic runtime paths cannot be exhaustively proved offline.')
    (out/'labels.json').write_text(json.dumps(result, indent=2)+'\n')
    lines=['| Path | Purpose | Mainline A16 | LOS24 |', '|---|---|---|---|']
    for r in results['initialize']['rows']:
        lines.append('| '+r['path']+' | '+r['ref']+' | '+r['daily']+' | '+r['actual']+' |')
    (out/'labels.md').write_text('\n'.join(lines)+'\n')
    if any(r['missing'] for r in results.values()):
        raise ValueError('crypto /dev label mismatch; see '+str(out/'labels.json'))
    print(json.dumps({p:dict(paths=len(v['rows']),missing=v['missing']) for p,v in results.items()}))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--matchpathcon',type=Path,required=True)
    a=p.parse_args();check(a.bundle,a.out,a.matchpathcon)


if __name__ == '__main__':main()

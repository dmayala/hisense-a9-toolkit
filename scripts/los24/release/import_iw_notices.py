#!/usr/bin/env python3
"""Bind the collected pinned IW sources/notices into an unfrozen H2 checkout.

This changes recipe metadata, so commit and restage after collection/import,
before assembly. It does not rewrite or accept old assembled-image validation.
"""
import argparse
import json
from pathlib import Path

import artifacts as a
import collect_iw_notices as iw


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('bundle', type=Path)
    args = p.parse_args()
    bundle = args.bundle.resolve()
    receipt = json.loads((bundle/'iw-source-notices.json').read_text())
    if receipt['status'] != 'COLLECTED' or receipt['binary_sha256'] != iw.IW_SHA:
        p.error('not the pinned retained IW source bundle')
    rows = receipt['components']
    if {r['component'] for r in rows} != set(iw.DRVS):
        p.error('static IW dependency/source inventory incomplete')
    here = Path(__file__).resolve().parent/'notices'
    catalog = json.loads((here/'catalog.json').read_text())
    proof = json.loads((here/'coverage.json').read_text())
    existing = {r['name']:r for r in catalog['texts']}
    selected, archives = [], []
    required = {'iw': {'COPYING'}, 'libnl': {'COPYING', 'LICENSE'},
                'musl': {'COPYRIGHT'}, 'gcc-runtime': {'COPYING3', 'COPYING.RUNTIME'}}
    for row in rows:
        component = row['component']
        if (row['derivation'], row['derivation_sha256']) != iw.DRVS[component]:
            p.error('changed source derivation: '+component)
        source = bundle/'sources'/row['source_archive']
        if not source.is_relative_to(bundle) or a.sha(source) != row['source_archive_sha256']:
            p.error('changed corresponding source archive')
        archives.append({'path':str(source), 'sha256':a.sha(source), 'component':component})
        for name,digest in row['patches'].items():
            path = bundle/'sources'/name
            if not path.is_relative_to(bundle) or a.sha(path) != digest:
                p.error('changed source patch')
            archives.append({'path':str(path), 'sha256':digest, 'component':component})
        if not required[component].issubset({Path(n).name for n in row['texts']}):
            p.error('missing full license/copyright/runtime exception text: '+component)
        for relative,digest in row['texts'].items():
            path = bundle/'texts'/relative
            if not path.is_relative_to(bundle) or a.sha(path) != digest:
                p.error('changed licence text')
            name = 'iw-static/'+relative
            existing[name] = {'name':name,'path':str(path),'sha256':digest,
                'source':{'component':component,'derivation_sha256':row['derivation_sha256'],
                          'source_archive_sha256':row['source_archive_sha256']}}
            selected.append(name)
    proof['vendor']['/vendor/etc/a9-wifi/session/tools/iw'] = {
        'sha256':iw.IW_SHA, 'component':'iw6.17 + static libnl3.11/musl1.2.5/GCC14.3 runtime',
        'source':receipt, 'copyright_evidence':{'full_source_and_attribution_bundle_sha256':a.sha(bundle/'iw-source-notices.json')},
        'texts':selected}
    catalog['texts'] = list(existing.values())
    catalog['unresolved_components'] = [r for r in catalog['unresolved_components'] if not r['component'].startswith('iw6.17')]
    (here/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n')
    (here/'coverage.json').write_text(json.dumps(proof,indent=2)+'\n')
    (here/'public-source-bundles.json').write_text(json.dumps({'schema':1,'files':archives},indent=2)+'\n')
    print('Pinned IW licence/source mapping imported. Commit and restage H2 before native assembly.')


if __name__ == '__main__':main()

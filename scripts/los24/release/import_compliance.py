#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Import final native compliance output; preview metadata never grants PASS."""
import argparse
import json
from pathlib import Path

import artifacts as a
import distribution_policy as policy


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('bundle',type=Path);args=p.parse_args()
    receipt=args.bundle/'compliance.json';value=json.loads(receipt.read_text())
    if value['status']!='PASS' or value['mode']!='final' or value['policy_sha256']!=a.sha(policy.POLICY):
        p.error('require native final compliance PASS for this exact policy')
    for name,key in [('LOS24-NOTICE.txt','native_notice_sha256'),('LOS24-SOURCE-SHARING.txt','native_share_sha256')]:
        if not value.get(key) or a.sha(args.bundle/name)!=value[key]:p.error('native compliance output changed')
    if value['pending_materialization'] or value['errors']:p.error('unresolved producing modules')
    here=Path(__file__).resolve().parent/'notices'
    catalog=json.loads((here/'catalog.json').read_text())
    catalog['texts']=[r for r in catalog['texts'] if r['name']!='los24-compliance/NOTICE.txt']
    catalog['texts'].append({'name':'los24-compliance/NOTICE.txt','path':str((args.bundle/'LOS24-NOTICE.txt').resolve()),
        'sha256':value['native_notice_sha256'],'source':{'project':'LOS24','compliance_receipt_sha256':a.sha(receipt),
        'module_metadata':'build-produced meta_lic graph, resolved by native textnotice and listshare'}})
    (here/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n')
    (here/'los24-compliance.json').write_text(json.dumps(value,indent=2)+'\n')
    print('Final LOS24 compliance imported. Commit and stage a fresh recipe before rerender/check; keep running recipes frozen.')


if __name__=='__main__':main()

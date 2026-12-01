#!/usr/bin/env python3
"""Freeze a fresh coordinator continuation bundle from clean integration heads."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess as sp


def git(root, *args):
    return sp.check_output(['git','-C',str(root),*args],text=True).strip()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--device',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    source=Path(__file__).resolve().parent;kit=source.parents[2]
    pins={}
    for name,root in [('toolkit',kit),('device',args.device.resolve())]:
        if git(root,'status','--porcelain'):
            p.error('freeze a clean source before staging: '+name)
        pins[name]={'path':str(root),'commit':git(root,'rev-parse','HEAD')}
    if args.out.exists():p.error('preserve previous bundle; choose a fresh --out')
    args.out.mkdir(parents=True)
    omit={'coordinator_user_build.py','clock_preflight.py'}
    for path in source.glob('*.py'):
        if not path.name.startswith('test_') and path.name not in omit:
            shutil.copyfile(path,args.out/path.name)
    shutil.copyfile(source/'r5-release-inputs.json',args.out/'r5-release-inputs.json')
    shutil.copytree(source/'notices',args.out/'notices')
    shutil.copyfile(kit/'docs/los24-rc1h3-policy-notices.md',args.out/'HANDOFF.md')
    shutil.copyfile(kit/'runs/los24/rc1-r5-release-inputs.md',args.out/'R5-HANDOFF.md')
    aliases={'coordinator-release.py':'coordinator_release.py','coordinator-exports.py':'coordinator_exports.py',
             'coordinator-assemble.py':'assemble.py','coordinator-check.py':'final_check.py',
             'coordinator-package.py':'package.py','audit-debug-notices.py':'audit_debug_notices.py'}
    for alias,name in aliases.items():shutil.copyfile(args.out/name,args.out/alias)
    (args.out/'integration-inputs.json').write_text(json.dumps(pins,indent=2)+'\n')
    hashes={}
    for path in sorted(args.out.rglob('*')):
        if path.is_file():hashes[str(path.relative_to(args.out))]=hashlib.sha256(path.read_bytes()).hexdigest()
    (args.out/'SCRIPT-SHA256SUMS').write_text(''.join(h+'  '+n+'\n' for n,h in hashes.items()))
    print(json.dumps({'bundle':str(args.out),'source':pins,'files':len(hashes)},indent=2))


if __name__=='__main__':main()

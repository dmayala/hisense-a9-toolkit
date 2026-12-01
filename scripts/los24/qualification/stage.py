#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Freeze RC1-K instructions/tools plus fresh release pins; no device access."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess as sp


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--device',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    args=p.parse_args();here=Path(__file__).resolve().parent;kit=here.parents[2]
    if args.out.exists():p.error('fresh bundle output required')
    args.out.mkdir(parents=True)
    sp.run(['python3','-B',str(kit/'scripts/los24/release/stage_recipe.py'),
            '--device',str(args.device),'--out',str(args.out/'release')],check=True)
    dest=args.out/'qualification';dest.mkdir()
    for path in here.iterdir():
        if path.is_file() and not path.name.startswith('test_'):shutil.copyfile(path,dest/path.name)
    pins=json.loads((args.out/'release/integration-inputs.json').read_text())
    (dest/'source.json').write_text(json.dumps(pins,indent=2)+'\n')
    shutil.copyfile(kit/'docs/los24-rc1k-hardware-qualification.md',args.out/'HANDOFF.md')
    firmware=kit/'docs/los24-rc1k-public-linux-firmware.md'
    if firmware.is_file():shutil.copyfile(firmware,args.out/'PUBLIC-FIRMWARE.md')
    update=kit/'docs/release/update-los24.md'
    if update.is_file():
        shutil.copyfile(update,args.out/'UPDATE.md')
        shutil.copyfile(update,args.out/'update-los24.md')
        shutil.copyfile(kit/'docs/release/install-los24.md',args.out/'install-los24.md')
    hashes={str(p.relative_to(args.out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in args.out.rglob('*') if p.is_file()}
    (args.out/'SHA256SUMS').write_text(''.join(h+'  '+n+'\n' for n,h in sorted(hashes.items())))
    print(json.dumps({'bundle':str(args.out),'source':pins,'files':len(hashes)},indent=2))


if __name__=='__main__':main()

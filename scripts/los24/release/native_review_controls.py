#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: real allocated-tail-slack regression through fresh builder.

All bytes are synthetic and all native work is confined to a fresh --out.
Never uses a phone, mounts a filesystem or reads private images.
"""
import argparse
from pathlib import Path
import re
import shutil
import subprocess as sp

import artifacts as a
import public_filesystem

MARKER=b'REVIEW_SYNTHETIC_STOCK_PAYLOAD_v1_987654321'


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    if args.out.exists():p.error('fresh output required')
    args.out.mkdir(parents=True);out=args.out.resolve();tree=out/'logical';tree.mkdir()
    (tree/'public-file').write_bytes(b'PUBLIC\n')
    source=out/'private-slack.img'
    with source.open('xb') as stream:stream.truncate(16*1024*1024)
    a.run(['mke2fs','-q','-t','ext4','-F','-d',tree,source],out/'source-mke2fs.log')
    block=int(sp.check_output(['debugfs','-R','blocks /public-file',str(source)],stderr=sp.DEVNULL).split()[0])
    details=sp.check_output(['dumpe2fs','-h',str(source)],text=True,stderr=sp.DEVNULL)
    size=int(re.search(r'^Block size:\s+(\d+)',details,re.M)[1])
    with source.open('r+b') as stream:stream.seek(block*size+128);stream.write(MARKER)
    a.run(['e2fsck','-fn',source],out/'source-fsck.log')
    assert MARKER in source.read_bytes(), 'slack positive control inactive'
    tools=out/'tools';tools.mkdir();(tools/'debugfs_static').symlink_to(shutil.which('debugfs'))
    work=out/'fresh-work';work.mkdir();target=out/'public.img'
    public_filesystem.build(source,tree,target,{},set(),work,tools)
    assert MARKER not in target.read_bytes(), 'private slack survived fresh construction'
    assert MARKER in source.read_bytes(), 'source was modified'
    a.save(out/'result.json',{'status':'PASS','source_slack_positive_control':True,
        'fresh_image_marker_absent':True,'private_source_unchanged':True,'scope':'synthetic real ext4; no actual release qualification'})
    print('PASS: synthetic allocated-file-tail marker absent from freshly constructed public filesystem')


if __name__=='__main__':main()

# SPDX-License-Identifier: Apache-2.0
"""Finite files from the owner's original stock FAT/ext4 images; never a cache."""
from pathlib import Path
import subprocess
import assemble
import inventory


def verify(descriptor):
    path=Path(descriptor['path'])
    if inventory.sha(path)!=descriptor['sha256']:raise ValueError('owner package input manifest changed')
    plan=assemble.load(path)
    if plan.get('schema')!=1 or not plan.get('images'):raise ValueError('explicit owner image/member plan required')
    for key,image in plan['images'].items():
        inventory.safe(key)
        if image['type'] not in ('fat','ext4') or not image.get('members'):raise ValueError('finite stock firmware/system image selection required')
        path=Path(image['path'])
        if not path.is_file() or inventory.sha(path)!=image['sha256']:raise ValueError('original owner package image missing or changed: '+key)
        for member in image['members']:
            inventory.safe(member)
            allowed=(member.startswith('image/') if image['type']=='fat' else member.startswith(('system/lib64/','system/apex/','lib64/')) and member.endswith('.so'))
            if not allowed:raise ValueError('member outside finite owner firmware/library input scope')
    return plan


def extract(descriptor,tools,directory):
    plan=verify(descriptor);directory.mkdir();roots=[];proofs={}
    for key,image in plan['images'].items():
        root=directory/key;root.mkdir();roots.append(root)
        with (root/'extraction.private.log').open('wb') as log:
            for member,expected in image['members'].items():
                destination=assemble.contained(root,member);destination.parent.mkdir(parents=True,exist_ok=True)
                if image['type']=='fat':
                    subprocess.run([str(tools['mcopy']),'-o','-i',image['path'],'::'+member,str(destination)],stdout=log,stderr=subprocess.STDOUT,check=True)
                else:
                    with destination.open('xb') as stream:
                        subprocess.run([str(tools['debugfs']),'-R','cat /'+member,image['path']],stdout=stream,stderr=log,check=True)
                if inventory.sha(destination)!=expected:raise ValueError('stock source member differs from recorded owner reconstruction: '+member)
        if inventory.sha(Path(image['path']))!=image['sha256']:raise ValueError('owner stock image changed during extraction')
        proofs[key]={'image_sha256':image['sha256'],'members':image['members']}
    return roots,{'manifest_sha256':descriptor['sha256'],'images':proofs}

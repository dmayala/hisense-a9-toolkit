#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: frozen reference diff -> producer plan -> NEW vendor FS.

No device operation, mount, network access, private-image payload import or
push. Fresh native/owner bundles must already have their producing receipts.
Missing bundles stop at the diff, before any filesystem is created.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
sys.dont_write_bytecode=True
import assemble
import inventory

HERE=Path(__file__).resolve().parent


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs',type=Path)
    parser.add_argument('--out',type=Path)
    parser.add_argument('--identity',action='store_true',help='print the complete source component digest without running native tools')
    args=parser.parse_args();os.umask(0o077)
    if args.identity:
        print(assemble.source_identity());return 0
    if not args.inputs or not args.out:parser.error('--inputs and --out are required')
    inputs=assemble.load(args.inputs)
    if inputs['source_component_sha256']!=assemble.source_identity():
        parser.error('exact frozen source component required')
    out=assemble.fresh(args.out,host=True)
    inventory.save(out/'input-pins.private.json',inputs)
    native=inputs['tools']
    for name,row in native.items():
        if inventory.sha(Path(row['path']))!=row['sha256']:raise ValueError('host tool identity differs: '+name)
    reference_path=Path(inputs['reference_inventory'])
    if inventory.sha(reference_path)!=inputs['reference_inventory_sha256']:
        raise ValueError('comparison inventory changed')
    reference=assemble.load(reference_path)
    if reference['image_sha256']!=inventory.REFERENCE_SHA256:
        raise ValueError('selected r7 reference inventory required')
    catalog=assemble.load(HERE/'producer-catalog.json')
    subprocess.run([sys.executable,'-B',str(HERE/'repo_bundle.py'),'--out',str(out/'repo')],check=True)
    bindings=assemble.load(out/'repo/repo-binding.json')
    if set(bindings)&set(inputs.get('bundles',{})):raise ValueError('duplicate producer name')
    bindings.update(inputs.get('bundles',{}))
    reference_tree=reference_path.parent/'comparison-only-tree'
    for selected in bindings.values():
        root=Path(selected['root']).resolve()
        if root.is_relative_to(reference_path.parent.resolve()) or reference_tree.resolve().is_relative_to(root):
            raise ValueError('comparison extraction can never be a producer')
    draft=assemble.fresh(out/'draft')
    assemble.plan(reference,catalog,bindings,draft,{})
    diff=assemble.load(draft/'diff.json')
    exceptions=assemble.known_differences(diff,catalog)
    for name,row in inputs.get('differences',{}).items():
        if name in exceptions and exceptions[name]!=row:raise ValueError('manual exception conflicts with source-bound exception')
        exceptions[name]=row
    final=assemble.fresh(out/'plan')
    manifest=assemble.plan(reference,catalog,bindings,final,exceptions)
    if manifest['status']!='PASS':
        print('STOP at complete diff: '+str(len(manifest['unexplained_paths']))+' unexplained paths; '+str(len(manifest['missing_producers']))+' missing/ambiguous producer outputs. See plan/diff.json.')
        return 1
    build=assemble.fresh(out/'build')
    assemble.build(manifest,build,*[Path(native[n]['path']) for n in ('debugfs','mke2fs','e2fsck')])
    command=[sys.executable,'-B',str(HERE/'validate.py'),'--manifest',str(final/'manifest.json'),
        '--assembly',str(build),'--out',str(out/'validation')]
    validation=inputs['validation']
    for name in ('system-root','file-contexts','toolkit','kernel-release','kernel-config'):
        command.extend(['--'+name,validation[name]])
    for name in ('libselinux','host-init-verifier','checkvintf','readelf'):
        command.extend(['--'+name,native[name]['path']])
    for name in ('partition','property'):
        for value in validation.get(name,[]):command.extend(['--'+name,value])
    subprocess.run(command,check=True)
    if inputs['source_component_sha256']!=assemble.source_identity():raise ValueError('source component changed during native assembly')
    report={'status':'PASS','vendor_sha256':inventory.sha(build/'vendor.img'),
        'producer_manifest_sha256':inventory.sha(final/'manifest.json'),
        'documented_differences':len(manifest['comparison']['documented']),
        'unexplained_rows':0,'construction':'new source-populated ext4; no old image/tree payload imports',
        'offline_validation':'PASS','hardware_tested':False,'full_RC1_tuple_proved':False,
        'source_component_sha256':inputs['source_component_sha256']}
    inventory.save(out/'result.json',report)
    print('Fresh vendor source assembly and offline checks PASS; coordinator tuple/device qualification remains separate.')
    return 0


if __name__=='__main__':sys.exit(main())

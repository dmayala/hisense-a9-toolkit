#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bind completed r5 artifacts to a separately accepted RC1-G r8 kernel tuple.

Pure host receipt/hash checks. Pending kernels refuse every release phase.
Binding records offline source/reproducibility acceptance, never hardware proof.
"""
import argparse
import json
from pathlib import Path
import re

import artifacts as a
import plain_boot

COUPLED = {'frameworks/base': 'd26fc8d4b80e7fbfa2a854687796928e7795d280',
           'frameworks/native': 'e0e0ee190cd5e22f3005abdb2935c8cf5192044d'}


def record(row):
    path = Path(row['path'])
    if not re.fullmatch('[0-9a-f]{64}', row['sha256']) or a.sha(path) != row['sha256']:
        raise ValueError('pinned receipt differs: '+path.name)
    return json.loads(path.read_text())


def build_inputs(plan):
    import xml.etree.ElementTree as ET
    build = record(plan['system_build'])
    source = plan['source_manifest']
    if a.sha(source['path']) != source['sha256'] or build['inputs']['source_manifest_sha256'] != source['sha256']:
        raise ValueError('r5 source manifest differs')
    pins = {p.get('path', p.get('name')):p.get('revision')
            for p in ET.parse(source['path']).getroot().findall('project')}
    if len(pins) != 1240 or any(pins.get(k) != v for k,v in COUPLED.items()):
        raise ValueError('r5 coupled source pins differ')
    platforms = record(plan['platform_sources'])
    if {r['path']:r['revision'] for r in platforms} != COUPLED or not all(r.get('restored') is True for r in platforms):
        raise ValueError('r5 platform selection/restoration differs')
    expected = {'toolkit':'db564561a3788229081f12c583f747795e413e75',
                'device':'4f65b45006475917ad31ed45c45b934001a45e7f',
                'variant':'user', 'gapps':False, 'signing_identity_changed':False,
                'out_dir':'out-rc1-user', 'executor':'ninja-strict-nfs-canary-v1',
                'prebuild_target':'A9Parts'}
    if any(build['inputs'].get(k) != v for k,v in expected.items()):
        raise ValueError('not the selected r5 vanilla user build')
    if set(plan['artifacts']) != {'system','target_files','otatools','sepolicy_analyze'}:
        raise ValueError('required r5 artifact inventory differs')
    for name, row in plan['artifacts'].items():
        actual = build['artifacts'][name]
        path = Path(row['path'])
        if any(actual.get(k) != row[k] for k in ('path','sha256','bytes')) or path.stat().st_size != row['bytes'] or a.sha(path) != row['sha256']:
            raise ValueError('r5 artifact differs: '+name)
    if build['system'] != plan['artifacts']['system']['path'] or build['system_sha256'] != plan['artifacts']['system']['sha256']:
        raise ValueError('r5 SYSTEM receipt is inconsistent')
    return build


def check_build(result):
    required = ('reproducible','tuple_compatible','release_policy_pass','gnu_build_id_equal',
                'functional_parity_pass','video_power_policy_pass')
    if any(result.get(k) is not True for k in required) or result.get('module_count') != 103 or result.get('differences') != {}:
        raise ValueError('RC1-G r8 two-pass release gates incomplete')
    runs = result.get('runs', [])
    if len(runs) != 2 or not runs[0].get('artifacts') or runs[0]['artifacts'] != runs[1].get('artifacts'):
        raise ValueError('RC1-G r8 exact two-run inventory required')
    for run in runs:
        if any(run.get(k) is not True for k in ('tuple_compatible','release_policy_pass','functional_parity_pass','video_power_policy_pass')):
            raise ValueError('RC1-G per-run gates incomplete')
        if not run.get('gnu_build_id') or not run.get('Image_build_id_notes'):
            raise ValueError('RC1-G build identity missing')
        for relative,digest in run['artifacts'].items():
            if Path(relative).is_absolute() or '..' in Path(relative).parts or a.sha(Path(run['attempt'])/'package'/relative) != digest:
                raise ValueError('RC1-G artifact differs: '+relative)
    if any(runs[0][k] != runs[1][k] for k in ('gnu_build_id','Image_build_id_notes')):
        raise ValueError('RC1-G build identities differ')
    inventory = runs[0]['artifacts']
    required_files = {'Image','Image.gz','a9-rc1g.dtb','recovery_dtbo.img','kernel.config','Module.symvers'}
    modules = {Path(n).name:h for n,h in inventory.items() if n.startswith('modules/') and n.endswith('.ko')}
    if not required_files.issubset(inventory) or len(modules) != 103:
        raise ValueError('RC1-G kernel/DT/103-module inventory incomplete')
    return inventory, modules


def kernel_inputs(plan):
    slot = plan['kernel']
    if slot.get('status') != 'READY' or slot.get('release') != 'RC1-G-r8':
        raise ValueError('BLOCKED: RC1-G r8 kernel slot pending; no r7 fallback')
    result = record(slot['build_result'])
    inventory, modules = check_build(result)
    swap = record(slot['swap_result'])
    if (swap.get('module_count') != 103 or swap.get('free_blocks_zeroed') is not True or
        swap.get('compiled_trial_deadline_default_seconds') != 0 or
        swap.get('kernel_Image_gz_sha256') != inventory['Image.gz'] or
        swap.get('recovery_dtbo_sha256') != inventory['recovery_dtbo.img']):
        raise ValueError('RC1-G swap is not paired with the selected build')
    for role in ('boot','vendor'):
        item = slot[role]
        if a.sha(item['path']) != item['sha256'] or item['sha256'] != swap[role+'_sha256']:
            raise ValueError('RC1-G swapped image differs: '+role)
    _, blobs = plain_boot.unpack(Path(slot['boot']['path']).read_bytes())
    validate_boot(blobs, inventory)
    return slot, inventory, modules


def validate_boot(blobs, inventory):
    for index,name in ((0,'Image.gz'),(3,'recovery_dtbo.img'),(4,'a9-rc1g.dtb')):
        if plain_boot.digest(blobs[index]) != inventory[name]:
            raise ValueError('RC1-G boot component differs: '+name)
    if inventory['recovery_dtbo.img'] != a.DTBO:
        raise ValueError('RC1-G minimal recovery DTBO differs')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--inputs',type=Path,required=True)
    ap.add_argument('--bind-build-result',type=Path)
    ap.add_argument('--bind-swap-result',type=Path)
    ap.add_argument('--out',type=Path)
    args=ap.parse_args()
    plan=json.loads(args.inputs.read_text())
    if args.bind_build_result or args.bind_swap_result:
        if not all((args.bind_build_result,args.bind_swap_result,args.out)) or args.out.exists():
            ap.error('binding needs both completed r8 receipts and a fresh --out')
        if plan['kernel'] != {'release':'RC1-G-r8','status':'PENDING'}:
            ap.error('bind only the declared pending RC1-G r8 slot; preserve old selections')
        swap=json.loads(args.bind_swap_result.read_text())
        plan['kernel']={'release':'RC1-G-r8','status':'READY',
            'acceptance_scope':'coordinator-selected offline two-pass build/swap; hardware untested',
            'build_result':{'path':str(args.bind_build_result.resolve()),'sha256':a.sha(args.bind_build_result)},
            'swap_result':{'path':str(args.bind_swap_result.resolve()),'sha256':a.sha(args.bind_swap_result)},
            **{n:{'path':str(args.bind_swap_result.resolve().parent/(n+'-rc1g.img')),'sha256':swap[n+'_sha256']} for n in ('boot','vendor')}}
        build_inputs(plan);kernel_inputs(plan)
        a.save(args.out,plan)
        print('Pinned r5 + RC1-G r8 offline selection written; final tuple gates and hardware qualification still required.')
    else:
        build_inputs(plan)
        kernel_inputs(plan)
        print('Input byte/provenance gates PASS; no final tuple/hardware claim.')


if __name__=='__main__':
    try:main()
    except ValueError as error:raise SystemExit(str(error))

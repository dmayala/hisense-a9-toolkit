#!/usr/bin/env python3
"""Host-only r5 user release continuation; RC1-G r8 must fill the pending kernel slot.

Run one phase at a time; all runs the four phases in order. Native image,
compiler and OTA operations belong to the coordinator. No phone or push code.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess as sp
import sys
import zipfile

import artifacts as a
import release_inputs

HERE = Path(__file__).resolve().parent
R4_TOOLKIT = 'db564561a3788229081f12c583f747795e413e75'
R4_DEVICE = '4f65b45006475917ad31ed45c45b934001a45e7f'
R7_SOURCE = 'fb2cb8c78ef9573234b187ba2bea0e22181270fa'
R7_IMAGES = {
    'boot': '56c0bd8466dbc2ab93d70347c4e1d7b7120216b327a1aa26df990e4c9cc9783f',
    'vendor': 'f1ed101dabb9438e1303c20d32893e1c3efc741cd426010b55d5d18dbb3f8be1',
}


def git(root, *args):
    return sp.check_output(['git', '-C', str(root), *args], text=True).strip()


def inputs(build_record, runtime_record):
    build = json.loads(build_record.read_text())
    expected = {'toolkit': R4_TOOLKIT, 'device': R4_DEVICE, 'variant': 'user',
                'gapps': False, 'signing_identity_changed': False, 'out_dir': 'out-rc1-user',
                'executor': 'ninja-strict-nfs-canary-v1'}
    if any(build['inputs'].get(k) != v for k, v in expected.items()):
        raise ValueError('SYSTEM is not the selected r4 vanilla/user build')
    artifacts = build['artifacts']
    for name in ('system', 'target_files', 'otatools', 'sepolicy_analyze'):
        item = artifacts[name]
        if a.sha(item['path']) != item['sha256']:
            raise ValueError('r4 copied artifact differs: '+name)
    if build['system'] != artifacts['system']['path'] or build['system_sha256'] != artifacts['system']['sha256']:
        raise ValueError('r4 SYSTEM record is inconsistent')
    runtime = json.loads(runtime_record.read_text())
    if runtime['source_commit'] != R7_SOURCE:
        raise ValueError('RC1-A result is not accepted r7')
    selected = {}
    for role, digest in R7_IMAGES.items():
        paths = [runtime_record.parent/name for name, value in runtime['outputs'].items()
                 if value == digest and name.endswith('/'+role+'-rc1a.img')]
        if len(paths) != 1 or a.sha(paths[0]) != digest:
            raise ValueError('accepted r7 input differs: '+role)
        selected[role] = paths[0]
    return build, selected


def tools(artifact, out):
    destination = out/'otatools'
    marker = destination/'rc1-source-zip.sha256'
    if destination.exists():
        if not marker.exists() or marker.read_text().strip() != artifact['sha256']:
            raise ValueError('preserve incomplete/different OTA tools; use a fresh --out')
        return destination/'bin'
    partial = out/'otatools.partial'
    partial.mkdir()  # Preserve incomplete extractions for diagnosis.
    with zipfile.ZipFile(artifact['path']) as archive:
        if any(Path(n).is_absolute() or '..' in Path(n).parts for n in archive.namelist()):
            raise ValueError('unsafe tools ZIP member')
    sp.run(['unzip', '-q', artifact['path'], '-d', str(partial)], check=True)
    for name in ('secilc', 'ota_from_target_files', 'avbtool', 'check_target_files_vintf',
                 'deapexer', 'debugfs_static', 'fsck.erofs'):
        if not (partial/'bin'/name).is_file():
            raise ValueError('required OTA tool absent: '+name)
    (partial/marker.name).write_text(artifact['sha256']+'\n')
    partial.rename(destination)
    return destination/'bin'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('phase', choices=['assemble', 'prepare', 'check', 'public', 'ota', 'all'])
    ap.add_argument('--release-inputs', type=Path, default=HERE/'r5-release-inputs.json')
    ap.add_argument('--pins', type=Path, default=HERE/'integration-inputs.json')
    ap.add_argument('--out', type=Path, default=Path('/share/build/los24-rc1/toshiro/r5-release'))
    ap.add_argument('--available-super-bytes', type=int)
    args = ap.parse_args()
    os.umask(0o077)
    pins = json.loads(args.pins.read_text())
    for role in ('toolkit', 'device'):
        selected = pins[role]
        if git(selected['path'], 'rev-parse', 'HEAD') != selected['commit'] or git(selected['path'], 'status', '--porcelain'):
            ap.error('freeze changed: '+role)
    # The isolated bundle is checked without rewriting files used by r4.
    for line in (HERE/'SCRIPT-SHA256SUMS').read_text().splitlines():
        digest, name = line.split(None, 1)
        if a.sha(HERE/name.strip()) != digest:
            ap.error('staged recipe changed: '+name)
    plan = json.loads(args.release_inputs.read_text())
    # Fail before output creation or native tool extraction if G r8 is pending.
    try:
        runtime, _, _ = release_inputs.kernel_inputs(plan)
        build = release_inputs.build_inputs(plan)
    except ValueError as error:
        ap.error(str(error))
    if args.phase in ('check', 'all') and (args.available_super_bytes is None or args.available_super_bytes <= 0):
        ap.error('check requires coordinator-owned remaining-super evidence in --available-super-bytes')
    args.out = args.out.resolve()
    if not args.out.is_relative_to('/share/build'):
        ap.error('--out must be container-visible below /share/build')
    selection_sha = a.sha(args.release_inputs)
    prior = args.out/'consumed-inputs.json'
    if prior.exists() and json.loads(prior.read_text()).get('release_inputs_sha256') != selection_sha:
        ap.error('output belongs to a different selection; preserve it and use a fresh --out')
    if args.phase != 'assemble' and args.phase != 'all':
        assembly = json.loads((args.out/'tuple/assembly.json').read_text())
        if (assembly.get('release_inputs_sha256') != selection_sha or
            assembly['images']['system'] != build['system_sha256']):
            ap.error('phase requires the selected r5 + RC1-G r8 assembly')
    args.out.mkdir(parents=True, exist_ok=True)
    otatools = tools(build['artifacts']['otatools'], args.out)
    os.environ['PATH'] = str(otatools)+os.pathsep+os.environ['PATH']
    a.save(args.out/'consumed-inputs.json', {'release_inputs_sha256': a.sha(args.release_inputs),
        'system_build_sha256': plan['system_build']['sha256'],
        'kernel_build_result_sha256': runtime['build_result']['sha256'],
        'kernel_swap_result_sha256': runtime['swap_result']['sha256'], 'integration': pins,
        'r5_system_preserved': True, 'hardware_tested': False})
    images = args.out/'tuple'
    package = args.out/'package'
    validation = args.out/'validation'
    phases = ('assemble', 'prepare', 'check', 'public') if args.phase == 'all' else (args.phase,)
    for phase in phases:
        if phase == 'assemble':
            command = ['assemble.py', '--out', images, '--secilc', otatools/'secilc']
            for role in ('boot', 'vendor', 'system'):
                path = Path(build['system']) if role == 'system' else runtime[role]['path']
                digest = build['system_sha256'] if role == 'system' else runtime[role]['sha256']
                command += ['--'+role, path, '--'+role+'-sha256', digest]
        elif phase == 'prepare':
            command = ['package.py', 'prepare', '--images', images, '--native-target-files',
                       build['artifacts']['target_files']['path'], '--out', package, '--otatools', otatools]
        elif phase == 'check':
            scanner = shlex.join(['python3', str(a.KIT/'scripts/los24/runtime-identity/scan_images.py'),
                '--denylist', '/home/user/A9/local/release/denylist.txt', '--device-json',
                '/home/user/A9/local/device.json', '--output', '{out}', '{boot}', '{vendor}', '{system}'])
            command = ['final_check.py', '--images', images, '--target-files', package/'rc1-target_files.zip',
                       '--out', validation, '--otatools', otatools, '--sepolicy-analyze',
                       build['artifacts']['sepolicy_analyze']['path'], '--available-super-bytes',
                       str(args.available_super_bytes), '--identity-scan-command', scanner,
                       '--denylist','/home/user/A9/local/release/denylist.txt','--device-json','/home/user/A9/local/device.json']
        elif phase == 'public':
            command = ['public_package.py', 'prepare', '--images', images, '--validation',
                       validation/'validation.json', '--tools', otatools, '--out', args.out/'public-kit',
                       '--denylist','/home/user/A9/local/release/denylist.txt','--device-json','/home/user/A9/local/device.json']
        else:
            command = ['package.py', 'ota', '--out', package, '--otatools', otatools,
                       '--validation', validation/'validation.json', '--owner-local']
        if phase in ('assemble', 'check'):
            command += ['--release-inputs', args.release_inputs.resolve()]
        print('COORDINATOR-RUN: '+shlex.join([sys.executable, str(HERE/command[0]), *map(str, command[1:])]), flush=True)
        sp.run([sys.executable, str(HERE/command[0]), *map(str, command[1:])], check=True)


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Coordinator-run external battery module build against the prepared r9 ABI.

Original kernel source/objects stay read-only through Kbuild's M= path.
This runner writes only a fresh output directory; no Image/DTB/image packaging,
modules_prepare, device, network, source archive or other module build is run.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys

sys.dont_write_bytecode = True
from common import imports, sha
from parity import FIELDS, field_values, module_info

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
R9 = Path('/share/build/los24-rc1g-toshiro-r9')
ATTEMPT = R9/'build/run-1'
OLD_BATTERY_SHA = '8fc9e388774c301fa09c64e291b6e53bccf3071a2c3e412d723c1cbf57abb6d8'
OLD_MODULE_SHA = 'ca81584416af8ee5383fab744944c792618b7bcc524035b134eb818ab7a54364'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    out = args.out.resolve()
    if out.exists() or not out.is_relative_to('/home/user/A9-build') or any(c.isspace() for c in str(out)):
        ap.error('choose a fresh A9-build output directory without whitespace')
    src, obj, package = ATTEMPT/'source', ATTEMPT/'obj', ATTEMPT/'package'
    old_module = package/'modules/pmi632-battery.ko'
    completion = json.loads((R9/'result.json').read_text())
    if sha(R9/'offline-toolchain.nix') != completion['offline_toolchain_sha256']:
        raise ValueError('prepared offline r9 toolchain changed')
    result = json.loads((R9/'build/result.json').read_text())
    if not result['reproducible'] or result['differences']:
        raise ValueError('expected the completed reproducible r9 kernel tuple')
    artifacts = result['runs'][0]['artifacts']
    if sha(src/'drivers/a9-fix11/pmi632-battery.c') != OLD_BATTERY_SHA or sha(old_module) != OLD_MODULE_SHA:
        raise ValueError('prepared/shipped r9 battery source or module changed')
    protected = [obj/'.config', obj/'Module.symvers', obj/'include/generated/utsrelease.h',
                 obj/'include/generated/autoconf.h', obj/'include/config/auto.conf',
                 obj/'include/config/kernel.release', package/'Image', old_module]
    original = {str(p): sha(p) for p in protected}
    if sha(obj/'.config') != artifacts['kernel.config'] or sha(obj/'Module.symvers') != artifacts['Module.symvers']:
        raise ValueError('prepared r9 configuration or exported symbol CRCs changed')
    if 'CONFIG_MODVERSIONS=y\n' not in (obj/'.config').read_text():
        raise ValueError('prepared r9 modversions required')

    record = json.loads((HERE/'r9-hang-gauge.json').read_text())
    patch = HERE/'r9-hang-gauge.patch'
    if sha(patch) != record['source_patch_sha256']:
        raise ValueError('candidate patch differs from its source pin')
    if sp.check_output(['git', '-C', str(REPO), 'status', '--porcelain']):
        raise ValueError('commit the candidate and run from its clean worktree')
    commit = sp.check_output(['git', '-C', str(REPO), 'rev-parse', 'HEAD'], text=True).strip()
    # Only the source inputs below are relevant to this single-module build.
    names = ('pmi632-battery.c', 'policy.h', 'profile.h', 'input-policy.h',
             'status.h', 'drain-qg.h', 'pmi632-drain.h')
    os.umask(0o077)
    out.mkdir(parents=True)
    stage = out/'source/drivers/a9-fix11'
    stage.mkdir(parents=True)
    source_pins = {}
    for name in names:
        source = REPO/'scripts/mainline/pmic/battery'/name
        source_pins[str(source.relative_to(REPO))] = sha(source)
        if name not in ('pmi632-battery.c', 'pmi632-drain.h') and source.read_bytes() != (src/'drivers/a9-fix11'/name).read_bytes():
            raise ValueError('unchanged battery header differs from r9: '+name)
        shutil.copyfile(source, stage/name)
    policy = REPO/'scripts/mainline/pmic/pmi632-policy.h'
    if policy.read_bytes() != (src/'drivers/a9-fix11/pmi632-policy.h').read_bytes():
        raise ValueError('shared battery policy differs from r9')
    source_pins[str(policy.relative_to(REPO))] = sha(policy)
    shutil.copyfile(policy, stage/policy.name)
    for name in ('pmi632-battery.c', 'pmi632-drain.h'):
        if sha(stage/name) != record['files']['drivers/a9-fix11/'+name]['before_sha256']:
            raise ValueError('canonical recipe baseline differs: '+name)
    command = ['git', '-C', str(out/'source'), 'apply', '--include=drivers/a9-fix11/pmi632-battery.c',
               '--include=drivers/a9-fix11/pmi632-drain.h']
    sp.run([*command, '--check', str(patch)], check=True)
    sp.run([*command, str(patch)], check=True)
    for name in ('pmi632-battery.c', 'pmi632-drain.h'):
        if sha(stage/name) != record['files']['drivers/a9-fix11/'+name]['after_sha256']:
            raise ValueError('candidate materialization differs: '+name)
    (stage/'Makefile').write_text('obj-m := pmi632-battery.o\n')

    env = dict(os.environ)
    for name in ('CFLAGS', 'CXXFLAGS', 'CPPFLAGS', 'LDFLAGS', 'MAKEFLAGS', 'KBUILD_OUTPUT',
                 'KCONFIG_CONFIG', 'KBUILD_EXTRA_SYMBOLS', 'CC', 'HOSTCC', 'CROSS_COMPILE',
                 'KBUILD_EXTMOD', 'KBUILD_EXTMOD_OUTPUT', 'KBUILD_SRC', 'KBUILD_MODPOST_WARN'):
        env.pop(name, None)
    env.update(ARCH='arm64', CROSS_COMPILE='aarch64-unknown-linux-gnu-', HOSTCC='gcc',
               LOCALVERSION='+', KBUILD_BUILD_VERSION='1', KBUILD_BUILD_USER='a9',
               KBUILD_BUILD_HOST='release', KBUILD_BUILD_TIMESTAMP='1970-01-01 00:00:00 UTC',
               SOURCE_DATE_EPOCH='0', KBUILD_ABS_SRCTREE='0', PYTHONDONTWRITEBYTECODE='1',
               PYTHON3='python3', LC_ALL='C', TZ='UTC', NIX_HARDENING_ENABLE='',
               NIX_CFLAGS_COMPILE='', NIX_LDFLAGS='', CONFIG_SHELL=shutil.which('bash'))
    mapping = json.loads((ATTEMPT/'path-mapping.json').read_text())
    env.update(KCFLAGS=mapping['KCFLAGS'], KAFLAGS=mapping['KAFLAGS'])
    # M= makes the original prepared kernel a read-only ABI/header provider.
    # This is the r9 make/toolchain pattern with Image.gz removed and M added.
    make = ['make', '-C', str(src), 'O='+str(obj), 'M='+str(stage),
            'SHELL='+shutil.which('bash'), '-j2', 'modules']
    inputs = {'toolkit_commit': commit, 'source_inputs': source_pins,
              'source_patch_sha256': sha(patch), 'candidate_battery_sha256': sha(stage/'pmi632-battery.c'),
              'candidate_drain_sha256': sha(stage/'pmi632-drain.h'), 'kernel_inputs': original,
              'make': make, 'build_environment': {k: env[k] for k in ('ARCH', 'CROSS_COMPILE',
                  'HOSTCC', 'LOCALVERSION', 'KCFLAGS', 'KAFLAGS', 'KBUILD_BUILD_TIMESTAMP')}}
    (out/'inputs.json').write_text(json.dumps(inputs, indent=2)+'\n')
    print('MODULE_ONLY '+shlex.join(make), flush=True)
    with (out/'module-build.log').open('w') as log:
        sp.run(make, env=env, stdout=log, stderr=sp.STDOUT, check=True)
    for path, digest in original.items():
        if sha(path) != digest:
            raise ValueError('prepared kernel input changed: '+path)

    module = out/'pmi632-battery.ko'
    sp.run(['aarch64-unknown-linux-gnu-strip', '--strip-debug', '-o', str(module),
            str(stage/'pmi632-battery.ko')], env=env, check=True)
    previous, current = module_info(old_module), module_info(module)
    loader_diff = {field: [field_values(previous, field), field_values(current, field)]
                   for field in ('name', 'vermagic', 'license', *FIELDS)
                   if field_values(previous, field) != field_values(current, field)}
    if loader_diff:
        raise ValueError('r9 module loader contract changed: '+json.dumps(loader_diff))
    exports = {line.split()[1]: int(line.split()[0], 16)
               for line in (obj/'Module.symvers').read_text().splitlines() if line.strip()}
    old_imports, new_imports = imports(old_module), imports(module)
    crc_diff = {name: hex(crc) for name, crc in new_imports.items() if exports.get(name) != crc}
    shared_diff = {name: [hex(old_imports[name]), hex(new_imports[name])]
                   for name in old_imports.keys() & new_imports.keys() if old_imports[name] != new_imports[name]}
    if crc_diff or shared_diff:
        raise ValueError('r9 symbol CRC mismatch: '+json.dumps([crc_diff, shared_diff]))
    if b'battery sample: %d stage=' not in module.read_bytes():
        raise ValueError('native recovery diagnostic absent')
    verified = {'status': 'PASS', 'module': str(module), 'sha256': sha(module),
                'bytes': module.stat().st_size, 'vermagic': current['vermagic'],
                'import_count': len(new_imports), 'imports': {n: hex(v) for n, v in new_imports.items()},
                'added_imports': sorted(new_imports.keys()-old_imports.keys()),
                'removed_imports': sorted(old_imports.keys()-new_imports.keys()),
                'loader_differences': loader_diff, 'CRC_differences': crc_diff,
                'prepared_kernel_inputs_unchanged': True,
                'external_module': True, 'intree': current.get('intree', []),
                'device_tested': False, 'vendor_image_created': False}
    (out/'result.json').write_text(json.dumps(verified, indent=2)+'\n')
    print('MODULE_ONLY_ABI_PASS '+str(module), flush=True)


if __name__ == '__main__':
    main()

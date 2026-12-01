# SPDX-License-Identifier: Apache-2.0
"""Verify an explicit module-only battery producer against the paired r9 ABI.

The original reproducible Image/package remains attested separately. This is
one named replacement, never a claim that the original two-pass build made it.
"""
from pathlib import Path
import subprocess
import sys
import assemble
import inventory

RECIPE = Path(__file__).resolve().parents[2]/'mainline/kernel/rc1g'
sys.path.insert(0, str(RECIPE))
from common import imports
from parity import FIELDS, field_values, module_info

NAME = 'pmi632-battery.ko'


def pinned(row):
    path = Path(row['path'])
    if inventory.sha(path) != row['sha256']:
        raise ValueError('battery producer input changed: '+str(path))
    return path


def verify(spec, package):
    package = Path(package)
    module, receipt, inputs_path = (pinned(spec[n]) for n in ('module', 'receipt', 'inputs'))
    result, inputs = assemble.load(receipt), assemble.load(inputs_path)
    if (result.get('status') != 'PASS' or result.get('sha256') != inventory.sha(module)
            or result.get('module') != str(module) or result.get('bytes') != module.stat().st_size
            or not result.get('prepared_kernel_inputs_unchanged')
            or result.get('loader_differences') or result.get('CRC_differences')):
        raise ValueError('battery producer ABI result is not PASS')
    source = Path(spec['source_root'])
    commit = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
    if commit != spec['source_commit'] or inputs['toolkit_commit'] != commit:
        raise ValueError('battery source commit changed')
    for name, digest in inputs['source_inputs'].items():
        if inventory.sha(assemble.contained(source, name)) != digest:
            raise ValueError('battery canonical source changed: '+name)
        committed = subprocess.check_output(['git', '-C', str(source), 'show', commit+':'+name])
        if committed != assemble.contained(source, name).read_bytes():
            raise ValueError('battery source differs from committed input: '+name)
    patch = source/'scripts/mainline/kernel/rc1g/r9-hang-gauge.patch'
    if inventory.sha(patch) != inputs['source_patch_sha256']:
        raise ValueError('battery materialization patch changed')
    staged = module.parent/'source/drivers/a9-fix11'
    for name, key in (('pmi632-battery.c', 'candidate_battery_sha256'),
                      ('pmi632-drain.h', 'candidate_drain_sha256')):
        if inventory.sha(staged/name) != inputs[key]:
            raise ValueError('battery compiled source changed: '+name)
    for name, digest in inputs['kernel_inputs'].items():
        if inventory.sha(Path(name)) != digest:
            raise ValueError('battery paired kernel input changed: '+name)
    original = package/'modules'/NAME
    exports_path = package/'Module.symvers'
    # These exact paths must be part of the module-only build's protected ABI.
    for path in (original, package/'Image', package.parent/'obj/Module.symvers'):
        if inputs['kernel_inputs'].get(str(path)) != inventory.sha(path):
            raise ValueError('battery producer names a different kernel package')
    if inventory.sha(exports_path) != inventory.sha(package.parent/'obj/Module.symvers'):
        raise ValueError('battery packaged exports differ from prepared exports')
    exports = {p[1]: int(p[0], 16) for line in exports_path.read_text().splitlines() if len(p := line.split()) >= 4}
    imported = imports(module)
    if not imported or any(exports.get(name) != crc for name, crc in imported.items()):
        raise ValueError('battery import CRC differs from paired kernel')
    if result['imports'] != {name: hex(crc) for name, crc in imported.items()}:
        raise ValueError('battery native imports differ from producer receipt')
    previous, current = module_info(original), module_info(module)
    for field in ('name', 'vermagic', 'license', *FIELDS):
        if field_values(previous, field) != field_values(current, field):
            raise ValueError('battery module loader contract changed: '+field)
    proof = {'module_sha256': inventory.sha(module), 'replaces_sha256': inventory.sha(original),
        'native_build_receipt_sha256': inventory.sha(receipt), 'inputs_sha256': inventory.sha(inputs_path),
        'source_commit': commit, 'source_patch_sha256': inputs['source_patch_sha256'],
        'paired_Image_sha256': inventory.sha(package/'Image'), 'import_count': len(imported),
        'vermagic': current['vermagic'], 'external_module': result['external_module'],
        'intree': current.get('intree', []), 'hardware_tested_by_this_recipe': False}
    return module, proof

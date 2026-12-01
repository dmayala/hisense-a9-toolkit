# SPDX-License-Identifier: GPL-2.0-only
"""Explicit r9 source delta; preserve the measured r8 alias/data baseline."""
import json
from pathlib import Path
import subprocess as sp
from common import sha

HERE = Path(__file__).resolve().parent


def ledger():
    return json.loads((HERE/'r9-hang-gauge.json').read_text())


def apply(source, recipe=HERE):
    source, recipe = Path(source), Path(recipe)
    record = json.loads((recipe/'r9-hang-gauge.json').read_text())
    patch = recipe/'r9-hang-gauge.patch'
    if sha(patch) != record['source_patch_sha256']:
        raise ValueError('r9 source patch changed')
    for rel, row in record['files'].items():
        path = source/rel
        if (sha(path) if path.is_file() else None) != row['before_sha256']:
            raise ValueError('r9 source baseline changed: '+rel)
    sp.run(['git', '-C', str(source), 'apply', '--check', str(patch)], check=True)
    sp.run(['git', '-C', str(source), 'apply', str(patch)], check=True)
    for rel, row in record['files'].items():
        if sha(source/rel) != row['after_sha256']:
            raise ValueError('r9 source output differs: '+rel)
    return record


def baseline_manifest(source, manifest, binding_parser):
    """Validate all r9 changes, then reconstruct the r8 manifest for its check.

    No file is newly excluded from the full-source digest; only this complete,
    pinned delta is reversed. Module binding sets must remain identical.
    """
    source = Path(source)
    normalized = dict(manifest)
    for rel, row in ledger()['files'].items():
        if manifest.get(rel) != row['after_sha256'] or sha(source/rel) != row['after_sha256']:
            raise ValueError('r9 unpinned source: '+rel)
        expected = [tuple(x) for x in row['bindings_before']]
        if row['bindings_before'] != row['bindings_after'] or binding_parser((source/rel).read_text()) != expected:
            raise ValueError('r9 module binding changed: '+rel)
        if row['before_sha256'] is None:
            del normalized[rel]
        else:
            normalized[rel] = row['before_sha256']
    return normalized


def check_config(config):
    for name in ('CONFIG_PSTORE', 'CONFIG_PSTORE_RAM', 'CONFIG_PSTORE_CONSOLE',
                 'CONFIG_PSTORE_PMSG', 'CONFIG_QCOM_WDT'):
        if config.get(name) != 'y':
            raise ValueError('r9 persistent diagnostics require '+name+'=y')


def check_native(image, modules):
    # Both outputs must come from this build's internally paired tuple.
    modules = Path(modules)
    battery = modules/'pmi632-battery.ko'
    required = {Path(image): (b'A9_WDT_BARK', b'A9_GDSC op=hwmode'),
                modules/'venus-core.ko': (b'A9_VENUS_PM',),
                modules/'venus-enc.ko': (b'A9_VENUS_PM', b'streamoff'),
                battery: (b'A9_SOC reconcile=', b'r132-r9')}
    for path, markers in required.items():
        data = path.read_bytes()
        for marker in markers:
            if marker not in data:
                raise ValueError('r9 native diagnostic/reconcile marker missing: '+str(path)+' '+repr(marker))
    return {'status': 'PASS', 'Image_sha256': sha(image), 'battery_sha256': sha(battery),
            'scope': 'native marker coverage; source hashes bind behavior; hardware retention and SOC accuracy unqualified'}

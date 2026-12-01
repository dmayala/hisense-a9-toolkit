#!/usr/bin/env python3
"""Shared host artifact operations; no device access or signing-key changes."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess as sp

_HERE = Path(__file__).resolve().parent
_PINS = _HERE/'integration-inputs.json'
if os.environ.get('A9_RELEASE_TOOLKIT'):
    KIT = Path(os.environ['A9_RELEASE_TOOLKIT']).resolve()
elif _PINS.is_file():
    KIT = Path(json.loads(_PINS.read_text())['toolkit']['path'])
elif _HERE.parent.parent.name == 'scripts':
    KIT = _HERE.parents[2]
else:
    raise ValueError('staged release helpers require integration-inputs.json or A9_RELEASE_TOOLKIT')
R131_KERNEL = 'c68cebc480916c8869ebd921d24688bd97ed6169db7a239c5a08d7323526010e'
DTBO = 'cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0'
R131_WATCHDOG = frozenset({'qcom_wdt.a9_guard=0'})


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def recipe_identity():
    """Do not reuse a completed tuple after changing release transforms/notices."""
    here = Path(__file__).resolve().parent
    names = ('assemble.py', 'render_vendor.py', 'debug_policy.py', 'notice_policy.py',
             'parts_properties.py', 'recipe.py', 'plain_boot.py', 'artifacts.py',
             'final_check.py', 'package.py', 'retire_strace.py', 'owner_scope.py',
             'public_package.py', 'notices/owned-source-map.json',
             'distribution_policy.py', 'project_license.py', 'artifact_security.py',
             'container_layout.py','public_filesystem.py','public_metadata.py', 'notices/distribution-policy.json',
             'public_firmware.py','notices/public-linux-firmware.json','update_policy.py','release_inputs.py',
             'notices/los24-compliance.json', 'notices/owner-delta-h3.json',
             'notices/public-source-bundles.json',
             'notices/owner-inputs.json', 'notices/catalog.json', 'notices/coverage.json')
    values = {name: sha(here/name) for name in names}
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def save(path, data):
    Path(path).write_text(json.dumps(data, indent=2)+'\n')


def run(args, log, cwd=None):
    with Path(log).open('wb') as output:
        sp.run(list(map(str, args)), stdout=output, stderr=sp.STDOUT, cwd=cwd, check=True)


def image_read(image, path):
    stat = sp.check_output(['debugfs', '-R', 'stat /'+path, str(image)], stderr=sp.DEVNULL)
    if b'Inode:' not in stat:
        return None
    return sp.check_output(['debugfs', '-R', 'cat /'+path, str(image)], stderr=sp.DEVNULL)


def raw_ext4(image):
    with Path(image).open('rb') as stream:
        stream.seek(1080)
        if stream.read(2) != b'\x53\xef':
            raise ValueError('raw ext4 required; convert sparse input before selecting it')


def policy_payload(system, vendor, work, secilc, vendor_changes=None):
    """Compile exact final split inputs, including explicitly rendered vendor CIL."""
    policy = load('rc1_split_policy', KIT/'scripts/mainline/release/boot-policy.py')
    release = load('rc1_policy_count', KIT/'scripts/mainline/release/build.py')
    sr = lambda name: image_read(system, name)
    vendor_changes = vendor_changes or {}
    vr = lambda name: vendor_changes[name] if name in vendor_changes else image_read(vendor, name)
    inputs = policy.collect(sr, vr)
    if work.exists():
        # Reuse only exact inputs and a previously checked complete compile.
        record = json.loads((work/'exact-inputs.json').read_text())
        if record != {n: hashlib.sha256(b).hexdigest() for n,b in inputs.items()}:
            raise ValueError('existing policy compile belongs to different inputs')
        if '-N' in json.loads((work/'command.json').read_text()):
            raise ValueError('existing compile skipped neverallow evaluation')
        binary = (work/'policy').read_bytes()
    else:
        binary, removed = policy.compile_policy(inputs, work, secilc, enforcing=False,
                                                check_neverallows=True)
        if removed:
            raise ValueError('policy compiler unexpectedly normalized permissive declarations')
        save(work/'exact-inputs.json', {n: hashlib.sha256(b).hexdigest() for n,b in inputs.items()})
    if release.permissive_count(binary) != 0:
        raise ValueError('final combined policy contains permissive domains')
    result = {'etc/selinux/precompiled_sepolicy': binary}
    for part, prefix in [('plat', 'system'), ('system_ext', 'system/system_ext'),
                         ('product', 'system/product')]:
        name = part+'_sepolicy_and_mapping.sha256'
        value = sr(prefix+'/etc/selinux/'+name)
        if not value or not value.splitlines()[0]:
            raise ValueError('final SYSTEM lacks policy selector: '+name)
        result['etc/selinux/precompiled_sepolicy.'+name] = value
    return result

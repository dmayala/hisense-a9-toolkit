#!/usr/bin/env python3
"""Replay Android init's split-policy selection and compile, without mounts or phone I/O.

SYSTEM is the system-as-root ext4 image (including system_ext and product).
The precompiled selector compares first lines of build IDs; these are not hashes
of the binary policy and init does not recompute them from CIL at boot.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess as sp

HERE = Path(__file__).resolve().parent
TOOLS = Path('/home/user/A9-build/mainline/android/dl/cf_arm64_x/otatools/bin')


def load_release():
    spec = importlib.util.spec_from_file_location('boot_policy_release', HERE/'build.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def image_read(image, path):
    present = sp.check_output(['debugfs', '-R', 'stat /'+path, str(image)], stderr=sp.DEVNULL)
    if b'Inode:' not in present:
        return None
    return sp.check_output(['debugfs', '-R', 'cat /'+path, str(image)], stderr=sp.DEVNULL)


def first(data):
    return data.split(b'\n', 1)[0] if data is not None else None


def select(system_read, vendor_read):
    ids = {}
    selected = vendor_read('etc/selinux/precompiled_sepolicy') is not None
    for part, directory in [('plat', 'system'), ('system_ext', 'system/system_ext'),
                            ('product', 'system/product')]:
        name = part+'_sepolicy_and_mapping.sha256'
        actual = first(system_read(directory+'/etc/selinux/'+name))
        cached = first(vendor_read('etc/selinux/precompiled_sepolicy.'+name))
        match = (actual is None and cached is None) or (bool(actual) and actual == cached)
        selected = selected and match
        ids[part] = dict(system=actual.decode() if actual is not None else None,
                         precompiled=cached.decode() if cached is not None else None,
                         match=bool(match))
    return ('precompiled' if selected else 'compile'), ids


def collect(system_read, vendor_read):
    version = first(vendor_read('etc/selinux/plat_sepolicy_vers.txt'))
    if version is None or not re.fullmatch(rb'[0-9]+(?:\.[0-9]+)?', version):
        raise ValueError('invalid vendor platform policy version')
    version = version.decode()
    paths = [('system/etc/selinux/plat_sepolicy.cil', True),
             (f'system/etc/selinux/mapping/{version}.cil', True),
             (f'system/etc/selinux/mapping/{version}.compat.cil', False),
             ('system/system_ext/etc/selinux/system_ext_sepolicy.cil', False),
             (f'system/system_ext/etc/selinux/mapping/{version}.cil', False),
             (f'system/system_ext/etc/selinux/mapping/{version}.compat.cil', False),
             ('system/product/etc/selinux/product_sepolicy.cil', False),
             (f'system/product/etc/selinux/mapping/{version}.cil', False),
             ('etc/selinux/plat_pub_versioned.cil', True),
             ('etc/selinux/vendor_sepolicy.cil', True)]
    genfs = first(vendor_read('etc/selinux/genfs_labels_version.txt'))
    # This image explicitly supplies its genfs version. Do not guess init's
    # vendor-API fallback for a different image family.
    if genfs is None or not re.fullmatch(rb'[0-9]+', genfs):
        raise ValueError('explicit vendor genfs version required for this replay')
    paths.append(('system/etc/selinux/plat_sepolicy_genfs_'+genfs.decode()+'.cil', False))
    inputs = {}
    for path, required in paths:
        data = (system_read if path.startswith('system/') else vendor_read)(path)
        if data is None and required:
            raise ValueError('required policy input absent: '+path)
        if data is not None:
            inputs[path] = data
    return inputs


def compile_policy(inputs, out, secilc, enforcing=False, disable_dontaudit=False,
                   check_neverallows=False):
    out.mkdir(parents=True, exist_ok=False)
    files, removed = [], []
    for i, (name, data) in enumerate(inputs.items()):
        if enforcing:
            removed += [n.decode() for n in re.findall(rb'\(typepermissive\s+([^)]+)\)', data)]
            data = re.sub(rb'\(typepermissive\s+[^)]+\)', b'', data)
        path = out/(str(i)+'-'+Path(name).name); path.write_bytes(data); files.append(path)
    cmd = [str(secilc), str(files[0]), '-m', '-M', 'true', '-G', '-N', '-c', '30',
           str(files[1]), '-o', str(out/'policy'), '-f', '/dev/null', *map(str, files[2:])]
    if check_neverallows:
        cmd.remove('-N')
    if disable_dontaudit:
        cmd.insert(1, '-D')
    (out/'command.json').write_text(json.dumps(cmd, indent=2)+'\n')
    with (out/'compile.log').open('wb') as log:
        sp.run(cmd, stdout=log, stderr=sp.STDOUT, check=True)
    return (out/'policy').read_bytes(), removed


def build_policy(system, vendor, out, additions, secilc=TOOLS/'secilc'):
    """Build the enforcing retaining cache from the actual SYSTEM, including genfs.

    Keep the existing development recipe's -D and no-permissive normalization;
    record these deliberate differences from init's unmodified fallback CIL.
    """
    sr = lambda path: image_read(system, path)
    vr = lambda path: image_read(vendor, path)
    inputs = collect(sr, vr)
    name = 'etc/selinux/vendor_sepolicy.cil'
    data = inputs[name]
    lines = set(data.splitlines())
    for line in additions.splitlines():
        if line.startswith(b'(') and line not in lines:
            data = data.rstrip(b'\n')+b'\n'+line+b'\n'
            lines.add(line)
    inputs[name] = data
    binary, removed = compile_policy(inputs, out, secilc, enforcing=True, disable_dontaudit=True)
    release = load_release()
    if release.permissive_count(binary):
        raise ValueError('retaining precompiled policy must have zero permissive domains')
    payload = {name: data, 'etc/selinux/precompiled_sepolicy': binary}
    for part, directory in [('plat', 'system'), ('system_ext', 'system/system_ext'),
                            ('product', 'system/product')]:
        name = part+'_sepolicy_and_mapping.sha256'
        data = sr(directory+'/etc/selinux/'+name)
        if data is None or not first(data):
            raise ValueError('missing selector build ID: '+name)
        payload['etc/selinux/precompiled_sepolicy.'+name] = data
    receipt = dict(inputs_sha256={n:hashlib.sha256(d).hexdigest() for n,d in inputs.items()},
                   removed_permissive_domains=removed, disable_dontaudit=True,
                   selected_policy_sha256=hashlib.sha256(binary).hexdigest(),
                   exact_system=str(Path(system).resolve()))
    (out/'build-policy.json').write_text(json.dumps(receipt, indent=2)+'\n')
    return payload


def replay(system, vendor, out, secilc=TOOLS/'secilc'):
    out.mkdir(parents=True, exist_ok=False)
    sr = lambda path: image_read(system, path)
    vr = lambda path: image_read(vendor, path)
    selection, ids = select(sr, vr)
    inputs = collect(sr, vr)
    compiled, _ = compile_policy(inputs, out/'fallback', secilc)
    selected = vr('etc/selinux/precompiled_sepolicy') if selection == 'precompiled' else compiled
    release = load_release()
    result = dict(host_only=True, hardware_tested=False, status='PASS', selection=selection,
                  selector_ids=ids, selected_sha256=hashlib.sha256(selected).hexdigest(),
                  selected_permissive_domains=release.permissive_count(selected),
                  fallback_permissive_domains=release.permissive_count(compiled),
                  inputs_sha256={n:hashlib.sha256(d).hexdigest() for n,d in inputs.items()},
                  fallback_sha256=hashlib.sha256(compiled).hexdigest(),
                  limitations=['No kernel load or physical boot claim.',
                    'No ODM or forced userdebug override; exact retaining dev4 SYSTEM layout.',
                    'Precompiled build IDs do not attest binary equivalence to fallback CIL.'])
    (out/'selected-policy').write_bytes(selected)
    (out/'replay.json').write_text(json.dumps(result, indent=2)+'\n')
    return result


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--system', type=Path, required=True)
    ap.add_argument('--vendor', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--secilc', type=Path, default=TOOLS/'secilc')
    args = ap.parse_args()
    print(json.dumps(replay(args.system, args.vendor, args.out, args.secilc), indent=2))

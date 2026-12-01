#!/usr/bin/env python3
"""Prepare the private QTI boot HAL overlay and exact paired policy, host-only.

Does not build/modify images or access devices. Feed the result to the existing
vendor refresh installer; the dogfood image owner retains image assembly.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess as sp

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def digest(path):
    with Path(path).open('rb') as src: return hashlib.file_digest(src, 'sha256').hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--base-vendor', type=Path, required=True, help='clean dev8 vendor without old global boot libraries')
    ap.add_argument('--system', type=Path, required=True, help='exact paired system-as-root image')
    ap.add_argument('--stock', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    if shutil.disk_usage(a.out.parent).free < 15*1024**3 + 128*1024**2:
        raise ValueError('need 15GiB floor plus 128MiB bundle scratch')
    a.out.mkdir(parents=True, exist_ok=False)
    config = load('bundle_config', HERE/'config.py')
    prepare = load('bundle_credential', HERE.parent/'credentials/prepare-vendor.py')
    policy = load('bundle_policy', HERE.parent/'release/boot-policy.py')
    release = policy.load_release()
    for name in ('libboot_control_qti.so', 'librecovery_updater.so',
                 'android.hardware.boot@1.0.so', 'android.hardware.boot@1.1.so'):
        if prepare.exists(a.base_vendor, 'lib64/'+name):
            raise ValueError('obsolete global boot library remains: '+name+'; use the clean dev8 base')
    payload = config.payload(lambda n: prepare.read(a.base_vendor, n), lambda n: prepare.read(a.stock, n))
    payload.update(config.interfaces(prepare.VNDK_APEX, a.out))
    payload.update(policy.build_policy(a.system, a.base_vendor, a.out/'policy',
                                      (HERE/'boot-control.cil').read_bytes()))
    selection, ids = policy.select(lambda n: policy.image_read(a.system, n),
                                   lambda n: payload[n] if n in payload else policy.image_read(a.base_vendor, n))
    assert selection == 'precompiled' and release.permissive_count(payload['etc/selinux/precompiled_sepolicy']) == 0
    overlay = a.out/'vendor-overlay'
    for name, data in payload.items():
        path = overlay/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(data)
    with (a.out/'init-verifier.log').open('wb') as log:
        sp.run([prepare.TOOLS/'host_init_verifier', overlay/config.RC], check=True, stdout=log, stderr=sp.STDOUT)
    sums = {name:hashlib.sha256(data).hexdigest() for name,data in payload.items()}
    (a.out/'SHA256SUMS').write_text(''.join(sums[n]+'  vendor-overlay/'+n+'\n' for n in sorted(sums)))
    record = dict(host_only=True, hardware_tested=False, image_modified=False,
        base_vendor=str(a.base_vendor.resolve()), base_vendor_sha256=digest(a.base_vendor),
        system=str(a.system.resolve()), system_sha256=digest(a.system),
        stock_sha256=digest(a.stock), private_library_path=config.LD_PATH,
        payload_sha256=sums, policy_selection=selection, selector_ids=ids, policy_permissive_domains=0,
        source_commit=sp.check_output(['git', '-C', HERE, 'rev-parse', 'HEAD'], text=True).strip(),
        source_sha256={str(p.relative_to(HERE)):digest(p) for p in HERE.iterdir() if p.suffix in ('.py', '.json', '.cil')},
        next='Image owner installs overlay, runs all-vendor symbol gate with boot plugin context, then coordinator tests registration/vold/GPT success.')
    (a.out/'bundle.json').write_text(json.dumps(record, indent=2)+'\n')
    print('PASS private boot HAL overlay and paired enforcing policy; no image or device writes')


if __name__ == '__main__': main()

#!/usr/bin/env python3
"""Offline R43 metadata policy derivative of the exact R42 final bundle."""
import argparse
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess as sp

import boot_guard as guard
import make_a_ram as common
import make_persistent as persistent
import persistent_plan as plan

SOURCE = persistent.OUT/'r42-img35-boot-evidence-final'
PINS = {
    'boot-los24-a-persistent.img': 'dcf420b40ea1b293d24d635a3c2b681994b6bf4590f1e85035b6559a286d38d9',
    'vendor-los24-a-persistent.img': 'a9654cce2c92d7c997ce1ce903e8fe90e0c9057b061b32cda228d509d71c226b',
    'vendor-los24-a-initialize.img': '2ca7df3734e576ba5a2443b0fedcd9268032f88570b741b6f9ab61401cfd6e3a',
    'dtbo.img': common.DTBO_PIN,
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    out = a.out.resolve()
    guard.require(out.parent == persistent.OUT and out.name.startswith('r43-') and not out.exists(),
                  'fresh r43-* directory under '+str(persistent.OUT)+' required')
    _, manifest = plan.bundle(SOURCE, ready=True)
    for name, pin in PINS.items():
        guard.require(common.sha(SOURCE/name) == pin, 'R42 input differs: '+name)
    guard.check(SOURCE/plan.A_IMAGES['boot_a'])
    os.umask(0o077)
    out.mkdir()
    for name in ('boot-los24-a-persistent.img', 'dtbo.img'):
        shutil.copyfile(SOURCE/name, out/name)
    meta = common.load('metadata_policy_meta', common.REPO/'scripts/mainline/android/refresh-integrated-vendor.py')
    policy_path = 'etc/selinux/vendor_sepolicy.cil'
    script_path = 'bin/a9ml-wrapped-start.sh'
    for name, label in [(plan.A_IMAGES['vendor_a'], 'mount-only'), (plan.INIT_NAME, 'initialize')]:
        base = SOURCE/name
        script, policy = persistent.metadata_changes(common.read(base, script_path), common.read(base, policy_path))
        meta.vendor_files_cache = set(meta.vendor_files(base))
        persistent.apply_vendor(base, {script_path: script, policy_path: policy}, set(), out/label, meta, name)
        plan.recovery_vendor(out/name, same_fstab=True)
        evidence = out/'evidence'/label
        for path in (script_path, policy_path, 'etc/selinux/vendor_file_contexts',
                     'etc/selinux/vendor_property_contexts', 'etc/fstab.hlte556n', 'etc/fstab.default',
                     'etc/init/hw/init.hlte556n.rc', 'etc/init/init.a9-wrapped-keymaster.rc',
                     'etc/init/init.a9-persist-ro.rc'):
            dest = evidence/path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(common.read(out/name, path))
        # Everything except these two files stays the copied R42 payload. In
        # particular: initializer helper/claim protocol, boot RC and logger.
        guard.require(common.read(out/name, 'etc/init/hw/init.hlte556n.rc') ==
                      common.read(base, 'etc/init/hw/init.hlte556n.rc'), 'R42 startup/deadline RC differs')
    policy = common.load('metadata_policy', common.REPO/'scripts/mainline/release/boot-policy.py')
    system = Path(manifest['system']['path'])
    for name, directory in [(plan.A_IMAGES['vendor_a'], 'system-policy-check'),
                            (plan.INIT_NAME, 'initializer-policy-check')]:
        vr = lambda n: policy.image_read(out/name, n)
        sr = lambda n: policy.image_read(system, n)
        selection, _ = policy.select(sr, vr)
        guard.require(selection == 'compile', 'unexpected stale precompiled policy')
        policy.compile_policy(policy.collect(sr, vr), out/directory, common.LOS/'out/host/linux-x86/bin/secilc')
    result = copy.deepcopy(manifest)
    result.update(images={n: dict(sha256=common.sha(out/n), size=(out/n).stat().st_size) for n in PINS},
                  install_ready=False, offline_ready=False, runtime_qualified=False,
                  pending=['Exact tuple VINTF and namespace/symbol checks pending'],
                  parent_bundle=dict(path=str(SOURCE), images=PINS), phone_access=False,
                  metadata_policy=dict(source_sha256=common.sha(persistent.HERE/'metadata.cil'),
                                       changed_files=[script_path, policy_path],
                                       relabel='Only /metadata and existing lost+found; no recursive key-tree relabel'))
    (out/'MANIFEST.json').write_text(json.dumps(result, indent=2)+'\n')
    for name, record in result['images'].items():
        (out/(name+'.sha256')).write_text(record['sha256']+'  '+name+'\n')
    with (out/'abl-check.log').open('wb') as log:
        sp.run([str(common.REPO/'scripts/abl-check.sh'), str(out/plan.A_IMAGES['boot_a']),
                'boot', '--dtbo', str(out/'dtbo.img'), '--json'], stdout=log, stderr=sp.STDOUT, check=True)
    for name, pin in PINS.items():
        guard.require(common.sha(SOURCE/name) == pin, 'immutable input changed: '+name)
    guard.check(out/plan.A_IMAGES['boot_a'])
    print(json.dumps(dict(bundle=str(out), images=result['images'], runtime_qualified=False), indent=2))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Offline R47 compatibility ION labels derivative of the exact R46 bundle."""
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

SOURCE = persistent.OUT/'r46-img35-keymaster-ta'
PINS = {
    'boot-los24-a-persistent.img': 'dcf420b40ea1b293d24d635a3c2b681994b6bf4590f1e85035b6559a286d38d9',
    'vendor-los24-a-persistent.img': '11e30cb24199e2fc876e5dada03047b611570b2f11020a8b2c1f8147f32ff301',
    'vendor-los24-a-initialize.img': '3cee09e4fdd7be7820f10f63fde5c2a14f981db9c076485322939f4c5642eb91',
    'dtbo.img': common.DTBO_PIN,
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    out = a.out.resolve()
    guard.require(out.parent == persistent.OUT and out.name.startswith('r47-') and not out.exists(),
                  'fresh r47-* directory under '+str(persistent.OUT)+' required')
    _, manifest = plan.bundle(SOURCE, ready=True)
    for name, pin in PINS.items():
        guard.require(common.sha(SOURCE/name) == pin, 'R46 input differs: '+name)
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
        hardware_path = 'etc/init/hw/init.hlte556n.rc'
        contexts_path = 'etc/selinux/vendor_file_contexts'
        ueventd_path = 'etc/ueventd.rc'
        contexts, ueventd, policy = persistent.ion_changes(
            common.read(base, contexts_path), common.read(base, ueventd_path),
            common.read(base, policy_path))
        changes = {contexts_path: contexts, ueventd_path: ueventd, policy_path: policy}
        meta.vendor_files_cache = set(meta.vendor_files(base))
        persistent.apply_vendor(base, changes, set(), out/label, meta, name)
        plan.recovery_vendor(out/name, same_fstab=True)
        evidence = out/'evidence'/label
        for path in (script_path, policy_path, ueventd_path, 'etc/selinux/vendor_file_contexts',
                     'etc/selinux/vendor_property_contexts', 'etc/fstab.hlte556n', 'etc/fstab.default',
                     'etc/init/hw/init.hlte556n.rc', 'etc/init/init.a9-wrapped-keymaster.rc',
                     'etc/init/init.a9-persist-ro.rc'):
            dest = evidence/path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(common.read(out/name, path))
        # Retain every existing startup, data, persist and deadline command.
        unchanged = [script_path, hardware_path, 'etc/init/init.a9-wrapped-keymaster.rc',
                     'etc/init/init.a9-stock-gatekeeper.rc', 'etc/init/init.a9-persist-ro.rc',
                     'etc/fstab.hlte556n', 'etc/fstab.default']
        if label == 'initialize':
            unchanged.append('bin/a9-initialize-marker')
        for path in unchanged:
            guard.require(common.read(out/name, path) == common.read(base, path),
                          'R46 unchanged payload differs: '+path)
        guard.require(guard.DISARM.encode() in common.read(out/name, hardware_path),
                      'R42 deadline disarm action lost')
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
                  ion_labels=dict(source_sha256=common.sha(persistent.HERE/'ion.cil'),
                                  changed_files=list(changes),
                                  context='/dev/ion u:object_r:ion_device:s0',
                                  permissions='0664 system system',
                                  other_device_labels='inherited unchanged; checked separately'))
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

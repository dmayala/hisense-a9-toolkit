#!/usr/bin/env python3
"""Offline R46 signed Keymaster firmware derivative of the exact R43 bundle."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp

import boot_guard as guard
import make_a_ram as common
import make_persistent as persistent
import persistent_plan as plan

SOURCE = persistent.OUT/'r43-img35-metadata-policy'
PINS = {
    'boot-los24-a-persistent.img': 'dcf420b40ea1b293d24d635a3c2b681994b6bf4590f1e85035b6559a286d38d9',
    'vendor-los24-a-persistent.img': 'f2394b7f802d54ac674e7d0690d8019f9edcc7f395ee26d71c2cb8bdbf777cca',
    'vendor-los24-a-initialize.img': '42c58ceb6fa4ad99b35839abb22ccbb6eacc68cc0c38365bb70a31ecb5acb32f',
    'dtbo.img': common.DTBO_PIN,
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    out = a.out.resolve()
    guard.require(out.parent == persistent.OUT and out.name.startswith('r46-') and not out.exists(),
                  'fresh r46-* directory under '+str(persistent.OUT)+' required')
    _, manifest = plan.bundle(SOURCE, ready=True)
    for name, pin in PINS.items():
        guard.require(common.sha(SOURCE/name) == pin, 'R43 input differs: '+name)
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
        script, policy, hardware, contexts = persistent.firmware_changes(
            common.read(base, script_path), common.read(base, policy_path),
            common.read(base, hardware_path), common.read(base, contexts_path))
        changes = {script_path: script, policy_path: policy, contexts_path: contexts}
        changes.update(persistent.firmware_payload())
        overrides = {path: dict(mode='0644', uid='0', gid='0', label='u:object_r:a9ml_firmware_file:s0')
                     for path in changes if path.startswith('firmware_mnt/image/')}
        meta.vendor_files_cache = set(meta.vendor_files(base))
        persistent.apply_vendor(base, changes, set(), out/label, meta, name, overrides=overrides, directories=persistent.FIRMWARE_DIRS)
        plan.recovery_vendor(out/name, same_fstab=True)
        evidence = out/'evidence'/label
        for path in (script_path, policy_path, 'etc/selinux/vendor_file_contexts',
                     'etc/selinux/vendor_property_contexts', 'etc/fstab.hlte556n', 'etc/fstab.default',
                     'etc/init/hw/init.hlte556n.rc', 'etc/init/init.a9-wrapped-keymaster.rc',
                     'etc/init/init.a9-persist-ro.rc'):
            dest = evidence/path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(common.read(out/name, path))
        # Hardware RC, deadline, logger, all original metadata/persist commands
        # stay exact. Only readiness, compiled policy, contexts and TA files change.
        guard.require(hardware == common.read(base, hardware_path), 'hardware RC changed')
        guard.require(guard.DISARM.encode() in hardware,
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
                  firmware_policy=dict(source_sha256=common.sha(persistent.HERE/'firmware.cil'),
                                       changed_files=list(changes), new_directories=persistent.FIRMWARE_DIRS,
                                       storage='saved device signed Keymaster TA copied into read-only vendor; no modem mount or write',
                                       ta_source=dict(path=str(persistent.TA_SOURCE), sha256=persistent.TA_PIN),
                                       ta_files={p: hashlib.sha256(b).hexdigest() for p,b in changes.items() if p.startswith('firmware_mnt/image/')}))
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

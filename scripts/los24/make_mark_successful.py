#!/usr/bin/env python3
"""Offline R51 boot-completed marking derivative of the exact R47 bundle."""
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

SOURCE = persistent.OUT/'r47-img35-ion-label-final'
OUT = Path('/home/user/A9-build/los24/kenpachi-r51')
PINS = {
    'boot-los24-a-persistent.img': 'dcf420b40ea1b293d24d635a3c2b681994b6bf4590f1e85035b6559a286d38d9',
    'vendor-los24-a-persistent.img': 'e6a35942dc2cf21eeca3e48c496c77b7ca0d2b200a6376c0d71ffed57ca42c93',
    'vendor-los24-a-initialize.img': 'fde73616cf59ca2e3697db084e7a5ff15cd37d6d25d10312b57225966a2be14d',
    'dtbo.img': common.DTBO_PIN,
}
SCRIPT = 'bin/a9-mark-successful.sh'
RC = 'etc/init/init.a9-mark-successful.rc'
CONTEXTS = 'etc/selinux/vendor_file_contexts'


def changes(read):
    return persistent.mark_successful_changes(read(CONTEXTS))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    out = a.out.resolve()
    guard.require(out.parent == OUT and out.name.startswith('r51-') and not out.exists(),
                  'fresh r51-* directory under '+str(OUT)+' required')
    guard.require(shutil.disk_usage(out.parent).free >= 15*1024**3+3*1024**3,
                  '15GiB floor plus 3GiB scratch required')
    _, manifest = plan.bundle(SOURCE, ready=True)
    for name, pin in PINS.items():
        guard.require(common.sha(SOURCE/name) == pin, 'R47 input differs: '+name)
    guard.check(SOURCE/plan.A_IMAGES['boot_a'])
    os.umask(0o077)
    out.mkdir()
    for name in ('boot-los24-a-persistent.img', 'dtbo.img'):
        shutil.copyfile(SOURCE/name, out/name)
    meta = common.load('mark_successful_meta', common.REPO/'scripts/mainline/android/refresh-integrated-vendor.py')
    for name, label in [(plan.A_IMAGES['vendor_a'], 'mount-only'), (plan.INIT_NAME, 'initialize')]:
        base = SOURCE/name
        read = lambda path: common.read(base, path)
        payload = changes(read)
        # No HAL replacement, linker override, storage or SELinux grants.
        overrides = {path: dict(mode='0644', uid='0', gid='0',
                               label='u:object_r:vendor_file:s0') for path in (SCRIPT, RC)}
        meta.vendor_files_cache = set(meta.vendor_files(base))
        persistent.apply_vendor(base, payload, set(), out/label, meta, name, overrides=overrides)
        plan.recovery_vendor(out/name, same_fstab=True)
        for path in ('etc/init/hw/init.hlte556n.rc', 'bin/a9ml-wrapped-start.sh',
                     'etc/init/android.hardware.boot@1.1-service.rc',
                     'etc/vintf/manifest/android.hardware.boot@1.1.xml',
                     'etc/selinux/vendor_sepolicy.cil', 'etc/selinux/vendor_hwservice_contexts',
                     'etc/fstab.hlte556n', 'etc/fstab.default', 'etc/ueventd.rc'):
            data = common.read(out/name, path)
            guard.require(data == read(path), 'inherited payload changed: '+path)
            dest = out/'evidence'/label/path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        for path, data in payload.items():
            dest = out/'evidence'/label/path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        guard.require(guard.DISARM.encode() in read('etc/init/hw/init.hlte556n.rc'),
                      'R42 disarm missing')
    policy = common.load('mark_successful_policy', common.REPO/'scripts/mainline/release/boot-policy.py')
    system = Path(manifest['system']['path'])
    for name, directory in [(plan.A_IMAGES['vendor_a'], 'system-policy-check'),
                            (plan.INIT_NAME, 'initializer-policy-check')]:
        vr = lambda n: policy.image_read(out/name, n)
        sr = lambda n: policy.image_read(system, n)
        selection, _ = policy.select(sr, vr)
        guard.require(selection == 'compile', 'unexpected stale precompiled policy')
        policy.compile_policy(policy.collect(sr, vr), out/directory, common.LOS/'out/host/linux-x86/bin/secilc')
        guard.require(common.sha(out/directory/'policy') == common.sha(SOURCE/directory/'policy'),
                      'unchanged policy does not match R47')
    result = copy.deepcopy(manifest)
    result.update(images={n: dict(sha256=common.sha(out/n), size=(out/n).stat().st_size) for n in PINS},
                  install_ready=False, offline_ready=False, runtime_qualified=False,
                  pending=['Exact tuple VINTF and namespace/symbol checks pending'],
                  parent_bundle=dict(path=str(SOURCE), images=PINS), phone_access=False,
                  mark_successful=dict(protocol='qti-bootctl-after-boot-completed-v1',
                      changed_files=list(payload), client='/system/bin/bootctl',
                      service='a9ml_mark_successful', timeout_seconds=30,
                      selinux='existing a9ml_rootsh client and stock hal_bootctl_default; no new grants',
                      script_sha256=common.sha(persistent.HERE/'mark-successful.sh'),
                      rc_sha256=common.sha(persistent.HERE/'init.a9-mark-successful.rc')))
    (out/'MANIFEST.json').write_text(json.dumps(result, indent=2)+'\n')
    for name, record in result['images'].items():
        (out/(name+'.sha256')).write_text(record['sha256']+'  '+name+'\n')
    guard.check(out/plan.A_IMAGES['boot_a'])
    for name, pin in PINS.items():
        guard.require(common.sha(SOURCE/name) == pin, 'immutable R47 input changed: '+name)
    print(json.dumps(dict(bundle=str(out), images=result['images'], runtime_qualified=False), indent=2))


if __name__ == '__main__':
    main()

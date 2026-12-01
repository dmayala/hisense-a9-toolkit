#!/usr/bin/env python3
"""Offline R53 native AIDL BootControl derivative of the exact R51 bundle."""
import argparse
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess as sp

import aidl_bootctl as aidl
import boot_guard as guard
import make_a_ram as common
import make_persistent as persistent
import persistent_plan as plan

SOURCE = Path('/home/user/A9-build/los24/kenpachi-r51/r51-img35-mark-successful')
OUT = Path('/home/user/A9-build/los24/kenpachi-r53')
PINS = {
    'boot-los24-a-persistent.img': 'dcf420b40ea1b293d24d635a3c2b681994b6bf4590f1e85035b6559a286d38d9',
    'vendor-los24-a-persistent.img': '390caa3f87b58539d2a5781e2c2b4608cbdaffa821d8f28aab71957d0940843c',
    'vendor-los24-a-initialize.img': '9f2bcf696047446fc754fe2e1aa31172bf471c2c9cc5002758a43acc9cf10430',
    'dtbo.img': common.DTBO_PIN,
}
SCRIPT = 'bin/a9-mark-successful.sh'
RC = 'etc/init/init.a9-mark-successful.rc'
CONTEXTS = 'etc/selinux/vendor_file_contexts'


def changes(read, files):
    changes, removals = aidl.changes(read, files)
    changes[SCRIPT] = (persistent.HERE/'mark-successful.sh').read_bytes()
    changes[RC] = (persistent.HERE/'init.a9-mark-successful.rc').read_bytes()
    return changes, removals


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--payload', type=Path, default=aidl.DEFAULT_PAYLOAD)
    a = ap.parse_args()
    out = a.out.resolve()
    guard.require(out.parent == OUT and out.name.startswith('r53-') and not out.exists(),
                  'fresh r53-* directory under '+str(OUT)+' required')
    guard.require(shutil.disk_usage(out.parent).free >= 15*1024**3+3*1024**3,
                  '15GiB floor plus 3GiB scratch required')
    _, manifest = plan.bundle(SOURCE, ready=True)
    for name, pin in PINS.items():
        guard.require(common.sha(SOURCE/name) == pin, 'R51 input differs: '+name)
    guard.check(SOURCE/plan.A_IMAGES['boot_a'])
    os.umask(0o077)
    out.mkdir()
    for name in ('boot-los24-a-persistent.img', 'dtbo.img'):
        shutil.copyfile(SOURCE/name, out/name)
    meta = common.load('mark_successful_meta', common.REPO/'scripts/mainline/android/refresh-integrated-vendor.py')
    files = aidl.payload(a.payload)
    for name, label in [(plan.A_IMAGES['vendor_a'], 'mount-only'), (plan.INIT_NAME, 'initialize')]:
        base = SOURCE/name
        read = lambda path: common.read(base, path)
        payload, removals = changes(read, files)
        # Native CAF QTI HAL; existing GPT policy/storage/deadline retained.
        overrides = {path: dict(mode='0644', uid='0', gid='0',
                               label='u:object_r:vendor_file:s0') for path in (SCRIPT, RC)}
        overrides.update(aidl.metadata(payload))
        meta.vendor_files_cache = set(meta.vendor_files(base))
        persistent.apply_vendor(base, payload, removals, out/label, meta, name, overrides=overrides, directories=aidl.DIRECTORIES)
        plan.recovery_vendor(out/name, same_fstab=True)
        for path in ('bin/a9ml-wrapped-start.sh',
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
                      'unchanged policy does not match R51')
    result = copy.deepcopy(manifest)
    result.update(images={n: dict(sha256=common.sha(out/n), size=(out/n).stat().st_size) for n in PINS},
                  install_ready=False, offline_ready=False, runtime_qualified=False,
                  pending=['Exact tuple VINTF and namespace/symbol checks pending'],
                  parent_bundle=dict(path=str(SOURCE), images=PINS), phone_access=False,
                  mark_successful=dict(protocol='qti-aidl-bootctl-after-boot-completed-v2',
                      changed_files=list(payload), client='/system/bin/bootctl',
                      service='a9ml_mark_successful', timeout_seconds=30,
                      selinux='existing a9ml_rootsh client and hal_bootctl_default AIDL server; no new grants',
                      script_sha256=common.sha(persistent.HERE/'mark-successful.sh'),
                      rc_sha256=common.sha(persistent.HERE/'init.a9-mark-successful.rc')))
    result['changed_files'] = sorted(set(result['changed_files']) | set(payload))
    result['removed_files'] = sorted(set(result['removed_files']) | removals)
    result['qualification_pending'] = ['Coordinator-owned AIDL discovery, slot-success readback and vold checkpoint log check']
    result['aidl_bootctl'] = dict(service='android.hardware.boot.IBootControl/default', version=1, backend='CAF QTI GPT/libboot_control_qti', payload_manifest=json.loads((a.payload/'MANIFEST.json').read_text()), runtime_qualified=False)
    (out/'MANIFEST.json').write_text(json.dumps(result, indent=2)+'\n')
    for name, record in result['images'].items():
        (out/(name+'.sha256')).write_text(record['sha256']+'  '+name+'\n')
    guard.check(out/plan.A_IMAGES['boot_a'])
    for name, pin in PINS.items():
        guard.require(common.sha(SOURCE/name) == pin, 'immutable R51 input changed: '+name)
    print(json.dumps(dict(bundle=str(out), images=result['images'], runtime_qualified=False), indent=2))


if __name__ == '__main__':
    main()

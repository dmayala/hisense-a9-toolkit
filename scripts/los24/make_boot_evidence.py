#!/usr/bin/env python3
"""Render an R42 deadline/logger derivative of the frozen R38 img35 bundle.

No phone I/O, kernel compilation, initialization or edits to the input bundle.
"""
import argparse
import copy
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess as sp

import boot_guard as guard
import make_a_ram as common
import make_persistent as persistent
import persistent_plan as plan

PINS = {
    'boot-los24-a-persistent.img': '1d467251035e51356b1b7b656cd8c47ade33a847d60feae95ca8a7f4e20ad8a3',
    'vendor-los24-a-persistent.img': '35a84644b5b4f420870eaa82bbbe5944aa7ca375aa468a791c87b9a4a1354279',
    'vendor-los24-a-initialize.img': '10dcb25998d9fb633eba182a4d27467561b39a3f0f45e79ddb6acdcb2b3977a7',
    'dtbo.img': common.DTBO_PIN,
}
KERNEL_PIN = guard.KERNEL_PIN


def boot_image(raw, logger):
    parts = guard.components(raw)
    guard.require(guard.digest(parts[0]) == KERNEL_PIN, 'renderer requires exact dev14 mainline kernel')
    old = guard.records(gzip.decompress(parts[1]))
    payloads = {n: d for n, f, d in old}
    guard.require(guard.MARKER not in payloads and all(n in payloads for n in
                  ('init', 'init.android', 'a9-mainline-logger')), 'expected original logger shim')
    marker = dict(protocol=guard.PROTOCOL, seconds=guard.SECONDS, target='bootloader',
                  kernel_sha256=KERNEL_PIN, log_directory='/kdebuginfo/los24',
                  payload_sha256={n: guard.digest(logger if n == 'a9-mainline-logger' else payloads[n])
                                  for n in ('init', 'init.android', 'a9-mainline-logger')})
    items = [(n, f, logger if n == 'a9-mainline-logger' else d) for n, f, d in old]
    fields = [0]*13
    fields[0], fields[1], fields[4] = max(f[0] for _, f, _ in old)+1, 0o100600, 1
    items.append((guard.MARKER, fields, (json.dumps(marker, indent=2)+'\n').encode()))
    parts[1] = gzip.compress(guard.pack_records(items), mtime=0)
    header = bytearray(raw[:4096])
    tokens = (raw[64:576].split(b'\0')[0]+b' '+raw[608:1632].split(b'\0')[0]).decode().split()
    overrides = {'a9_deadline': str(guard.SECONDS), 'qcom_pon.beacon': '2',
                 'androidboot.init_fatal_reboot_target': 'bootloader',
                 'qcom_scm.download_mode': '0', 'androidboot.a9_deadline': 'r42'}
    # Keep all critical arguments in the primary field: some ABL paths ignore extra_cmdline.
    critical = [k+'='+v for k, v in overrides.items()] + [
        'androidboot.slot_suffix=_a', 'androidboot.hardware=hlte556n', 'qcom_ice.use_wrapped_keys=1']
    tokens = critical+[t for t in tokens if t.split('=', 1)[0] not in overrides and t not in critical]
    primary, extra = [], []
    for token in tokens:
        (primary if len(' '.join(primary+[token]).encode()) <= 511 else extra).append(token)
    guard.require(all(t in primary for t in critical) and len(' '.join(extra)) < 1024, 'cmdline overflow')
    header[64:576] = ' '.join(primary).encode().ljust(512, b'\0')
    header[608:1632] = ' '.join(extra).encode().ljust(1024, b'\0')
    digest = hashlib.sha1()
    body = bytearray()
    for field, data in zip((8, 16, 24, 1632, 1648), parts):
        if field == 1632:
            struct.pack_into('<Q', header, 1636, 4096+len(body))
        struct.pack_into('<I', header, field, len(data))
        digest.update(data)
        digest.update(struct.pack('<I', len(data)))
        body += data
        body += bytes(-len(body) % 4096)
    header[576:608] = digest.digest()+bytes(12)
    return bytes(header+body), marker


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, default=Path('/share/build/los24-out/persist/r38-img35-recovery-fstab'))
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--cc', type=Path, required=True, help='existing ARM64 static musl compiler')
    a = p.parse_args()
    out = a.out.resolve()
    guard.require(out.parent == persistent.OUT and out.name.startswith('r42-') and not out.exists(),
                  'fresh r42-* directory under '+str(persistent.OUT)+' required')
    images, manifest = plan.bundle(a.source, ready=True)
    for name, pin in PINS.items():
        guard.require(common.sha(a.source/name) == pin, 'input bundle differs: '+name)
    os.umask(0o077)
    out.mkdir()
    logger = out/'a9-los24-logger'
    source = common.REPO/'scripts/mainline/boot-deadline/logger.c'
    argv = [str(a.cc), '-static', '-O2', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
            '-DLOGDIR="los24"', '-DA9_LOS24_LOG', str(source), '-o', str(logger)]
    with (out/'logger-build.log').open('wb') as log:
        sp.run(argv, stdout=log, stderr=sp.STDOUT, check=True)
    (out/'logger-build.json').write_text(json.dumps(dict(argv=argv, source_sha256=common.sha(source),
        compiler_sha256=common.sha(a.cc), sha256=common.sha(logger)), indent=2)+'\n')
    boot, marker = boot_image((a.source/plan.A_IMAGES['boot_a']).read_bytes(), logger.read_bytes())
    bootpath = out/plan.A_IMAGES['boot_a']
    bootpath.write_bytes(boot)
    guard.check(bootpath)
    shutil.copyfile(a.source/'dtbo.img', out/'dtbo.img')
    meta = common.load('boot_evidence_meta', common.REPO/'scripts/mainline/android/refresh-integrated-vendor.py')
    for name, label in [(plan.A_IMAGES['vendor_a'], 'mount-only'), (plan.INIT_NAME, 'initialize')]:
        base = a.source/name
        rc = common.read(base, 'etc/init/hw/init.hlte556n.rc')
        guard.require(b'/sys/module/a9_boot_deadline/parameters/boot_completed' not in rc, 'unexpected existing disarm')
        rc = rc.replace(b'on early-init\n', b'on early-init\n    write /dev/kmsg "A9_LOS24 early-init R42"\n', 1)
        rc += b'\n'+guard.DISARM.encode()
        meta.vendor_files_cache = set(meta.vendor_files(base))
        persistent.apply_vendor(base, {'etc/init/hw/init.hlte556n.rc': rc}, set(), out/label, meta, name)
        evidence = out/'evidence'/label
        for path in ('etc/fstab.hlte556n', 'etc/fstab.default', 'etc/init/hw/init.hlte556n.rc',
                     'etc/init/init.a9ml-early-adbd.rc', 'bin/a9ml-wrapped-start.sh'):
            dest = evidence/path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(common.read(out/name, path))
        plan.recovery_vendor(out/name, same_fstab=True)
    policy = common.load('boot_evidence_policy', common.REPO/'scripts/mainline/release/boot-policy.py')
    system = Path(manifest['system']['path'])
    for name, directory in [(plan.A_IMAGES['vendor_a'], 'system-policy-check'),
                            (plan.INIT_NAME, 'initializer-policy-check')]:
        inputs = policy.collect(lambda n: policy.image_read(system, n),
                                lambda n: policy.image_read(out/name, n))
        policy.compile_policy(inputs, out/directory, common.LOS/'out/host/linux-x86/bin/secilc')
    ram = guard.records(gzip.decompress(guard.components(boot)[1]))
    evidence = out/'evidence/ramdisk'
    evidence.mkdir(parents=True)
    for name, fields, data in ram:
        if name in ('fstab.hlte556n', guard.MARKER):
            (evidence/name).write_bytes(data)
    result = copy.deepcopy(manifest)
    result.pop('boot_only_changed_byte_offset', None)
    result.update(images={name: dict(sha256=common.sha(out/name), size=(out/name).stat().st_size) for name in PINS},
                  install_ready=False, offline_ready=False,
                  pending=['Exact tuple VINTF and namespace/symbol checks pending'],
                  runtime_qualified=False, parent_bundle=dict(path=str(a.source.resolve()), images=PINS),
                  boot_deadline=marker, phone_access=False)
    (out/'MANIFEST.json').write_text(json.dumps(result, indent=2)+'\n')
    for name, record in result['images'].items():
        (out/(name+'.sha256')).write_text(record['sha256']+'  '+name+'\n')
    with (out/'abl-check.log').open('wb') as log:
        sp.run([str(common.REPO/'scripts/abl-check.sh'), str(bootpath), 'boot', '--dtbo', str(out/'dtbo.img'), '--json'],
               stdout=log, stderr=sp.STDOUT, check=True)
    for name, pin in PINS.items():
        guard.require(common.sha(a.source/name) == pin, 'immutable input changed')
    print(json.dumps(dict(bundle=str(out), images=result['images'], boot_deadline=marker), indent=2))


if __name__ == '__main__':
    main()

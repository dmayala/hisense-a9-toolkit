#!/usr/bin/env python3
"""Offline RC1-G boot/vendor variant; no flashing, device access or root mount.

Requires the successful two-pass build/ABI comparison. Replaces the 103 modules,
two stale kernel hash markers and the boot guard's descriptive kernel digest.
Removes the R7 vendor trial-completion action and trial boot arguments.
Replaces the duplicate vendor /data/misc mkdir by Byakuya 222f599f's comment;
platform post-fs-data creates the encrypted parent.
Other userspace services, arguments, policy and DT property bytes persist.
The new kernel/module tuple still requires runtime qualification.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess as sp
import sys

sys.dont_write_bytecode = True
from common import boot_parts, cpio, pack_cpio, repack_boot, sha, write
from release_policy import clean_header, check_ramdisk, verify_package, check_tuple_result, release_vendor_init

HERE = Path(__file__).resolve().parent
R7_BOOT = '56c0bd8466dbc2ab93d70347c4e1d7b7120216b327a1aa26df990e4c9cc9783f'
R7_VENDOR = 'f1ed101dabb9438e1303c20d32893e1c3efc741cd426010b55d5d18dbb3f8be1'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--build-result', type=Path, required=True)
    ap.add_argument('--boot', type=Path, required=True)
    ap.add_argument('--vendor', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    args.out = args.out.resolve()
    if args.out.exists() or any(c.isspace() for c in str(args.out)):
        ap.error('fresh output directory without whitespace required by debugfs batch format')
    result = json.loads(args.build_result.read_text())
    check_tuple_result(result)
    if sha(args.boot) != R7_BOOT or sha(args.vendor) != R7_VENDOR:
        ap.error('the pinned R7 base tuple is required')
    first = result['runs'][0]
    package = Path(first['attempt'])/'package'
    for run in result['runs']:
        native=Path(run['attempt'])/'package'
        for relative, digest in run['artifacts'].items():
            if sha(native/relative) != digest:
                ap.error('build artifact changed: '+relative)
        verify_package(native)
    args.out.mkdir(parents=True)
    new_kernel = package/'Image.gz'
    raw = args.boot.read_bytes()
    if hashlib.sha256(boot_parts(raw)[3]).hexdigest() != sha(package/'recovery_dtbo.img'):
        raise RuntimeError('rebuilt DTBO does not match selected boot recovery-DTBO')
    items = cpio(gzip.decompress(boot_parts(raw)[1]))
    check_ramdisk(items)
    release_header,removed_args=clean_header(raw)
    marker = 'a9-los24-boot-guard.json'
    original = next(data for name, fields, data in items if name == marker)
    document = json.loads(original)
    old_guard_digest = document['kernel_sha256']
    document['kernel_sha256'] = sha(new_kernel)
    edited = [(name, fields, (json.dumps(document, indent=2)+'\n').encode() if name == marker else data)
              for name, fields, data in items]
    rebuilt = cpio(pack_cpio(edited))
    if [(n, f, d) for n, f, d in rebuilt if n != marker] != [(n, f, d) for n, f, d in items if n != marker]:
        raise RuntimeError('unrequested ramdisk payload/metadata change')
    ramdisk = gzip.compress(pack_cpio(edited), mtime=0)
    boot = args.out/'boot-rc1g.img'
    boot.write_bytes(repack_boot(release_header, new_kernel.read_bytes(), (package/'a9-rc1g.dtb').read_bytes(), ramdisk))
    if clean_header(boot.read_bytes())[1]:raise RuntimeError('release boot still contains a trial argument')
    (args.out/'recovery_dtbo.img').write_bytes(boot_parts(raw)[3])
    vendor = args.out/'vendor-rc1g.img'
    sp.run(['cp', '--reflink=auto', '--sparse=always', str(args.vendor), str(vendor)], check=True)
    inputs, old_modules = args.out/'inputs', args.out/'old-modules'
    inputs.mkdir()
    old_modules.mkdir()
    with (args.out/'old-modules.log').open('wb') as log:
        sp.run(['debugfs', '-R', 'rdump /lib/modules '+str(old_modules), str(args.vendor)],
               stdout=log, stderr=sp.STDOUT, check=True)
    old_paths = {p.name: p for p in old_modules.rglob('*.ko')}
    new_paths = {p.name: p for p in (package/'modules').glob('*.ko')}
    if set(old_paths) != set(new_paths):
        raise RuntimeError('module name selection differs')
    reference = json.loads((HERE/'rc1a-r7-module-imports.json').read_text())
    for name in old_paths:
        if sha(old_paths[name]) != reference[name]['sha256']:
            raise RuntimeError('R7 base module differs: '+name)
        # The flat vendor modprobe tables remain valid only for the same graph
        # and matching rules. Report an actual change rather than retain stale tables.
        for field in ('depends', 'alias', 'softdep'):
            old = sp.check_output(['modinfo', '-F', field, str(old_paths[name])], text=True)
            new = sp.check_output(['modinfo', '-F', field, str(new_paths[name])], text=True)
            normalize = (lambda text: sorted(filter(None, text.strip().split(',')))) if field == 'depends' else (lambda text: sorted(text.splitlines()))
            if normalize(old) != normalize(new):
                raise RuntimeError('module loader metadata changed: '+name+' '+field)
    meta = runpy.run_path(str(HERE.parents[1]/'android/refresh-integrated-vendor.py'))
    changes = {'lib/modules/'+name: path for name, path in new_paths.items()}
    init_path='etc/init/hw/init.hlte556n.rc'
    original_init=sp.check_output(['debugfs','-R','cat /'+init_path,str(args.vendor)],stderr=sp.DEVNULL)
    release_init=inputs/'release-init.hlte556n.rc'
    release_init.write_bytes(release_vendor_init(original_init))
    changes[init_path]=release_init
    for name in ('lib/modules/kernel-image.sha256', 'etc/thermal-a9.kernel-image.sha256'):
        path = inputs/('kernel-pin-'+str(len(changes)))
        path.write_text(sha(new_kernel)+'\n')
        changes[name] = path
    commands, metadata = [], {}
    for index, (path, source) in enumerate(sorted(changes.items())):
        info = meta['metadata'](args.vendor, path)
        metadata[path] = info
        label = inputs/(str(index)+'.label')
        label.write_bytes(info['label'].encode()+b'\0')
        staged = inputs/(str(index)+'.payload')
        shutil.copyfile(source, staged)
        commands += ['rm /'+path, f'write {staged} /{path}',
                     f'sif /{path} mode 0{0o100000 | int(info["mode"], 8):o}',
                     f'sif /{path} uid {info["uid"]}', f'sif /{path} gid {info["gid"]}',
                     f'ea_set -f {label} /{path} security.selinux']
        for field in ('atime', 'mtime', 'ctime', 'crtime'):
            commands.append(f'sif /{path} {field} @{int(info[field], 16)}')
    batch = args.out/'apply.debugfs'
    batch.write_text('\n'.join(commands)+'\n')
    with (args.out/'apply.log').open('wb') as log:
        sp.run(['debugfs', '-w', '-f', str(batch), str(vendor)], stdout=log, stderr=sp.STDOUT, check=True)
    for path, source in changes.items():
        data = sp.check_output(['debugfs', '-R', 'cat /'+path, str(vendor)], stderr=sp.DEVNULL)
        if hashlib.sha256(data).hexdigest() != sha(source) or meta['metadata'](vendor, path) != metadata[path]:
            raise RuntimeError('vendor replacement content/metadata mismatch: '+path)
    with (args.out/'fsck.log').open('wb') as log:
        sp.run(['e2fsck', '-fn', str(vendor)], stdout=log, stderr=sp.STDOUT, check=True)
    with (args.out/'zerofree.log').open('wb') as log:
        sp.run(['zerofree', str(vendor)], stdout=log, stderr=sp.STDOUT, check=True)
    with (args.out/'fsck-final.log').open('wb') as log:
        sp.run(['e2fsck', '-fn', str(vendor)], stdout=log, stderr=sp.STDOUT, check=True)
    if sha(args.boot) != R7_BOOT or sha(args.vendor) != R7_VENDOR:
        raise RuntimeError('base input changed during assembly')
    write(args.out/'result.json', {'boot_sha256': sha(boot), 'vendor_sha256': sha(vendor),
          'kernel_Image_gz_sha256': sha(new_kernel), 'recovery_dtbo_sha256': sha(args.out/'recovery_dtbo.img'),
          'module_count': len(new_paths), 'changed_vendor_files': sorted(changes),
          'ramdisk_change': 'descriptive guard kernel digest only; no trial completion beacon',
          'vendor_init_change':'exact R7 trial-completion action removed; duplicate vendor /data/misc mkdir replaced by platform-ownership comment (222f599f); all other bytes/metadata preserved',
          'removed_trial_cmdline_arguments':removed_args,'compiled_trial_deadline_default_seconds':0,
          'ordinary_qcom_watchdog':'owner/timeout/bite and non-trial arguments retained; A9 bark panics with up to five seconds pretimeout',
          'module_policy':'new RC1-G Image and all103 new RC1-G modules paired; R7 ABI diagnostic only',
          'previous_descriptive_guard_digest': old_guard_digest,
          'metadata_preserved': metadata, 'free_blocks_zeroed': True,
          'ABL_checked': False, 'device_tested': False, 'runtime_qualified': False,
          'cleanup_owner': 'coordinator invocation; offline outputs retained, no mount or device owner'})
    print('RC1-G OFFLINE VARIANT READY: '+str(args.out/'result.json'))


if __name__ == '__main__':
    main()

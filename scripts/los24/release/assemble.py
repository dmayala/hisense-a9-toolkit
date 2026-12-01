#!/usr/bin/env python3
"""COORDINATOR ONLY: assemble RC1-A's R131-derived inputs plus RC1-B release delta.

Offline debugfs/fsck/ABL operations only. Requires actual RC1-A output hashes;
never chooses donor seeds, regenerates keys, changes signing or touches USB.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess as sp

import artifacts as a
import plain_boot
import render_vendor
import notice_policy
import public_firmware
import release_inputs


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ('boot', 'vendor', 'system'):
        ap.add_argument('--'+name, type=Path, required=True)
        ap.add_argument('--'+name+'-sha256', required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--secilc', type=Path, required=True)
    ap.add_argument('--release-inputs', type=Path)
    args = ap.parse_args()
    os.umask(0o077)
    selection_sha = a.sha(args.release_inputs) if args.release_inputs else None
    kernel = None
    if args.release_inputs:
        plan = json.loads(args.release_inputs.read_text())
        slot, kernel, _ = release_inputs.kernel_inputs(plan)
        for role in ('boot', 'vendor'):
            if getattr(args, role+'_sha256') != slot[role]['sha256']:
                ap.error('selected RC1-G input differs: '+role)
        if args.system_sha256 != plan['artifacts']['system']['sha256']:
            ap.error('selected r5 SYSTEM differs')
    expected = {}
    recipe_hash = a.recipe_identity()
    for name in ('boot', 'vendor', 'system'):
        path = getattr(args, name).resolve()
        value = getattr(args, name+'_sha256')
        if a.sha(path) != value:
            ap.error('selected input hash differs: '+name)
        expected[name] = value
    if shutil.disk_usage(args.out.parent).free < 19*1024**3:
        ap.error('retain15GiB plus4GiB assembly scratch')
    args.out.mkdir(parents=True, exist_ok=True)
    receipt = args.out/'assembly.json'
    if receipt.exists():
        record = json.loads(receipt.read_text())
        if record.get('release_inputs_sha256') != selection_sha or record.get('recipe_sha256') != recipe_hash or record['inputs'] != expected or any(a.sha(args.out/(n+'.img')) != h for n,h in record['images'].items()):
            ap.error('existing assembly differs; preserve it and select a fresh output directory')
        print('Identical completed assembly already present.')
        return
    a.raw_ext4(args.system)
    a.raw_ext4(args.vendor)
    boot, boot_report = plain_boot.transform(args.boot.read_bytes())
    _, blobs = plain_boot.unpack(boot)
    if kernel is not None:
        release_inputs.validate_boot(blobs, kernel)
    elif plain_boot.digest(blobs[0]) != a.R131_KERNEL or plain_boot.digest(blobs[3]) != a.DTBO:
        ap.error('legacy RC1-A kernel/minimal recovery DTBO differs')
    firmware_receipt=public_firmware.collect(args.out/'public-linux-firmware',require_licences=True)
    # These files are private intermediate artifacts until final validation.
    (args.out/'boot.img').write_bytes(boot)
    (args.out/'dtbo.img').write_bytes(blobs[3])
    a.save(args.out/'plain-boot.json', boot_report)
    vendor_tree = args.out/'runtime-vendor-tree'
    if not vendor_tree.exists():
        vendor_tree.mkdir()
        a.run(['debugfs', '-R', 'rdump / '+str(vendor_tree), args.vendor], args.out/'rdump-vendor.log')
    # Verify the extracted inputs against the selected image for each changed
    # file; an interrupted/stale rdump must not become an assembly input.
    changed, removed = render_vendor.changes(vendor_tree)
    firmware_names=set()
    # Only freshly downloaded, archive-verified upstream payloads are used.
    for row in public_firmware.pin()['files']:
        name=row['path'].removeprefix('vendor/')
        firmware_names.add(name)
        changed[name]=(args.out/'public-linux-firmware/files'/row['path']).read_bytes()
    for name in changed:
        if name in firmware_names:continue  # independent verified public input, not inherited vendor bytes
        if (vendor_tree/name).read_bytes() != a.image_read(args.vendor, name):
            raise ValueError('extracted vendor source differs: '+name)
    policy = a.policy_payload(args.system, args.vendor, args.out/'policy', args.secilc,
                              vendor_changes=changed)
    changed.update(policy)
    notice_files, notice_report = notice_policy.vendor_delta(vendor_tree, changed, set(removed), boot=boot)
    changed.update(notice_files)
    a.save(args.out/'notice-coverage.json', notice_report)
    release = a.load('rc1_ext4_install', a.KIT/'scripts/mainline/release/build.py')
    work = args.out/'vendor-write'
    work.mkdir(exist_ok=True)
    target = args.out/'vendor.partial.img'
    if target.exists():
        target.unlink()  # Only this invocation's disposable image copy.
    present = {n for n in removed if a.image_read(args.vendor, n) is not None}
    # New cache files inherit regular-file metadata from vendor CIL; selector
    # texts also get exact existing metadata whenever they already exist.
    templates = {n: 'etc/selinux/vendor_sepolicy.cil' for n in policy}
    templates.update({n:'firmware/regulatory.db' for n in firmware_names})
    templates.update({n: 'etc/NOTICE.xml.gz' for n in notice_files})
    release.install(args.vendor, target, changed, present, work, new_templates=templates)
    libraries = vendor_tree/'lib64/a9ml-adbd'
    if libraries.exists():
        a.run(['debugfs', '-w', '-R', 'rmdir /lib64/a9ml-adbd', target], args.out/'remove-adbd-directory.log')
        if a.image_read(target, 'lib64/a9ml-adbd') is not None:
            raise ValueError('private early-adbd library directory was not removed')
    # RC1-A scrubs its donor removals; RC1-B's later host-key/root-ADB removal
    # must also scrub newly freed blocks in this owned output image.
    runtime = a.load('rc1_runtime_scrub', a.KIT/'scripts/los24/runtime-identity/assemble.py')
    runtime.zero_free_blocks(target, args.out/'free-block-scrub.json')
    a.run(['e2fsck', '-fn', target], args.out/'vendor-fsck.log')
    target.replace(args.out/'vendor.img')
    system_copy = args.out/'system.img'
    if system_copy.exists() and a.sha(system_copy) != expected['system']:
        ap.error('existing SYSTEM copy differs')
    if not system_copy.exists():
        sp.run(['cp', '--reflink=auto', '--sparse=always', str(args.system), str(system_copy)], check=True)
    if a.sha(system_copy) != expected['system']:
        raise ValueError('SYSTEM copy hash differs')
    a.run([a.KIT/'scripts/abl-check.sh', args.out/'boot.img', 'boot',
           '--dtbo', args.out/'dtbo.img', '--json'], args.out/'abl-check.json')
    # Readback includes new cache/selector files and all ADB removals.
    for name, data in changed.items():
        if a.image_read(args.out/'vendor.img', name) != data:
            raise ValueError('assembled vendor readback differs: '+name)
    for name in present:
        if a.image_read(args.out/'vendor.img', name) is not None:
            raise ValueError('assembled vendor removal failed: '+name)
    images = {n: a.sha(args.out/(n+'.img')) for n in ('boot', 'vendor', 'system', 'dtbo')}
    a.save(receipt, {'inputs': expected, 'release_inputs_sha256': selection_sha, 'images': images, 'recipe_sha256': recipe_hash, 'changed_vendor_files': sorted(changed),
                    'public_linux_firmware':firmware_receipt,
                    'input_paths': {n: str(getattr(args, n).resolve()) for n in expected},
                    'removed_vendor_files': sorted(present), 'signing_identity_changed': False,
                    'free_blocks_scrubbed': True,
                    'combined_policy_permissive_domains': 0, 'hardware_tested': False,
                    'notice_coverage_status': notice_report['status'],
                    'final_artifact_validation': False})
    print('RC1 tuple assembled; run final artifact checks before packaging or publication.')


if __name__ == '__main__':
    main()

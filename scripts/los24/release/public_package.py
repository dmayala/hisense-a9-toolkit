#!/usr/bin/env python3
"""COORDINATOR ONLY: create a public kit without owner-supplied payloads.

This is a vendor BASE, not a bootable full vendor or public installer ZIP.
Owners restore the selected installed files locally, then run the existing
full-tuple checks and RC1-F package.py. No partition or device operations here.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import zipfile

import artifacts as a
import notice_policy
import owner_scope
import public_filesystem
import public_metadata


def prepare(args):
    if args.out.exists():
        raise ValueError('preserve prior public preparation; choose a fresh --out')
    patterns=owner_scope.identity_patterns(args.denylist,args.device_json)
    assembly = json.loads((args.images/'assembly.json').read_text())
    validation = json.loads(args.validation.read_text())
    if (validation.get('status') != 'PASS' or validation.get('notices') != 'PASS' or
        validation.get('decoded_identifier_scan')!='PASS' or
        validation.get('debug_policy') != 'PASS' or validation.get('images') != assembly['images'] or
        assembly.get('recipe_sha256') != a.recipe_identity()):
        raise ValueError('exact full tuple must pass its existing checks before public split')
    for name, digest in assembly['images'].items():
        if a.sha(args.images/(name+'.img')) != digest:
            raise ValueError('selected full tuple changed')
    args.out.mkdir(parents=True)
    tree = args.out/'private-source-tree'; tree.mkdir()
    source = args.images/'vendor.img'
    a.run([args.tools/'debugfs_static', '-R', 'rdump / '+str(tree), source], args.out/'extract-private.log')
    release = a.load('public_ext4_install', a.KIT/'scripts/mainline/release/build.py')
    removed, restore = set(), []
    value = owner_scope.catalog()
    selected_paths = {r['path'].removeprefix('vendor/') for r in value['files']}
    hashes = owner_scope.denied_hashes(value)
    for path in sorted(tree.rglob('*')):
        if not path.is_file() or path.is_symlink():
            continue
        name = str(path.relative_to(tree)); digest = a.sha(path)
        if name in selected_paths or digest in hashes:
            removed.add(name)
            restore.append({'path': name, 'sha256': digest, 'bytes': path.stat().st_size,
                            'metadata': release.metadata(source, name), 'supplied_by': 'owner-local extraction',
                            'owner_source_paths': [r['path'].removeprefix('vendor/') for r in value['files']
                                                   if digest in r['hashes']]})
    # Do not include a complete private image, target-files ZIP, OTA operation
    # stream or F installer in the public directory. Notice regeneration removes
    # owner rows from the public coverage's installed-file inventory.
    notice_files, report = notice_policy.vendor_delta(tree, {}, removed,
                                                     boot=(args.images/'boot.img').read_bytes(),public=True)
    if report['status'] != 'PASS' or any(r['status'] != 'covered' for r in report['files']):
        raise ValueError('public selected-file notice coverage incomplete')
    payload = args.out/'public'; payload.mkdir()
    work = args.out/'vendor-write'; work.mkdir()
    public_filesystem.build(source,tree,payload/'vendor-base.img',notice_files,removed,work,args.tools)
    for name in removed:
        if a.image_read(payload/'vendor-base.img', name) is not None:
            raise ValueError('owner path remains in public base: '+name)
    for name in ('boot', 'system', 'dtbo'):
        sp.run(['cp', '--reflink=auto', '--sparse=always', str(args.images/(name+'.img')),
                str(payload/(name+'.img'))], check=True)
    a.save(payload/'owner-restore.json',public_metadata.restore_manifest(assembly,
        a.sha(payload/'vendor-base.img'),a.sha(owner_scope.HERE/'notices/owner-inputs.json'),restore,
        {str(p.relative_to(tree)):a.sha(p) for p in tree.rglob('*')
         if p.is_file() and not p.is_symlink() and str(p.relative_to(tree)) not in notice_policy.FILES}))
    a.save(payload/'owner-inputs.json',public_metadata.portable(value))
    # External public toolkit/device exports supply the source/recipes. Pin the
    # exact source revisions, and include only licence artifacts as supplements.
    a.save(payload/'release-scope.json', {'schema': 1, 'notices': 'PASS', 'scope': 'public base kit; owner-local completion required',
        'recipe_sha256': assembly['recipe_sha256'], 'full_vendor_redistributed': False,
        'owner_local_ota_or_installer_redistributed': False,
        'removed_files': len(removed), 'hardware_tested': False})
    source_manifest = json.loads((owner_scope.HERE/'notices/public-source-bundles.json').read_text())
    if source_manifest['files']:
        sources = payload/'corresponding-source'; sources.mkdir()
        for row in source_manifest['files']:
            source = Path(row['path'])
            if a.sha(source) != row['sha256']:
                raise ValueError('corresponding-source input changed')
            shutil.copyfile(source, sources/(row['component']+'-'+source.name))
    (payload/'README.txt').write_text('This is a public base kit. vendor-base.img is incomplete and must not be flashed.\n'
        'Run the matching public RC1-F backup/extraction tools on your own supported stock firmware.\n'
        'Use public_package.py restore with the resulting installed vendor tree. Re-run full tuple checks\n'
        'and create your RC1-F recovery installer locally. Keep those owner-local images and ZIP private.\n')
    with tempfile.TemporaryDirectory(prefix='public-gate-', dir=args.out) as temp:
        scanner = owner_scope.Scanner(temp, args.tools,patterns=patterns)
        scanner.directory(payload, 'public')
        exclusion = scanner.report()
    a.save(args.out/'public-exclusion.json', exclusion)
    if exclusion['status'] != 'PASS':
        raise ValueError('owner hash in public artifact; see public-exclusion.json')
    archive = args.out/'a9-rc1-public-base.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1, allowZip64=True) as dest:
        for path in sorted(payload.rglob('*')):
            if path.is_file():
                dest.write(path, str(path.relative_to(payload)))
    # Scan the actual distributable ZIP, not merely its staging directory.
    with tempfile.TemporaryDirectory(prefix='zip-gate-', dir=args.out) as temp:
        scanner = owner_scope.Scanner(temp, args.tools,patterns=patterns); scanner.file(archive)
        exclusion = scanner.report()
    a.save(args.out/'public-archive-exclusion.json', exclusion)
    if exclusion['status'] != 'PASS':
        raise ValueError('owner hash in final public ZIP')
    a.save(args.out/'public-package.json', {'status': 'PASS', 'notices': 'PASS',
        'owner_exclusion': 'PASS', 'decoded_identifier_scan':'PASS','fresh_public_filesystem':True, 'archive': archive.name, 'sha256': a.sha(archive),
        'scope': 'public base kit, not complete installer', 'owner_local_completion_required': True,
        'hardware_tested': False})
    print('Public base kit prepared; full vendor/installer remains owner-local.')


def restore(args):
    """Restore installed outputs with the exact recorded ext4 metadata, offline."""
    manifest = json.loads((args.public/'owner-restore.json').read_text())
    source = args.public/'vendor-base.img'
    if a.sha(source) != manifest['base_sha256'] or args.out.exists():
        raise ValueError('base differs or output exists')
    # All owner bytes must already have been extracted/transformed locally by D.
    selected = {}
    for row in manifest['files']:
        relative = Path(row['path'])
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('unsafe owner restore path')
        candidates = [args.owner_vendor/relative, *[args.owner_vendor/p for p in row['owner_source_paths']]]
        matches = [path for path in candidates if path.is_file() and not path.is_symlink()
                   and path.resolve().is_relative_to(args.owner_vendor.resolve()) and a.sha(path) == row['sha256']]
        if not matches:
            raise ValueError('owner installed output missing/different: '+row['path'])
        selected[row['path']] = matches[0]
    args.out.mkdir(parents=True)
    target = args.out/'vendor.img'
    sp.run(['cp', '--reflink=auto', '--sparse=always', str(source), str(target)], check=True)
    work = args.out/'restore'; work.mkdir()
    commands = []
    for i,row in enumerate(manifest['files']):
        name = row['path']; meta = row['metadata']
        # Stage under controlled names to keep debugfs batch syntax independent
        # of user input filenames. Parents were preserved in the base image.
        data = work/('file-'+str(i)); shutil.copyfile(selected[name], data)
        commands += ['write '+str(data)+' /'+name, 'sif /'+name+' mode 010'+meta['mode'],
                     'sif /'+name+' uid '+meta['uid'], 'sif /'+name+' gid '+meta['gid']]
        if meta['label']:
            label = work/('label-'+str(i)); label.write_bytes(meta['label'].encode()+b'\0')
            commands += ['ea_set -f '+str(label)+' /'+name+' security.selinux']
        for field in ('atime', 'mtime', 'ctime', 'crtime'):
            commands += [f'sif /{name} {field} @{int(meta[field],16)}',
                         f'sif /{name} {field}_extra 0x{meta[field+"_extra"]}']
    batch = work/'restore.debugfs'; batch.write_text('\n'.join(commands)+'\n')
    a.run([args.tools/'debugfs_static', '-w', '-f', batch, target], work/'restore.log')
    a.run(['e2fsck', '-fn', target], work/'fsck.log')
    for row in manifest['files']:
        content = a.image_read(target, row['path'])
        if content is None or notice_policy.digest(content) != row['sha256']:
            raise ValueError('restored owner file differs: '+row['path'])
    tree = args.out/'private-vendor-tree'; tree.mkdir()
    a.run([args.tools/'debugfs_static', '-R', 'rdump / '+str(tree), target], work/'extract.log')
    inventory = {str(p.relative_to(tree)): a.sha(p) for p in tree.rglob('*')
                 if p.is_file() and not p.is_symlink() and str(p.relative_to(tree)) not in notice_policy.FILES}
    if inventory != manifest['expected_full_file_inventory']:
        raise ValueError('restored full vendor file inventory differs')
    os.environ['A9_NOTICE_SUPPLEMENT'] = str(tree/'etc/NOTICE.rc1.tar.gz')
    notice_files, coverage = notice_policy.vendor_delta(tree, {}, set(), boot=(args.public/'boot.img').read_bytes())
    if coverage['status'] != 'PASS':
        raise ValueError('restored public/owner notice scopes differ')
    release = a.load('owner_ext4_install', a.KIT/'scripts/mainline/release/build.py')
    staged = args.out/'vendor-notices.img'
    release.install(target, staged, notice_files, set(), work)
    target.unlink(); staged.rename(target)
    for name in ('boot', 'system', 'dtbo'):
        sp.run(['cp', '--reflink=auto', '--sparse=always', str(args.public/(name+'.img')),
                str(args.out/(name+'.img'))], check=True)
    images = {name:a.sha(args.out/(name+'.img')) for name in ('boot','system','vendor','dtbo')}
    a.save(args.out/'assembly.json', {'recipe_sha256': a.recipe_identity(), 'images': images,
        'public_linux_firmware':manifest.get('public_linux_firmware'),
        'scope': 'owner-local', 'signing_identity_changed': False, 'hardware_tested': False,
        'inputs': {'vendor':manifest['base_sha256']}, 'input_paths': {'vendor':str(source.resolve())},
        'final_artifact_validation': False, 'notice_coverage_status': coverage['status']})
    a.save(args.out/'owner-local.json', {'scope': 'owner-local; never redistribute',
        'vendor_sha256': a.sha(target), 'owner_files_restored': len(manifest['files']),
        'full_tuple_checks_required': True, 'hardware_tested': False})
    print('Owner-local vendor restored. Revalidate the complete tuple before creating the private RC1-F installer.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='phase', required=True)
    build = sub.add_parser('prepare'); build.add_argument('--images', type=Path, required=True)
    build.add_argument('--validation', type=Path, required=True)
    build.add_argument('--denylist',type=Path,required=True)
    build.add_argument('--device-json',type=Path)
    local = sub.add_parser('restore'); local.add_argument('--public', type=Path, required=True)
    local.add_argument('--owner-vendor', type=Path, required=True)
    for parser in (build, local):
        parser.add_argument('--tools', type=Path, required=True)
        parser.add_argument('--out', type=Path, required=True)
    args = p.parse_args(); os.umask(0o077)
    (prepare if args.phase == 'prepare' else restore)(args)


if __name__ == '__main__':
    main()

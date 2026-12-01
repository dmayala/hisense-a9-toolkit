#!/usr/bin/env python3
"""COORDINATOR ONLY: validate the exact assembled vanilla RC1 tuple.

No image mutation, target execution, phone access or key replacement. Requires
RC1-A's actual denylist scan command; braces {boot},{vendor},{system},{out} in
that command are substituted as argv values, never interpreted by a shell.
"""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shlex
import ssl
import subprocess as sp
import zipfile

import artifacts as a
import release_inputs
import parts_properties
import debug_policy
import notice_policy
import plain_boot
import artifact_security
import public_firmware
import update_policy
import owner_scope
import tempfile


def props(tree, name):
    path = tree/name
    return dict(line.split('=', 1) for line in path.read_text().splitlines()
                if '=' in line and not line.lstrip().startswith('#')) if path.is_file() else {}


def metadata_rows(text):
    return {row['name']: row for line in text.splitlines() if line.strip()
            for row in [dict(x.split('=', 1) for x in shlex.split(line))]}


def signing(system_tree, target_files, source, tools, out):
    inventory = a.load('rc1_certificates', a.KIT/'scripts/los24/inventory_signing.py')
    baseline = json.loads((a.KIT/'runs/los24/img36-signing-inventory-r60.json').read_text())
    old = {Path(p['path']).name.replace('.capex', '.apex'): p for p in baseline['packages']}
    with zipfile.ZipFile(target_files) as archive:
        apk = metadata_rows(archive.read('META/apkcerts.txt').decode())
        apex = metadata_rows(archive.read('META/apexkeys.txt').decode())
    checks = []
    for path in sorted(system_tree.rglob('*')):
        if path.is_symlink() or not path.is_file() or path.suffix not in ('.apk', '.apex', '.capex'):
            continue
        name = path.name.replace('.capex', '.apex')
        row = (apex if path.suffix != '.apk' else apk)[name]
        cert_path = row['container_certificate'] if path.suffix != '.apk' else row['certificate']
        actual = inventory.certificates(path)
        if name in old and not old[name]['matching_source_certificates']:
            raise ValueError('publisher Google component found in vanilla build: '+name)
        if cert_path == 'PRESIGNED':
            expected = old[name]['signer_certificate_sha256']
        else:
            cert = source/cert_path
            expected = [hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()]
        if actual != expected:
            raise ValueError('installed signer differs from retained role: '+name)
        if name in old and actual != old[name]['signer_certificate_sha256']:
            raise ValueError('signing identity changed from R60: '+name)
        work = out/name
        work.mkdir(parents=True, exist_ok=True)
        a.run([tools/'apksigner', 'verify', '--verbose', '--min-sdk-version', '37', path], work/'container-signature.log')
        record = {'path': str(path.relative_to(system_tree)), 'certificates': actual}
        if path.suffix != '.apk':
            with zipfile.ZipFile(path) as outer:
                data = outer.read('original_apex') if 'original_apex' in outer.namelist() else None
                inner = zipfile.ZipFile(io.BytesIO(data)) if data is not None else outer
                key = inner.read('apex_pubkey')
                expected_key = (source/row['public_key']).read_bytes() if row['public_key'] != 'PRESIGNED' else None
                key_hash = hashlib.sha256(key).hexdigest()
                if expected_key is not None and key != expected_key:
                    raise ValueError('APEX payload key differs from source role: '+name)
                if name in old and key_hash != old[name].get('apex_payload_avb_public_key_sha256'):
                    raise ValueError('APEX payload identity changed from R60: '+name)
                if expected_key is None and name not in old:
                    raise ValueError('unclassified presigned APEX: '+name)
                payload = work/'apex_payload.img'
                a.save(work/'container.json', {'path': str(path), 'sha256': a.sha(path)})
                with inner.open('apex_payload.img') as reader, payload.open('wb') as writer:
                    import shutil
                    shutil.copyfileobj(reader, writer, 1024*1024)
                command = [tools/'avbtool', 'verify_image', '--image', payload]
                if row['private_key'] != 'PRESIGNED':
                    command += ['--key', source/row['private_key']]
                a.run(command, work/'payload-signature.log')
                record['apex_payload_key_sha256'] = key_hash
                if inner is not outer:
                    inner.close()
        checks.append(record)
    if not checks:
        raise ValueError('empty package signing inventory')
    a.save(out/'inventory.json', checks)
    return len(checks)


def vendor_signing(tree, reference, tools, out):
    """Opaque retained vendor containers keep exact bytes and embedded keys."""
    out.mkdir(parents=True, exist_ok=True)
    checked = []
    for path in sorted(tree.rglob('*')):
        if path.is_symlink() or not path.is_file() or path.suffix not in ('.apk', '.apex', '.capex'):
            continue
        name = str(path.relative_to(tree))
        original = a.image_read(reference, name)
        if original is None or hashlib.sha256(original).hexdigest() != a.sha(path):
            raise ValueError('retained vendor container changed: '+name)
        work = out/name
        work.mkdir(parents=True, exist_ok=True)
        a.run([tools/'apksigner', 'verify', '--verbose', '--min-sdk-version', '37', path], work/'container-signature.log')
        if path.suffix != '.apk':
            with zipfile.ZipFile(path) as outer:
                data = outer.read('original_apex') if 'original_apex' in outer.namelist() else None
                inner = zipfile.ZipFile(io.BytesIO(data)) if data is not None else outer
                payload = work/'apex_payload.img'
                a.save(work/'container.json', {'path': str(path), 'sha256': a.sha(path)})
                with inner.open('apex_payload.img') as reader, payload.open('wb') as writer:
                    import shutil
                    shutil.copyfileobj(reader, writer, 1024*1024)
                # Embedded key identity is anchored by byte-equality with the
                # retained input container; avbtool also verifies its signature.
                a.run([tools/'avbtool', 'verify_image', '--image', payload], work/'payload-signature.log')
                if inner is not outer:
                    inner.close()
        checked.append({'path': name, 'sha256': a.sha(path)})
    a.save(out/'inventory.json', checked)
    return len(checked)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--images', type=Path, required=True)
    ap.add_argument('--release-inputs', type=Path)
    ap.add_argument('--target-files', type=Path, required=True)
    ap.add_argument('--source', type=Path, default=Path('/share/build/los24'))
    ap.add_argument('--otatools', type=Path, required=True)
    ap.add_argument('--sepolicy-analyze', type=Path, required=True)
    ap.add_argument('--available-super-bytes', type=int, required=True,
                    help='actual bytes available for target group after preserving all other extents/metadata')
    ap.add_argument('--identity-scan-command', required=True,
                    help='RC1-A scan argv template, shell quoting accepted but no shell is used')
    ap.add_argument('--denylist',type=Path,required=True)
    ap.add_argument('--device-json',type=Path)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    os.umask(0o077)
    args.out.mkdir(parents=True, exist_ok=True)
    images = {n: args.images/(n+'.img') for n in ('boot', 'vendor', 'system', 'dtbo')}
    hashes = {n: a.sha(p) for n,p in images.items()}
    assembly = json.loads((args.images/'assembly.json').read_text())
    if assembly.get('recipe_sha256') != a.recipe_identity():
        ap.error('tuple belongs to a different release/notice recipe; select fresh assembly output')
    selection_sha = a.sha(args.release_inputs) if args.release_inputs else None
    if assembly.get('release_inputs_sha256') != selection_sha:
        ap.error('tuple belongs to a different kernel/SYSTEM selection')
    kernel = modules = None
    if args.release_inputs:
        plan = json.loads(args.release_inputs.read_text())
        _, kernel, modules = release_inputs.kernel_inputs(plan)
        if hashes['system'] != plan['artifacts']['system']['sha256']:
            ap.error('final SYSTEM differs from r5')
    if hashes != assembly['images']:
        ap.error('assembled image changed')
    firmware=assembly.get('public_linux_firmware',{}) or {}
    fw_pin=public_firmware.pin()
    if (firmware.get('status')!='PASS' or firmware.get('archive_sha256')!=fw_pin['archive_sha256'] or
        firmware.get('texts')!=fw_pin['texts'] or firmware.get('fresh_upstream_download') is not True or
        fw_pin['licence_status']!='verified-upstream-collection' or not fw_pin['texts']):
        ap.error('missing pinned public firmware acquisition/licence evidence')
    reference_vendor = Path(assembly['input_paths']['vendor'])
    if a.sha(reference_vendor) != assembly['inputs']['vendor']:
        ap.error('retained runtime-vendor input changed')
    used = sum(images[n].stat().st_size for n in ('system', 'vendor'))
    if used > 4*1024**3 or used > args.available_super_bytes:
        ap.error('SYSTEM/vendor do not fit target group while preserving other super extents')
    identifier_selection={'denylist_sha256':a.sha(args.denylist),
                          'device_json_sha256':a.sha(args.device_json) if args.device_json else None}
    done = args.out/'validation.json'
    if done.exists():
        previous = json.loads(done.read_text())
        if previous.get('identifier_selection')!=identifier_selection or previous.get('recipe_sha256') != assembly['recipe_sha256'] or previous['status'] != 'PASS' or previous.get('debug_policy') != 'PASS' or previous.get('notices') != 'PASS' or previous['images'] != hashes or previous['target_files_sha256'] != a.sha(args.target_files):
            ap.error('existing validation belongs to different artifacts')
        print('Identical artifacts already passed final offline validation.')
        return
    trees = {}
    # Fresh extraction prevents stale removed members from hiding in a retry.
    for name in ('system', 'vendor'):
        a.raw_ext4(images[name])
        a.run(['e2fsck', '-fn', images[name]], args.out/(name+'-fsck.log'))
        tree = args.out/(name+'-tree')
        if tree.exists():
            ap.error('validation extraction already exists; use fresh --out for a new check')
        tree.mkdir()
        a.run(['debugfs', '-R', 'rdump / '+str(tree), images[name]], args.out/(name+'-rdump.log'))
        trees[name] = tree
    debug_report = debug_policy.inventory(trees, images['boot'].read_bytes())
    a.save(args.out/'debug-inventory.json', debug_report)
    if debug_report['errors']:
        raise ValueError('release diagnostic policy failed: '+'; '.join(debug_report['errors']))
    artifact_security.require_init_sources(args.source)
    a.save(args.out/'property-defaults.json',artifact_security.property_defaults(trees,images['boot'].read_bytes()))
    artifact_security.reject_baked_keys(trees,images['boot'].read_bytes())
    a.save(args.out/'update-policy.json',update_policy.reject_android_updater(trees))
    expected_apex=artifact_security.installed_apex(trees,args.target_files)
    forbidden = ('etc/adb_keys', 'bin/a9ml-adbd', 'lib64/a9ml-adbd',
                 'etc/init/init.a9ml-early-adbd.rc', 'etc/a9-sensors/registry-seed.tar',
                 'etc/a9-sensors/registry.sha256', 'etc/a9-sensors/SHA256SUMS')
    for name in forbidden:
        path = trees['vendor']/name
        if path.exists() or path.is_symlink():
            raise ValueError('forbidden vendor member remains: '+name)
    # RC1-A deliberately retains empty mount points for read-only RAM binds.
    seeds = trees['vendor']/'etc/a9-wifi/seeds'
    if seeds.is_symlink() or not seeds.is_dir() or any(seeds.iterdir()):
        raise ValueError('Wi-Fi seed mount point must be an empty directory')
    bt = trees['vendor']/'etc/bluetooth/local-bd-address'
    if bt.is_symlink() or not bt.is_file() or bt.stat().st_size != 0:
        raise ValueError('BT identity mount point must be an empty regular file')
    soc = trees['vendor']/'etc/a9-sensors/soc0'
    if soc.is_symlink() or (soc.is_dir() and any(p.is_file() or p.is_symlink() for p in soc.rglob('*'))):
        raise ValueError('copied donor soc0 input remains')
    for tree in trees.values():
        for path in tree.rglob('*'):
            if path.name in ('su', 'adb_root', 'a9_eink_server', 'Updater.apk') or path.name.startswith('backuptool'):
                raise ValueError('debug/update payload remains: '+path.name)
            if path.suffix == '.pk8':
                raise ValueError('private signing-key payload remains')
            if path.name in ('PrebuiltGmsCore.apk', 'Phonesky.apk', 'GoogleServicesFramework.apk'):
                raise ValueError('bundled GApps found in vanilla candidate')
            if path.is_file() and not path.is_symlink() and path.suffix == '.rc':
                text = path.read_text()
                if '/vendor/etc/adb_keys' in text or re.search(r'^service\s+adbd\s+/vendor/', text, re.M):
                    raise ValueError('host ADB key/daemon override remains in init')
                if 'seclabel u:r:su:s0' in text:
                    raise ValueError('debug su init service remains')
    a.save(args.out/'wifi-integrity.json',artifact_security.wifi_inventory(trees['vendor']))
    boot = images['boot'].read_bytes()
    _, blobs = plain_boot.unpack(boot)
    if kernel is not None:
        release_inputs.validate_boot(blobs, kernel)
        if a.sha(images['dtbo']) != kernel['recovery_dtbo.img']:
            ap.error('selected RC1-G DTBO differs')
        actual = {p.name:a.sha(p) for p in (trees['vendor']/'lib/modules').glob('*.ko')}
        if actual != modules:
            ap.error('final vendor modules differ from paired RC1-G build')
        for name in ('lib/modules/kernel-image.sha256','etc/thermal-a9.kernel-image.sha256'):
            if (trees['vendor']/name).read_text().strip() != kernel['Image.gz']:
                ap.error('final vendor kernel marker differs')
    elif plain_boot.digest(blobs[0]) != a.R131_KERNEL or a.sha(images['dtbo']) != a.DTBO:
        ap.error('legacy R131 kernel/minimal DTBO differs')
    entries = plain_boot.read_cpio(gzip.decompress(blobs[1]))
    if not entries['init'][1].startswith(b'\x7fELF') or b'selinux_setup' not in entries['init'][1]:
        ap.error('normal Android init missing')
    if any('magisk' in n or n.startswith(('.backup', 'overlay.d')) or 'boot-guard' in n or n == 'a9-mainline-logger' for n in entries):
        ap.error('Magisk/bootstrap/trial ramdisk member remains')
    primary = boot[64:576].split(b'\0')[0].decode().split()
    flags = primary+boot[608:1632].split(b'\0')[0].decode().split()
    if not {'a9_deadline=0', 'qcom_pon.beacon=0', 'enforcing=1'}.issubset(primary):
        ap.error('primary boot field does not disable trial mechanisms and enforce SELinux')
    artifact_security.validate_boot_arguments(boot)
    # Literal set measured from the pinned R131 boot b333a7e4. This also lets
    # owner-local checks use the public base without a private old boot cache.
    if not a.R131_WATCHDOG.issubset(primary):
        ap.error('normal R131 watchdog option differs or was pushed past the ABL primary field')
    dt = a.load('rc1_fdt', a.KIT/'scripts/mainline/boot-deadline/build-idle-c2.py').fdt_properties(blobs[4])
    if any(n.endswith(('/local-bd-address', '/fitipower,vcom-millivolt')) for n in dt):
        ap.error('provisioned DT identity/calibration remains')
    if any(t.startswith(('androidboot.slot=', 'androidboot.slot_suffix=')) for t in dt.get('/chosen/bootargs', b'').decode().split()):
        ap.error('DT slot pin remains')
    a.run([a.KIT/'scripts/abl-check.sh', images['boot'], 'boot', '--dtbo', images['dtbo'], '--json'], args.out/'abl-check.json')
    # Exact fallback plus selected cache must independently query as enforcing.
    parts_properties.verify((trees['vendor']/'etc/selinux/vendor_property_contexts').read_text(),
                            (trees['vendor']/'etc/selinux/vendor_sepolicy.cil').read_text())
    policy = a.policy_payload(images['system'], images['vendor'], args.out/'policy', args.otatools/'secilc')
    selected = a.image_read(images['vendor'], 'etc/selinux/precompiled_sepolicy')
    if selected != policy['etc/selinux/precompiled_sepolicy']:
        ap.error('installed policy differs from exact final fallback compile')
    for name, value in policy.items():
        if a.image_read(images['vendor'], name) != value:
            ap.error('policy cache/selector mismatch: '+name)
    a.run([args.sepolicy_analyze, args.out/'policy/policy', 'permissive'], args.out/'permissive-domains.txt')
    if (args.out/'permissive-domains.txt').read_text().strip():
        ap.error('sepolicy-analyze reported permissive domains')
    count = signing(trees['system'], args.target_files, args.source, args.otatools, args.out/'signatures')
    count += vendor_signing(trees['vendor'], reference_vendor, args.otatools, args.out/'vendor-signatures')
    a.run([args.otatools/'avbtool', 'verify_image', '--image', images['system'],
           '--key', args.source/'external/avb/test/data/testkey_rsa2048.pem'], args.out/'system-avb.log')
    command = [x.format(**{n: str(p) for n,p in images.items()}, out=str(args.out/'identity-scan'))
               for x in shlex.split(args.identity_scan_command)]
    a.run(command, args.out/'identity-scan.log')
    patterns=owner_scope.identity_patterns(args.denylist,args.device_json)
    with tempfile.TemporaryDirectory(prefix='decoded-identity-',dir=args.out) as temp:
        scanner=owner_scope.Scanner(temp,args.otatools,patterns=patterns,owner_checks=False)
        for image in images.values(): scanner.file(image)
        privacy=scanner.report()
    a.save(args.out/'decoded-identity.json',privacy)
    if privacy['status']!='PASS' or not privacy['decoded_identifier_scan']:
        raise ValueError('decoded final-image identifier check failed; values withheld')
    a.run([args.otatools/'check_target_files_vintf', args.target_files], args.out/'vintf.log')
    a.run(['python3', a.KIT/'scripts/mainline/android/check-hal-needed.py',
           '--system-root', trees['system']/'system', '--vendor-image', images['vendor'],
           '--out', args.out/'linker'], args.out/'linker.log')
    # Run after native checks so a notice gap does not hide those results.
    os.environ['A9_NOTICE_SUPPLEMENT'] = str(trees['vendor']/'etc/NOTICE.rc1.tar.gz')
    payloads=sorted((args.out/'signatures').rglob('apex_payload.img'))+sorted((args.out/'vendor-signatures').rglob('apex_payload.img'))
    apex_count=artifact_security.require_apex_payloads(expected_apex,payloads)
    notice_report = {'status': 'INCOMPLETE', 'errors': []}
    for name, check in (
        ('system', lambda: notice_policy.verify_system(trees['system'], args.target_files)),
        ('vendor', lambda: notice_policy.verify_vendor(trees['vendor'])),
        ('boot', lambda: notice_policy.verify_boot(images['boot'].read_bytes(), trees['vendor'])),
        ('apex', lambda: notice_policy.verify_apex_notices(
            payloads, args.otatools)),
    ):
        try:
            notice_report[name] = check()
        except (ValueError, OSError, KeyError) as error:
            notice_report['errors'].append(name+': '+str(error))
    notice_report['status'] = 'FAIL' if notice_report['errors'] else 'PASS'
    a.save(args.out/'notices.json', notice_report)
    # apexd imports rc files from mounted payloads after activation. Inspect the
    # exact signed containers extracted by deapexer, including EROFS/CAPEX.
    apex_rc = {}
    for folder in (args.out/'signatures', args.out/'vendor-signatures'):
        for path in folder.rglob('notice-tree/**/*.rc'):
            if path.is_file() and not path.is_symlink():
                tree = next(parent for parent in path.parents if parent.name == 'notice-tree')
                name = tree.parent.name.removesuffix('.apex').removesuffix('.capex')
                apex_rc['/apex/'+name+'/'+str(path.relative_to(tree))] = path.read_text()
    debug_report = debug_policy.inventory(trees, images['boot'].read_bytes(), extra_rc=apex_rc)
    debug_report['apex_init_files_inspected'] = len(apex_rc)
    artifact_security.reject_baked_keys(trees,images['boot'].read_bytes(),extra_rc=apex_rc)
    debug_report['apex_init_inventory_complete'] = len(notice_report.get('apex',[]))==apex_count and apex_count>0
    if not debug_report['errors'] and 'apex' not in notice_report:
        debug_report['status'] = 'INCOMPLETE'
    a.save(args.out/'debug-inventory.json', debug_report)
    if debug_report['errors']:
        raise ValueError('release APEX diagnostic policy failed; see debug-inventory.json')
    if notice_report['errors']:
        raise ValueError('release NOTICE coverage failed; see notices.json')
    update_facts=update_policy.measured_facts(json.loads((args.out/'property-defaults.json').read_text()),
        json.loads((args.out/'signatures/inventory.json').read_text()))
    a.save(args.out/'validation.json', {'status': 'PASS', 'images': hashes,'update_facts':update_facts,
        'target_files_sha256': a.sha(args.target_files), 'permissive_domains': 0,
        'signed_containers_verified': count, 'signing_identity_changed': False,
        'super_target_bytes': used, 'available_super_bytes': args.available_super_bytes,
        'identity_scan_exit': 0, 'decoded_identifier_scan':'PASS','apex_payloads_verified':apex_count, 'hardware_tested': False, 'debug_policy': 'PASS', 'notices': 'PASS',
        'recipe_sha256': assembly['recipe_sha256'],
        'identifier_selection':identifier_selection,
        'debug_inventory_sha256': a.sha(args.out/'debug-inventory.json'),
        'notice_report_sha256': a.sha(args.out/'notices.json')})
    print('Final offline artifact checks PASS; hardware installation remains coordinator-owned.')


if __name__ == '__main__':
    main()

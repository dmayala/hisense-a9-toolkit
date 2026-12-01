#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build both boot8-r5 RROs from source; no shared LOS tree writes or device use.

--write-plan is read-only apart from its plan and two exact target APK copies.
Only --build compiles/signs. The coordinator runs that stage after source freeze.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import zipfile
import xml.etree.ElementTree as ET

import assemble
import inventory
from release_overlays import TARGETS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SDK = Path('/nix/store/iqyx3zkviyc1ik9snyhhw77aanc4b3zx-android-sdk-build-tools-36.0.0/libexec/android-sdk/build-tools/36.0.0')
CERT_SHA = 'a40da80a59d170caa950cf15c18c454d47a39b26989d8b640ecd745ba71bf5dc'
ANDROID = '{http://schemas.android.com/apk/res/android}'


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args], text=True).strip()


def pinned(path):
    path = Path(path).resolve()
    return {'path': str(path), 'sha256': inventory.sha(path)}


def sources():
    return {str(p.relative_to(ROOT)): inventory.sha(p)
            for p in sorted((HERE/'release-overlays').rglob('*')) if p.is_file()} | {
                str(p.relative_to(ROOT)): inventory.sha(p) for p in
                (Path(__file__), HERE/'release_overlays.py')}


def write_plan(profile_path, path):
    profile = assemble.load(profile_path)
    completion = assemble.load(profile['los']['completion'])
    archive = Path(completion['artifacts']['target_files']['path'])
    targets = path.parent/'target-apks'
    targets.mkdir(exist_ok=False)
    members = {'android': 'SYSTEM/framework/framework-res.apk',
               'com.android.settings': 'SYSTEM_EXT/priv-app/Settings/Settings.apk'}
    # Some target-files place SYSTEM_EXT below SYSTEM/system_ext instead.
    with zipfile.ZipFile(archive) as z:
        for package, member in list(members.items()):
            if member not in z.namelist() and package == 'com.android.settings':
                member = 'SYSTEM/system_ext/priv-app/Settings/Settings.apk'
                members[package] = member
            out = targets/(package+'.apk')
            out.write_bytes(z.read(member))
    los = Path(profile['los']['source'])
    tools = {name: pinned(p) for name, p in {
        'aapt2': SDK/'aapt2', 'apksigner': SDK/'lib/apksigner.jar',
        'java': Path('/home/user/A9-build/tools/jdk21/bin/java'),
        'android_jar': Path('/nix/store/ynv47k6r22z1x1062cyqvxyvxwmbv42h-android-sdk-platforms-36/libexec/android-sdk/platforms/android-36/android.jar'),
        'testkey_cert': los/'build/make/target/product/security/testkey.x509.pem',
        'testkey_pk8': los/'build/make/target/product/security/testkey.pk8',
    }.items()}
    plan = {'schema': 1, 'kind': 'a9-release-rro-plan',
            'source_root': str(ROOT), 'source_commit': git('rev-parse', 'HEAD'),
            'source_files': sources(), 'recipe_sha256': inventory.sha(Path(__file__)),
            'tools': tools, 'targets': sorted(TARGETS),
            'target_apks': {p: dict(pinned(targets/(p+'.apk')), member=m) for p, m in members.items()},
            'platform_completion': pinned(profile['los']['completion']),
            'platform_target_files': completion['artifacts']['target_files'],
            'certificate_sha256': CERT_SHA, 'overlay_policy': 'vendor',
            'overlayable_enforced': True}
    inventory.save(path, plan)


def validate_plan(plan):
    if (plan['source_root'] != str(ROOT) or plan['source_commit'] != git('rev-parse', 'HEAD')
            or plan['source_files'] != sources()
            or plan['recipe_sha256'] != inventory.sha(Path(__file__))
            or plan['targets'] != sorted(TARGETS) or plan['certificate_sha256'] != CERT_SHA
            or plan['overlay_policy'] != 'vendor' or plan['overlayable_enforced'] is not True):
        raise ValueError('release RRO plan/source scope differs')
    for item in [*plan['tools'].values(), *plan['target_apks'].values(), plan['platform_completion']]:
        if inventory.sha(Path(item['path'])) != item['sha256']:
            raise ValueError('release RRO pinned input changed: '+item['path'])
    completion = assemble.load(plan['platform_completion']['path'])
    if completion['artifacts']['target_files'] != plan['platform_target_files']:
        raise ValueError('platform target-files completion differs')
    # Bind copies to exact members of the accepted platform target-files.
    with zipfile.ZipFile(plan['platform_target_files']['path']) as z:
        for item in plan['target_apks'].values():
            if hashlib.sha256(z.read(item['member'])).hexdigest() != item['sha256']:
                raise ValueError('target APK differs from accepted platform archive')


def build(plan_path, out):
    plan = assemble.load(plan_path)
    validate_plan(plan)
    if git('status', '--porcelain'):
        raise ValueError('build requires committed clean source')
    out.mkdir(exist_ok=False)
    payloads = out/'payloads'
    payloads.mkdir()
    tools = {k: v['path'] for k, v in plan['tools'].items()}
    signing = [tools['java'], '-jar', tools['apksigner']]
    commands = []

    def run(argv, label):
        result = subprocess.run(list(map(str, argv)), capture_output=True, text=True)
        (out/(label+'.out')).write_text(result.stdout+result.stderr)
        commands.append({'argv': list(map(str, argv)), 'rc': result.returncode, 'log': label+'.out'})
        if result.returncode:
            raise ValueError('RRO command failed; see '+str(out/(label+'.out')))
        return result.stdout

    # Never bypass overlayable enforcement. These exact targets have no
    # overlayable declarations: idmap2 ResourceMapping's preinstalled vendor
    # policy applies, just as for the existing A9Jack framework overlay.
    for package, row in plan['target_apks'].items():
        output = run([tools['aapt2'], 'dump', 'overlayable', row['path']], package+'-overlayable')
        if output.strip():
            raise ValueError('target now declares overlayables: requalify vendor policy')
        dump = run([tools['aapt2'], 'dump', 'resources', row['path']], package+'-resources')
        names = ['drawable/default_wallpaper', 'drawable/default_lock_wallpaper'] if package == 'android' else ['string/config_nearby_devices_slice_uri']
        for name in names:
            if name not in dump:
                raise ValueError('required target resource absent: '+name)
    files = {}
    for target, name in TARGETS.items():
        source = HERE/'release-overlays'/name
        manifest = ET.parse(source/'AndroidManifest.xml').getroot()
        overlay = manifest.find('overlay')
        package = overlay.get(ANDROID+'targetPackage')
        assert overlay.get(ANDROID+'isStatic') == 'true'
        assert manifest.find('application').get(ANDROID+'hasCode') == 'false'
        resources = out/(name+'-resources.zip')
        unsigned = out/(name+'-unsigned.apk')
        run([tools['aapt2'], 'compile', '--no-crunch', '--dir', source/'res', '-o', resources], name+'-compile')
        run([tools['aapt2'], 'link', '-I', tools['android_jar'], '--manifest', source/'AndroidManifest.xml',
             '-o', unsigned, resources], name+'-link')
        apk = payloads/target
        apk.parent.mkdir(parents=True, exist_ok=True)
        run([*signing, 'sign', '--key', tools['testkey_pk8'], '--cert', tools['testkey_cert'],
             '--out', apk, unsigned], name+'-sign')
        certificate = run([*signing, 'verify', '--print-certs', apk], name+'-verify')
        if 'certificate SHA-256 digest: '+CERT_SHA not in certificate:
            raise ValueError('RRO must use accepted A9Jack/A9Wifi public testkey')
        with zipfile.ZipFile(apk) as z:
            if any(re.fullmatch(r'classes\d*\.dex', n) for n in z.namelist()):
                raise ValueError('resource overlay contains executable code')
        dump = run([tools['aapt2'], 'dump', 'resources', apk], name+'-dump')
        if name == 'A9SettingsNoFastPair':
            if not re.search(r'\(\)\s+""', dump):
                raise ValueError('compiled Settings resource must be the empty string')
        else:
            for resource in ('drawable/default_wallpaper', 'drawable/default_lock_wallpaper'):
                if resource not in dump:
                    raise ValueError('compiled wallpaper mapping absent: '+resource)
            pixels = HERE/'release-overlays/A9WhiteWallpaper/res/drawable-nodpi/default_wallpaper.png'
            # No PNG crunching: exact procedural white source bytes in APK.
            with zipfile.ZipFile(apk) as z:
                names = [n for n in z.namelist() if re.fullmatch(
                    r'res/drawable-(?:sw(?:600|720)dp-)?nodpi(?:-v\d+)?/default_wallpaper\.png', n)]
                if not names or any(z.read(n) != pixels.read_bytes() for n in names):
                    raise ValueError('wallpaper pixel source/configurations differ in APK')
            for qualifier in ('(nodpi)', '(sw600dp-nodpi)', '(sw720dp-nodpi)'):
                if qualifier not in dump:
                    raise ValueError('compiled wallpaper configuration absent: '+qualifier)
        files[target] = {'source': target, 'module': name, 'sha256': inventory.sha(apk)}
    validate_plan(plan)
    native = {'status': 'PASS', 'kind': 'project-standalone-native-build',
              'source_root': str(ROOT), 'source_commit': plan['source_commit'],
              'source_lock_sha256': inventory.sha(plan_path), 'recipe_sha256': plan['recipe_sha256'],
              'source_files': plan['source_files'], 'tools': plan['tools'], 'files': files,
              'target_executed': False, 'shared_sources_modified': False, 'hardware_tested': False,
              'commands': commands, 'overlay_policy': 'vendor', 'overlayable_bypass': False,
              'policy_verification': 'Exact target APKs define no overlayables; platform idmap2 preinstalled vendor fallback; no runtime idmap execution claimed',
              'certificate_sha256': CERT_SHA}
    inventory.save(out/'native-build.json', native)
    receipt = {'schema': 1, 'kind': 'project', 'status': 'PASS', 'files': files,
               'provenance': {'source_lock_sha256': inventory.sha(plan_path),
                              'recipe_sha256': plan['recipe_sha256'],
                              'native_build_receipt_sha256': inventory.sha(out/'native-build.json')}}
    inventory.save(out/'receipt.json', receipt)
    inventory.save(out/'binding.json', {'project': {'root': str(payloads),
                    'receipt': str(out/'receipt.json'), 'receipt_sha256': inventory.sha(out/'receipt.json')}})
    print('PASS: both static RROs compiled/signed/verified from frozen source')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--base-profile', type=Path)
    parser.add_argument('--write-plan', action='store_true')
    parser.add_argument('--build', type=Path)
    args = parser.parse_args()
    if args.write_plan:
        assert args.base_profile and not args.plan.exists()
        write_plan(args.base_profile, args.plan)
    elif args.build:
        build(args.plan, args.build)
    else:
        validate_plan(assemble.load(args.plan))


if __name__ == '__main__':
    main()

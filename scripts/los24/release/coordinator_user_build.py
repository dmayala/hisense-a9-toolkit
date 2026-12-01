#!/usr/bin/env python3
"""Coordinator-only vanilla user build; no device access or signing changes.

Run after merging RC1-C's device/input closure into --device-source. Both RC1-A
and RC1-C report paths must exist before consuming this candidate build.
Acquires the shared build lock, temporarily selects the frozen device snapshot
and Lineage package delta, then restores the shared source paths on exit.
The selected project is a real directory copy so Android product discovery can
find it. Retired copies and failed logs survive under source-stage for review.
The build uses relative out-rc1-user inside the AOSP tree; completed artifacts
are copied into the RC1 output only after the container build succeeds.
"""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import tarfile
import tempfile

ROOT = Path('/share/build/los24')
KIT = Path('/home/user/A9/local/rc1/toshiro/A9')
OUT = Path('/share/build/los24-rc1/toshiro')
BUILD_OUT = 'out-rc1-user'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def git(root, *args):
    return sp.check_output(['git', '-C', str(root), *args], text=True).strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--device-source', type=Path, required=True,
                    help='coordinator-integrated clean clone including RC1-B and RC1-C')
    ap.add_argument('--runtime-report', type=Path, default=Path('/home/user/A9/runs/los24/rc1a-runtime-identity.md'))
    ap.add_argument('--closure-report', type=Path, default=Path('/home/user/A9/runs/los24/rc1c-source-closure.md'))
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--clock-safe-ninja', action='store_true',
                    help='explicit skew fallback: measured NFS/Ninja canary, strict outputs, no fake clock')
    ap.add_argument('--preflight-only', action='store_true',
                    help='with --clock-safe-ninja, check clocks/disk/Ninja without swapping source or building')
    a = ap.parse_args()
    if a.preflight_only and not a.clock_safe_ninja:
        ap.error('--preflight-only requires --clock-safe-ninja')
    if not 1 <= a.jobs <= 16:
        ap.error('jobs must be1..16')
    for report in (a.runtime_report, a.closure_report):
        if not report.is_file():
            ap.error('pending RC integration input: '+str(report))
    if git(KIT, 'status', '--porcelain') or git(a.device_source, 'status', '--porcelain'):
        ap.error('freeze toolkit and integrated device source before building')
    identity = {'toolkit': git(KIT, 'rev-parse', 'HEAD'),
                'device': git(a.device_source, 'rev-parse', 'HEAD'),
                'runtime_report_sha256': sha(a.runtime_report),
                'closure_report_sha256': sha(a.closure_report),
                'variant': 'user', 'gapps': False, 'signing_identity_changed': False,
                'out_dir': BUILD_OUT}
    if a.clock_safe_ninja:
        identity['executor'] = 'ninja-strict-nfs-canary-v1'
    OUT.mkdir(parents=True, exist_ok=True)
    # A consumed successful build is reused only for identical pinned inputs.
    done = OUT/'system-build.json'
    if done.exists() and not a.preflight_only:
        previous = json.loads(done.read_text())
        if (previous['inputs'] != identity or sha(previous['system']) != previous['system_sha256'] or
                any(sha(item['path']) != item['sha256'] for item in previous['artifacts'].values())):
            ap.error('existing successful build differs; keep it and use a new output path')
        print('Identical successful vanilla user build already recorded.')
        return
    stage = OUT/'source-stage'
    stage.mkdir(exist_ok=True)
    snapshot = stage/'device'
    backup = OUT/'shared-device-before-build'
    device = ROOT/'device/hisense/hlte556n'
    lineage = ROOT/'vendor/lineage'
    common = lineage/'config/common.mk'
    patch = KIT/'scripts/los24/release/lineage-common.patch'
    owner = 'toshiro-rc1b-user-build'
    with (ROOT/'.build-lock').open('r+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if lock.read().strip() != 'free':
            ap.error('shared build lock has an owner; do not break it')
        if backup.exists() or backup.is_symlink():
            ap.error('source backup exists from earlier interruption; coordinator must inspect ownership')
        lock.seek(0); lock.truncate(); lock.write(owner+'\n'); lock.flush()
        common_before = common.read_bytes()
        swapped, patched = False, False
        installed_identity = None
        build_copy = None
        try:
            attempt = Path(tempfile.mkdtemp(prefix='device-attempt-', dir=stage))
            clock_script = None
            if a.clock_safe_ninja:
                local_free = shutil.disk_usage(KIT).free
                if local_free < 15*1024**3:
                    raise RuntimeError('need >=15 GiB free on local workspace filesystem')
                print('Local workspace free bytes: '+str(local_free), flush=True)
                clock_script = attempt/'clock_preflight.py'
                shutil.copyfile(KIT/'scripts/los24/release/clock_preflight.py', clock_script)
                sp.run([str(KIT/'scripts/los24/run.sh'), 'python3', str(clock_script),
                        '--out', str(attempt/'clock-canary')], check=True)
                if a.preflight_only:
                    print('Preflight only; source unchanged, no Android build started. Evidence: '+str(attempt))
                    return
            # Keep failure evidence and the matching immutable source snapshot.
            # The former absolute out-user remains untouched for diagnosis;
            # relative out-rc1-user is the separate, retryable build cache.
            for name in ('system-build.log', 'source-manifest.xml', 'build-inputs.json'):
                old = OUT/name
                if old.is_file():
                    shutil.copyfile(old, attempt/('previous-'+name))
            (OUT/'build-inputs.json').write_text(json.dumps(identity, indent=2)+'\n')
            # Record the original checkout's repo manifest before substituting
            # an archive snapshot without its original .git metadata.
            with (OUT/'source-manifest.xml').open('w') as manifest:
                sp.run([str(KIT/'scripts/los24/run.sh'), 'bash', '-c', 'repo manifest -r'],
                       stdout=manifest, check=True)
            if snapshot.exists():
                # A failed build may reuse its own immutable snapshot.
                marker = stage/'device-commit.txt'
                if not marker.exists() or marker.read_text().strip() != identity['device']:
                    ap.error('existing source snapshot belongs to another commit')
            else:
                snapshot.mkdir()
                archive = stage/'device.tar'
                with archive.open('wb') as output:
                    sp.run(['git', '-C', str(a.device_source), 'archive', identity['device']], stdout=output, check=True)
                with tarfile.open(archive) as files:
                    files.extractall(snapshot, filter='data')
                (stage/'device-commit.txt').write_text(identity['device']+'\n')
            # Android's product discovery does not descend into a symlinked
            # device project. Prepare a real directory before moving originals.
            build_copy = attempt/'device'
            shutil.copytree(snapshot, build_copy, symlinks=True)
            info = build_copy.lstat()
            installed_identity = (info.st_dev, info.st_ino)
            sp.run(['git', '-C', str(lineage), 'apply', '--check', str(patch)], check=True)
            sp.run(['git', '-C', str(lineage), 'apply', str(patch)], check=True)
            patched = True
            device.rename(backup)
            swapped = True
            build_copy.rename(device)
            output_dir = ROOT/BUILD_OUT
            script = stage/'build-user.sh'
            backend = ''
            just_before_build = ''
            if a.clock_safe_ninja:
                backend = '''unset NINJA_ARGS NINJA_EXTRA_ARGS SISO_EXPERIMENTS
export SOONG_NINJA=ninja
export NINJA_EXTRA_ARGS='-w missingoutfile=err -w oldoutput=err -w outputdir=err'
'''
                just_before_build = ('python3 '+shlex.quote(str(clock_script))+
                    ' --measure-only --out '+shlex.quote(str(attempt/'clock-before-build'))+'\n')
            script.write_text('''#!/usr/bin/env bash
set -euo pipefail
cd /share/build/los24
unset WITH_ADB_INSECURE A9_RELEASE_KEYS
export A9_WITH_GAPPS=false
export OUT_DIR='''+shlex.quote(BUILD_OUT)+'''\n'''+backend+'''
source build/envsetup.sh
lunch lineage_a9_gsi-cp2a-user
'''+just_before_build+'''m -j'''+str(a.jobs)+''' systemimage target-files-package otatools-package sepolicy-analyze
''')
            with (OUT/'system-build.log').open('w') as log:
                sp.run([str(KIT/'scripts/los24/run.sh'), 'bash', str(script)],
                       stdout=log, stderr=sp.STDOUT, check=True)
            image = output_dir/'target/product/generic_arm64/system.img'
            if not image.is_file():
                raise RuntimeError('build completed without SYSTEM image')
            targets = list((output_dir/'target/product/generic_arm64/obj/PACKAGING/target_files_intermediates').glob('*.zip'))
            if len(targets) != 1:
                raise RuntimeError('build must produce exactly one native target-files ZIP')
            sources = {'system': image, 'target_files': targets[0],
                'otatools': output_dir/'soong/.intermediates/build/make/tools/otatools_package/otatools-package/linux_glibc_x86_64/gen/otatools.zip',
                'sepolicy_analyze': output_dir/'host/linux-x86/bin/sepolicy-analyze'}
            for name, source in sources.items():
                if not source.is_file():
                    raise RuntimeError('build completed without required artifact: '+name)
            # A per-attempt directory preserves incomplete copies on failure and
            # cannot overwrite another candidate's completed artifacts.
            exported = attempt/'artifacts'
            exported.mkdir()
            artifacts = {}
            for name, source in sources.items():
                digest = sha(source)
                target = exported/source.name
                shutil.copy2(source, target)
                if sha(target) != digest:
                    raise RuntimeError('artifact copy hash mismatch: '+name)
                artifacts[name] = {'path': str(target), 'sha256': digest, 'bytes': target.stat().st_size}
            copied = artifacts['system']
            done.write_text(json.dumps({'inputs': identity, 'system': copied['path'],
                'system_sha256': copied['sha256'], 'bytes': copied['bytes'],
                'build_output_directory': str(output_dir), 'artifacts': artifacts,
                'final_vendor_policy_checked': False, 'final_tuple_packaged': False,
                'device_tested': False}, indent=2)+'\n')
            print('Vanilla user SYSTEM built; final combined-policy/image/package validation remains.')
        finally:
            if swapped:
                if not device.exists() and not device.is_symlink():
                    backup.rename(device)
                elif (not device.is_symlink() and device.is_dir() and
                      (device.lstat().st_dev, device.lstat().st_ino) == installed_identity):
                    if build_copy.exists() or build_copy.is_symlink():
                        raise RuntimeError('retired copy path changed; leave original backup for inspection')
                    # Retain this invocation's real copy for diagnosis. Only
                    # its exact directory inode may be moved out of the way.
                    device.rename(build_copy)
                    backup.rename(device)
                else:
                    raise RuntimeError('shared device path changed; leave backup for coordinator inspection')
            if patched:
                common.write_bytes(common_before)
            lock.seek(0)
            if lock.read().strip() != owner:
                raise RuntimeError('build lock ownership changed')
            lock.seek(0); lock.truncate(); lock.write('free\n'); lock.flush()


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Stage hash-checked public HIDL Codec2 sources for the coordinator's native build.

No fetch, build invocation, library extraction or target execution. Platform root
must be a source checkout/export qualified by the coordinator, never an out tree.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
STAGE_ROOT = 'device/hisense/hlte556n/rc1m-batch3/codec2-source'
OUTPUTS = [
    ('a9_rc1m_c2_plugin_store', 'libc2plugin_store.so', 'vendor/lib64/a9-video/libc2plugin_store.so', 'cc_library_shared'),
    ('a9_rc1m_v4l2_codec2', 'libv4l2_codec2.so', 'vendor/lib64/a9-video/libv4l2_codec2.so', 'cc_library_shared'),
    ('a9_rc1m_c2_hidl_service', 'android.hardware.media.c2@1.2-service-v4l2-64', 'vendor/bin/hw/android.hardware.media.c2@1.2-service-v4l2-64', 'cc_binary'),
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def archive_entries(archive):
    """Same Gitiles content-tree digest as the original locked source recipe."""
    entries, names, total = [], set(), 0
    with tarfile.open(archive) as tar:
        for member in tar:
            if member.isdir():
                continue
            path = PurePosixPath(member.name)
            if path.is_absolute() or '..' in path.parts or member.name in names:
                raise ValueError('unsafe or duplicate archive path: ' + member.name)
            names.add(member.name)
            if not member.isfile():
                raise ValueError('Codec2 public source export must contain regular files only')
            total += member.size
            if member.size > 8 * 1024**2 or total > 32 * 1024**2 or len(names) > 2048:
                raise ValueError('source export exceeds Codec2 source budget')
            data = tar.extractfile(member).read()
            entries.append((member.name, member.type.decode('ascii'), sha(data)))
    return entries


def tree_sha(archive):
    return sha(json.dumps(sorted(archive_entries(archive)), separators=(',', ':')).encode())


def qualify_platform(root, specification=None):
    spec = specification or json.loads((HERE / 'platform-dependencies.json').read_text())
    checked = []
    for project in spec['projects']:
        for entry in project['files']:
            name = project['project'] + '/' + entry['path']
            path = root / name
            if not path.is_file() or sha(path.read_bytes()) != entry['sha256']:
                raise ValueError('qualified public source dependency missing or changed: ' + name)
            checked.append({'path': name, 'sha256': entry['sha256'], 'role': entry['role']})
    return checked


def provider_plan(out_dir='out-rc1-user'):
    result = []
    for module, stem, target, kind in OUTPUTS:
        variant = 'android_vendor_arm64_armv8-a' + ('_shared' if kind == 'cc_library_shared' else '')
        intermediate = f'{out_dir}/soong/.intermediates/{STAGE_ROOT}/{module}/{variant}'
        result.append({'module': module, 'stem': stem, 'target': target,
                       'native_output_hint': f'{out_dir}/target/product/generic_arm64/{target}',
                       'native_intermediate_hint': f'{intermediate}/{stem}',
                       'native_metadata_hint': f'{intermediate}/meta_lic',
                       'selection': 'Resolve the unique actual arm64 provider/variant/meta_lic in the fresh native graph; these are hints, never cached proof.'})
    return result


def stage(archive, platform_root, destination):
    pins = json.loads((HERE / 'source-pins.json').read_text())
    if tree_sha(archive) != pins['source']['tree_sha256']:
        raise ValueError('public Codec2 source tree hash mismatch; acquire exact pinned public archive')
    for patch in pins['patches']:
        if sha((HERE / patch['path']).read_bytes()) != patch['sha256']:
            raise ValueError('original patch changed: ' + patch['path'])
    proofs = qualify_platform(platform_root)
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError('stage destination must be empty; do not overwrite a native build source root')
    src = destination / 'src'
    src.mkdir()
    with tarfile.open(archive) as tar:
        for member in tar:
            if member.isfile():
                path = src / member.name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(tar.extractfile(member).read())
    for entry in pins['patches']:
        patch = HERE / entry['path']
        run = subprocess.run(['patch', '--batch', '--forward', '--fuzz=0', '-p1', '-i', str(patch)],
                             cwd=src, capture_output=True, text=True)
        (destination / (patch.stem + '.log')).write_text(run.stdout + run.stderr)
        if run.returncode:
            raise ValueError('original patch replay failed: ' + patch.name)
    # Upstream service must remain HIDL1.2; filenames alone are not evidence.
    service = (src / 'service/service.cpp').read_text()
    if '<codec2/hidl/1.2/ComponentStore.h>' not in service or 'registerAsService' not in service or 'AServiceManager' in service:
        raise ValueError('pinned source does not implement the required HIDL1.2 transport')
    provenance = destination / 'provenance/blueprints'
    for blueprint in sorted(src.rglob('Android.bp')):
        copy = provenance / (str(blueprint.relative_to(src)) + '.txt')
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(blueprint, copy)
        blueprint.unlink()
    shutil.copyfile(HERE / 'Android.bp.in', destination / 'Android.bp')
    shutil.copyfile(HERE / 'MODIFICATIONS.txt', destination / 'MODIFICATIONS.txt')
    shutil.copytree(HERE / 'notices', destination / 'notices')
    for name in ['source-pins.json', 'platform-dependencies.json']:
        shutil.copyfile(HERE / name, destination / name)
    manifest = {str(p.relative_to(destination)): sha(p.read_bytes())
                for p in sorted(destination.rglob('*')) if p.is_file()}
    report = {'schema': 1, 'status': 'SOURCE_STAGED_NOT_COMPILED',
              'stage_relative_root': STAGE_ROOT, 'source': pins['source'],
              'blueprint_sha256': sha((destination / 'Android.bp').read_bytes()),
              'patches': pins['patches'], 'qualified_platform_files': proofs,
              'files': manifest, 'providers': provider_plan(),
              'functional_scope': 'All fourteen original patches, HIDL1.2, AVC/HEVC encoder and decoder/SPS/MMAP/RGB surface paths retained. Native compile/link and runtime qualification pending.',
              'closure': 'Coordinator must collect native DT_NEEDED and full source-derived transitive meta_lic/NOTICE closure. No donor cache or prebuilt fallback.'}
    (destination / 'source-stage.json').write_text(json.dumps(report, indent=2) + '\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, type=Path)
    parser.add_argument('--platform-root', required=True, type=Path)
    parser.add_argument('--dest', required=True, type=Path)
    args = parser.parse_args()
    result = stage(args.archive.resolve(), args.platform_root.resolve(), args.dest.resolve())
    print(json.dumps({'status': result['status'], 'providers': [x['module'] for x in result['providers']],
                      'source_files': len(result['files']), 'patches': len(result['patches'])}))


if __name__ == '__main__':
    main()

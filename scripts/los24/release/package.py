#!/usr/bin/env python3
"""COORDINATOR ONLY: R60-style full TWRP A/B transport, retaining current keys.

prepare grafts the exact final tuple/config onto the native user target-files.
ota requires final_check.py's PASS for those exact inputs, then runs the existing
container's OTA tools under the shared build lock. No APK/APEX re-signing, key
mapping/generation, snapshots, postinstall, device access or firmware writes.
"""
import argparse
import base64
import collections
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess as sp
import zipfile

import artifacts as a

ROOT = Path('/share/build/los24')


def kv(text):
    return dict(line.split('=', 1) for line in text.splitlines() if '=' in line)


def serialize(values):
    return ''.join(k+'='+str(v)+'\n' for k,v in sorted(values.items()))


def wire(data):
    """R60's bounded protobuf wire reader for update_metadata.proto."""
    fields, pos = collections.defaultdict(list), 0
    def varint():
        nonlocal pos
        value = shift = 0
        while pos < len(data) and shift < 70:
            byte = data[pos]; pos += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value
            shift += 7
        raise ValueError('invalid protobuf varint')
    while pos < len(data):
        tag = varint(); field, kind = tag >> 3, tag & 7
        if not field:
            raise ValueError('invalid zero protobuf field')
        if kind == 0:
            value = varint()
        elif kind in (1, 2, 5):
            length = varint() if kind == 2 else (8 if kind == 1 else 4)
            value = data[pos:pos+length]; pos += length
            if len(value) != length:
                raise ValueError('truncated protobuf field')
        else:
            raise ValueError('unsupported protobuf wire type')
        fields[field].append(value)
    return fields


def prepare(args):
    args.out.mkdir(parents=True, exist_ok=True)
    selected = json.loads((args.images/'assembly.json').read_text())
    paths = {n: args.images/(n+'.img') for n in selected['images']}
    if any(a.sha(p) != selected['images'][n] for n,p in paths.items()):
        raise ValueError('selected tuple changed before target-files assembly')
    done = args.out/'prepared.json'
    target = args.out/'rc1-target_files.zip'
    native_hash = a.sha(args.native_target_files)
    if done.exists():
        old = json.loads(done.read_text())
        if old['native_sha256'] != native_hash or old['images'] != selected['images'] or a.sha(target) != old['target_files_sha256']:
            raise ValueError('existing package preparation differs')
        print('Identical full target-files already prepared.')
        return
    inputs = args.out/'inputs'
    inputs.mkdir(exist_ok=True)
    for name, path in paths.items():
        destination = inputs/(name+'.img')
        if destination.exists() and a.sha(destination) != selected['images'][name]:
            raise ValueError('existing package input differs: '+name)
        if not destination.exists():
            sp.run(['cp', '--reflink=auto', '--sparse=always', str(path), str(destination)], check=True)
    # Direct payload operations require 4KiB blocks. Preserve all391 selected
    # meaningful DTBO bytes, padding only its unused tail as in qualified R60.
    dtbo = inputs/'dtbo.img'
    if dtbo.stat().st_size != 391 or a.sha(dtbo) != a.DTBO:
        raise ValueError('selected minimal DTBO differs')
    padded = dtbo.read_bytes()+bytes(4096-391)
    config = args.out/'vendor-config'
    config.mkdir(exist_ok=True)
    (config/'etc').mkdir(exist_ok=True)
    a.run(['debugfs', '-R', 'rdump /etc/vintf '+str(config/'etc'), paths['vendor']], args.out/'vendor-vintf-extraction.log')
    (config/'build.prop').write_bytes(a.image_read(paths['vendor'], 'build.prop'))
    dynamic = {'use_dynamic_partitions': 'true', 'dynamic_partition_list': 'system vendor',
               'super_partition_groups': 'qti_dynamic_partitions',
               'super_qti_dynamic_partitions_group_size': str(4*1024**3),
               'super_qti_dynamic_partitions_partition_list': 'system vendor',
               'super_partition_size': str(10*1024**3), 'super_metadata_device': 'super',
               'super_block_devices': 'super', 'super_super_device_size': str(10*1024**3),
               'virtual_ab': 'false'}
    partial = args.out/'rc1-target_files.partial.zip'
    with zipfile.ZipFile(args.native_target_files) as source:
        # Source APK/APEX files and certificate-role metadata are copied as-is.
        if 'IMAGES/system.img' in source.namelist():
            with source.open('IMAGES/system.img') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != selected['images']['system']:
                    raise ValueError('native target-files SYSTEM differs from selected user SYSTEM')
        info = kv(source.read('META/misc_info.txt').decode())
        for key in list(info):
            if key.startswith(('super_', 'virtual_ab', 'dynamic_partition')):
                del info[key]
        info.update(dynamic)
        info.update(ab_update='true', no_boot='true', no_recovery='true',
                    building_vendor_image='false', has_dtbo='false', has_pvmfw='false',
                    build_super_partition='false', build_super_empty_partition='false',
                    avb_building_vbmeta_image='false', build_type='user')
        info.pop('avb_boot_key_path', None)
        changes = {'META/misc_info.txt': serialize(info).encode(),
                   'META/dynamic_partitions_info.txt': serialize(dynamic).encode(),
                   'META/ab_partitions.txt': b'boot\ndtbo\nsystem\nvendor\n',
                   'META/pack_radioimages.txt': b'boot.img\ndtbo.img\nvendor.img\n',
                   'ODM/build.prop': b'# No ODM partition in this mainline tuple.\n'}
        # Retain the notice evidence with the native target-files. The same
        # complete texts travel in vendor's payload, including original bytes.
        coverage = a.image_read(paths['vendor'], 'etc/NOTICE.rc1-coverage.json')
        if coverage is not None:
            changes['META/a9-notice-coverage.json'] = coverage
        with zipfile.ZipFile(partial, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1, allowZip64=True) as dest:
            for member in source.infolist():
                if member.filename in changes or member.filename.startswith(('VENDOR/', 'RADIO/', 'IMAGES/', 'META/postinstall_config.txt')):
                    continue
                with source.open(member) as reader, dest.open(copy.copy(member), 'w', force_zip64=True) as writer:
                    shutil.copyfileobj(reader, writer, 1024*1024)
            for name, data in changes.items():
                dest.writestr(name, data)
            for path in config.rglob('*'):
                if path.is_file():
                    dest.write(path, 'VENDOR/'+str(path.relative_to(config)))
            for name in paths:
                if name == 'dtbo':
                    dest.writestr('RADIO/dtbo.img', padded)
                    dest.writestr('IMAGES/dtbo.img', padded)
                else:
                    dest.write(inputs/(name+'.img'), 'IMAGES/'+name+'.img')
                    if name != 'system':
                        dest.write(inputs/(name+'.img'), 'RADIO/'+name+'.img')
    partial.replace(target)
    # META cert roles and every original SYSTEM/APEX member are byte-preserved
    # by copy. No sign_target_files_apks invocation occurs anywhere here.
    a.save(done, {'native_sha256': native_hash, 'target_files_sha256': a.sha(target),
                 'images': selected['images'], 'dtbo_payload_sha256': hashlib.sha256(padded).hexdigest(),
                 'signing_identity_changed': False, 'gapps': False, 'hardware_tested': False})
    print('Full target-files prepared; run final_check.py on the tuple and this ZIP before ota phase.')


def validate_payload(args, package):
    prepared = json.loads((args.out/'prepared.json').read_text())
    work = args.out/'payload-validation'
    work.mkdir(exist_ok=True)
    payload = work/'payload.bin'
    with zipfile.ZipFile(package) as z:
        props = kv(z.read('payload_properties.txt').decode())
        metadata = kv(z.read('META-INF/com/android/metadata').decode())
        if metadata.get('ota-type') != 'AB' or metadata.get('pre-device') != 'HLTE556N' or metadata.get('ota-wipe') == 'yes':
            raise ValueError('OTA metadata violates the qualified recovery update contract')
        with z.open('payload.bin') as reader, payload.open('wb') as writer:
            shutil.copyfileobj(reader, writer, 1024*1024)
    with payload.open('rb') as stream:
        magic, major, length, signature_size = struct.unpack('>4sQQI', stream.read(24))
        if magic != b'CrAU' or major != 2 or length > payload.stat().st_size-24:
            raise ValueError('unsupported payload header')
        manifest = wire(stream.read(length))
    if manifest.get(12, [0])[0] != 0 or manifest.get(16, [0])[0]:
        raise ValueError('OTA must be a full nonpartial payload')
    dynamic = wire(manifest[15][0])
    if dynamic.get(2, [0])[0] or dynamic.get(3, [0])[0]:
        raise ValueError('snapshots/VABC are not qualified for RC1')
    groups = [wire(group) for group in dynamic[1]]
    if len(groups) != 1 or groups[0][1] != [b'qti_dynamic_partitions'] or groups[0][2] != [4*1024**3] or groups[0][3] != [b'system', b'vendor']:
        raise ValueError('payload dynamic group differs')
    expected = dict(prepared['images'], dtbo=prepared['dtbo_payload_sha256'])
    partitions = []
    for raw in manifest[13]:
        part = wire(raw); name = part[1][0].decode()
        if name not in expected or part.get(6) or part.get(2, [0])[0]:
            raise ValueError('unexpected partition, source dependency or postinstall')
        info = wire(part[7][0]); size = info[1][0]; digest = info[2][0].hex()
        if digest != expected[name]:
            raise ValueError('OTA payload image hash differs: '+name)
        if not {wire(op)[1][0] for op in part[8]} <= {0, 1, 6, 8}:
            raise ValueError('operation unsupported by retained TWRP')
        partitions.append((name, size, digest))
    if sorted(n for n,_,_ in partitions) != ['boot', 'dtbo', 'system', 'vendor']:
        raise ValueError('OTA partition set differs')
    if int(props['FILE_SIZE']) != payload.stat().st_size or props['FILE_HASH'] != base64.b64encode(bytes.fromhex(a.sha(payload))).decode():
        raise ValueError('payload property hash/size differs')
    with payload.open('rb') as stream:
        if int(props['METADATA_SIZE']) != 24+length or props['METADATA_HASH'] != base64.b64encode(hashlib.sha256(stream.read(24+length)).digest()).decode():
            raise ValueError('payload metadata property differs')
    paths = []
    for name, size, digest in partitions:
        path = work/(name+'.img')
        with path.open('wb') as stream:
            stream.truncate(size)
        paths.append(path)
    a.run([args.otatools/'delta_generator', '--in_file='+str(payload),
           '--partition_names='+':'.join(n for n,_,_ in partitions),
           '--new_partitions='+':'.join(map(str, paths))], args.out/'payload-reconstruction.log')
    for path, (name,_,digest) in zip(paths, partitions):
        if a.sha(path) != digest:
            raise ValueError('reconstructed full image differs: '+name)
    a.run([args.otatools/'check_ota_package_signature', ROOT/'build/make/target/product/security/testkey.x509.pem', package],
          args.out/'ota-signatures.log')
    return [{'name': n, 'bytes': s, 'sha256': h} for n,s,h in partitions]


def inside_ota(args):
    target = args.out/'rc1-target_files.zip'
    prepared = json.loads((args.out/'prepared.json').read_text())
    validation = json.loads(args.validation.read_text())
    if validation['status'] != 'PASS' or validation.get('debug_policy') != 'PASS' or validation.get('notices') != 'PASS' or validation['images'] != prepared['images'] or validation['target_files_sha256'] != a.sha(target):
        raise ValueError('final artifact validation does not describe this exact tuple/target-files')
    result = args.out/'ota.json'
    output = args.out/'a9-los24-rc1-vanilla.zip'
    if result.exists():
        old = json.loads(result.read_text())
        if old['target_files_sha256'] != a.sha(target) or a.sha(output) != old['sha256']:
            raise ValueError('completed OTA differs')
        print('Identical validated full OTA already present.')
        return
    partial = args.out/'a9-los24-rc1-vanilla.partial.zip'
    # Same already-selected test OTA key used by the qualified R60/R50 route.
    # This signs the transport envelope/payload; APK/APEX identities stay intact.
    a.run([args.otatools/'ota_from_target_files', '-v', '-k', ROOT/'build/make/target/product/security/testkey',
           '--max_threads=4', '--compressor_types=bz2', '--skip_postinstall',
           '--output_metadata_path', args.out/'ota-metadata.txt', target, partial], args.out/'ota-build.log', cwd=ROOT)
    parts = validate_payload(args, partial)
    partial.replace(output)
    a.save(result, {'sha256': a.sha(output), 'bytes': output.stat().st_size,
                   'target_files_sha256': a.sha(target), 'partitions': parts,
                   'current_test_ota_identity_retained': True, 'hardware_tested': False})
    (args.out/'SHA256SUMS').write_text(a.sha(output)+'  '+output.name+'\n'+a.sha(target)+'  '+target.name+'\n')
    print('Full TWRP OTA signatures and reconstructed payload hashes PASS; no installation performed.')


def stage_ota_recipe(stage):
    """Carry the utility's source binding into the container-visible recipe."""
    stage.mkdir(exist_ok=True)
    for name in ('package.py', 'artifacts.py'):
        shutil.copyfile(Path(__file__).with_name(name), stage/name)
    # The container wrapper does not inherit the host's A9_RELEASE_TOOLKIT.
    # Inside OTA only uses hash/run helpers; it never reads the toolkit checkout.
    a.save(stage/'integration-inputs.json', {'toolkit': {'path': str(a.KIT)}})


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('phase', choices=['prepare', 'ota'])
    ap.add_argument('--images', type=Path)
    ap.add_argument('--native-target-files', type=Path)
    ap.add_argument('--validation', type=Path)
    ap.add_argument('--out', type=Path, required=True, help='container-visible output below /share/build')
    ap.add_argument('--otatools', type=Path, required=True)
    ap.add_argument('--inside-container', action='store_true', help=argparse.SUPPRESS)
    ap.add_argument('--owner-local', action='store_true', help='complete OTA includes locally acquired stock inputs; keep private')
    args = ap.parse_args()
    os.umask(0o077)
    os.environ['A9_RELEASE_TOOLKIT'] = str(a.KIT)
    args.out = args.out.resolve()
    args.otatools = args.otatools.resolve()
    if not args.out.is_relative_to('/share/build') or not args.otatools.resolve().is_relative_to('/share/build'):
        ap.error('output and OTA tools must be container-visible below /share/build')
    if args.phase == 'prepare':
        if args.images is None or args.native_target_files is None:
            ap.error('prepare requires --images and --native-target-files')
        prepare(args)
        return
    if args.validation is None:
        ap.error('ota requires --validation')
    if not args.owner_local:
        ap.error('complete OTA is owner-local; use --owner-local or create the public base kit instead')
    os.environ['PATH'] = str(args.otatools)+os.pathsep+os.environ['PATH']
    if args.inside_container:
        inside_ota(args)
        return
    args.out.mkdir(parents=True, exist_ok=True)
    # Stage the script/shared utility, its import binding and validation report.
    stage = args.out/'recipe'
    stage_ota_recipe(stage)
    validation = args.out/'artifact-validation.json'
    if args.validation.resolve() != validation:
        shutil.copyfile(args.validation, validation)
    with (ROOT/'.build-lock').open('r+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if lock.read().strip() != 'free':
            ap.error('shared build lock has an owner')
        owner = 'toshiro-rc1b-full-ota'
        lock.seek(0); lock.truncate(); lock.write(owner+'\n'); lock.flush()
        try:
            a.run([a.KIT/'scripts/los24/run.sh', 'python3', stage/'package.py', 'ota',
                   '--inside-container', '--out', args.out, '--otatools', args.otatools,
                   '--validation', validation, '--owner-local'], args.out/'container-ota.log')
        finally:
            lock.seek(0)
            if lock.read().strip() != owner:
                raise RuntimeError('OTA build lock ownership changed')
            lock.seek(0); lock.truncate(); lock.write('free\n'); lock.flush()


if __name__ == '__main__':
    main()

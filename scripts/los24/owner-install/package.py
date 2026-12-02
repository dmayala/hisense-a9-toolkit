#!/usr/bin/env python3
"""Build an owner-local, recovery-first ZIP from a frozen vanilla RC1 tuple.

Input directory: boot.img, system.img, vendor.img, dtbo.img and vbmeta.img
(the owner's own vbmeta with verification disabled, see disable_vbmeta). No
initializer vendor: the steady vendor initializes wrapped keys itself (one phase).
No host path or firmware payload is added to source.
The matching static recovery helper must pass its self-test before packaging.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import zipfile

HERE = Path(__file__).resolve().parent
BASE = ('boot.img', 'system.img', 'vendor.img', 'dtbo.img')
EXTRA = ('vbmeta.img',)  # flashed to the destination slot only; not part of the version tuple
spec=importlib.util.spec_from_file_location('rc_update_policy',HERE.parent/'release/update_policy.py')
policy=importlib.util.module_from_spec(spec);spec.loader.exec_module(policy)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def validate_image(path):
    n = path.stat().st_size
    if not n or n % 512:
        raise ValueError('image must be nonempty and sector aligned: ' + path.name)
    with path.open('rb') as f:
        raw = f.read(4096)
    if path.name in ('system.img', 'vendor.img'):
        if raw[1080:1082] != b'\x53\xef':
            raise ValueError('raw ext4 required: ' + path.name)
    elif path.name == 'boot.img':
        if raw[:8] != b'ANDROID!' or struct.unpack_from('<II', raw, 36) != (4096, 2):
            raise ValueError('A9 v2/page4096 boot image required')
        if not struct.unpack_from('<I', raw, 1648)[0]:
            raise ValueError('boot DTB missing')
        cmdline = raw[64:576].split(b'\0')[0] + b' ' + raw[608:1632].split(b'\0')[0]
        if any(p in cmdline for p in (b'androidboot.slot_suffix=', b'a9_deadline=', b'qcom_pon.beacon=')):
            raise ValueError('slot pin or trial boot flags present')
    elif path.name == 'vbmeta.img':
        # AVB0 header, our own flags field: HASHTREE_DISABLED|VERIFICATION_DISABLED (3).
        if n > 65536 or raw[:4] != b'AVB0' or struct.unpack_from('>I', raw, 120)[0] != 3:
            raise ValueError('vbmeta must be AVB0, at most 64 KiB, flags=3 (verification disabled)')
    elif path.name == 'dtbo.img':
        # The mainline tuple requires the release's minimal DTBO, never the
        # owner's stock DTBO. It is validated with the actual ABL separately.
        magic, total, header, entry, count, offset, _, _ = struct.unpack_from('>8I', raw)
        if magic != 0xd7b7ab1e or total > n or header < 32 or entry < 32 or not 1 <= count <= 256 or offset + entry * count > total:
            raise ValueError('invalid DTBO table')
    return (digest(path), n, path.name)


def disable_vbmeta(raw):
    """Owner-local equivalent of `fastboot --disable-verity --disable-verification flash vbmeta`:
    the owner's own vbmeta with only the header flags word set to 3. This is exactly the state of
    the qualified phone (both vbmeta slots carry flags=3). The signature is intentionally left
    stale: an unlocked bootloader reports orange and continues. Nothing from the stock image is
    redistributed; the result stays on the owner's computer and phone."""
    if len(raw) < 256 or raw[:4] != b'AVB0' or struct.unpack_from('>II', raw, 4) != (1, 0):
        raise ValueError('owner vbmeta must be an AVB 1.0 image')
    return raw[:120] + struct.pack('>I', 3) + raw[124:]


def validate_helper(path):
    with path.open('rb') as f:
        raw = f.read(64)
        if len(raw) != 64 or raw[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H', raw, 18)[0] != 183:
            raise ValueError('AArch64 ELF64 recovery helper required')
        offset = struct.unpack_from('<Q', raw, 32)[0]
        size, count = struct.unpack_from('<HH', raw, 54)
        if size != 56 or not 1 <= count <= 256:
            raise ValueError('invalid helper program headers')
        f.seek(offset)
        headers = f.read(size * count)
        if len(headers) != size * count or any(struct.unpack_from('<I', headers, i * size)[0] == 3 for i in range(count)):
            raise ValueError('helper must be static (no PT_INTERP)')


def build(images, helper, output, data_id, tools_output=None, release_info=None, against=None, operation=None, public=False):
    if output.exists() or not re.fullmatch('[0-9a-f]{64}', data_id):
        raise ValueError('new output and 64-character data compatibility SHA256 required')
    if release_info is None:raise ValueError('measured release version metadata required')
    policy.validate(release_info)
    if release_info['data_id']!=data_id:raise ValueError('version/Data identity differs')
    operation=operation or ('update' if against is not None else 'fresh')
    if operation not in ('fresh','update','rollback'):
        raise ValueError('operation must be fresh, update or rollback')
    if operation!='fresh':
        if against is None:raise ValueError('exact installed source version required')
        result=policy.check(against,release_info,operation)
        if result['status']!='PASS':raise ValueError('; '.join(result['errors']))
    elif against is not None:raise ValueError('fresh is a Data transition, not an in-place update')
    validate_helper(helper)
    if public and (operation!='fresh' or against is not None):raise ValueError('the public ZIP is fresh-install only')
    if public and (images/'vbmeta.img').exists():raise ValueError('the public ZIP must not carry any vbmeta')
    names = BASE if public else BASE + EXTRA
    rows = [validate_image(images / name) for name in names]
    actual={n:dict(sha256=h,size=s) for h,s,n in rows if n in BASE}
    extra=[r for r in rows if r[2] in EXTRA]; rows=[r for r in rows if r[2] in BASE]
    if actual!=release_info['images']:raise ValueError('version metadata is for different images')
    # A data ID is the release assembler's digest of platform/shared-UID/APEX
    # signer identities, Keymaster patch identity and wrapped-FBE protocol.
    # It is never inferred from ro.build.tags or a reused OTA envelope key.
    manifest = dict(schema=1, device='HLTE556N', keys='test', gapps='none',
                    data_id=data_id, initializer=None,
                    images={n: dict(sha256=h, size=s) for h, s, n in rows+extra},version=release_info,operation=operation)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'x', compression=zipfile.ZIP_DEFLATED if public else zipfile.ZIP_STORED, compresslevel=6 if public else None, allowZip64=True) as archive:
        for name in names:
            archive.write(images / name, 'images/' + name)
        for name in ('common.sh', 'install.sh', 'owner.sh'):
            archive.write(HERE / name, 'installer/' + name)
        archive.write(helper, 'installer/a9-owner-lp')
        archive.write(HERE / 'update-binary', 'META-INF/com/google/android/update-binary')
        archive.writestr('META-INF/com/google/android/updater-script', '# Recovery shell installer; see update-binary.\n')
        archive.writestr('installer/images.tsv', ''.join(f'{h} {s} {n}\n' for h, s, n in rows))
        archive.writestr('installer/extra.tsv', ''.join(f'{h} {s} {n}\n' for h, s, n in extra))
        archive.writestr('installer/data-id', data_id + '\n')
        archive.writestr('installer/compat.tsv',policy.compatibility_tsv(release_info))
        archive.writestr('installer/steady-images.tsv',policy.images_tsv(release_info))
        archive.writestr('installer/operation',operation+'\n')
        if public:archive.writestr('installer/public','1\n')
        if against is not None:
            archive.writestr('installer/source-compat.tsv',policy.compatibility_tsv(against))
            archive.writestr('installer/source-images.tsv',policy.images_tsv(against))
        archive.writestr('release.json', json.dumps(manifest, sort_keys=True, indent=2) + '\n')
    if tools_output is not None:
        tools_output.mkdir(parents=True, exist_ok=False)
        for name in ('common.sh', 'owner.sh', 'unpack-owner.py'):
            shutil.copyfile(HERE / name, tools_output / name)
        shutil.copyfile(helper, tools_output / 'a9-owner-lp')
        (tools_output / 'a9-owner-lp').chmod(0o755)
    output.with_suffix(output.suffix + '.sha256').write_text(digest(output) + '  ' + output.name + '\n')
    return manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--images', type=Path, required=True)
    p.add_argument('--helper', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--tools-output', type=Path, required=False)
    p.add_argument('--data-id', required=True)
    p.add_argument('--release-info',type=Path,required=True,help='measured owner-local version descriptor')
    p.add_argument('--against',type=Path,help='exact installed owner-local version descriptor')
    p.add_argument('--operation',choices=['fresh','update','rollback'])
    p.add_argument('--owner-vbmeta', type=Path, help='owner backup vbmeta.img; writes images/vbmeta.img with verification disabled when absent')
    p.add_argument('--public', action='store_true', help='public ZIP: no vbmeta shipped (built on the phone from its own), confirm-file gate, fresh only')
    p.add_argument('--skip-selftest', action='store_true', help='no AArch64 runner available; the helper hash is the release pin')
    p.add_argument('--runner', nargs='+', help='AArch64 runner for the static helper, e.g. qemu-aarch64')
    a = p.parse_args()
    validate_helper(a.helper)
    runner = a.runner or ([] if platform.machine() in ('aarch64', 'arm64') else ['qemu-aarch64'])
    if not a.skip_selftest:
        subprocess.run([*runner, str(a.helper.resolve()), 'self-test'], check=True)
    if a.public and a.owner_vbmeta:p.error('--public ships no vbmeta')
    if a.owner_vbmeta and not (a.images / 'vbmeta.img').exists():
        (a.images / 'vbmeta.img').write_bytes(disable_vbmeta(a.owner_vbmeta.read_bytes()))
    build(a.images, a.helper, a.output, a.data_id, a.tools_output,
          json.loads(a.release_info.read_text()),json.loads(a.against.read_text()) if a.against else None,a.operation,a.public)
    print('Owner-local ZIP and recovery tools created. Sign using the published RC test OTA key before distribution.')


if __name__ == '__main__':
    main()

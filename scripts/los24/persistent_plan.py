#!/usr/bin/env python3
"""Host-only persistent bundle / TWRP backup validation. No device discovery."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess as sp
import xml.etree.ElementTree as ET

from aram_plan import sha

PHYSICAL = dict(kind='physical', data='/dev/block/by-name/userdata',
                metadata='/dev/block/by-name/metadata')
A_IMAGES = dict(boot_a='boot-los24-a-persistent.img', dtbo_a='dtbo.img',
                vendor_a='vendor-los24-a-persistent.img')
INIT_NAME = 'vendor-los24-a-initialize.img'
INIT_PROTOCOL = 'physical-vold-encryptFstab-once-v1'
B_PARTS = ('boot_b', 'dtbo_b', 'system_b', 'vendor_b', 'product_b', 'system_ext_b')
CACHES = {'.transforms', '.picker_transcoded', '.thumbnails'}
RECOVERY_CRYPTO = ('/bin/qseecomd', '/bin/hw/android.hardware.keymaster@4.1-service-qti')
RECOVERY_LIBS = ('libdiag.so', 'libdrmfs.so', 'libkeymasterutils.so', 'libqtikeymaster4.so')


def image_text(image, path):
    result = sp.run(['debugfs', '-R', 'cat '+path, str(image)],
                    stdout=sp.PIPE, stderr=sp.PIPE, text=True, timeout=30)
    require(result.returncode == 0, 'cannot inspect recovery vendor file: '+path)
    return result.stdout


def recovery_vendor(image, same_fstab=False):
    """Inspect the actual raw vendor candidate, not its manifest's claims."""
    ext4(image)
    fstab = image_text(image, '/etc/fstab.default') or image_text(image, '/etc/fstab.qcom')
    require(bool(fstab), 'recovery vendor lacks fstab.default/fstab.qcom: '+Path(image).name)
    if same_fstab:
        require(fstab == image_text(image, '/etc/fstab.hlte556n'), 'recovery fstab copy differs')
    rows = {r[1]: r for line in fstab.splitlines() if not line.lstrip().startswith('#')
            and len(r := line.split()) == 5}
    require('/data' in rows and '/metadata' in rows and rows['/data'][2] == 'f2fs' and
            rows['/metadata'][2] == 'ext4' and 'inlinecrypt' in rows['/data'][3].split(',') and
            all(flag in rows['/data'][4] for flag in ('fileencryption=', 'metadata_encryption=',
                                                    'wrappedkey_v0', 'keydirectory=/metadata/vold/metadata_encryption')),
            'recovery vendor fstab lacks wrapped metadata/FBE options')
    declarations = []
    for path in ('/etc/vintf/manifest.xml', '/etc/vintf/manifest/android.hardware.keymaster-qti.xml',
                 '/etc/vintf/manifest/android.hardware.keymaster@4.1-service-default-qti.xml',
                 '/etc/vintf/manifest/android.hardware.gatekeeper-qti.xml'):
        text = image_text(image, path)
        if text:
            try:
                declarations.extend(ET.fromstring(text).findall('hal'))
            except ET.ParseError as exc:
                raise ValueError('invalid recovery vendor manifest: '+path) from exc
    require(any(h.findtext('name') == 'android.hardware.keymaster' and
                h.findtext('transport') == 'hwbinder' and
                any(v.text in ('4.0', '4.1') for v in h.findall('version')) for h in declarations) and
            any(h.findtext('name') == 'android.hardware.gatekeeper' and h.findtext('transport') == 'hwbinder'
                for h in declarations), 'recovery vendor lacks keymaster/gatekeeper manifests')
    for path in (*RECOVERY_CRYPTO, '/bin/hw/android.hardware.gatekeeper@1.0-service-qti',
                 *('/lib64/'+name for name in RECOVERY_LIBS)):
        result = sp.run(['debugfs', '-R', 'stat '+path, str(image)],
                        stdout=sp.PIPE, stderr=sp.PIPE, text=True, timeout=30)
        size = re.search(r'\bSize:\s*(\d+)', result.stdout)
        require(result.returncode == 0 and 'Type: regular' in result.stdout and
                size is not None and int(size[1]) > 0,
                'recovery decrypt vendor lacks '+path+': '+Path(image).name)


def require(ok, why):
    if not ok:
        raise ValueError(why)


def record(path, rec):
    require(type(rec.get('size')) is int and rec['size'] > 0, 'positive image size required')
    require(path.is_file() and path.stat().st_size == rec['size'] and sha(path) == rec.get('sha256'),
            'file differs from hash/size: ' + path.name)
    return dict(path=str(path.resolve()), size=rec['size'], sha256=rec['sha256'])


def ext4(path):
    with Path(path).open('rb') as f:
        f.seek(1080)
        require(f.read(2) == b'\x53\xef', 'raw ext4 required (never a sparse container)')


def bundle(root, ready=False):
    m = json.loads((root/'MANIFEST.json').read_text())
    require(m.get('profile') == 'los24-a-persistent-offline', 'persistent profile required')
    require(all(m.get('storage', {}).get(k) == v for k, v in PHYSICAL.items()),
            'option A requires fixed physical userdata/metadata')
    images = {part: record(root/name, m['images'][name]) for part, name in A_IMAGES.items()}
    s = m['system']
    # R32 manifests without size can still be inspected, but cannot be installed.
    require(not ready or 'size' in s, 'SYSTEM size required; regenerate bundle')
    images['system_a'] = record(Path(s['path']), {'size': Path(s['path']).stat().st_size, **s})
    ext4(images['system_a']['path'])
    ext4(images['vendor_a']['path'])
    with Path(images['boot_a']['path']).open('rb') as f:
        raw = f.read(4096)
    require(len(raw) >= 1660 and raw[:8] == b'ANDROID!' and
            struct.unpack_from('<I', raw, 40)[0] == 2 and
            struct.unpack_from('<I', raw, 36)[0] == 4096, 'boot v2/page4096 required')
    tokens = raw[64:576].split(b'\0')[0].split()+raw[608:1632].split(b'\0')[0].split()
    require([t for t in tokens if t.startswith(b'androidboot.slot_suffix=')] ==
            [b'androidboot.slot_suffix=_a'], 'exact A boot pin required')
    if ready:
        require(m.get('install_ready') is True and m.get('pending') == [],
                'PREPARATORY bundle: matching SYSTEM/VINTF/policy/initializer not ready')
        init = m.get('initializer', {})
        require(init.get('protocol') == INIT_PROTOCOL, 'separate one-shot initializer required')
        images['initializer'] = record(root/INIT_NAME, m['images'][INIT_NAME])
        ext4(images['initializer']['path'])
        require(images['initializer']['sha256'] != images['vendor_a']['sha256'],
                'initializer must differ from steady-state mount-only vendor')
        checks = json.loads((root/'tuple-check/RESULT.json').read_text())
        require(checks.get('images') == m['images'] and checks.get('system') == m['system'] and
                checks.get('vintf', {}).get('status') == 'PASS' and
                checks.get('linkage', {}).get('status') == 'PASS',
                'exact tuple needs passing check_persistent.py VINTF/linkage results')
    return images, m


def inventory(root):
    """Paths are JSON strings: preserve spaces, newlines and empty directories."""
    require(root.is_dir(), 'internal storage copy missing')
    result = {}
    for p in sorted(root.rglob('*')):
        rel = p.relative_to(root)
        if rel.parts[0] in CACHES or rel.parts[0] == 'TWRP':
            continue
        require(not p.is_symlink(), 'symlink in saved storage')
        require(p.is_dir() or p.is_file(), 'special file in saved storage')
        result[str(rel)] = {'type': 'dir'} if p.is_dir() else {
            'type': 'file', 'size': p.stat().st_size, 'sha256': sha(p)}
    return result


def backup(root, max_age, fresh=True):
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', root.name) is not None, 'unsafe backup name')
    require(root.parent.name == 'twrp', 'backup must be under BACKUPS/twrp/NAME')
    text = (root/'reference/backup.txt').read_text()
    require('name: '+root.name in text, 'backup identity mismatch')
    dates = re.findall(r'^taken: (.+)$', text, re.M)
    require(len(dates) == 1, 'one backup timestamp required')
    taken = datetime.fromisoformat(dates[0].replace('Z', '+00:00'))
    require(taken.tzinfo is not None, 'backup time needs timezone')
    age = (datetime.now(timezone.utc) - taken).total_seconds()
    require(age >= 0 and (not fresh or age <= max_age*3600), 'backup expired or future dated')
    props = (root/'reference/props.txt').read_text()
    require('ro.boot.slot_suffix=_b' in props.splitlines(), 'backup must originate in Android B')
    for name in ('plat_mac_permissions.xml', 'packages.txt', 'packages-user.txt', 'accounts.txt',
                 'home.txt', 'appdata-counts.txt', 'twrp-path.txt'):
        require((root/'reference'/name).is_file(), 'missing B Android reference: '+name)
    require('value="platform"' in (root/'reference/plat_mac_permissions.xml').read_text(),
            'platform signer reference missing')
    # Validate every manifest entry and require coverage of ALL backup payloads.
    covered = set()
    for line in (root/'manifest.txt').read_text().splitlines():
        require(not line.startswith('\\'), 'escaped manifest paths unsupported; regenerate safely')
        match = re.fullmatch(r'([0-9a-f]{64}) [ *](.+)', line)
        require(match is not None, 'malformed backup manifest')
        rel = Path(match[2])
        require(not rel.is_absolute() and '..' not in rel.parts, 'unsafe manifest path')
        p = root/rel
        require(p.resolve().is_relative_to(root.resolve()) and not p.is_symlink(), 'unsafe backup file')
        require(p.is_file() and sha(p) == match[1], 'backup manifest digest differs')
        require(str(rel) not in covered, 'duplicate manifest entry')
        covered.add(str(rel))
    for p in root.rglob('*'):
        require(not p.is_symlink(), 'symlink in backup')
        if p.is_file() and p.relative_to(root).as_posix() not in ('manifest.txt', 'reference/backup.txt'):
            require(str(p.relative_to(root)) in covered, 'manifest omits backup file')
    archives = sorted((root/'twrp').glob('data.f2fs.win*'))
    archives = [p for p in archives if re.fullmatch(r'data\.f2fs\.win(?:[0-9]{3})?', p.name)]
    require(bool(archives), 'no TWRP Data archives')
    if len(archives) > 1 or archives[0].name != 'data.f2fs.win':
        require([p.name for p in archives] == [f'data.f2fs.win{i:03d}' for i in range(len(archives))],
                'missing multipart Data archive')
    for p in archives:
        digest = Path(str(p)+'.sha2').read_text().split()
        require(digest and digest[0] == sha(p), 'TWRP Data digest differs')
    log = root/'twrp/recovery.log'
    check_log(log.read_text(errors='replace'))
    # The saved recovery.log carries '[BACKUP COMPLETED IN N SECONDS]'; the
    # 'Backup Complete' text only reaches the twrp command's console (measured
    # in the 2026-10-14, 10-27 and 11-01 backups).
    require(re.search(r'^\[BACKUP COMPLETED IN \d+ SECONDS\]$', log.read_text(errors='replace'), re.M),
            'no completed TWRP backup log')
    return dict(name=root.name, taken=dates[0], manifest=sha(root/'manifest.txt'),
                backup_reference=sha(root/'reference/backup.txt'), internal=inventory(root/'internal'))


def check_log(text):
    # Cosmetic ZIP/Image chip fallback recorded in docs/twrp-ink-theme.md §10.
    # Match the whole known line; keep the full original log as evidence.
    # Measured 2026-11-01 on a successful B backup (TWRP 38670003107): routine
    # recovery noise, matched as whole lines. 'I:' lines are informational and
    # include archived file names such as '*-error.log'. Anything else that
    # looks like an error still refuses.
    benign = (re.compile(r"E:String resource 'image' not found\. Using default value\."),
              re.compile(r"Failed to unmount '/vendor' \(Device or resource busy\)"),
              re.compile(r"Atomic Commit failed in DisableNonMainCrtcs"),
              re.compile(r"Atomic Commit failed, rc = 0"),
              re.compile(r"Failed to read '/data/system_de/0/spblob/[0-9a-f]+\.pwd'"),
              re.compile(r"Failed to Get_Password_Data"))
    text = '\n'.join(line for line in text.splitlines()
                     if not line.startswith('I:') and not any(b.fullmatch(line) for b in benign))
    require(not re.search(r'(^E:|\b(?:error|failed|unable|corrupt)\b)', text, re.I | re.M),
            'recovery log reports error; retain recovery and inspect private evidence')


def b_reference(path):
    m = json.loads(path.read_text())
    require(set(m.get('images', {})) == set(B_PARTS), 'complete fixed B image tuple required')
    for part, r in m['images'].items():
        require(type(r.get('size')) is int and r['size'] > 0 and
                re.fullmatch('[0-9a-f]{64}', r.get('sha256', '')), 'invalid B image record: '+part)
    for part in ('system_b', 'vendor_b', 'product_b', 'system_ext_b'):
        image = m['images'][part]['readback_image']
        record(Path(image['path']), image)
        require(image['size'] == m['images'][part]['size'], 'B readback image size differs')
        sidecar = Path(image['path']+'.sha256')
        require(not sidecar.exists() or sidecar.read_text().split()[0] == image['sha256'],
                'B readback sidecar differs from frozen image hash')
    require(set(m.get('props', {})) == {'ro.build.display.id', 'ro.build.version.security_patch',
                                      'ro.build.version.sdk'}, 'B build/version/patch reference required')
    require(m.get('fresh_key_bootstrap') == 'mainline-wrapped-no-casefold',
            'B must provide the existing fresh-key initialization path')
    require(re.fullmatch('[0-9a-f]{64}', m.get('packages_uids_sha256', '')), 'B UID reference required')
    require(isinstance(m.get('files'), dict) and m['files'], 'selected B DE/CE file references required')
    for path, r in m['files'].items():
        require(re.fullmatch(r'/data/(?:user|user_de)/0/[A-Za-z0-9._/-]+', path) is not None and
                '..' not in Path(path).parts, 'selected file outside B app DE/CE')
        require(re.fullmatch('[0-9a-f]{64}', r.get('sha256', '')) and
                re.fullmatch(r'[0-9]+:[0-9]+', r.get('owner', '')) and
                re.fullmatch(r'u:object_r:[a-z0-9_]+:s0(?::c[0-9]+(?:,c[0-9]+)*)?', r.get('label', '')),
                'selected file digest/owner/SELinux categories required')
    require(any(p.startswith('/data/user/0/') for p in m['files']) and
            any(p.startswith('/data/user_de/0/') for p in m['files']), 'both DE and CE references required')
    return m

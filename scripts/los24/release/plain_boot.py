#!/usr/bin/env python3
"""Remove Magisk/bootstrap/logger from a pinned R131-derived Android v2 boot.

The runtime-identity lane must supply the final clean DT. This utility does not
sanitize DT identity or qualify a firmware tuple. Never opens a device.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import struct

from recipe import boot_commandline


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unpack(raw):
    if raw[:8] != b'ANDROID!' or struct.unpack_from('<I', raw, 40)[0] != 2:
        raise ValueError('Android v2 boot required')
    page = struct.unpack_from('<I', raw, 36)[0]
    if page != 4096:
        raise ValueError('A9 page size4096 required')
    pos, blobs = page, []
    for field in (8, 16, 24, 1632, 1648):
        size = struct.unpack_from('<I', raw, field)[0]
        if pos+size > len(raw):
            raise ValueError('truncated boot component')
        blobs.append(raw[pos:pos+size])
        pos += (size+page-1)//page*page
    return page, blobs


def read_cpio(raw):
    pos, entries = 0, {}
    while pos+110 <= len(raw):
        if raw[pos:pos+6] != b'070701':
            raise ValueError('newc archive required')
        fields = [int(raw[pos+6+i*8:pos+14+i*8], 16) for i in range(13)]
        start, end = pos+110, pos+110+fields[11]
        if fields[11] < 1 or end > len(raw) or raw[end-1] != 0:
            raise ValueError('invalid newc name')
        name = raw[start:end-1].decode()
        pos = (end+3)&~3
        data = raw[pos:pos+fields[6]]
        if len(data) != fields[6]:
            raise ValueError('truncated newc payload')
        pos = (pos+fields[6]+3)&~3
        if name == 'TRAILER!!!':
            if any(raw[pos:]): raise ValueError('unaccounted newc trailing bytes')
            return entries
        if name in entries or name.startswith('/') or '..' in Path(name).parts:
            raise ValueError('unsafe/duplicate newc path')
        entries[name] = (fields, data)
    raise ValueError('newc trailer missing')


def write_cpio(entries):
    raw = bytearray()
    records = list(entries.items())+[('TRAILER!!!', ([0]*13, b''))]
    for name, (old_fields, data) in records:
        fields = old_fields.copy()
        fields[6], fields[11], fields[12] = len(data), len(name.encode())+1, 0
        raw += b'070701'+''.join(f'{v:08x}' for v in fields).encode()+name.encode()+b'\0'
        raw += bytes(-len(raw)%4)
        raw += data
        raw += bytes(-len(raw)%4)
    raw += bytes(-len(raw)%512)
    return bytes(raw)


def plain_ramdisk(raw):
    old = read_cpio(gzip.decompress(raw))
    # The actual R131 has all of these. Requiring the Android init rather than
    # using Magisk's backup/init.xz avoids restoring the logger/trial shim.
    init = old.get('init.android')
    if init is None or not init[1].startswith(b'\x7fELF') or b'selinux_setup' not in init[1]:
        raise ValueError('bundled normal Android init not recognized')
    remove = {n for n in old if n in ('init', 'init.android', 'a9-mainline-logger',
              'a9-los24-boot-guard.json', 'debug_ramdisk') or
              n == '.backup' or n.startswith('.backup/') or
              n == 'overlay.d' or n.startswith('overlay.d/')}
    # Refuse unrelated overlays rather than silently discard another subsystem.
    allowed = {'overlay.d', 'overlay.d/sbin', 'overlay.d/a9-magisk-bootstrap.rc',
               'overlay.d/sbin/a9-magisk', 'overlay.d/sbin/a9-magisk-bootstrap.sh',
               'overlay.d/sbin/a9-magisk/busybox', 'overlay.d/sbin/a9-magisk/magiskpolicy',
               'overlay.d/sbin/init-ld.xz', 'overlay.d/sbin/magisk.xz'}
    if {n for n in remove if n.startswith('overlay.d')} - allowed:
        raise ValueError('unrecognized boot overlay requires inspection')
    new = {n: (f.copy(), d) for n, (f, d) in old.items() if n not in remove}
    new['init'] = (init[0].copy(), init[1])
    packed = write_cpio(new)
    check = read_cpio(packed)
    if check['init'][1] != init[1] or check.get('fstab.hlte556n') != old.get('fstab.hlte556n'):
        raise ValueError('normal init/fstab round trip differs')
    return gzip.compress(packed, mtime=0), sorted(remove), digest(init[1])


def transform(raw):
    page, old = unpack(raw)
    blobs = old.copy()
    blobs[1], removed, init_sha = plain_ramdisk(old[1])
    header = bytearray(boot_commandline(raw)[:page])
    body, identifier = bytearray(), hashlib.sha1()
    for field, data in zip((8, 16, 24, 1632, 1648), blobs):
        struct.pack_into('<I', header, field, len(data))
        if field == 1632:
            struct.pack_into('<Q', header, 1636, page+len(body))
        identifier.update(data)
        identifier.update(struct.pack('<I', len(data)))
        body += data
        body += bytes(-len(body)%page)
    header[576:608] = identifier.digest()+bytes(12)
    result = bytes(header+body)
    _, check = unpack(result)
    if check != blobs or any(check[i] != old[i] for i in (0, 2, 3, 4)):
        raise ValueError('non-ramdisk boot component changed')
    return result, {'removed_ramdisk_paths': removed, 'android_init_sha256': init_sha,
                    'kernel_second_recovery_dtbo_dtb_unchanged': True,
                    'runtime_identity_sanitized': False, 'hardware_tested': False}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--boot', type=Path, required=True)
    ap.add_argument('--expected-sha256', required=True)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    raw = a.boot.read_bytes()
    if digest(raw) != a.expected_sha256:
        ap.error('input boot hash mismatch')
    result, report = transform(raw)
    if a.out.exists():
        if a.out.read_bytes() != result:
            ap.error('existing output differs')
    else:
        with a.out.open('xb') as stream:
            stream.write(result)
    report.update(input_sha256=digest(raw), sha256=digest(result), bytes=len(result))
    a.out.with_suffix('.json').write_text(json.dumps(report, indent=2)+'\n')
    print('Plain boot prepared; runtime DT identity and final ABL validation still required.')


if __name__ == '__main__':
    main()

"""Offline contract for the LOS24 mainline APSS deadline and ramdisk logger.

This is an artifact check, never evidence that hardware armed or disarmed.
The renderer pins the known kernel; the installer checks its marker and payloads.
"""
import gzip
import hashlib
import json
from pathlib import Path
import struct

PROTOCOL = 'los24-mainline-apss-deadline-v1'
SECONDS = 600
MARKER = 'a9-los24-boot-guard.json'
CMDLINE_MARKER = 'androidboot.a9_deadline=r42'
KERNEL_PIN = '06f3ff104de654cd23f1792bdf258037056c20f86b2c1ee663abc124d450c7d9'
DISARM = '''# LOS24 R42: kernel also requires actual USB CONFIGURED before disarm.
on property:sys.boot_completed=1
    write /sys/module/a9_boot_deadline/parameters/boot_completed 1
'''


def require(ok, why):
    if not ok:
        raise ValueError('LOS24 boot deadline: '+why)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def components(raw):
    require(len(raw) >= 4096 and raw[:8] == b'ANDROID!' and
            struct.unpack_from('<I', raw, 40)[0] == 2 and
            struct.unpack_from('<I', raw, 36)[0] == 4096, 'boot v2/page4096 required')
    parts = []
    pos = 4096
    for field in (8, 16, 24, 1632, 1648):
        size = struct.unpack_from('<I', raw, field)[0]
        require(pos+size <= len(raw), 'truncated boot component')
        parts.append(raw[pos:pos+size])
        pos += (size+4095)//4096*4096
    return parts


def records(raw):
    pos = 0
    result = []
    while pos+110 <= len(raw):
        require(raw[pos:pos+6] == b'070701', 'newc ramdisk required')
        fields = [int(raw[pos+6+i*8:pos+14+i*8], 16) for i in range(13)]
        size, namesize = fields[6], fields[11]
        require(0 < namesize <= 4096 and pos+110+namesize <= len(raw), 'invalid cpio name')
        name = raw[pos+110:pos+110+namesize-1].decode()
        start = (pos+110+namesize+3)//4*4
        require(start+size <= len(raw), 'truncated cpio data')
        data = raw[start:start+size]
        pos = (start+size+3)//4*4
        if name == 'TRAILER!!!':
            return result
        require(name not in {n for n, _, _ in result}, 'duplicate cpio member')
        result.append((name, fields, data))
    raise ValueError('LOS24 boot deadline: missing cpio trailer')


def pack_records(items):
    buf = bytearray()
    for name, fields, data in [*items, ('TRAILER!!!', [0]*13, b'')]:
        f = fields.copy()
        f[6], f[11] = len(data), len(name.encode())+1
        buf += b'070701'+b''.join(f'{v:08x}'.encode() for v in f)+name.encode()+b'\0'
        buf += bytes(-len(buf) % 4)
        buf += data
        buf += bytes(-len(buf) % 4)
    buf += bytes(-len(buf) % 512)
    return bytes(buf)


def check(boot):
    raw = Path(boot).read_bytes()
    parts = components(raw)
    primary = raw[64:576].split(b'\0')[0].decode().split()
    extra = raw[608:1632].split(b'\0')[0].decode().split()
    required = [CMDLINE_MARKER, f'a9_deadline={SECONDS}', 'qcom_pon.beacon=2',
                'qcom_scm.download_mode=0', 'androidboot.init_fatal_reboot_target=bootloader',
                'androidboot.slot_suffix=_a']
    for token in required:
        key = token.split('=', 1)[0]+'='
        require([t for t in primary+extra if t.startswith(key)] == [token] and token in primary,
                'missing/conflicting primary '+token)
    items = {n: (f, d) for n, f, d in records(gzip.decompress(parts[1]))}
    require(MARKER in items, 'ramdisk deadline marker missing; regenerate R42 bundle')
    marker = json.loads(items[MARKER][1])
    require(marker.get('protocol') == PROTOCOL and marker.get('seconds') == SECONDS and
            marker.get('target') == 'bootloader', 'wrong marker protocol/deadline/target')
    require(marker.get('kernel_sha256') == digest(parts[0]) == KERNEL_PIN, 'marker/known kernel differs')
    for name in ('init', 'init.android', 'a9-mainline-logger'):
        require(name in items and items[name][0][1] & 0o170000 == 0o100000 and
                items[name][0][1] & 0o100 and
                marker.get('payload_sha256', {}).get(name) == digest(items[name][1]),
                'marker/executable differs: '+name)
    return marker

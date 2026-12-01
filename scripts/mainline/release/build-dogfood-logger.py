#!/usr/bin/env python3
"""Replace only the early logger in an unrooted Android-v2 boot, host files only."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import struct


def replace_logger(raw, logger):
    pos = 0
    output = bytearray()
    changed = 0
    while True:
        if raw[pos:pos+6] != b'070701':
            raise ValueError('expected newc ramdisk')
        header = bytearray(raw[pos:pos+110])
        fields = [int(header[6+i*8:14+i*8], 16) for i in range(13)]
        name_start = pos+110
        name_end = name_start+fields[11]
        name = raw[name_start:name_end-1].decode()
        start = (name_end+3)&~3
        end = start+fields[6]
        next_entry = (end+3)&~3
        if name == 'a9-mainline-logger':
            header[54:62] = f'{len(logger):08x}'.encode()
            output += header+raw[name_start:start]+logger
            output += b'\0'*(-len(output)%4)
            changed += 1
        else:
            output += raw[pos:next_entry]
        pos = next_entry
        if name == 'TRAILER!!!':
            output += raw[pos:]
            break
    if changed != 1:
        raise ValueError('exactly one existing early logger required')
    return bytes(output)


def repack(raw, logger):
    if raw[:8] != b'ANDROID!' or struct.unpack_from('<I', raw, 40)[0] != 2:
        raise ValueError('Android boot header v2 required')
    page = struct.unpack_from('<I', raw, 36)[0]
    fields = (8, 16, 24, 1632, 1648)
    sizes = [struct.unpack_from('<I', raw, f)[0] for f in fields]
    parts = []
    pos = page
    for size in sizes:
        parts.append(raw[pos:pos+size]); pos += (size+page-1)//page*page
    if any(raw[pos:]):
        raise ValueError('unexpected trailing boot data')
    parts[1] = gzip.compress(replace_logger(gzip.decompress(parts[1]), logger), mtime=0)
    header = bytearray(raw[:page]); body = bytearray(); digest = hashlib.sha1()
    for field, data in zip(fields, parts):
        struct.pack_into('<I', header, field, len(data))
        if field == 1632:
            struct.pack_into('<Q', header, 1636, page+len(body))
        body += data+b'\0'*(-len(data)%page)
        digest.update(data); digest.update(struct.pack('<I', len(data)))
    header[576:608] = digest.digest()+b'\0'*12
    return bytes(header+body)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--boot', type=Path, required=True)
    ap.add_argument('--logger', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    if args.out.exists():
        ap.error('fresh output required')
    raw = args.boot.read_bytes(); logger = args.logger.read_bytes()
    rebuilt = repack(raw, logger)
    args.out.write_bytes(rebuilt)
    receipt = dict(host_only=True, hardware_tested=False,
                   source_boot_sha256=hashlib.sha256(raw).hexdigest(),
                   logger_sha256=hashlib.sha256(logger).hexdigest(),
                   sha256=hashlib.sha256(rebuilt).hexdigest(),
                   change='ramdisk a9-mainline-logger only; size/offset/image-ID fields updated')
    args.out.with_suffix('.json').write_text(json.dumps(receipt, indent=2)+'\n')
    args.out.with_suffix('.img.sha256').write_text(receipt['sha256']+'  '+args.out.name+'\n')
    print(json.dumps(receipt, indent=2))

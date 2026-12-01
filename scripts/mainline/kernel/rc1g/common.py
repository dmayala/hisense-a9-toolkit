"""Small, offline binary/source helpers used by the RC1-G build and swap."""
import hashlib
import json
from pathlib import Path
import struct


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write(path, data):
    Path(path).write_text(json.dumps(data, indent=2, sort_keys=True)+'\n')


def imports(path):
    data = Path(path).read_bytes()
    if data[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H', data, 18)[0] != 183:
        raise ValueError('ARM64 little-endian ELF required')
    offset = struct.unpack_from('<Q', data, 40)[0]
    size, count, names = struct.unpack_from('<HHH', data, 58)
    sections = [struct.unpack_from('<IIQQQQIIQQ', data, offset+i*size) for i in range(count)]
    strings = data[sections[names][4]:sections[names][4]+sections[names][5]]
    section = next(s for s in sections if strings[s[0]:].split(b'\0', 1)[0] == b'__versions')
    rows = data[section[4]:section[4]+section[5]]
    if len(rows) % 64:
        raise ValueError('unexpected modversions layout')
    return {rows[i+8:i+64].split(b'\0', 1)[0].decode(): struct.unpack_from('<Q', rows, i)[0]
            for i in range(0, len(rows), 64)}


def dependency_failures(modules):
    """Match modinfo names using the kernel's '-'/'_' module equivalence.

    depends can retain hyphens from filenames while name uses underscores.
    Still reject missing dependencies and two packaged names that canonicalize
    to the same module: normalization must not hide an ambiguous producer.
    """
    names={};failures=[]
    for filename,row in modules.items():
        canonical=(row.get('name') or '').replace('-','_')
        if not canonical:failures.append(filename+':missing-module-name')
        elif canonical in names:failures.append(filename+':ambiguous-module-name:'+canonical)
        else:names[canonical]=filename
    for filename,row in modules.items():
        for dep in (row.get('depends') or '').split(','):
            dep=dep.strip()
            if dep and dep.replace('-','_') not in names:
                failures.append(filename+':unpackaged-dependency:'+dep)
    return failures


def fdt(raw):
    header = struct.unpack_from('>10I', raw)
    if header[0] != 0xd00dfeed or header[1] > len(raw):
        raise ValueError('FDT required')
    offset, strings = header[2:4]
    stack, props, reservations = [], {}, []
    pos = header[4]
    while True:
        address, size = struct.unpack_from('>QQ', raw, pos)
        pos += 16
        if not address and not size:
            break
        reservations.append([address, size])
    while True:
        token = struct.unpack_from('>I', raw, offset)[0]
        offset += 4
        if token == 1:
            end = raw.index(b'\0', offset)
            stack.append(raw[offset:end].decode())
            offset = (end+4) & ~3
        elif token == 2:
            stack.pop()
        elif token == 3:
            length, nameoff = struct.unpack_from('>II', raw, offset)
            offset += 8
            name = raw[strings+nameoff:raw.index(b'\0', strings+nameoff)].decode()
            key = '/'.join(stack)+'/'+name
            if key in props:
                raise ValueError('duplicate DT property')
            props[key] = raw[offset:offset+length]
            offset = (offset+length+3) & ~3
        elif token == 4:
            continue
        elif token == 9:
            if stack:
                raise ValueError('unclosed FDT node')
            return props, reservations
        else:
            raise ValueError('unknown FDT token')


def property_hash(props):
    encoded = json.dumps({k: v.hex() for k, v in sorted(props.items())},
                         sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()


def boot_parts(raw):
    if raw[:8] != b'ANDROID!' or struct.unpack_from('<I', raw, 40)[0] != 2:
        raise ValueError('boot header v2 required')
    page = struct.unpack_from('<I', raw, 36)[0]
    if page != 4096:
        raise ValueError('A9 page4096 required')
    pos, parts = page, []
    for field in (8, 16, 24, 1632, 1648):
        size = struct.unpack_from('<I', raw, field)[0]
        if pos+size > len(raw):
            raise ValueError('truncated boot component')
        parts.append(raw[pos:pos+size])
        pos += (size+page-1)//page*page
    return parts


def cpio(raw):
    pos, result = 0, []
    while pos+110 <= len(raw):
        if raw[pos:pos+6] != b'070701':
            raise ValueError('newc ramdisk required')
        fields = [int(raw[pos+6+i*8:pos+14+i*8], 16) for i in range(13)]
        size, namesize = fields[6], fields[11]
        if not 0 < namesize <= 4096 or pos+110+namesize > len(raw):
            raise ValueError('bad newc name')
        name = raw[pos+110:pos+110+namesize-1].decode()
        start = (pos+110+namesize+3)//4*4
        if start+size > len(raw):
            raise ValueError('truncated newc record')
        pos = (start+size+3)//4*4
        if name == 'TRAILER!!!':
            return result
        if any(name == old[0] for old in result):
            raise ValueError('duplicate newc name')
        result.append((name, fields, raw[start:start+size]))
    raise ValueError('missing newc trailer')


def pack_cpio(items):
    result = bytearray()
    for name, original, data in [*items, ('TRAILER!!!', [0]*13, b'')]:
        fields = original.copy()
        fields[6], fields[11] = len(data), len(name.encode())+1
        result.extend(b'070701'+b''.join(f'{v:08x}'.encode() for v in fields)+name.encode()+b'\0')
        result.extend(bytes(-len(result) % 4))
        result.extend(data)
        result.extend(bytes(-len(result) % 4))
    result.extend(bytes(-len(result) % 512))
    return bytes(result)


def repack_boot(raw, kernel, dtb, ramdisk=None):
    parts = boot_parts(raw)
    parts[0], parts[4] = kernel, dtb
    if ramdisk is not None:
        parts[1] = ramdisk
    header, body, digest = bytearray(raw[:4096]), bytearray(), hashlib.sha1()
    for field, blob in zip((8, 16, 24, 1632, 1648), parts):
        if field == 1632:
            struct.pack_into('<Q', header, 1636, 4096+len(body) if blob else 0)
        struct.pack_into('<I', header, field, len(blob))
        digest.update(blob)
        digest.update(struct.pack('<I', len(blob)))
        body.extend(blob)
        body.extend(bytes(-len(body) % 4096))
    header[576:608] = digest.digest()+bytes(12)
    result = bytes(header+body)
    if boot_parts(result)[2:4] != boot_parts(raw)[2:4]:
        raise ValueError('unrequested second/recovery-DTBO change')
    if ramdisk is None and boot_parts(result)[1] != boot_parts(raw)[1]:
        raise ValueError('unrequested ramdisk change')
    allowed = set(range(8, 12)) | set(range(576, 608)) | set(range(1636, 1644)) | set(range(1648, 1652))
    if ramdisk is not None:
        allowed.update(range(16, 20))
    if any(a != b and i not in allowed for i, (a, b) in enumerate(zip(raw[:4096], header))):
        raise ValueError('unrequested boot header change')
    return result

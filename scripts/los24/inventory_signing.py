#!/usr/bin/env python3
"""Offline certificate and APEX-key inventory of an extracted SYSTEM image.

This reads signer certificates; it does not verify cryptographic signatures.
Use apksigner/avbtool to verify the selected containers separately.
"""
import argparse
import hashlib
import json
from pathlib import Path
import ssl
import struct
import subprocess
import zipfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def lp(data, offset=0):
    size, = struct.unpack_from('<I', data, offset)
    end = offset + 4 + size
    if end > len(data):
        raise ValueError('truncated APK signature field')
    return data[offset+4:end], end


def certificates(path):
    """Return DER certificates from an APK/APEX v2/v3 signing block."""
    with path.open('rb') as stream:
        stream.seek(0, 2)
        size = stream.tell()
        stream.seek(max(0, size - 65557))
        tail = stream.read()
        eocd = tail.rfind(b'PK\x05\x06')
        if eocd < 0:
            raise ValueError('ZIP end record absent')
        central, = struct.unpack_from('<I', tail, eocd + 16)
        stream.seek(central - 24)
        footer = stream.read(24)
        if footer[8:] != b'APK Sig Block 42':
            return []
        block_size, = struct.unpack_from('<Q', footer)
        if block_size > central - 8:
            raise ValueError('invalid APK signing block size')
        stream.seek(central - block_size - 8)
        block = stream.read(block_size + 8)
        if struct.unpack_from('<Q', block)[0] != block_size:
            raise ValueError('APK block sizes differ')
    result = set()
    offset = 8
    while offset < len(block) - 24:
        entry_size, = struct.unpack_from('<Q', block, offset)
        entry = block[offset+8:offset+8+entry_size]
        if entry_size < 4 or len(entry) != entry_size:
            raise ValueError('invalid APK signature pair')
        signature_id, = struct.unpack_from('<I', entry)
        if signature_id in (0x7109871a, 0xf05368c0, 0x1b93ad61):
            signers, _ = lp(entry[4:])
            pos = 0
            while pos < len(signers):
                signer, pos = lp(signers, pos)
                signed, _ = lp(signer)
                _, cert_offset = lp(signed)  # digests
                certs, _ = lp(signed, cert_offset)
                cert_pos = 0
                while cert_pos < len(certs):
                    cert, cert_pos = lp(certs, cert_pos)
                    result.add(digest(cert))
        offset += entry_size + 8
    return sorted(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tree', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    security = args.source / 'build/make/target/product/security'
    keys = {}
    for path in sorted(security.glob('*.x509.pem')):
        keys[path.stem.removesuffix('.x509')] = digest(ssl.PEM_cert_to_DER_cert(path.read_text()))
    source_certificates = {}
    paths = subprocess.check_output(['rg', '--files', '--hidden', '--no-ignore',
        '-g', '*.x509.pem', '-g', '!**/.git/**', '-g', '!**/out/**', str(args.source)], text=True)
    for name in paths.splitlines():
        path = Path(name)
        try:
            fingerprint = digest(ssl.PEM_cert_to_DER_cert(path.read_text()))
        except (ValueError, UnicodeError):
            continue
        source_certificates.setdefault(fingerprint, []).append(str(path.relative_to(args.source)))
    packages = []
    for path in sorted(args.tree.rglob('*')):
        if path.is_symlink() or not path.is_file() or path.suffix not in ('.apk', '.apex', '.capex'):
            continue
        certs = certificates(path)
        item = {'path': str(path.relative_to(args.tree)), 'bytes': path.stat().st_size,
                'signer_certificate_sha256': certs,
                'known_aosp_keys': sorted(k for k, h in keys.items() if h in certs)}
        item['matching_source_certificates'] = {h: source_certificates[h] for h in certs if h in source_certificates}
        if path.suffix in ('.apex', '.capex'):
            with zipfile.ZipFile(path) as archive:
                if 'apex_pubkey' in archive.namelist():
                    item['apex_payload_avb_public_key_sha256'] = digest(archive.read('apex_pubkey'))
        packages.append(item)
    result = {'tree': str(args.tree), 'source': str(args.source), 'aosp_certificates': keys,
              'packages': packages, 'count': len(packages), 'signature_verification': False}
    args.out.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'count': len(packages), 'apex': sum(p['path'].endswith(('.apex','.capex')) for p in packages),
                      'unknown_signer_packages': [p['path'] for p in packages if not p['known_aosp_keys']],
                      'without_v2_v3_block': [p['path'] for p in packages if not p['signer_certificate_sha256']]}))


if __name__ == '__main__':
    main()

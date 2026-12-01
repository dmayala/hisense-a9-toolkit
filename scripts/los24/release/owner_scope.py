"""Public redistribution boundary. Owner extraction is not redistribution.

Hash both the source forms and the installed transformed/generated forms.
Paths are additional evidence, never an exemption from the content hash gate.
Native filesystem extraction belongs to coordinator-run host operations.
"""
import argparse
import gzip
import functools
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess as sp
import tarfile
import tempfile
import zipfile
import io
import mmap
import bz2
import lzma
import zlib
import container_layout
import artifacts as a

HERE = Path(__file__).resolve().parent
EMPTY = hashlib.sha256(b'').hexdigest()


def identity_patterns(denylist, device_json=None):
    scanner=a.load('h3_identifier_forms',a.KIT/'scripts/los24/runtime-identity/scan_images.py')
    deny=scanner.pii.load_deny(str(denylist),str(device_json) if device_json else None)
    if not deny: raise ValueError('selected identifier inventory is empty')
    patterns=scanner.forms(deny)
    if not patterns or not all(scanner.scan_data(lit,[(cat,lit,fold)]) for cat,lit,fold in patterns):
        raise ValueError('identifier positive control failed')
    return patterns


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


@functools.lru_cache(maxsize=1)
def catalog():
    value = json.loads((HERE/'notices/owner-inputs.json').read_text())
    if value['schema'] != 1 or not value['files']:
        raise ValueError('missing owner provenance inventory')
    return value


def denied_hashes(value=None):
    value = value or catalog()
    return {h for row in value['files'] for h in row['hashes'] if h != EMPTY}


def owner_record(path, digest, value=None):
    value = value or catalog()
    matches = [row for row in value['files'] if row['path'] == path or
               (digest != EMPTY and digest in row['hashes'])]
    if not matches:
        return None
    return {'status': 'owner-supplied', 'redistributed': False,
            'provenance': [row['path'] for row in matches],
            'acquisition': value['acquisition']}


class Scanner:
    def __init__(self, work, tools=None, value=None, patterns=None, owner_checks=True):
        self.work = Path(work)
        self.tools = Path(tools) if tools else None
        self.value = value or catalog()
        self.denied = denied_hashes(self.value)
        self.owner_paths = {row['path'] for row in self.value['files']}
        self.rows, self.hits = [], []
        self.counter = 0
        self.patterns=patterns or []
        self.owner_checks=owner_checks
        self.identity_hits=[]
        self.layouts=[]
        self.identity=a.load('h3_scan_data',a.KIT/'scripts/los24/runtime-identity/scan_images.py') if self.patterns else None

    def identity_data(self, data, label):
        if self.identity:
            counts=self.identity.scan_data(data,self.patterns)
            if counts:
                # Never serialize a matching filename, link or identifier value.
                self.identity_hits.append({'object_index':len(self.rows),'categories':counts,'location':label})

    def safe_label(self, label):
        if self.identity and self.identity.scan_data(label.encode(),self.patterns):
            self.identity_data(label.encode(),'filename/link')
            return '[identifier-bearing path withheld]'
        return label

    def opaque_metadata(self,data):
        self.identity_data(data,'container metadata')
        digest=hashlib.sha256(data).hexdigest()
        if self.owner_checks and digest in self.denied:
            self.hits.append({'path':'[container metadata]','matched_by':['owner-content-hash'],'sha256':digest})

    def directory(self, root, label, depth=0):
        before=len(self.rows)
        for path in sorted(Path(root).rglob('*')):
            name=label.rstrip('!')+'!/'+str(path.relative_to(root))
            self.safe_label(name)
            if path.is_symlink():
                self.identity_data(str(path.readlink()).encode(),'symlink target')
                self.rows.append({'path':self.safe_label(name),'kind':'symlink'})
                self.check_owner_path(name)
                continue
            if path.is_file():
                self.file(path, name, depth)
        if len(self.rows)==before: raise ValueError('required decoded/public inventory empty')

    def check_owner_path(self,label):
        relative=label.split('!/')[-1].lstrip('/')
        # Directory walkers use vendor!/relative; generic public trees may
        # include the explicit vendor namespace instead.
        segments=label.split('!/')
        named = relative in self.owner_paths or (any(Path(s.rstrip('!')).name in
            ('vendor','vendor.img','vendor-base.img') for s in segments[:-1]) and 'vendor/'+relative in self.owner_paths)
        if self.owner_checks and named:
            self.hits.append({'path':self.safe_label(label),'matched_by':['owner-path']})
        return named

    def member(self, stream, label, depth):
        self.counter += 1
        target = self.work/('member-'+str(self.counter))
        with target.open('xb') as output:
            shutil.copyfileobj(stream, output, 1024*1024)
        try:
            self.file(target, label, depth)
        finally:
            target.unlink()

    def file(self, path, label=None, depth=0):
        path = Path(path); label = label or path.name
        if depth > 16:
            raise ValueError('nested public container exceeds supported depth: '+self.safe_label(label))
        digest = sha(path)
        row = {'path': self.safe_label(label), 'sha256': digest, 'bytes': path.stat().st_size}
        self.rows.append(row)
        self.check_owner_path(label)
        if self.owner_checks and digest in self.denied:
            row['matched_by'] = ['owner-content-hash']
            self.hits.append(row)
        if self.patterns and path.stat().st_size:
            with path.open('rb') as stream, mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as data:
                self.identity_data(data,'content')
        with path.open('rb') as stream:
            header = stream.read(2048)
        if header.startswith(b'ANDROID!'):
            import plain_boot
            fields, blobs = plain_boot.unpack(path.read_bytes())
            for i, data in enumerate(blobs):
                if not data:
                    continue
                import io
                self.member(io.BytesIO(data), label+'!/boot-'+str(i), depth+1)
            # The ramdisk's file content must be checked independently too.
            entries = plain_boot.read_cpio(gzip.decompress(blobs[1]))
            for name, (meta, data) in entries.items():
                self.safe_label(label+'!/ramdisk/'+name)
                if stat.S_ISLNK(meta[1]): self.identity_data(data,'ramdisk link')
                if stat.S_ISREG(meta[1]):
                    self.member(io.BytesIO(data), label+'!/ramdisk/'+name, depth+1)
        elif header.startswith(b'PK'):
            if not zipfile.is_zipfile(path):
                raise ValueError('invalid public ZIP container: '+self.safe_label(label))
            with zipfile.ZipFile(path) as archive:
                layout=container_layout.zip_layout(path,archive)
                with path.open('rb') as stream:
                    for begin,length in layout.pop('metadata_regions'):
                        stream.seek(begin); self.opaque_metadata(stream.read(length))
                self.layouts.append(layout)
                for info in archive.infolist():
                    self.safe_label(label+'!/'+info.filename)
                    if not info.is_dir():
                        if stat.S_ISLNK(info.external_attr>>16):
                            self.identity_data(archive.read(info),'ZIP link target')
                        with archive.open(info) as stream:
                            self.member(stream, label+'!/'+info.filename, depth+1)
        elif header.startswith(b'\x1f\x8b'):
            # gzip.GzipFile rejects non-gzip trailing data and checks every
            # concatenated member's CRC/length. Do not use a one-member decoder.
            with gzip.open(path, 'rb') as stream:
                self.member(stream, label+'!/gzip', depth+1)
        elif header.startswith(b'\xfd7zXZ\0') or header.startswith(b'BZh'):
            data=path.read_bytes()
            factory=lzma.LZMADecompressor if header.startswith(b'\xfd7zXZ\0') else bz2.BZ2Decompressor
            decoded=[]
            while data:
                decoder=factory();decoded.append(decoder.decompress(data))
                if not decoder.eof: raise ValueError('incomplete compressed public stream')
                data=decoder.unused_data
            self.member(io.BytesIO(b''.join(decoded)),label+'!/decoded',depth+1)
        elif header.startswith((b'070701', b'070702')):
            import plain_boot
            import io
            for name, (meta, data) in plain_boot.read_cpio(path.read_bytes()).items():
                self.safe_label(label+'!/'+name)
                if stat.S_ISLNK(meta[1]): self.identity_data(data,'cpio link')
                if stat.S_ISREG(meta[1]):
                    self.member(io.BytesIO(data), label+'!/'+name, depth+1)
        elif header[1080:1082] == b'\x53\xef':
            # ext4 starts with a zero block, which tarfile otherwise accepts
            # as an empty tar archive. Detect native images before tar probing.
            self.filesystem(path, label, 'ext4', depth)
        elif header[1024:1028] == b'\xe2\xe1\xf5\xe0':
            self.filesystem(path, label, 'erofs', depth)
        elif tarfile.is_tarfile(path):
            with tarfile.open(path) as archive:
                container_layout.tar_layout(path,archive)
                for info in archive:
                    self.safe_label(label+'!/'+info.name)
                    self.identity_data(info.linkname.encode(),'TAR link target')
                    if info.isfile():
                        with archive.extractfile(info) as stream:
                            self.member(stream, label+'!/'+info.name, depth+1)
        elif header.startswith((b'CrAU', b'\x3a\xff\x26\xed')):
            # Never bless an opaque OTA operation stream or sparse image by
            # hashing only its outer wrapper. Decode it before public intake.
            raise ValueError('decode OTA/sparse image before public intake: '+self.safe_label(label))
        elif header.startswith((b'7z\xbc\xaf\x27\x1c',b'Rar!',b'\x28\xb5\x2f\xfd',b'hsqs',b'\x04\x22\x4d\x18')) or Path(label).suffix.lower() in ('.7z','.rar','.zst','.lz4','.squashfs','.lzma','.lz','.br','.lzo'):
            raise ValueError('unsupported encoded public container')
        elif Path(label).suffix.lower() in ('.zip','.apk','.apex','.capex','.gz','.xz','.bz2','.tar','.img'):
            # FDT/DTBO are decoded and checked by the boot gates, and are not
            # filesystems. Everything else with these container names must decode.
            if not header.startswith((b'\xd0\x0d\xfe\xed',b'\xd7\xb7\xab\x1e')):
                raise ValueError('unrecognized public container encoding')

    def filesystem(self, path, label, kind, depth):
        if self.tools is None:
            raise ValueError('native image extraction required: '+self.safe_label(label))
        self.counter += 1
        folder = self.work/('filesystem-'+str(self.counter)); folder.mkdir()
        log = folder.with_suffix('.log')
        with log.open('wb') as output:
            if kind == 'ext4':
                sp.run(['e2fsck', '-fn', str(path)], check=True, stdout=output, stderr=sp.STDOUT)
                sp.run([str(self.tools/'debugfs_static'), '-R', 'rdump / '+str(folder), str(path)],
                       check=True, stdout=output, stderr=sp.STDOUT)
            else:
                sp.run([str(self.tools/'fsck.erofs'), '--extract='+str(folder), str(path)],
                       check=True, stdout=output, stderr=sp.STDOUT)
        errors = log.read_text(errors='replace')
        if any(token in errors for token in ('File not found', 'Permission denied', 'short read', 'error while', 'Could not')):
            raise ValueError('public filesystem extraction failed: '+self.safe_label(label))
        self.directory(folder, label+'!', depth+1)

    def report(self):
        return {'status': 'FAIL' if self.hits or self.identity_hits or not self.rows else 'PASS', 'scope': 'artifacts, decoded members, filenames and links',
                'owner_inventory_sha256': sha(HERE/'notices/owner-inputs.json'),
                'zero_byte_owner_hash_exempted': True, 'owner_paths_still_excluded': True,
                'hits': self.hits, 'files': self.rows, 'identifier_hits':self.identity_hits,
                'identifier_forms':len(self.patterns),'decoded_identifier_scan':bool(self.patterns),
                'object_count':len(self.rows),'container_layouts':self.layouts}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('artifacts', type=Path, nargs='+')
    ap.add_argument('--tools', type=Path)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--denylist',type=Path,required=True)
    ap.add_argument('--device-json',type=Path)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix='a9-public-scan-', dir=args.out.parent) as scratch:
        scanner = Scanner(scratch, args.tools,patterns=identity_patterns(args.denylist,args.device_json))
        for path in args.artifacts:
            if path.is_dir():
                scanner.directory(path, path.name)
            else:
                scanner.file(path)
        report = scanner.report()
    args.out.write_text(json.dumps(report, indent=2)+'\n')
    if report['status'] != 'PASS':
        raise SystemExit('FAIL: owner-input bytes present in public artifacts')
    print('PASS: no owner-input hashes in public artifacts or decoded members')


if __name__ == '__main__':
    main()

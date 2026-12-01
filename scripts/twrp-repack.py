#!/usr/bin/env python3
"""Repack a CI-built TWRP recovery image with device-tree ramdisk changes.

For changes that only touch files under the device tree's recovery/root
(rc scripts, prebuilt blobs, fstabs, file moves) no compile is needed: apply
`git diff BASE..NEW -- recovery/root` to the image's ramdisk cpio and rebuild
the image with the exact mkbootimg arguments of the base (incl. recovery_dtbo).

Everything not in the diff stays byte-identical (name, mode, uid/gid, data).
New files: mode 0755 under */bin/* (the fs_config rule the build applies),
else 0644; new directories 0755; owner root:root. Modified files keep their
existing cpio mode. Refuses if the diff touches anything outside recovery/root
that would need a compile (unless --allow-other).

  scripts/twrp-repack.py --base twrp-<RID>.img --tree <device-tree> \
      --from <commit the base image was built from> --to <new commit> --out new.img

Then run scripts/abl-check.sh new.img recovery before flashing.
"""
import argparse, gzip, hashlib, os, re, shlex, subprocess, sys, tempfile

ROOT = 'recovery/root/'


def git(tree, *a, binary=False):
    out = subprocess.run(['git', '-C', tree, *a], check=True, capture_output=True).stdout
    return out if binary else out.decode()


def read_cpio(data):
    ents, i = [], 0
    while True:
        h = data[i:i + 110]
        if h[:6] != b'070701':
            sys.exit(f'bad cpio magic at {i}')
        f = [int(h[6 + 8 * k:14 + 8 * k], 16) for k in range(13)]
        ns, fs = f[11], f[6]
        name = data[i + 110:i + 110 + ns - 1].decode()
        i += (110 + ns + 3) & ~3
        body = data[i:i + fs]
        i += (fs + 3) & ~3
        if name == 'TRAILER!!!':
            return ents
        ents.append({'name': name, 'mode': f[1], 'uid': f[2], 'gid': f[3],
                     'nlink': f[4], 'mtime': f[5], 'devmaj': f[7], 'devmin': f[8],
                     'rdevmaj': f[9], 'rdevmin': f[10], 'data': body})


def write_cpio(ents):
    out = bytearray()

    def one(e, ino):
        name = e['name'].encode() + b'\0'
        fields = [ino, e['mode'], e['uid'], e['gid'], e['nlink'], e['mtime'], len(e['data']),
                  e['devmaj'], e['devmin'], e['rdevmaj'], e['rdevmin'], len(name), 0]
        out.extend(b'070701' + b''.join(b'%08x' % v for v in fields) + name)
        out.extend(b'\0' * ((-len(out)) % 4))
        out.extend(e['data'])
        out.extend(b'\0' * ((-len(out)) % 4))

    for n, e in enumerate(ents, 300000):
        one(e, n)
    one({'name': 'TRAILER!!!', 'mode': 0, 'uid': 0, 'gid': 0, 'nlink': 1, 'mtime': 0,
         'devmaj': 0, 'devmin': 0, 'rdevmaj': 0, 'rdevmin': 0, 'data': b''}, 0)
    out.extend(b'\0' * ((-len(out)) % 512))
    return bytes(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', required=True)
    ap.add_argument('--tree', required=True)
    ap.add_argument('--from', dest='frm', required=True)
    ap.add_argument('--to', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--allow-other', action='store_true',
                    help='ignore diff entries outside recovery/root (docs, tools)')
    a = ap.parse_args()

    diff = git(a.tree, 'diff', '--name-status', '-M', a.frm, a.to).splitlines()
    ops, other = [], []
    for line in diff:
        p = line.split('\t')
        st, paths = p[0], p[1:]
        if not all(x.startswith(ROOT) for x in paths):
            other.append(line)
            continue
        ops.append((st[0], [x[len(ROOT):] for x in paths], paths))
    if other:
        print('outside recovery/root:\n  ' + '\n  '.join(other))
        if not a.allow_other:
            sys.exit('REFUSED: diff needs more than a ramdisk repack (pass --allow-other '
                     'only if those files are not built into the image)')
    if not ops:
        sys.exit('nothing under recovery/root changed')

    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(['unpack_bootimg', '--boot_img', a.base, '--out', tmp,
                            '--format=mkbootimg'], check=True, capture_output=True, text=True)
        args = shlex.split(r.stdout)
        raw = open(os.path.join(tmp, 'ramdisk'), 'rb').read()
        ents = read_cpio(gzip.decompress(raw))
        by = {e['name']: e for e in ents}

        def blob(path):
            return git(a.tree, 'show', f'{a.to}:{path}', binary=True)

        def ensure_dirs(name):
            parts = name.split('/')[:-1]
            for k in range(1, len(parts) + 1):
                d = '/'.join(parts[:k])
                if d not in by:
                    # fs_config gives new dirs their parent's mode (system/bin -> 0751)
                    parent = by.get('/'.join(parts[:k - 1]))
                    e = {'name': d, 'mode': parent['mode'] if parent else 0o40755, 'uid': 0, 'gid': 0, 'nlink': 2, 'mtime': 0,
                         'devmaj': 0, 'devmin': 0, 'rdevmaj': 0, 'rdevmin': 0, 'data': b''}
                    ents.append(e); by[d] = e
                    print(f'  mkdir {d}')

        def add(name, data, mode=None):
            if mode is None:
                mode = 0o100755 if re.search(r'(^|/)bin/', name) else 0o100644
            ensure_dirs(name)
            e = {'name': name, 'mode': mode, 'uid': 0, 'gid': 0, 'nlink': 1, 'mtime': 0,
                 'devmaj': 0, 'devmin': 0, 'rdevmaj': 0, 'rdevmin': 0, 'data': data}
            ents.append(e); by[name] = e
            print(f'  add   {oct(mode)} {name}')

        def remove(name):
            if name not in by:
                sys.exit(f'REFUSED: {name} not in base ramdisk (wrong --from?)')
            ents.remove(by.pop(name))
            print(f'  del   {name}')

        for st, rel, full in ops:
            if st == 'M':
                e = by.get(rel[0]) or sys.exit(f'REFUSED: {rel[0]} not in base ramdisk')
                e['data'] = blob(full[0])
                print(f'  mod   {oct(e["mode"])} {rel[0]}')
            elif st == 'A':
                if rel[0] in by:
                    sys.exit(f'REFUSED: {rel[0]} already in base ramdisk')
                add(rel[0], blob(full[0]))
            elif st == 'D':
                remove(rel[0])
            elif st in 'RC':
                if st == 'R':
                    remove(rel[0])
                add(rel[1], blob(full[1]))
            else:
                sys.exit(f'REFUSED: unsupported status {st}')

        # Drop directories left empty by moves (only ones the diff emptied).
        names = {e['name'] for e in ents}
        for e in sorted([e for e in ents if e['mode'] & 0o170000 == 0o040000],
                        key=lambda e: -e['name'].count('/')):
            if not any(n.startswith(e['name'] + '/') for n in names) and \
                    any(op[1][0].startswith(e['name'] + '/') for op in ops if op[0] in 'RD'):
                ents.remove(e); names.discard(e['name'])
                print(f'  rmdir {e["name"]}')

        ents.sort(key=lambda e: e['name'])
        newrd = os.path.join(tmp, 'ramdisk.new')
        with open(newrd, 'wb') as f:
            f.write(gzip.compress(write_cpio(ents), 9, mtime=0))
        i = args.index('--ramdisk')
        args[i + 1] = newrd
        subprocess.run(['mkbootimg', *args, '--output', a.out], check=True)

    base_size = os.path.getsize(a.base)
    with open(a.out, 'r+b') as f:  # same partition-sized image as CI output
        f.seek(0, 2)
        if f.tell() > base_size:
            sys.exit('REFUSED: repacked image larger than base')
        f.truncate(base_size)
    h = hashlib.sha256(open(a.out, 'rb').read()).hexdigest()
    print(f'OK {a.out} sha256 {h}')


if __name__ == '__main__':
    main()

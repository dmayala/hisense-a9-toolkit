#!/usr/bin/env python3
"""Add official daemon prerequisites to the exact R56 Magisk boot, offline."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess as sp
import zipfile

from magisk_boot import APK_SHA, entries, sha

BOOT_SHA = '995b2b2ff46a547ef477cc1aad8142d8f07b53eb9b5e9c84e49473a1f4467645'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for opt in ('boot', 'apk', 'out', 'work'):
        ap.add_argument('--'+opt, required=True, type=Path)
    a = ap.parse_args()
    for key in ('boot', 'apk', 'out', 'work'):
        setattr(a, key, getattr(a, key).absolute())
    if a.work.exists() or a.out.exists():
        ap.error('work and output must be fresh')
    if sha(a.boot) != BOOT_SHA or sha(a.apk) != APK_SHA:
        ap.error('requires exact R56 boot and official Magisk 31.1 APK')
    os.umask(0o077)
    a.work.mkdir(parents=True)
    with zipfile.ZipFile(a.apk) as z:
        tool = a.work/'magiskboot'
        tool.write_bytes(z.read('lib/x86_64/libmagiskboot.so'))
        tool.chmod(0o700)
        payloads = {}
        for name in ('busybox', 'magiskpolicy'):
            data = z.read('lib/arm64-v8a/lib'+name+'.so')
            assert data[:4] == b'\x7fELF' and struct.unpack_from('<H', data, 18)[0] == 183
            path = a.work/name
            path.write_bytes(data)
            path.chmod(0o700)
            payloads['overlay.d/sbin/a9-magisk/'+name] = (0o755, path)
    here = Path(__file__).resolve().parent
    payloads['overlay.d/a9-magisk-bootstrap.rc'] = (0o644, here/'magisk-bootstrap.rc')
    payloads['overlay.d/sbin/a9-magisk-bootstrap.sh'] = (0o755, here/'magisk-bootstrap.sh')
    with (a.work/'patch.log').open('w') as log:
        def run(args, cwd=a.work):
            return sp.run(list(map(str, args)), cwd=cwd, stdout=log,
                          stderr=sp.STDOUT, check=True)
        run([tool, 'unpack', a.boot])
        base = entries(a.work/'ramdisk.cpio')
        assert not any(k in base for k in payloads)
        assert 'overlay.d' in base and 'overlay.d/sbin' in base
        assert b'PREINITDEVICE=metadata\n' in base['.backup/.magisk'][1]
        baseline = a.work/'baseline'; baseline.mkdir()
        run([tool, 'unpack', a.boot], baseline)
        run([tool, 'cpio', 'ramdisk.cpio', 'restore', 'rm apex'], baseline)
        original_ramdisk = entries(baseline/'ramdisk.cpio')
        dirs = ('overlay.d/sbin/a9-magisk',)
        commands = ['mkdir 0755 '+name for name in dirs]
        commands += [f'add {mode:04o} {name} {path}' for name, (mode, path) in payloads.items()]
        # Keep upstream uninstall capable of restoring the original logger boot.
        # R56 added apex after its backup; include it along with this overlay.
        old_rm = base['.backup/.rmlist'][1]
        rm_names = set(old_rm.decode().strip('\0').split('\0'))
        rm_names.update(dirs); rm_names.update(payloads); rm_names.add('apex')
        rm_names.discard('')
        rm_file = a.work/'rmlist'
        rm_file.write_bytes(('\0'.join(sorted(rm_names))+'\0').encode())
        commands.append(f'add 0000 .backup/.rmlist {rm_file}')
        run([tool, 'cpio', 'ramdisk.cpio', *commands])
        # Let repack copy the exact compressed kernel from the input image.
        # Recompressing the unpacked kernel changes gzip bytes unnecessarily.
        (a.work/'kernel').unlink()
        run([tool, 'repack', a.boot, a.work/'candidate.img'])
        verify = a.work/'verify'; verify.mkdir()
        run([tool, 'unpack', a.work/'candidate.img'], verify)
        after = entries(verify/'ramdisk.cpio')
        for name in base.keys() - {'.backup/.rmlist'}:
            assert base[name] == after[name], name
        assert set(after) - set(base) == set(dirs) | set(payloads)
        for name, (mode, path) in payloads.items():
            assert after[name] == ([0o100000 | mode, 0, 0], path.read_bytes()), name
        run([tool, 'cpio', 'ramdisk.cpio', 'restore'], verify)
        assert entries(verify/'ramdisk.cpio') == original_ramdisk
        # Compare exact compressed components separately from decoded ramdisks.
        raw_old = a.work/'raw-old'; raw_new = a.work/'raw-new'
        raw_old.mkdir(); raw_new.mkdir()
        run([tool, 'unpack', '-n', a.boot], raw_old)
        run([tool, 'unpack', '-n', a.work/'candidate.img'], raw_new)
        components = {}
        for path in raw_old.iterdir():
            if path.name != 'ramdisk.cpio':
                assert path.read_bytes() == (raw_new/path.name).read_bytes(), path.name
                components[path.name] = sha(path)
        old, new = a.boot.read_bytes(), (a.work/'candidate.img').read_bytes()
        h1, h2 = bytearray(old[:4096]), bytearray(new[:4096])
        for start, end in ((16, 20), (576, 608), (1636, 1644)):
            h1[start:end] = h2[start:end] = bytes(end-start)
        assert h1 == h2, 'unexpected header/cmdline change'
        assert sha(a.boot) == BOOT_SHA and sha(a.apk) == APK_SHA
        with a.out.open('xb') as f:
            f.write(new)
    receipt = dict(host_only=True, hardware_tested=False, input_sha256=BOOT_SHA,
                   apk_sha256=APK_SHA, sha256=sha(a.out), bytes=a.out.stat().st_size,
                   unchanged_components=components, all_existing_entries_unchanged_except='.backup/.rmlist',
                   original_ramdisk_restore_verified=True, preinit_device='metadata',
                   added_entries=sorted(set(dirs) | set(payloads)),
                   payload_sha256={name: sha(path) for name, (_, path) in payloads.items()},
                   header_changes_allowed=['ramdisk_size', 'image_id', 'recovery_dtbo_offset'],
                   device_writes=['/data/adb directory setup', '/data/adb/magisk/busybox',
                                  '/data/adb/magisk/magiskpolicy'])
    a.out.with_suffix('.json').write_text(json.dumps(receipt, indent=2)+'\n')
    a.out.with_suffix(a.out.suffix+'.sha256').write_text(sha(a.out)+'  '+a.out.name+'\n')
    print('R57 boot prepared; original ramdisk restore, deadline and components verified.')


if __name__ == '__main__':
    main()

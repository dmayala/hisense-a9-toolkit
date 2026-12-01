#!/usr/bin/env python3
"""Offline Magisk 31.1 patch for the exact LOS24 R42 logger/deadline boot.

Uses the APK's static x86_64 magiskboot and ARM64 boot payloads. Never runs
magiskinit, magisk, phone tools, or live SELinux operations on the host.
"""
import argparse
import hashlib
import json
import lzma
import os
from pathlib import Path
import struct
import subprocess as sp
import zipfile

import boot_guard

BOOT_SHA = 'dcf420b40ea1b293d24d635a3c2b681994b6bf4590f1e85035b6559a286d38d9'
APK_SHA = '89cefac0a318afa39fb3880c45c87b036c05bc1ebf02a7a715b7f8d7c26ac6e7'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def entries(path):
    """Read newc files/modes/owners; Magisk drops '.' and normalizes timestamps."""
    raw = path.read_bytes(); pos = 0; result = {}
    while True:
        assert raw[pos:pos+6] in (b'070701', b'070702'), 'invalid newc'
        fields = [int(raw[pos+6+i*8:pos+14+i*8], 16) for i in range(13)]
        start = pos+110; end = start+fields[11]
        name = raw[start:end-1].decode(); pos = (end+3) & ~3
        data = raw[pos:pos+fields[6]]; pos = (pos+fields[6]+3) & ~3
        if name == 'TRAILER!!!':
            return result
        if name == '.':
            continue
        assert name not in result
        result[name] = (fields[1:4], data)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--boot', type=Path, required=True)
    ap.add_argument('--apk', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--work', type=Path, required=True, help='fresh private work directory')
    a = ap.parse_args()
    for name in ('boot', 'apk', 'out', 'work'):
        setattr(a, name, getattr(a, name).absolute())
    if a.out.exists() or a.work.exists():
        ap.error('output and work paths must be fresh')
    if sha(a.apk) != APK_SHA:
        ap.error('requires the official Magisk v31.1 APK')
    before = sha(a.boot)
    if before != BOOT_SHA:
        ap.error('requires the exact R42 boot from the R53 bundle')
    marker = boot_guard.check(a.boot)
    os.umask(0o077); a.work.mkdir(parents=True)
    stage = a.work/'patch'; stage.mkdir()
    with zipfile.ZipFile(a.apk) as z:
        for name in ('boot_patch.sh', 'util_functions.sh'):
            (stage/name).write_bytes(z.read('assets/'+name))
        for name, arch in [('magiskboot', 'x86_64'), ('magiskinit', 'arm64-v8a'),
                           ('magisk', 'arm64-v8a'), ('init-ld', 'arm64-v8a')]:
            data = z.read('lib/'+arch+'/lib'+name+'.so')
            assert struct.unpack_from('<H', data, 18)[0] == (62 if arch == 'x86_64' else 183)
            (stage/name).write_bytes(data); (stage/name).chmod(0o700)
    tool = stage/'magiskboot'
    with (a.work/'patch.log').open('w') as log:
        def run(args, cwd=stage, env=None, check=True):
            return sp.run(list(map(str, args)), cwd=cwd, env=env, stdout=log,
                          stderr=sp.STDOUT, check=check)
        original = a.work/'original'; original.mkdir()
        run([tool, 'unpack', '-n', a.boot], original)
        decoded = a.work/'decoded'; decoded.mkdir()
        run([tool, 'unpack', a.boot], decoded)
        source = entries(decoded/'ramdisk.cpio')
        assert b'/init.android' in source['init'][1]
        assert b'/a9-mainline-logger' in source['init'][1]
        assert b'selinux_setup' in source['init.android'][1]
        # Magisk's getinfo.rs cannot detect 2SI by inspecting our small shim.
        # The existing /sdcard must also be absent for the switch-root hijack.
        assert 'sdcard' not in source and 'first_stage_ramdisk/sdcard' not in source
        env = dict(os.environ, SOURCEDMODE='1', BOOTMODE='true', PREINITDEVICE='metadata',
                   KEEPVERITY='true', KEEPFORCEENCRYPT='true', RECOVERYMODE='false',
                   PATCHVBMETAFLAG='false', LEGACYSAR='false', TMPDIR=str(stage/'tmp'))
        (stage/'tmp').mkdir()
        run(['bash', '-c', '. ./util_functions.sh; . ./boot_patch.sh "$1"',
             'host-patch', a.boot], env=env)
        # Explicit stock Magisk 2SI marker, preserving the original init backup.
        # With no /sdcard this selects hijack_init_with_switch_root, which restores
        # the logger shim before executing it; no hexpatch of /init.android.
        if 'apex' not in source:
            run([tool, 'cpio', 'ramdisk.cpio', 'mkdir 0755 apex'])
        run([tool, 'repack', a.boot, stage/'checked-boot.img'])
        verify = a.work/'verify'; verify.mkdir()
        run([tool, 'unpack', stage/'checked-boot.img'], verify)
        patched = entries(verify/'ramdisk.cpio')
        assert patched['init'][1] == (stage/'magiskinit').read_bytes()
        for name in source.keys() - {'init'}:
            assert patched[name] == source[name], name
        assert patched['.backup/init.xz'][0] == source['init'][0]
        assert lzma.decompress(patched['.backup/init.xz'][1]) == source['init'][1]
        added = set(patched) - set(source)
        run([tool, 'cpio', 'ramdisk.cpio', 'extract .backup/.magisk config'], verify)
        (verify/'config').chmod(0o600)  # CPIO deliberately stores this entry mode000.
        config = (verify/'config').read_text()
        for setting in ('KEEPVERITY=true', 'KEEPFORCEENCRYPT=true', 'PREINITDEVICE=metadata'):
            assert setting in config.splitlines()
        run([tool, 'cpio', 'ramdisk.cpio', 'restore'], verify)
        if 'apex' not in source:
            run([tool, 'cpio', 'ramdisk.cpio', 'rm apex'], verify)
        assert entries(verify/'ramdisk.cpio') == source, 'original ramdisk restore mismatch'
        raw = a.work/'raw-patched'; raw.mkdir()
        run([tool, 'unpack', '-n', stage/'checked-boot.img'], raw)
        components = {}
        for p in original.iterdir():
            if p.name != 'ramdisk.cpio':
                assert p.read_bytes() == (raw/p.name).read_bytes(), p.name
                components[p.name] = sha(p)
        old, new = a.boot.read_bytes(), (stage/'checked-boot.img').read_bytes()
        # v2 only the compressed ramdisk size, image ID and physical recovery
        # DTBO location may differ. Preserve all other header bytes/addresses.
        old_header, new_header = bytearray(old[:4096]), bytearray(new[:4096])
        for start, end in ((16, 20), (576, 608), (1636, 1644)):
            old_header[start:end] = new_header[start:end] = bytes(end-start)
        assert old_header == new_header, 'unintended boot header change'
        guard_failure = None
        try:
            boot_guard.check(stage/'checked-boot.img')
        except ValueError as e:
            guard_failure = str(e)
        assert guard_failure == 'LOS24 boot deadline: marker/executable differs: init'
        assert sha(a.boot) == before
        with a.out.open('xb') as f:
            f.write(new)
    digest = sha(a.out)
    a.out.with_suffix(a.out.suffix+'.sha256').write_text(digest+'  '+a.out.name+'\n')
    receipt = dict(host_only=True, hardware_tested=False, magisk_version=31100,
                   apk_sha256=APK_SHA, input_boot_sha256=before, sha256=digest,
                   two_stage_marker='apex', config=config.splitlines(),
                   original_ramdisk_restore_verified=True, unchanged_components=components,
                   ramdisk_comparison='file bytes, mode, uid, gid; Magisk normalizes timestamps and drops dot root record',
                   init_chain=['magiskinit', 'original /init logger shim', '/init.android',
                               'Magisk second-stage hook', '/system/bin/init'],
                   runtime_init_chain_verified=False,
                   original_deadline_marker=marker,
                   marker_bytes_unchanged=True,
                   legacy_boot_guard_refusal=guard_failure,
                   header_changes_allowed=['ramdisk_size', 'image_id', 'recovery_dtbo_offset'],
                   added_ramdisk_entries=sorted(added))
    a.out.with_suffix('.json').write_text(json.dumps(receipt, indent=2)+'\n')
    print('Magisk ARM64 boot patched; ramdisk round-trip and kernel/DT preservation verified.')


if __name__ == '__main__':
    main()

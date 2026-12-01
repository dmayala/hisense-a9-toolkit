#!/usr/bin/env python3
"""Build the daily E Ink module and a one-file vendor update, entirely offline."""
import argparse
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess as sp

MAIN = Path(__file__).resolve().parents[2]
BUILD = Path('/home/user/A9-build/mainline')
BASE_SHA = '2ed38e12ec8302244a52c8d38b2931d12c9836afce8ed6db46d436974513f061'
BOOT_SHA = '217115c53e797a53d43a683bee17c9c3b13dbd8c1e15beb9213c902b092bef67'
HEADER_SHA = 'd27b58b58ec25ef5e08f98bf65c5e613bf892ed9cd046b3c64ffa0efcd6fadcf'


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source_hashes():
    paths = [p for p in (MAIN/'eink/driver').rglob('*') if p.is_file()]
    paths += [MAIN/'tcon'/n for n in ('a9tcon.c', 'a9tcon.h')]
    paths += [Path(__file__)]
    return {str(p.relative_to(MAIN)): sha(p) for p in paths}


def symbol_byte(module, name):
    """Inspect a local ELF variable's actual initialized byte, including .bss."""
    b = module.read_bytes()
    offset = struct.unpack_from('<Q', b, 40)[0]
    size, count, _ = struct.unpack_from('<HHH', b, 58)
    sections = [struct.unpack_from('<IIQQQQIIQQ', b, offset+i*size) for i in range(count)]
    for sec in sections:
        if sec[1] != 2:  # SHT_SYMTAB
            continue
        strings = sections[sec[6]]
        text = b[strings[4]:strings[4]+strings[5]]
        for pos in range(sec[4], sec[4]+sec[5], sec[9]):
            nm, _, _, index, value, length = struct.unpack_from('<IBBHQQ', b, pos)
            if text[nm:].split(b'\0', 1)[0].decode() == name:
                assert length == 1
                target = sections[index]
                return 0 if target[1] == 8 else b[target[4]+value]
    raise ValueError('module variable not found: '+name)


def build(a):
    assert not a.out.exists(), 'fresh output directory required'
    assert sha(a.base_vendor) == a.base_sha
    assert sha(a.boot) == BOOT_SHA
    assert sha(a.pmic_header) == HEADER_SHA, 'use the retained daily PMIC API header'
    assert shutil.disk_usage(a.out.parent).free > 15*1024**3 + 600*1024**2
    a.out.mkdir()
    os.umask(0o077)
    # Existing cached toolchain only. No network, daemon, source or image build.
    paths = ['/nix/store/535df86ylm3xa5kd5psgkkxqnwn7frr2-aarch64-unknown-linux-gnu-gcc-wrapper-14.3.0/bin',
             '/nix/store/95k9rsn1zsw1yvir8mj824ldhf90i4qw-gcc-wrapper-14.3.0/bin']
    for pattern in ('*gnumake*/bin', '*binutils*/bin', '*coreutils*/bin', '*gnused*/bin',
                    '*gnugrep*/bin', '*gawk*/bin', '*findutils*/bin', '*e2fsprogs*-bin/bin'):
        paths += [str(p) for p in Path('/nix/store').glob(pattern) if 'aarch64' not in str(p)]
    os.environ['PATH'] = ':'.join(paths)+':'+os.environ['PATH']
    release = load('eink_full_release', MAIN/'release/build.py')
    abi = load('eink_full_abi', MAIN/'pmic/battery/module-payload.py')
    original_sources = source_hashes()
    delivered = ['a9_eink.ko']
    bridge_imports = {}
    kernel_image = (a.kernel/'Image.gz').read_bytes()
    assert release.read(a.base_vendor, 'lib/modules/kernel-image.sha256').strip().decode() == sha(a.kernel/'Image.gz')
    boot = a.boot.read_bytes()
    assert boot[:8] == b'ANDROID!'
    size, = struct.unpack_from('<I', boot, 8)
    page, = struct.unpack_from('<I', boot, 36)
    assert boot[page:page+size].startswith(kernel_image), 'daily boot kernel does not match retained exports'
    version = re.search(rb'Linux version ([^ ]+)', gzip.decompress(kernel_image)).group(1)
    obj, mod = a.out/'obj', a.out/'module'
    obj.mkdir()
    for n in ('include', 'scripts', 'arch/arm64/include'):
        shutil.copytree(a.prepared/n, obj/n, symlinks=False)
    for n in ('.config', 'Makefile'):
        shutil.copyfile(a.prepared/n, obj/n)
    assert (obj/'.config').read_bytes() == (a.kernel/'kernel.config').read_bytes()
    shutil.copyfile(a.kernel/'Module.symvers', obj/'Module.symvers')
    (obj/'source').symlink_to(a.source)
    shutil.copytree(MAIN/'eink/driver', mod)
    for n in ('a9tcon.c', 'a9tcon.h'):
        shutil.copyfile(MAIN/'tcon'/n, mod/n)
    shutil.copyfile(a.pmic_header, mod/'fp9929a-published.h')
    for n in ('a9_eink_drv.c', 'a9_eink_transport.c'):
        p = mod/n
        p.write_text(p.read_text().replace('<linux/regulator/fp9929a.h>', '"fp9929a-published.h"'))
    if a.bridge_start:
        stage = a.out/'bridge-source'
        bridge_mod = a.out/'bridge-module'
        bridge_mod.mkdir()
        names = ('drivers/gpu/drm/bridge/tc358767.c',
                 'drivers/gpu/drm/panel/panel-hisense-hlte556n-eink.c')
        baseline = {'drivers/gpu/drm/bridge/tc358767.c': '715ecb0722cfa09a4ac665c339e94aa8804b920b98750238f4cbd64228a7cf1d', 'drivers/gpu/drm/panel/panel-hisense-hlte556n-eink.c': 'c886d07102cb4fbd5242913e953fe643f6318085f4fd75614d10b622ac1d6027'}
        for n in names:
            assert sha(a.source/n) == baseline[n], "bridge patch requires exact retained baseline"
            dest = stage/n
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(a.source/n, dest)
        with (a.out/'bridge-patch.log').open('w') as log:
            sp.run(['patch', '--batch', '--fuzz=0', '-p1', '-d', stage,
                    '-i', MAIN/'eink/boot-diag/bridge-start.patch'],
                   check=True, stdout=log, stderr=sp.STDOUT)
        for n in names:
            shutil.copyfile(stage/n, bridge_mod/Path(n).name)
        (bridge_mod/'Makefile').write_text('obj-m += tc358767.o\nobj-m += panel-hisense-hlte556n-eink.o\n')
        with (a.out/'bridge-build.log').open('w') as log:
            sp.run(['make', '-C', str(a.source), 'O='+str(obj), 'M='+str(bridge_mod),
                    'ARCH=arm64', 'CROSS_COMPILE=aarch64-unknown-linux-gnu-',
                    'HOSTCC=gcc', 'LOCALVERSION=+', '-j3', 'W=1', 'modules'],
                   check=True, stdout=log, stderr=sp.STDOUT)
        with (a.out/'host-first-boot.log').open('w') as log:
            sp.run(['python3', MAIN/'eink/test/test-bridge-first-boot.py',
                    '--cc', paths[1]+'/gcc', '--source', stage,
                    '--r1-source', BUILD/'eink-thin-lines-rootcause-20261027/bridge-start-daily-r1/bridge-source',
                    '--kernel-source', a.source],
                   check=True, stdout=log, stderr=sp.STDOUT)
        # New TC export is supplied by the paired vendor module, never boot.
        with (obj/'Module.symvers').open('a') as out:
            out.write((bridge_mod/'Module.symvers').read_text())
        for n in ('tc358767.ko', 'panel-hisense-hlte556n-eink.ko'):
            dest = a.out/n
            shutil.copyfile(bridge_mod/n, dest)
            sp.run(['aarch64-unknown-linux-gnu-strip', '--strip-debug', dest], check=True)
            delivered.append(n)
        bridge_imports = {n: abi.imports(a.out/n) for n in delivered[1:]}
    command = ['make', '-C', str(a.source), 'O='+str(obj), 'M='+str(mod), 'ARCH=arm64',
               'CROSS_COMPILE=aarch64-unknown-linux-gnu-', 'HOSTCC=gcc', 'LOCALVERSION=+',
               '-j3', 'W=1', 'modules']
    (a.out/'build-command.json').write_text(json.dumps(command, indent=2)+'\n')
    with (a.out/'build.log').open('w') as log:
        sp.run(command, check=True, stdout=log, stderr=sp.STDOUT)
    module = a.out/'a9_eink.ko'
    shutil.copyfile(mod/'a9_eink.ko', module)
    sp.run(['aarch64-unknown-linux-gnu-strip', '--strip-debug', module], check=True)
    assert source_hashes() == original_sources
    exports = {s[1]: int(s[0], 16) for line in (obj/'Module.symvers').read_text().splitlines()
               if len(s := line.split()) >= 4}
    imports = abi.imports(module)
    assert imports and all(exports.get(n) == crc for n, crc in imports.items())
    assert all(exports.get(n) == crc for group in bridge_imports.values() for n, crc in group.items())
    old = a.out/'daily-a9_eink.ko'
    old.write_bytes(release.read(a.base_vendor, 'lib/modules/a9_eink.ko'))
    vermagic = lambda p: next(v for v in p.read_bytes().split(b'\0') if v.startswith(b'vermagic='))
    assert vermagic(module) == vermagic(old)
    assert vermagic(module).startswith(b'vermagic='+version+b' ')
    assert symbol_byte(module, 'full_input') == 1
    assert symbol_byte(module, 'input_rectangles') == 0
    assert b'parmtype=full_input:bool\0' in module.read_bytes()
    print('PASS daily boot kernel, config, module CRCs/vermagic and initialized switch defaults', flush=True)
    overlay = a.out/'vendor-overlay/lib/modules'
    overlay.mkdir(parents=True)
    for n in delivered:
        shutil.copyfile(a.out/n, overlay/n)
        old_bytes = release.read(a.base_vendor, 'lib/modules/'+n)
        new_bytes = (a.out/n).read_bytes()
        assert next(v for v in old_bytes.split(b'\0') if v.startswith(b'vermagic=')) == vermagic(a.out/n)
    if a.bridge_start:
        assert symbol_byte(a.out/'panel-hisense-hlte556n-eink.ko', 'stock_reset') == 1
    changed = {'lib/modules/'+n for n in delivered}
    if a.bridge_start:
        dep = release.read(a.base_vendor, 'lib/modules/modules.dep').decode()
        lines = dep.splitlines(True)
        targets = [i for i, line in enumerate(lines) if line.startswith('a9_eink.ko:')]
        assert len(targets) == 1
        i = targets[0]
        assert 'tc358767.ko' not in lines[i] and 'panel-hisense-hlte556n-eink.ko' not in lines[i]
        lines[i] = lines[i].rstrip()+' tc358767.ko panel-hisense-hlte556n-eink.ko\n'
        j = next(i for i, line in enumerate(lines) if line.startswith('tc358767.ko:'))
        assert 'panel-hisense-hlte556n-eink.ko' not in lines[j]
        lines[j] = lines[j].rstrip()+' panel-hisense-hlte556n-eink.ko\n'
        (overlay/'modules.dep').write_text(''.join(lines))
        changed.add('lib/modules/modules.dep')
        order = release.read(a.base_vendor, 'lib/modules/modules.load').decode().splitlines()
        assert order.index('panel-hisense-hlte556n-eink.ko') < order.index('tc358767.ko') < order.index('a9_eink.ko')
    image_dir = a.out/'image'
    with (a.out/'vendor-refresh.log').open('w') as log:
        sp.run(['python3', '-B', MAIN/'android/refresh-integrated-vendor.py',
                '--base-vendor', a.base_vendor, '--overlay-only', '--overlay', overlay.parents[1],
                '--out', image_dir], check=True, stdout=log, stderr=sp.STDOUT)
    image = image_dir/'vendor.img'
    result = json.loads((image_dir/'build-result.json').read_text())
    assert set(result['changed']) == changed and not result['removed']
    assert image.stat().st_size == a.base_vendor.stat().st_size
    for n in delivered:
        assert release.read(image, 'lib/modules/'+n) == (a.out/n).read_bytes()
    before = set(release.meta.vendor_files(a.base_vendor))
    after = set(release.meta.vendor_files(image))
    assert before == after
    for n in sorted(before):
        if n not in changed:
            assert release.read(a.base_vendor, n) == release.read(image, n), 'unexpected regular file change'
        assert release.metadata(a.base_vendor, n) == release.metadata(image, n), 'unexpected metadata change'
    assert sha(a.base_vendor) == a.base_sha and sha(a.boot) == BOOT_SHA
    assert shutil.disk_usage(a.out).free > 15*1024**3
    record = dict(host_only=True, hardware_tested=False, base_vendor_sha256=a.base_sha,
                  vendor_sha256=sha(image), vendor_bytes=image.stat().st_size,
                  module_sha256=sha(module), old_module_sha256=sha(old),
                  source_commit=sp.check_output(['git', 'rev-parse', 'HEAD'], cwd=MAIN, text=True).strip(),
                  source_sha256=original_sources, kernel_image_sha256=sha(a.kernel/'Image.gz'),
                  config_sha256=sha(a.kernel/'kernel.config'), exports_sha256=sha(a.kernel/'Module.symvers'),
                  pmic_header_sha256=sha(a.pmic_header), imports_checked=len(imports),
                  vermagic=vermagic(module).decode(), default_full_input=True,
                  default_input_rectangles=False, unchanged_regular_files=len(before)-len(changed),
                  delivered_modules={n: sha(a.out/n) for n in delivered},
                  bridge_imports_checked={n: len(v) for n, v in bridge_imports.items()},
                  changed_regular_files=sorted(changed), all_existing_regular_file_metadata_unchanged=True, fsck='PASS',
                  required_update='vendor only; keep daily boot, SYSTEM and DTBO',
                  files={'module':str(module), 'vendor':str(image)})
    (a.out/'delivery.json').write_text(json.dumps(record, indent=2)+'\n')
    (a.out/'SHA256SUMS').write_text(''.join(sha(a.out/n)+'  '+n+'\n' for n in delivered)+sha(image)+'  image/vendor.img\n')
    print('PASS vendor readback/fsck; '+str(len(delivered))+' modules replaced, '+str(len(before)-len(changed))+' regular files and all metadata unchanged', flush=True)
    print('module '+str(module)+'\nvendor '+str(image), flush=True)
    return record


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--base-vendor', type=Path, default=BUILD/'wifi-first-boot-autojoin-20261027/image/vendor.img')
    ap.add_argument('--base-sha', default=BASE_SHA)
    ap.add_argument('--bridge-start', action='store_true')
    ap.add_argument('--boot', type=Path, default=BUILD/'dogfood-20261027-10-dev/boot.img')
    ap.add_argument('--kernel', type=Path, default=BUILD/'integ-20261027-43')
    ap.add_argument('--prepared', type=Path, default=BUILD/'integ43-host/battery-prepared')
    ap.add_argument('--source', type=Path, default=BUILD/'linux-7.2.10-gpu')
    ap.add_argument('--pmic-header', type=Path, default=BUILD/'agent-pg-stock-20261024/stage4/module/fp9929a-published.h')
    build(ap.parse_args())

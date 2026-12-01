#!/usr/bin/env python3
"""Build a small external module against immutable R4 headers/CRCs. Host only."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import hashlib
import gzip
import re

HERE = Path(__file__).resolve().parent
BASE = Path.home() / 'A9-build/mainline/demo-integrated-20261019'


def build(out, kernel=None, prepared=None):
    out = Path(out).resolve()
    assert shutil.disk_usage(out.parent).free > 15*1024**3 + 50*1024**2
    # Current incremental images must compile against their exact CRC/config,
    # rather than keep the compatibility module inherited from a binary base.
    prepared = Path(prepared) if prepared else (Path.home()/'A9-build/mainline/6r3-host/q6/obj' if kernel else BASE/'obj')
    source = Path.home()/'A9-build/mainline/linux-7.2.10' if kernel else BASE/'kernel'
    obj, mod = out / 'obj', out / 'module'
    obj.mkdir(parents=True, exist_ok=True)
    mod.mkdir(exist_ok=True)
    # Only prepared headers and build tools, not a second complete kernel tree.
    for name in ('include', 'scripts', 'arch/arm64/include'):
        shutil.copytree(prepared / name, obj / name, symlinks=True, dirs_exist_ok=True)
    for name in ('.config', 'Module.symvers', 'Makefile'):
        origin = Path(kernel)/name if kernel and name == 'Module.symvers' else prepared/name
        shutil.copyfile(origin, obj/name)
    if kernel:
        assert (obj/'.config').read_bytes() == (Path(kernel)/'kernel.config').read_bytes()
    if not (obj / 'source').exists():
        (obj / 'source').symlink_to(source)
    for name in ('Makefile', 'a9-usb-compat.c'):
        shutil.copyfile(HERE / name, mod / name)
    env = dict(os.environ)
    if kernel:
        paths = [str(p) for pattern in ('*gcc-wrapper-14.3.0/bin','*binutils*/bin','*gnumake*/bin',
            '*coreutils*/bin','*gnused*/bin','*gnugrep*/bin','*gawk*/bin','*findutils*/bin')
            for p in Path('/nix/store').glob(pattern)]
    else:
        paths = json.loads((BASE/'source.json').read_text())['tools']
    env['PATH'] = ':'.join(paths) + ':' + env['PATH']
    command = ['make', '-C', str(source), 'O=' + str(obj), 'M=' + str(mod),
               'ARCH=arm64', 'CROSS_COMPILE=aarch64-unknown-linux-gnu-', 'HOSTCC=gcc',
               'LOCALVERSION=+', '-j4', 'modules']
    with (out / 'module-build.log').open('w') as log:
        subprocess.run(command, env=env, check=True, stdout=log, stderr=subprocess.STDOUT)
    shutil.copyfile(mod / 'a9-usb-compat.ko', out / 'a9-usb-compat.ko')
    record = dict(host_only=True,hardware_tested=False,
        source_sha256=hashlib.sha256((HERE/'a9-usb-compat.c').read_bytes()).hexdigest(),
        module_sha256=hashlib.sha256((out/'a9-usb-compat.ko').read_bytes()).hexdigest())
    if kernel:
        import importlib.util
        spec=importlib.util.spec_from_file_location('abi',HERE.parent/'pmic/battery/module-payload.py')
        abi=importlib.util.module_from_spec(spec);spec.loader.exec_module(abi)
        expected={s[1]:int(s[0],16) for line in (Path(kernel)/'Module.symvers').read_text().splitlines()
                  if len(s:=line.split())>=4}
        imports=abi.imports(out/'a9-usb-compat.ko')
        assert imports and all(expected.get(name)==crc for name,crc in imports.items())
        release=re.search(rb'Linux version ([^ ]+)',gzip.decompress((Path(kernel)/'Image.gz').read_bytes())).group(1)
        assert b'vermagic='+release+b' ' in (out/'a9-usb-compat.ko').read_bytes()
        record['imports_checked']=len(imports)
        record['vermagic_verified']=True
    (out/'build.json').write_text(json.dumps(record,indent=2)+'\n')
    return out/'a9-usb-compat.ko'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--kernel', type=Path, help='exact current kernel config and exports')
    parser.add_argument('--prepared', type=Path, help='immutable prepared headers matching that config')
    args = parser.parse_args()
    build(args.out,args.kernel,args.prepared)


if __name__ == '__main__':
    main()

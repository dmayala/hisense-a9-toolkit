#!/usr/bin/env python3
"""Host-only Venus rebuild for the matching nonpixel-capable kernel.

Reuse prepared Kbuild tools/config without writing to the retained build.
Only Venus is recompiled. No Codec2 or firmware binary is changed.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp

HERE = Path(__file__).resolve().parent
ROOT = Path('/home/user/A9-build/mainline')
PATCHES = ('sm6115-stock-firmware.patch', 'sm6115-encoder-diag.patch',
           'sm6115-mapped-eos.patch', 'sm6115-encoder-variants.patch',
           'sm6115-first-frame.patch', 'sm6115-stock-encoder-buffers.patch')
KMOD = Path('/nix/store/r9w3d23q74l0vx73xc5m07chv6mrwi2h-kmod-31/bin')


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def symbols(path):
    return {r[1]: int(r[0], 16) for line in path.read_text().splitlines()
            if len(r := line.split()) >= 4}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--kernel', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--prepared', type=Path, default=ROOT/'integ29-host/encoder-trace-build')
    ap.add_argument('--source', type=Path, default=ROOT/'linux-7.2.10')
    a = ap.parse_args()
    out, kernel = a.out.resolve(), a.kernel.resolve()
    assert not out.exists(), 'preserve partial output; use a new output directory'
    assert shutil.disk_usage(out.parent).free >= 15_000_000_000 + 64*1024**2
    config = (kernel/'kernel.config').read_bytes()
    # The prepared effective config intentionally lacks out-of-tree Kconfig
    # names. Bind it to its original derivation; the new kernel changes no config.
    derivation = json.loads((a.prepared/'config-derivation.json').read_text())
    assert hashlib.sha256(config).hexdigest() == derivation['target_sha256']
    assert sha(a.prepared/'obj/.config') == derivation['effective_sha256']
    exports = symbols(kernel/'Module.symvers')
    assert 'qcom_smmu_nonpixel_domain_ready' in exports
    os.umask(0o077)
    out.mkdir()
    obj = out/'obj'
    shutil.copytree(a.prepared/'obj', obj, symlinks=True)
    # Symlink entries remain immutable inputs. Detach each output overwritten.
    sym = obj/'Module.symvers'
    sym.unlink(missing_ok=True)
    sym.write_text(''.join(line for line in (kernel/'Module.symvers').read_text().splitlines(True)
                          if '/venus/' not in line))
    venus = out/'module/drivers/media/platform/qcom/venus'
    venus.parent.mkdir(parents=True)
    shutil.copytree(a.source/'drivers/media/platform/qcom/venus', venus,
                    ignore=shutil.ignore_patterns('*.o', '*.ko', '.*.cmd', 'Module.symvers', 'modules.order'))
    include = out/'include/linux'
    include.mkdir(parents=True)
    shutil.copyfile(kernel/'kernel-source/include/linux/arm-smmu-qcom-nonpixel.h',
                    include/'arm-smmu-qcom-nonpixel.h')
    tool_dirs=[]
    for pattern in ('*gcc-wrapper-14.3.0/bin', '*aarch64-unknown-linux-gnu-binutils-2.44/bin',
                    '*gnumake*/bin', '*coreutils*/bin', '*gnused*/bin', '*gnugrep*/bin',
                    '*gawk*/bin', '*findutils*/bin', '*diffutils*/bin', '*bash-5*/bin'):
        tool_dirs.extend(str(p) for p in Path('/nix/store').glob(pattern))
    env = dict(os.environ, PATH=':'.join(tool_dirs)+':'+os.environ['PATH'])
    def run(argv, name):
        with (out/(name+'.log')).open('w') as log:
            sp.run(list(map(str, argv)), env=env, check=True, stdout=log, stderr=sp.STDOUT)
    for patch in PATCHES:
        run(['patch', '--batch', '--fuzz=0', '-d', out/'module', '-p1', '-i', HERE/patch], patch)
    command = ['make', '-C', a.source, 'O='+str(obj), 'M='+str(venus), 'ARCH=arm64',
               'CROSS_COMPILE=aarch64-unknown-linux-gnu-', 'HOSTCC=gcc', 'LOCALVERSION=+',
               'KCFLAGS=-I'+str(out/'include'), '-j3', 'modules']
    (out/'module-command.json').write_text(json.dumps(list(map(str, command)), indent=2)+'\n')
    run(command, 'modules')
    # Existing Venus exports keep their CRCs; all imports bind to the new kernel.
    assert symbols(venus/'Module.symvers') == symbols(a.prepared/'module/drivers/media/platform/qcom/venus/Module.symvers')
    modules = {}
    for p in sorted(venus.glob('*.ko')):
        imports = {r[1]:int(r[0],16) for line in sp.check_output(
            [KMOD/'modprobe', '--dump-modversions', p], text=True).splitlines() if len(r:=line.split())==2}
        assert all(exports.get(n)==crc for n,crc in imports.items()), p
        modules[p.name] = sha(p)
    assert set(modules) == {'venus-core.ko','venus-enc.ko','venus-dec.ko'}
    record = dict(exports_identical=True, compiled_sources_match_patch=True,
                  phone_access=False, hardware_tested=False, modules=modules,
                  kernel_exports_sha256=sha(kernel/'Module.symvers'),
                  source_sha256={'scripts/mainline/video/'+name:sha(HERE/name) for name in PATCHES},
                  compiled_source_sha256={p.name:sha(p) for p in venus.iterdir() if p.suffix in ('.c','.h')})
    (out/'kernel-trace-checks.json').write_text(json.dumps(record,indent=2)+'\n')
    print('STOCK_INTERNALS_MODULES_PASS: three Venus modules; all imports match new kernel')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build the LineageOS 24 RC2 kernel (Image.gz and the 103 modules) from the public export.

Recipe: the clean RC1-G effective source (rc1g/prepare.py, Linux v7.2.10 plus the
published patches), then the files of overlay/ copied over it (sleep policy, boot
deadline, pstore, PSCI/cpuidle, regulator/clock/UFS observability; 71 files), then
kernel.config as the final configuration. Same toolchain and path-map rules as rc1g.

Run it like rc1g (see README.md): through rc1g/toolchain.nix, on the folder export.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'rc1g'))
from build import run, config            # noqa: E402  (rc1g helpers)
from common import sha                    # noqa: E402
from prepare import prepare               # noqa: E402
from reproducibility import compiler_path_flags  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--export-root', type=Path, required=True)
    ap.add_argument('--upstream', type=Path, required=True)
    ap.add_argument('--work-dir', type=Path, required=True)
    ap.add_argument('--jobs', type=int, default=12)
    args = ap.parse_args()
    root = args.export_root.resolve()
    if not (root / 'scripts/mainline/kernel/rc2/overlay').is_dir():
        ap.error('use the public folder export')
    work = args.work_dir.resolve()
    if work.exists():
        ap.error('fresh work directory required')
    work.mkdir(parents=True)
    src, obj, package = work / 'source', work / 'obj', work / 'package'
    record = prepare(root, args.upstream, src)
    overlay = root / 'scripts/mainline/kernel/rc2/overlay'
    files = sorted(p for p in overlay.rglob('*') if p.is_file())
    for p in files:
        dest = src / p.relative_to(overlay)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            dest.chmod(0o644)
        shutil.copyfile(p, dest)
    (work / 'overlay-files.json').write_text(json.dumps(
        {p.relative_to(overlay).as_posix(): sha(p) for p in files}, indent=1, sort_keys=True) + '\n')
    obj.mkdir()
    package.mkdir()
    env = dict(os.environ)
    for name in ('CFLAGS', 'CXXFLAGS', 'CPPFLAGS', 'LDFLAGS', 'MAKEFLAGS', 'KBUILD_OUTPUT',
                 'KCONFIG_CONFIG', 'KBUILD_EXTRA_SYMBOLS', 'CC', 'HOSTCC', 'CROSS_COMPILE'):
        env.pop(name, None)
    flags = compiler_path_flags(work, src, obj)
    env.update(ARCH='arm64', CROSS_COMPILE='aarch64-unknown-linux-gnu-', HOSTCC='gcc', LOCALVERSION='+',
               KBUILD_BUILD_VERSION='1', KBUILD_BUILD_USER='a9', KBUILD_BUILD_HOST='release',
               KBUILD_BUILD_TIMESTAMP='1970-01-01 00:00:00 UTC', SOURCE_DATE_EPOCH='0',
               KBUILD_ABS_SRCTREE='0', PYTHONDONTWRITEBYTECODE='1', PYTHON3='python3', LC_ALL='C', TZ='UTC',
               NIX_HARDENING_ENABLE='', NIX_CFLAGS_COMPILE='', NIX_LDFLAGS='', KCFLAGS=flags, KAFLAGS=flags,
               CONFIG_SHELL=shutil.which('bash'))
    make = ['make', '-C', src, 'O=' + str(obj), 'SHELL=' + shutil.which('bash')]
    run([*make, 'a9_rc1g_defconfig'], work / 'defconfig.log', env)
    shutil.copyfile(root / 'scripts/mainline/kernel/rc2/kernel.config', obj / '.config')
    run([*make, 'olddefconfig'], work / 'olddefconfig.log', env)
    want, got = config(root / 'scripts/mainline/kernel/rc2/kernel.config'), config(obj / '.config')
    if want != got:
        diff = {k: (want.get(k), got.get(k)) for k in want.keys() | got.keys() if want.get(k) != got.get(k)}
        (work / 'config-mismatch.json').write_text(json.dumps(diff, indent=1, sort_keys=True))
        raise RuntimeError('olddefconfig changed kernel.config; see config-mismatch.json')
    run([*make, '-j' + str(args.jobs), 'Image.gz', 'modules', 'qcom/sm6115-a9-rc1g.dtb'], work / 'build.log', env)
    selected = {r['installed_path'].rsplit('/', 1)[1] for r in json.loads(
        (root / 'scripts/mainline/kernel/rc1/rc1a-modules-metadata.json').read_text())}
    modules = package / 'native-modules'
    modules.mkdir()
    for ko in sorted(obj.rglob('*.ko')):
        if ko.name in selected:
            shutil.copyfile(ko, modules / ko.name)
    if {p.name for p in modules.iterdir()} != selected:
        raise RuntimeError('missing modules')
    shutil.copyfile(obj / 'arch/arm64/boot/Image.gz', package / 'Image.gz')
    shutil.copyfile(obj / 'arch/arm64/boot/Image', package / 'Image')
    shutil.copyfile(obj / '.config', package / 'kernel.config')
    shutil.copyfile(obj / 'Module.symvers', package / 'Module.symvers')
    (package / 'result.json').write_text(json.dumps(
        {'Image.gz': sha(package / 'Image.gz'), 'modules': {p.name: sha(p) for p in sorted(modules.iterdir())}},
        indent=1, sort_keys=True) + '\n')
    print('DONE', package)


if __name__ == '__main__':
    main()

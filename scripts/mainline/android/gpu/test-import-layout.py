#!/usr/bin/env python3
"""Run actual Android Turnip image layout on the host; no Vulkan/DRM device.

Reuse a completed build-mesa.sh build, and show that the original object fails
while the patched object passes. The synthetic tu_device only supplies A610
capabilities; no device is created or opened. Outputs stay in --out.
"""
import argparse
import json
from pathlib import Path
import shlex
import subprocess as sp

HERE = Path(__file__).resolve().parent
SYSTEM = Path('/home/user/A9-build/mainline/adsp/d2-v8-20261017/system-image/system')
CF = Path('/home/user/A9-build/mainline/android/dl/cf_arm64_x/tf/VENDOR/lib64')
QEMU = '/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'


def run(argv, cwd, log):
    r = sp.run(list(map(str, argv)), cwd=cwd, capture_output=True, text=True)
    log.write_text(r.stdout + r.stderr)
    if r.returncode:
        raise RuntimeError(str(log) + ': ' + str(r.returncode))
    return r.stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--work', type=Path, required=True, help='A9_GPU_WORK from completed build')
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args(); a.out = a.out.resolve(); a.out.mkdir(parents=True, exist_ok=True)
    build = (a.work/'build-mesa/mesa').resolve(); source = (a.work/'mesa-src').resolve()
    entry = next(x for x in json.loads((build/'compile_commands.json').read_text())
                 if x['file'].endswith('/tu_image.cc'))
    compile = shlex.split(entry['command']); cleaned = []
    i = 0
    while i < len(compile):
        if compile[i] in ('-MD',):
            i += 1
        elif compile[i] in ('-MQ', '-MF', '-o', '-c'):
            i += 2
        else:
            cleaned.append(compile[i]); i += 1
    # Keep assertions in the test even though the production build uses NDEBUG.
    obj = a.out/'test.o'
    run([*cleaned, '-UNDEBUG', '-Werror', '-c', HERE/'test-import-layout.cc', '-o', obj],
        build, a.out/'compile.log')
    commands = run(['ninja', '-t', 'commands', 'src/freedreno/vulkan/libvulkan_freedreno.so'],
                   build, a.out/'ninja-commands.log').splitlines()
    link = shlex.split(commands[-1]); keep = []; i = 0
    while i < len(link):
        if link[i] == '-o':
            i += 2
        elif link[i] == '-shared' or link[i].startswith(('-Wl,-soname,', '-Wl,--version-script=')):
            i += 1
        else:
            keep.append(link[i]); i += 1
    patched = a.out/'layout-patched'
    run([*keep, obj, '-o', patched], build, a.out/'link-patched.log')
    # Recompile only upstream tu_image.cc, leaving every dependency identical.
    original = a.out/'tu_image-original.cc'
    original.write_bytes(sp.check_output(['git', '-C', source, 'show', 'HEAD:src/freedreno/vulkan/tu_image.cc']))
    baseline_obj = a.out/'tu_image-original.o'
    run([*cleaned, '-c', original, '-o', baseline_obj], build, a.out/'compile-original.log')
    baseline_link = [str(baseline_obj) if x.endswith('/tu_image.cc.o') else x for x in keep]
    baseline = a.out/'layout-original'
    run([*baseline_link, obj, '-o', baseline], build, a.out/'link-original.log')
    libs = ':'.join(map(str, (CF, SYSTEM/'lib64/bootstrap', SYSTEM/'lib64')))
    for exe, expected in ((baseline, 1), (patched, 0)):
        r = sp.run([QEMU, '-E', 'LD_LIBRARY_PATH='+libs, SYSTEM/'bin/bootstrap/linker64', exe],
                   capture_output=True, text=True, timeout=20)
        (a.out/(exe.name+'.log')).write_text(r.stdout+r.stderr)
        print(exe.name+':\n'+r.stdout+r.stderr, end='')
        if r.returncode != expected:
            raise RuntimeError(str(exe)+': unexpected status '+str(r.returncode))
        if r.stdout.count('PASS') != (3 if expected else 5) or r.stdout.count('FAIL') != (2 if expected else 0):
            raise RuntimeError('unexpected layout regression result')
    print('PASS actual Turnip/FDL regression: upstream fails two implicit imports, patch passes all five')


if __name__ == '__main__': main()

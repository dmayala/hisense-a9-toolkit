#!/usr/bin/env python3
"""Compile/run the adapter with an already-built AOSP host liblp. No device I/O."""
import argparse
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--android-root', type=Path, required=True)
    p.add_argument('--libcxx-headers', type=Path, required=True)
    p.add_argument('--clang', type=Path, required=True)
    p.add_argument('--linker', type=Path, required=True)
    p.add_argument('--gcc-runtime', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=False)
    libs = a.android_root / 'out/host/linux-x86/lib64'
    binary = a.out / 'a9-owner-lp-host'
    command = [str(a.clang), '-std=c++20', '-Wall', '-Wextra', '-Werror', '-nostdinc++',
               '-isystem', str(a.libcxx_headers), '-I', str(a.android_root / 'system/fs/fs_mgr/liblp/include'),
               '-I', str(a.android_root / 'system/libbase/include'), str(HERE / 'owner-lp.cpp'),
               '--ld-path=' + str(a.linker), '-L', str(libs), '-Wl,-rpath,' + str(libs),
               '-Wl,--allow-shlib-undefined', '-l:liblp.so', '-l:libc++.so', '-l:libbase.so', '-l:liblog.so',
               '-o', str(binary)]
    with (a.out / 'compile.log').open('w') as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
    env = dict(os.environ, LD_LIBRARY_PATH=str(libs) + ':' + str(a.gcc_runtime))
    with (a.out / 'self-test.log').open('w') as log:
        subprocess.run([str(binary), 'self-test'], env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    print('Real host liblp planning, metadata round-trip, and durable journal self-test PASS')


if __name__ == '__main__':
    main()

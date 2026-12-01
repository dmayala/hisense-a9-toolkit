#!/usr/bin/env python3
"""Run the same five groups with retained Android mksh/Toybox. No device I/O."""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--system', type=Path, required=True, help='retained Android system/ with bin/sh, linker64, toybox and lib64')
    p.add_argument('--awk', type=Path, required=True)
    p.add_argument('--qemu', required=True)
    p.add_argument('--scratch', type=Path, required=True)
    a = p.parse_args()
    with tempfile.TemporaryDirectory(prefix='rc1f-android-', dir=a.scratch) as t:
        root = Path(t); binaries = root / 'bin'; binaries.mkdir(); wrappers = root / 'wrappers'; wrappers.mkdir()
        for name, source in [('linker64', a.system / 'bin/linker64'), ('sh', a.system / 'bin/sh'),
                             ('toybox', a.system / 'bin/toybox'), ('awk', a.awk)]:
            shutil.copyfile(source, binaries / name); (binaries / name).chmod(0o700)
        raw = (binaries / 'awk').read_bytes(); offset = struct.unpack_from('<Q', raw, 32)[0]
        size, count = struct.unpack_from('<HH', raw, 54)
        dynamic = any(struct.unpack_from('<I', raw, offset + i * size)[0] == 3 for i in range(count))
        bash = shutil.which('bash'); assert bash
        for app in ('od','stat','sed','tr','find','du','cp','mkdir','rm','head','tail','cut','wc','dd','timeout',
                    'awk','mv','readlink','ln','grep','cat','sort','tar','sha256sum','rmdir','chmod','flock'):
            if app == 'awk':
                command = [a.qemu, '-L', '/', str(binaries / 'linker64'), str(binaries / 'awk')] if dynamic else [a.qemu, str(binaries / 'awk')]
            else:
                command = [a.qemu, '-L', '/', str(binaries / 'linker64'), str(binaries / 'toybox'), app]
            wrapper = wrappers / app
            wrapper.write_text('#!' + bash + '\nexec ' + shlex.join(command) + ' "$@"\n'); wrapper.chmod(0o700)
        shell = [a.qemu, '-L', '/', str(binaries / 'linker64'), str(binaries / 'sh')]
        env = dict(os.environ, LD_LIBRARY_PATH=str(a.system / 'lib64'), PATH=str(wrappers) + ':' + os.environ['PATH'],
                   A9_OWNER_TEST_SHELL=json.dumps(shell))
        subprocess.run([*shell, '-c', 'echo ANDROID_SHELL_READY'], env=env, check=True, timeout=10)
        subprocess.run(['python3', '-B', str(HERE / 'test_owner_install.py')], env=env, check=True, timeout=300)


if __name__ == '__main__':
    main()

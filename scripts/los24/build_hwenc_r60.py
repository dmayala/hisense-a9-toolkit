#!/usr/bin/env python3
"""Build the opt-in 640x480 synthetic encoder diagnostic; never access a phone."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp

HERE = Path(__file__).resolve().parent
NDK = Path('/nix/store/f2n16g0sj97brhnfvj6wavpgv0qix94b-android-sdk-ndk-27.0.12077973/libexec/android-sdk/ndk/27.0.12077973/toolchains/llvm/prebuilt/linux-x86_64')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    out = a.out.resolve()
    allowed = (Path('/share/build/los24-r60-hwenc-evidence'), HERE.parents[1])
    if not any(out.is_relative_to(p) for p in allowed) or out.exists():
        ap.error('new directory in this worktree or /share/build/los24-r60-hwenc-evidence required')
    if shutil.disk_usage(out.parent).free < 15*1024**3 + 1024**2:
        ap.error('15 GiB floor plus 1 MiB scratch required')
    os.umask(0o077)
    # Yamamoto explicitly exempted this standalone NDK compile from the LOS
    # tree lock. It neither invokes Soong nor writes under /share/build/los24.
    out.mkdir()
    source = HERE/'hwenc_r60.c'
    shared = HERE.parent/'mainline/video/qualification/qualify.c'
    command = ['nice', '-n', '19', str(NDK/'bin/aarch64-linux-android30-clang'), '-std=c11',
        '-D_POSIX_C_SOURCE=200809L', '-O2', '-Wall', '-Wextra', '-Werror',
        str(source), '-lmediandk', '-llog', '-lEGL', '-lGLESv2', '-landroid',
        '-o', str(out/'hwenc-r60')]
    with (out/'build.log').open('w') as log:
        sp.run(command, check=True, stdout=log, stderr=sp.STDOUT, timeout=60)
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    record = dict(width=640, height=480, frames=30, fps=10, bitrate=300000,
        hardware_tested=False, vendor_delta=[], command=command,
        native_deadline_seconds=dict(create=12, encode=35),
        sources={str(p.relative_to(HERE.parents[1])): sha(p)
                 for p in (source, shared, Path(__file__).resolve())},
        files={'hwenc-r60': dict(sha256=sha(out/'hwenc-r60'),
                                size=(out/'hwenc-r60').stat().st_size)})
    (out/'MANIFEST.json').write_text(json.dumps(record, indent=2)+'\n')
    print(json.dumps(record['files']))


if __name__ == '__main__':
    main()

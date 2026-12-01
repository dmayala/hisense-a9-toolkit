#!/usr/bin/env python3
"""LOS24 ATS time payload; offline build, shared by persistent renderers."""
import json
from pathlib import Path
import subprocess as sp
import make_a_ram as common

HERE = Path(__file__).resolve().parent
TIME = common.REPO/'scripts/mainline/time'
CC = Path('/nix/store/00sy1wdgz3h4bgpsjp2g7a8v0j9b1vqr-aarch64-unknown-linux-musl-gcc-wrapper-16.2.0/bin/aarch64-unknown-linux-musl-gcc')
BINARY = 'bin/a9-time'
RC = 'etc/init/init.a9-time.rc'
METADATA = {
    BINARY: dict(mode='0755', uid='0', gid='0', label='u:object_r:a9_time_exec:s0'),
    RC: dict(mode='0644', uid='0', gid='0', label='u:object_r:vendor_configs_file:s0'),
}


def build(out):
    out = Path(out); out.mkdir()
    command = [str(CC), '-static', '-O2', '-Wall', '-Wextra', '-Werror',
               '-fstack-protector-strong', str(TIME/'a9-time.c'), str(TIME/'time-log.c'),
               '-o', str(out/'a9-time')]
    sp.run(command, check=True)
    headers = sp.check_output([str(CC.with_name('aarch64-unknown-linux-musl-readelf')),
                              '-h', '-l', '-d', str(out/'a9-time')], text=True)
    (out/'elf-headers.txt').write_text(headers)
    if 'AArch64' not in headers or 'INTERP' in headers or '(NEEDED)' in headers:
        raise ValueError('static ARM64 time helper required')
    sources = [TIME/n for n in ('a9-time.c', 'ats.h', 'time-log.c', 'time-log.h')]
    sources += [HERE/'init.a9-time.rc', Path(__file__)]
    (out/'build.json').write_text(json.dumps(dict(command=command,
        sources={str(p.relative_to(common.REPO)): common.sha(p) for p in sources},
        binary_sha256=common.sha(out/'a9-time'), phone_access=False), indent=2)+'\n')
    return {BINARY: (out/'a9-time').read_bytes(), RC: (HERE/'init.a9-time.rc').read_bytes()}

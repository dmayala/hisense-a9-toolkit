#!/usr/bin/env python3
"""Build a static ARM64 ATS helper and metadata for the common vendor path."""
from pathlib import Path
import hashlib
import importlib.util
import json
import subprocess as sp

HERE = Path(__file__).resolve().parent
BINARY = 'bin/a9-time'
RC = 'etc/init/init.a9-time.rc'
CC = '/nix/store/ik128k4xm49sbm27i1nzxlr06aflixma-aarch64-unknown-linux-musl-gcc-wrapper-14.3.0/bin/aarch64-unknown-linux-musl-gcc'


def stage(out, read, system, vendor):
    """Time-only overlay using the exact paired SYSTEM's policy inputs."""
    out = Path(out); out.mkdir()
    result = payload(out / 'binary', read)
    spec = importlib.util.spec_from_file_location('time_boot_policy', HERE.parent / 'release/boot-policy.py')
    policy = importlib.util.module_from_spec(spec); spec.loader.exec_module(policy)
    result.update(policy.build_policy(system, vendor, out / 'policy', (HERE / 'time.cil').read_bytes()))
    with (out / 'init-verifier.log').open('w') as log:
        sp.run([policy.TOOLS / 'host_init_verifier', HERE / 'init.a9-time.rc'],
               check=True, stdout=log, stderr=sp.STDOUT)
    return result


def label(image, out):
    """The release installer inherits template labels; give this binary its domain."""
    path = Path(out) / 'time-exec-label'
    path.write_bytes(b'u:object_r:a9_time_exec:s0\0')
    sp.run(['debugfs', '-w', '-R', f'ea_set -f {path} /{BINARY} security.selinux', str(image)],
           check=True, capture_output=True)


def payload(out, read):
    out = Path(out); out.mkdir()
    command = [CC, '-static', '-O2', '-Wall', '-Wextra', '-Werror',
               '-fstack-protector-strong', str(HERE/'a9-time.c'), str(HERE/'time-log.c'),
               '-o', str(out/'a9-time')]
    sp.run(command, check=True)
    contexts = 'etc/selinux/vendor_file_contexts'
    fc = read(contexts)
    for line in (b'/vendor/bin/a9-time u:object_r:a9_time_exec:s0',
                 b'/data/vendor/time(/.*)? u:object_r:a9_time_data_file:s0'):
        if line not in fc.splitlines(): fc += b'\n' + line + b'\n'
    result = {BINARY: (out/'a9-time').read_bytes(), RC: (HERE/'init.a9-time.rc').read_bytes(), contexts: fc}
    (out/'build.json').write_text(json.dumps(dict(host_only=True, hardware_tested=False,
        command=command, source_sha256={n:hashlib.sha256((HERE/n).read_bytes()).hexdigest()
        for n in ('a9-time.c', 'ats.h', 'time-log.c', 'time-log.h', 'init.a9-time.rc', 'time.cil')},
        binary_sha256=hashlib.sha256(result[BINARY]).hexdigest()), indent=2)+'\n')
    return result

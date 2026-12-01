#!/usr/bin/env python3
"""Query launch and runtime permissions in the exact installed policy bytes."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess as sp

HERE = Path(__file__).resolve().parent
CC = '/nix/store/23wxjvr0712zdrjlkg3p4533g8f8g1if-gcc-wrapper-14.3.0/bin/gcc'
DEV = '/nix/store/blq676h0hx4dq5hlrn6gbxa7zygkvqvz-libsepol-3.8.1-dev/include'
LIB = '/nix/store/q97pqkiy6bc27zh80167c8w478wbvg42-libsepol-3.8.1/lib/libsepol.a'


def check(image, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=False)
    data = sp.check_output(['debugfs', '-R', 'cat /etc/selinux/precompiled_sepolicy', str(image)],
                           stderr=sp.DEVNULL)
    policy = out / 'precompiled_sepolicy'; policy.write_bytes(data)
    tool = out / 'policy-check'
    command = [CC, '-O2', '-Wall', '-Wextra', '-Werror', '-I' + DEV,
               str(HERE / 'policy-check.c'), LIB, '-Wl,--wrap=sepol_polcap_getname', '-o', str(tool)]
    sp.run(command, check=True)
    init, time, exe = 'u:r:init:s0', 'u:r:a9_time:s0', 'u:object_r:a9_time_exec:s0'
    obj = lambda name: 'u:object_r:' + name + ':s0'
    queries = [
        # Exec access in the old domain is independent of the type transition.
        *[(init, exe, 'file', p, '1') for p in ('execute', 'read', 'open', 'getattr')],
        (init, exe, 'process', 'type_transition', time),
        *[(init, time, 'process', p, '1') for p in ('transition', 'siginh', 'rlimitinh', 'noatsecure')],
        *[(time, exe, 'file', p, '1') for p in ('entrypoint', 'execute', 'read', 'open', 'map')],
        (time, init, 'process', 'sigchld', '1'),
        (time, time, 'capability', 'sys_time', '1'),
        (time, obj('rtc_device'), 'chr_file', 'read', '1'),
        (time, obj('rtc_device'), 'chr_file', 'write', '0'),
        # Atomic open/create -> write -> fsync -> rename -> directory fsync.
        # fsync uses the existing write permission, with no separate SELinux bit.
        *[(time, obj('a9_time_data_file'), 'dir', p, '1') for p in
          ('search', 'open', 'read', 'getattr', 'write', 'add_name', 'remove_name')],
        *[(time, obj('a9_time_data_file'), 'file', p, '1') for p in
          ('create', 'open', 'read', 'write', 'getattr', 'rename', 'unlink')],
        (time, obj('a9_time_data_file'), 'file', 'type_transition', obj('a9_time_data_file')),
        (time, obj('system_file'), 'dir', 'getattr', '1'),
        *[(time, time, 'unix_dgram_socket', p, '1') for p in ('create', 'write', 'getattr')],
        (time, obj('socket_device'), 'dir', 'search', '1'),
        (time, obj('logdw_socket'), 'sock_file', 'write', '1'),
        (time, 'u:r:logd:s0', 'unix_dgram_socket', 'sendto', '1'),
        *[(time, obj(n), 'file', 'write', '0') for n in
          ('vendor_persist_data_file', 'vendor_data_file', 'system_data_file')],
        (time, obj('block_device'), 'blk_file', 'write', '0'),
        # The wrapped-mount path uses an explicit seclabel with /system/bin/sh.
        # Confirm the existing launcher works under the same init policy.
        (init, obj('shell_exec'), 'file', 'execute', '1'),
        (init, 'u:r:a9ml_rootsh:s0', 'process', 'transition', '1'),
        ('u:r:a9ml_rootsh:s0', obj('shell_exec'), 'file', 'entrypoint', '1'),
    ]
    rows = []
    with (out / 'queries.log').open('w') as log:
        for query in queries:
            result = sp.run([str(tool), str(policy), *query], capture_output=True, text=True)
            log.write(result.stdout + result.stderr); log.flush()
            if result.returncode:
                raise ValueError('compiled policy query failed: ' + result.stdout + result.stderr)
            rows.append(result.stdout.strip())
    # No bitmaps, capabilities or other policy bytes are removed for this query.
    assert policy.read_bytes() == data
    result = dict(status='PASS', exact_image=str(Path(image).resolve()),
                  precompiled_policy_sha256=hashlib.sha256(data).hexdigest(),
                  policy_bytes_modified=False, policycap_bitmap_modified=False,
                  host_compatibility='libsepol 3.8 name lookup extended only for Android functionfs_seclabel bit12',
                  compiler_command=command, queries=rows)
    (out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print('PASS exact compiled policy: init execute + type_transition + entrypoint, enforcing runtime access, wrapped-mount comparison')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vendor-image', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    check(args.vendor_image, args.out)

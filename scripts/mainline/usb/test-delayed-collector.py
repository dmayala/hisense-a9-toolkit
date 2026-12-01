#!/usr/bin/env python3
"""Focused cached Android-shell rehearsal; no device access."""
from pathlib import Path
import os
import signal
import shlex
import subprocess as sp
import tempfile
import time

HERE = Path(__file__).resolve().parent
ANDROID = Path('/home/user/A9-build/mainline/sol-wifi/target-audit')
QEMU = '/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64'
SHELL = [QEMU, str(ANDROID/'linker64'), str(ANDROID/'system/bin/sh')]

with tempfile.TemporaryDirectory(prefix='usb-delayed-') as temp:
    root = Path(temp)
    def put(name, text):
        path = root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path
    put('proc/uptime', '100.00 0.00\n')
    put('proc/self/mountinfo', '1 0 0:1 / /sys/kernel/debug rw - debugfs debugfs rw\n')
    put('sys/kernel/debug/usb/4e00000.usb/ep1out/software_state',
        'software_state_version=1 active=1 pending=2 started=0 hwo=0\n')
    (root/'data/local/tmp').mkdir(parents=True)
    for name, args in {'sh': SHELL,
                       'sleep': [QEMU, str(ANDROID/'linker64'), str(ANDROID/'system/bin/toybox'), 'sleep'],
                       'awk': [QEMU, str(ANDROID/'linker64'), str(ANDROID/'system/bin/awk')],
                       'getprop': ['true']}.items():
        put('bin/'+name, '#!/bin/sh\nexec '+shlex.join(args)+' "$@"\n').chmod(0o755)
    env = dict(os.environ, USB_DIAG_ROOT=str(root),
               LD_LIBRARY_PATH=str(ANDROID/'lib64'), PATH=str(root/'bin')+':'+os.environ['PATH'])
    log = root/'data/local/tmp/adb-out-queue-delayed.txt'
    command = SHELL+[str(HERE/'collect-adb-out-delayed.sh'), '1']
    proc = sp.Popen(command, env=env, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.PIPE)
    for _ in range(100):
        if log.exists() and 'delay_seconds=1' in log.read_text():
            break
        time.sleep(.02)
    else:
        raise AssertionError('logger never started')
    proc.send_signal(signal.SIGHUP)
    stdout, stderr = proc.communicate(timeout=25)
    assert proc.returncode == 0, (proc.returncode, stderr)
    assert stdout == b''
    content = log.read_text()
    assert 'queue.before.ep1out.pending=2' in content
    assert 'queue.after.ep1out.pending=2' in content
    assert 'out_queue_capture_complete=1' in content
    assert 'delayed_capture_rc=0\ndelayed_capture_complete=1' in content
    assert log.stat().st_mode & 0o777 == 0o600
    print('PASS delayed Android capture survives HUP and writes the complete local log mode 0600')
    refused = sp.run(command, env=env, capture_output=True, timeout=5)
    assert refused.returncode == 2 and log.read_text() == content
    log.unlink()
    sentinel = put('sentinel', 'unchanged\n')
    log.symlink_to(sentinel)
    refused = sp.run(command, env=env, capture_output=True, timeout=5)
    assert refused.returncode == 2 and sentinel.read_text() == 'unchanged\n'
    print('PASS existing logs and symlinks are preserved')

    # The failed cap5 acquisition had no mounted debugfs. Keep that distinct
    # from a mounted filesystem with a missing/denied diagnostic node.
    (root/'sys/kernel/debug/usb/4e00000.usb/ep1out/software_state').unlink()
    command = SHELL+[str(HERE/'collect-adb-out-queue.sh')]
    def unavailable(expected):
        before = {str(p): p.read_bytes() for p in root.rglob('*') if p.is_file()}
        result = sp.run(command, env=env, capture_output=True, text=True, timeout=5)
        assert result.returncode == 2
        assert 'software_state_available=0\n' in result.stdout
        assert 'software_state_unavailable_reason='+expected+'\n' in result.stdout
        assert 'PRIVATE' not in result.stdout
        assert before == {str(p): p.read_bytes() for p in root.rglob('*') if p.is_file()}
    put('proc/self/mountinfo', '1 0 0:1 / /PRIVATE rw - tmpfs PRIVATE rw\n')
    unavailable('debugfs_not_mounted')
    print('PASS absent debugfs mount is explicit and no mount metadata leaks')
    put('proc/self/mountinfo', '1 0 0:1 / /sys/kernel/debug rw - debugfs debugfs rw\n')
    unavailable('software_state_missing_or_unreadable')
    print('PASS mounted debugfs with no readable node is distinguished')
    (root/'proc/self/mountinfo').unlink()
    unavailable('debugfs_mount_state_unavailable')
    print('PASS missing mount information remains unknown')

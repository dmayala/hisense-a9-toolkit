#!/usr/bin/env python3
"""Host-owned renewal of the existing Android deadman lease, until owner end."""
import argparse
import ctypes
import importlib.util
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

spec = importlib.util.spec_from_file_location('lease_adb_host', Path(__file__).with_name('adb_host.py'))
adb_host = importlib.util.module_from_spec(spec); spec.loader.exec_module(adb_host)


def renew(adb, deadline, now=time.monotonic, run=subprocess.run, report=print, probe=None):
    remaining = math.ceil(deadline-now())
    if remaining <= 0:
        return False
    # A warm restart removes both the adb transport and the volatile lease.
    # Do not push root scripts into that expected outage. A single read-only
    # shell probe replaces those doomed pushes; the existing offline recovery
    # handles a wedged host transport without resending any reboot.
    probe = probe or adb_host.Host(adb).run
    try:
        ready = probe([adb, 'shell', '-T',
                       'printf "A9_HOLD_READY slot=%s completed=%s\\n" '
                       '"$(getprop ro.boot.slot_suffix)" "$(getprop sys.boot_completed)"'],
                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                      timeout=min(3, remaining))
        if ready.returncode:
            kind = adb_host.error_kind(ready.stdout.decode(errors='replace'))
            report('HOLD_LEASE waiting=transport' if kind in (1, 2, 4)
                   else 'HOLD_LEASE failure=boot_probe')
            return False
        status = ready.stdout.replace(b'\r', b'').strip()
        if status in (b'A9_HOLD_READY slot=_b completed=', b'A9_HOLD_READY slot=_b completed=0'):
            report('HOLD_LEASE waiting=boot')
            return False
        if status != b'A9_HOLD_READY slot=_b completed=1':
            report('HOLD_LEASE failure=boot_identity')
            return False
    except subprocess.TimeoutExpired:
        report('HOLD_LEASE failure=boot_probe_timeout')
        return False
    except OSError:
        report('HOLD_LEASE failure=host_io')
        return False
    remaining = math.ceil(deadline-now())
    if remaining <= 0:
        return False
    # Root already owns the vendor property; ordinary shell owns the FBE
    # heartbeat. Keep the same 21600s cap and 600s freshness after owner loss.
    bound = r'''[ "$(getprop ro.boot.slot_suffix)" = _b ] || exit 1
stay=$(sed -n 's/^STAY=//p' /vendor/bin/a9ml-deadman.sh)
case "$stay" in /dev/a9-row29-hold/stay|/data/local/tmp/a9-stay) ;; *) exit 1;; esac
read -r up rest < /proc/uptime || exit 1
up=${up%%.*}
case "$up" in ''|*[!0-9]*) exit 1;; esac
cap=$((up + REMAINING + 60))
[ "$cap" -le 21600 ] || cap=21600
setprop vendor.a9ml.maxstay "$cap" || exit 1
[ "$(getprop vendor.a9ml.maxstay)" = "$cap" ] || exit 1
printf '%s\n' "$stay"
'''.replace('REMAINING', str(remaining))
    heartbeat = r'''[ "$(getprop ro.boot.slot_suffix)" = _b ] || exit 1
stay=STAY_PATH
touch "$stay"
'''
    try:
        # Let the helper time out its adb client and emit its diagnostic before
        # our outer timeout. Previously its 30s/70s calls outlived this 10s wait.
        result = run([sys.executable, '-B', str(Path(__file__).with_name('onb-root.py')),
                      '--timeout', str(min(8, remaining))],
                     input=bound.encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
        if result.returncode:
            # Never forward arbitrary root/adb output: it can contain private
            # identifiers. Preserve only the helper's fixed numeric protocol.
            phase = re.findall(rb'^A9_ONB_TRANSPORT phase=([123]) rc=(-?\d{1,5})$', result.stdout, re.M)
            kind = re.findall(rb'^A9_ONB_ERROR kind=([0-6])$', result.stdout, re.M)
            detail = (' phase='+phase[-1][0].decode()+' rc='+phase[-1][1].decode()) if phase else ''
            detail += ' kind='+kind[-1].decode() if kind else ''
            report('HOLD_LEASE failure=root'+detail)
            return False
        if result.stdout.strip() not in (b'/dev/a9-row29-hold/stay', b'/data/local/tmp/a9-stay'):
            report('HOLD_LEASE failure=lease_path')
            return False
        if now() >= deadline:
            return False
        heartbeat = heartbeat.replace('STAY_PATH', result.stdout.strip().decode('ascii'))
        okay = run([adb, 'shell', '-T', heartbeat], stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=min(10, max(.001, deadline-now()))).returncode == 0
        if not okay:
            report('HOLD_LEASE failure=heartbeat')
        return okay
    except subprocess.TimeoutExpired:
        report('HOLD_LEASE failure=timeout')
        return False
    except OSError:
        report('HOLD_LEASE failure=host_io')
        return False  # Reconnect after reboot; never renew beyond owner end.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deadline', type=float, required=True)
    args = parser.parse_args()
    parent = os.getppid()
    # The existing b-try owner alone controls this keeper's lifetime.
    stopped = False
    def stop(*_):
        nonlocal stopped
        stopped = True
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    if ctypes.CDLL(None).prctl(1, signal.SIGTERM, 0, 0, 0) != 0:
        return 1
    if os.getppid() != parent or parent == 1:
        return 1
    next_renewal = 0
    while not stopped and os.getppid() == parent and time.monotonic() < args.deadline:
        if time.monotonic() >= next_renewal:
            okay = renew(os.environ['ADB'], args.deadline)
            print('HOLD_LEASE renewed='+str(int(okay)), flush=True)
            next_renewal = time.monotonic() + (60 if okay else 3)
        time.sleep(min(1, max(0, args.deadline-time.monotonic())))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

#!/usr/bin/env python3
"""Read-only/diagnostic privacy smoke in the cached Android mksh, on fixtures."""
from pathlib import Path
import os
import subprocess as sp
import tempfile
import time
import shutil

HERE = Path(__file__).resolve().parent
ANDROID = Path('/home/user/A9-build/mainline/sol-wifi/target-audit')
QEMU = '/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64'


def put(root, name, data):
    p = root/name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data)
    return p


def snapshot(root):
    return {str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mode)
            for p in root.rglob('*') if p.is_file() and not p.is_symlink()} | {
                str(p.relative_to(root)): ('symlink', os.readlink(p))
                for p in root.rglob('*') if p.is_symlink()}


with tempfile.TemporaryDirectory(prefix='usb-collect-') as tmp:
    root = Path(tmp)
    bins = root/'bin'
    bins.mkdir()
    commands = {
        'cat': 'echo external_cat_is_not_allowed >&2; exit 91',
        'getprop': 'case "$1" in sys.usb.configfs) echo 2;; sys.usb.ffs.ready) echo 1;; init.svc.adbd) echo running;; esac',
        'dmesg': f'[ "$#" = 0 ] || exit 1\n{shutil.which("cat")} "$USB_DIAG_ROOT/kernel-fixture"',
        'logcat': f'[ "$1" = -d ] || exit 1\n{shutil.which("cat")} "$USB_DIAG_ROOT/logcat-fixture"',
    }
    for name, body in commands.items():
        put(root, 'bin/'+name, '#!/bin/sh\n'+body+'\n').chmod(0o755)
    # Exercise the selected Android awk and Toybox applets as well as mksh.
    for name in ('awk', 'readlink', 'timeout'):
        applet = ANDROID/'system/bin'/('awk' if name == 'awk' else 'toybox')
        suffix = '' if name == 'awk' else ' '+name
        put(root, 'bin/'+name, f'#!/bin/sh\nexec {QEMU} {ANDROID}/linker64 {applet}{suffix} "$@"\n').chmod(0o755)
    env = dict(os.environ, USB_DIAG_ROOT=str(root),
               LD_LIBRARY_PATH=str(ANDROID/'lib64'), PATH=str(bins)+':'+os.environ['PATH'])

    def run(*args):
        before = snapshot(root)
        r = sp.run([QEMU, str(ANDROID/'linker64'), str(ANDROID/'system/bin/sh'),
                    str(HERE/'collect-adb-stall.sh'), *args], env=env,
                   capture_output=True, text=True, check=True, timeout=20)
        assert snapshot(root) == before, 'collector modified fixture files'
        assert 'usb_stall_snapshot_complete=1' in r.stdout
        return r.stdout

    # Missing debugfs/proc files must still complete, without reading real /proc.
    put(root, 'kernel-fixture', '')
    put(root, 'logcat-fixture', '')
    out = run()
    assert 'udc_count=0' in out and 'adbd_process_count=0' in out
    print('PASS missing files complete without mutation')

    for name, data in {
        'proc/uptime': '120.00 50.00\n',
        'proc/meminfo': 'MemAvailable: 123456 kB\nDirty: 8 kB\n',
        'proc/sys/fs/aio-nr': '16\n',
        'proc/sys/fs/aio-max-nr': '65536\n',
        'proc/interrupts': ' 5: 10 20 GIC dwc3\n',
        'proc/7/comm': 'adbd\n',
        'proc/7/status': 'Name: adbd\nState:\tS (sleeping)\nThreads:\t8\n',
        'proc/7/task/7/comm': 'UsbFfs-worker\n',
        'proc/7/task/7/syscall': '63 0x9 0xPRIVATE 0xPRIVATE 0xPRIVATE\n',
        'proc/7/fdinfo/9': 'eventfd-count: 0\neventfd-id: 99123\n',
        'config/usb_gadget/g1/functions/ffs.adb/ready': '1\n',
        'sys/kernel/debug/usb/4e00000.usb/ep1out/transfer_type': 'bulk\n',
        'sys/kernel/debug/usb/4e00000.usb/ep2in/transfer_type': '--\n',
        'proc/7/task/7/wchan': 'eventfd_read\n',
        'proc/7/task/7/stack': '[<0123456789abcdef>] ffs_epfile_io+0x10/0x80\n',
        'sys/class/udc/test/state': 'configured\n',
        'sys/class/udc/test/current_speed': 'high-speed\n',
        'sys/class/android_usb/android0/state': 'CONFIGURED\n',
        'sys/bus/platform/devices/4e00000.usb/power/runtime_status': 'active\n',
        'sys/kernel/debug/wakeup_sources': 'name active_count event_count\nandroid0 3 4\n',
        'config/usb_gadget/g1/UDC': 'test\n',
        'dev/usb-ffs/adb/ep0': '',
    }.items():
        put(root, name, data)
    (root/'proc/7/fd').mkdir()
    (root/'proc/7/fd/9').symlink_to('anon_inode:[eventfd]')
    (root/'proc/7/fd/10').symlink_to('/dev/usb-ffs/adb/ep1')
    out = run()
    for expected in ('udc.1.state=configured', 'dwc3.runtime_status=active',
                     'android0_wakeup_stats=3 4', 'usb_irq_counter=30',
                     'adbd.1.thread.1.wait=eventfd_read', 'stack=ffs_epfile_io',
                     'role=usb_worker', 'syscall_fd_kind=eventfd',
                     'eventfd_count_hex=0', 'kind=ffs_adb_ep1',
                     'ffs.adb.descriptors_ready=1',
                     'dwc3.ep1out.transfer_type=bulk',
                     'dwc3.ep2in.transfer_type=disabled',
                     'fast_end_uptime_seconds=120.00', 'kernel_log_rc=skipped',
                     'aio_current=16', 'aio_max=65536'):
        assert expected in out, expected
    # Reproduce the real proc-sysctl partial-read semantics on this HOST only.
    # A regular fixture cannot model the handler's EOF after its first read.
    host_sysctl = Path('/proc/sys/fs/aio-max-nr')
    expected = host_sysctl.read_text().strip()
    functions = (HERE/'collect-adb-stall.sh').read_text().split("printf 'usb_stall_snapshot_version=", 1)[0]
    probe = put(root, 'sysctl-probe.sh', functions +
                f'\nscalar {host_sysctl}\nprintf "legacy=%s\\n" "$scalar_value"\n'
                f'number buffered {host_sysctl}\n')
    r = sp.run([QEMU, str(ANDROID/'linker64'), str(ANDROID/'system/bin/sh'), str(probe)],
               env=env, capture_output=True, text=True, check=True, timeout=5)
    assert f'buffered={expected}\n' in r.stdout, r.stdout
    if len(expected) > 1:
        assert f'legacy={expected[:1]}\n' in r.stdout, r.stdout
    print('PASS UDC/PM/waits/FDs and buffered sysctl regression in Android shell')

    # Synthetic private content in fields that must never reach the output.
    sentinel = 'PRIVATE_SENTINEL'
    put(root, 'config/usb_gadget/g1/strings/0x409/serialnumber', sentinel)
    put(root, 'proc/7/cmdline', sentinel)
    put(root, 'kernel-fixture', '[ 10.000] PM: suspend entry (deep) '+sentinel+'\n'
        '[ 20.000] dwc3 request '+sentinel+' was not queued to ep0out\n'
        '[ 21.000] dwc3 failed '+sentinel+'\n'
        '[ 22.000] dwc3 4e00000.usb: PM: failed to resume: error -5\n')
    put(root, 'logcat-fixture', 'E/adbd: failed to submit read '+sentinel+'\n'
        'I/adbd: monitor thread finished '+sentinel+'\n')
    put(root, 'proc/7/fdinfo/9', 'eventfd-count: a\neventfd-id: '+sentinel+'\n')
    put(root, 'proc/7/task/7/syscall', '63 0x9 '+sentinel+'\n')
    (root/'proc/7/fd/11').symlink_to('/private/'+sentinel)
    put(root, 'sys/kernel/debug/usb/4e00000.usb/ep2in/trb_ring', sentinel)
    out = run('--logs')
    assert sentinel not in out
    assert 'kernel.suspend_entry.count=1 last_seconds=10.000' in out, out
    assert 'kernel.ep0_cancel_not_queued.count=1 last_seconds=20.000' in out
    assert 'logcat.aio_read_submit_failed.count=1' in out
    assert 'logcat.ffs_monitor_finished.count=1' in out
    assert 'kernel.usb_pm_resume_failed.count=1 last_seconds=22.000 last_errno=-5' in out
    print('PASS log categories retained; private content excluded; fixtures unchanged')

    # Reproduce the expensive process-discovery shape without executing cat
    # for each process. Log reads must not run at all in the default fast path.
    for i in range(1000, 1500):
        put(root, f'proc/{i}/comm', 'unrelated\n')
    for name in ('dmesg', 'logcat'):
        put(root, 'bin/'+name, '#!/bin/sh\necho forbidden_log_read >&2; exit 91\n').chmod(0o755)
    started = time.monotonic()
    out = run()
    elapsed = time.monotonic() - started
    assert 'kernel_log_rc=skipped' in out and 'logcat_rc=skipped' in out
    assert 'adbd_process_count=1' in out
    print(f'PASS 500-process fast snapshot, no external cat/log reads; host QEMU {elapsed:.3f}s')

    # Optional logs have independent two-second limits. Failures/timeouts are
    # visible even when a partial category was read, never relabeled success.
    put(root, 'bin/dmesg', '#!/bin/sh\necho "[ 1.0] dwc3 timeout"; exec sleep 30\n').chmod(0o755)
    put(root, 'bin/logcat', '#!/bin/sh\nexit 13\n').chmod(0o755)
    started = time.monotonic()
    out = run('--logs')
    elapsed = time.monotonic() - started
    assert 'kernel_log_rc=124' in out and 'logcat_rc=13' in out
    assert 'kernel.usb_timeout.count=1' in out
    assert elapsed < 8, elapsed
    print(f'PASS bounded optional log reads, timeout/denial retained; host QEMU {elapsed:.3f}s')

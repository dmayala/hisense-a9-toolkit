#!/usr/bin/env python3
"""Daily-only removal of syscall diagnostics; sandbox and live admission stay.

Apply after daily-wifi.controller. The trial controller is untouched. Legacy
*.tracer identity files now identify a blocking EXITKILL lifetime owner, whose
one child is still the exact confined daemon. No synthetic trace is produced.
"""
from pathlib import Path
import subprocess as sp

HERE = Path(__file__).resolve().parent
LIFETIME = '/vendor/bin/a9-wifi-lifetime'


def replace(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError('idle daily input changed: ' + old[:90])
    return text.replace(old, new)


def eink_watcher(text):
    # Patch the supplied vendor's watcher, preserving its image-specific
    # setup/open/recovery helpers rather than replacing it with a source copy.
    if 'daily fault observer retired; kernel recovery remains active' in text:
        return text
    return replace(text, '\nwatch)\n', '''
watch)
    if [ "$(getprop ro.vendor.a9ml.retain)" = 1 ]; then
        log "daily fault observer retired; kernel recovery remains active"
        exit 0
    fi
''')


def controller(text):
    old = '''"$TOOLS/strace" -A --kill-on-exit -f -qq -yy -s 256 \\
              -e 'trace=%file,%process,mount,umount2,pivot_root,prctl,seccomp,fcntl,close,close_range,socket,bind,connect,fstat' \\
              -o "$D/$role.trace" /vendor/bin/a9-wifi-sandbox "$role"'''
    text = replace(text, old, '"' + LIFETIME + '" "$role"')
    text = replace(text,
        '        "$TOOLS/strace" --help | grep -q -- --kill-on-exit || die \'strace must support kill-on-exit\'',
        '        [ -x "' + LIFETIME + '" ] || die \'daily lifetime owner absent\'')
    # Exe checks in observe, freshness and watchdog still bind the same parent
    # lifetime. The filename format is retained for ordered cleanup/rearming.
    text = text.replace('= "$TOOLS/strace"', '= "' + LIFETIME + '"')
    text = replace(text, '[ -s "$D/$role.trace" ] && [ ! -e "$D/$role.exit" ]',
                   '[ ! -e "$D/$role.exit" ]')
    begin = text.index('audit() {')
    end = text.index('# Read one inventory per gate', begin)
    text = text[:begin] + '''# Daily admission uses native sandbox enforcement plus the live process,
# UID/GID/capability/seccomp/SELinux/mount/FD proofs in observe/mutable_gate.
# Syscall history is a trial diagnostic, not an enforcement mechanism.
audit() {
    audit_failed_role=
    for role in $ROLES; do
        audit_failed_role=$role
        grep -qx "A9_WIFI_READY $role" "$D/$role.log" || return 1
        ! grep -Eq 'A9_WIFI_FAULT|A9_WIFI_FATAL|A9_WIFI_DIAG_FAULT' "$D/$role.log" || return 1
        [ ! -e "$D/$role.exit" ] || expected_teardown "$role" || return 1
    done
    audit_failed_role=
}
''' + text[end:]
    text = replace(text, 'for file in "$D/$role.trace" "$D/$role.log";',
                   'for file in "$D/$role.log";')
    # QRTR lookup + proc audits are useful for fault recovery, not every second.
    # Startup/release/stop loops and their original bounds are unchanged.
    begin = text.index('    --watchdog)\n'); end = text.index('    --worker)\n', begin)
    watchdog = replace(text[begin:end], '            sleep 1\n', '            sleep 5\n')
    text = text[:begin] + watchdog + text[end:]
    begin = text.index('    --session-body)\n'); end = text.index('    stop)\n', begin)
    session = replace(text[begin:end], '            sleep 2\n', '            sleep 10\n')
    text = text[:begin] + session + text[end:]
    text = replace(text, 'while [ ! -e "$D/complete" ]; do sleep 2; done',
                   'while [ ! -e "$D/complete" ]; do sleep 10; done')
    text = text.replace('# strace owns exactly one launched helper.', '# The lifetime owner owns exactly one launched helper.')
    text = text.replace('native launcher. strace output is a separate root-only file.',
                        'native launcher. The lifetime owner writes no syscall diagnostics.')
    text = text.replace('pinned --kill-on-exit uses PTRACE_O_EXITKILL.',
                        'the native lifetime owner uses PTRACE_O_EXITKILL.')
    text = text.replace('SIGTERM can let strace detach; never rely on it to remove tracees.',
                        'Keep the same frozen-parent, owned-child cleanup ordering.')
    text = text.replace('during strace startup', 'during lifetime-owner startup')
    text = text.replace('offline trace audit failed', 'offline readiness audit failed')
    return text


def build(output):
    # Same pinned NDK as the existing USB observer. Static: no dynamic loader
    # or new library/namespace policy dependency in the radio domain.
    import importlib.util
    spec = importlib.util.spec_from_file_location('idle_usb', HERE.parent/'usb/stage-init-switching.py')
    usb = importlib.util.module_from_spec(spec); spec.loader.exec_module(usb)
    sp.run([str(usb.NDK_BIN/'aarch64-linux-android34-clang'), '-std=c11', '-O2',
            '-Wall', '-Wextra', '-Werror', '-static', '-fstack-protector-strong',
            '-D_FORTIFY_SOURCE=2', str(HERE.parent/'wifi/lifetime.c'), '-o', str(output)], check=True)

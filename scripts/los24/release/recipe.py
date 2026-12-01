#!/usr/bin/env python3
"""Pure release transforms; image assembly and final qualification are separate."""
import re
import struct


def boot_commandline(raw):
    """Disable custom trial timers in the primary ABL field; retain watchdog.

    Explicit zeroes are necessary because the retained kernel implements the
    trial defaults. These follow the established retaining.py neutral pattern.
    No slot suffix is injected: TWRP/bootloader select the actual slot.
    """
    if raw[:8] != b'ANDROID!' or struct.unpack_from('<I', raw, 40)[0] != 2:
        raise ValueError('Android v2 boot required')
    tokens = (raw[64:576].split(b'\0')[0]+b' '+raw[608:1632].split(b'\0')[0]).decode().split()
    drop = ('a9_deadline=', 'a9_deadline_selftest=', 'qcom_pon.beacon=',
            'a9ml.deadman=', 'a9ml.hold=', 'a9ml.maxstay=',
            'androidboot.slot_suffix=', 'androidboot.slot=',
            'androidboot.init_fatal_reboot_target=', 'androidboot.selinux=', 'enforcing=')
    diagnostic = ('androidboot.a9_deadline=', 'a9ml.drmdebug_s=', 'ftrace=',
                  'trace_event=', 'trace_buf_size=', 'dyndbg=', 'initcall_debug=', 'drm.debug=')
    tokens = ['a9_deadline=0', 'qcom_pon.beacon=0', 'enforcing=1',
              'androidboot.init_fatal_reboot_target=normal'] + [
                  t for t in tokens if not t.startswith(drop+diagnostic) and
                  t not in ('initcall_debug', 'no_console_suspend')]
    primary = []
    while tokens and len(' '.join(primary+[tokens[0]])) < 511:
        primary.append(tokens.pop(0))
    one, two = (' '.join(primary)+' ').encode(), ' '.join(tokens).encode()
    if len(one) >= 512 or len(two) >= 1024 or 'enforcing=1' not in primary:
        raise ValueError('boot command line does not fit')
    result = bytearray(raw)
    result[64:576] = one.ljust(512, b'\0')
    result[608:1632] = two.ljust(1024, b'\0')
    return bytes(result)


def vendor_properties(text):
    """Set release security/type tags without falsifying vendor SDK/patch ABI."""
    values = {'ro.debuggable': '0', 'ro.secure': '1', 'ro.adb.secure': '1',
              'ro.force.debuggable': '0', 'ro.vendor.build.type': 'user',
              'ro.vendor.build.tags': 'test-keys', 'ro.vendor.a9ml.release': '1'}
    lines = []
    for line in text.splitlines():
        key, sep, value = line.partition('=')
        if key in values or key == 'persist.sys.usb.config':
            continue
        if key == 'ro.vendor.build.fingerprint' and sep:
            line = key+'='+re.sub(r':(?:userdebug|eng)/[^/]+$', ':user/test-keys', value)
        lines.append(line)
    return '\n'.join(lines)+'\n'+''.join(k+'='+v+'\n' for k,v in values.items())


def hardware_init(text):
    """Remove host-key injection/forced ADB and trial disarm, preserving FBE."""
    lines = []
    for line in text.splitlines(True):
        command = line.strip()
        if '/adb_keys' in command or command in ('start adbd', 'setprop sys.usb.config adb'):
            continue
        if '/sys/module/a9_boot_deadline/parameters/boot_completed' in command:
            continue
        lines.append(line)
    return ''.join(lines)

#!/usr/bin/env python3
"""Persistent LOS24 radio startup, independent of mainline WLAN admission.

Only adapt init and the preparation gates. The existing MPSS/rmtfs owner,
protected-store policy, proprietary clients and verified file copying stay put.
"""
from pathlib import Path
import hashlib
import re

HERE = Path(__file__).resolve().parent
RC = 'etc/init/init.a9ml-stock-radio.rc'
WIFI_RC = 'etc/init/init.a9ml-wifi.rc'
MODULES = 'bin/a9ml-cellular-prepare.sh'
PREPARE = 'bin/a9ml-stock-radio-prepare.sh'


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('expected one donor radio fragment: ' + old.strip())
    return text.replace(old, new, 1)


def prepare(data, modules=False):
    text = data.decode()
    if modules:
        text = once(text, '[ "$(getprop ro.a9ml.wifi.session)" = 1 ] || failed\n'
                          '[ "$(getprop ro.boot.slot_suffix)" = _b ] || failed\n',
                          '[ "$(getprop vendor.a9.data.ready)" = 1 ] || failed\n')
    else:
        text = once(text, '    [ "$(getprop ro.a9ml.wifi.session)" = 1 ] &&\n'
                          '    [ "$(getprop ro.boot.slot_suffix)" = _b ] || return 1\n',
                          '    [ "$(getprop vendor.a9.data.ready)" = 1 ] || return 1\n')
        text = text.replace('opt-in/B-slot prerequisites', 'cellular/real-data prerequisites')
    return text.encode()


def wifi(data):
    # Keep radio preparation after the firmware bridge in this same file, so
    # IPA can never precede firmware on a different init import order. Only its
    # trigger loses the WLAN/owner conditions. MPSS/rmtfs startup stays verbatim.
    text = data.decode()
    blocks = re.split(r'(?=^(?:on|service|import) )', text, flags=re.M)
    matches = [b for b in blocks if b.startswith(
        'on post-fs-data && property:ro.a9ml.wifi=1 && property:ro.a9ml.wifi.session=1 && property:ro.vendor.a9ml.cellular=1\n')]
    if len(matches) != 1:
        raise ValueError('one donor WLAN radio preparation action required')
    return text.replace(matches[0], (HERE/'init.a9-radio-boot.rc.inc').read_text(), 1).encode()


def changes(read):
    """read(relative_path) -> bytes; usable on the original or current vendor.

    Current R54 vendors still contain these donor radio files. Use
    persistent_changes() for the complete incremental update, including MPSS
    slot admission and its controller checksum.
    """
    original = read(RC).decode()
    services, actions = original.split('on property:vendor.a9ml.cellular=1', 1)
    if (services.count('\nservice ') != 1 or
            not services.startswith('service a9ml-cellular-prepare ') or
            'service a9ml-stock-radio-prepare ' not in services or
            'property:vendor.a9ml.wifi.session.state=serving' not in actions):
        raise ValueError('expected donor radio services and WLAN-gated actions')
    return {RC: services.encode() + (HERE/'init.a9-radio.rc.inc').read_bytes(),
            WIFI_RC: wifi(read(WIFI_RC)), MODULES: prepare(read(MODULES), True),
            PREPARE: prepare(read(PREPARE))}


def default(data):
    text = data.decode()
    text, count = re.subn(r'^ro.vendor.a9ml.cellular=[01]$', 'ro.vendor.a9ml.cellular=1',
                         text, flags=re.M)
    if count != 1:
        raise ValueError('one cellular build default required')
    return text.encode()


def persistent_slots(data):
    """The shared MPSS owner must also admit persistent LOS24 on either slot."""
    text = once(data.decode(), '[ "$(getprop ro.boot.slot_suffix)" = _a ] &&\n',
                '{ [ "$(getprop ro.boot.slot_suffix)" = _a ] || '
                '[ "$(getprop ro.boot.slot_suffix)" = _b ]; } &&\n')
    return text.replace('slot A persistent data required',
                        'persistent data on slot A/B required').encode()


def persistent_changes(read):
    """Eight replacements for an existing R54 persistent vendor; no image I/O."""
    result = changes(read)
    result['build.prop'] = default(read('build.prop'))
    controller = 'etc/a9-wifi/session/tools/coordinator-target.sh'
    for path in ('bin/a9ml-wifi-session.sh', controller):
        result[path] = persistent_slots(read(path))
    sums = 'etc/a9-wifi/session/tools/SHA256SUMS'
    digest = hashlib.sha256(result[controller]).hexdigest()
    text, count = re.subn(r'^[0-9a-f]{64}  coordinator-target.sh$',
                         digest+'  coordinator-target.sh', read(sums).decode(), flags=re.M)
    if count != 1:
        raise ValueError('one controller checksum required')
    result[sums] = text.encode()
    return result

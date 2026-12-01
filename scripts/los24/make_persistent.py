#!/usr/bin/env python3
"""Render an offline A-only persistent vendor from ORIGINAL dev14; never install.

Storage selection describes an artifact, not permission to initialize that target.
External media retains the stock wrapped policy for investigation only: SD ICE
support is unproved. No software-crypto substitution is silently made.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess as sp

import aidl_bootctl as aidl
import make_a_ram as common
import persistent_plan
import radio
import timekeeping

OUT = Path('/share/build/los24-out/persist')
PHYSICAL = ('/dev/block/by-name/userdata', '/dev/block/by-name/metadata')
HERE = Path(__file__).resolve().parent
INIT_PROTOCOL = 'physical-vold-encryptFstab-once-v1'
# Recovery's init does not import Android's LD_LIBRARY_PATH from vendor rc.
# These stock dependencies exist only in the donor's private crypto directory.
RECOVERY_LIBS = ('libdiag.so', 'libdrmfs.so', 'libkeymasterutils.so', 'libqtikeymaster4.so')
FIRMWARE_DIRS = {path: dict(mode='0755', uid='0', gid='0', label='u:object_r:a9ml_firmware_file:s0')
                 for path in ('firmware_mnt', 'firmware_mnt/image')}
TA_SOURCE = Path('/home/user/a9-assets/Backups/edl_2026-10-14_110759/lun4/keymaster_a.bin')
TA_PIN = '11c120cabd09e9caa48e85f6f7ce307ff7fe5f3a2b82a465f2afeaf4313bec43'


def mark_successful_changes(contexts):
    """Post-framework fallback through the retained stock QTI BootControl HAL."""
    if b'a9-mark-successful' in contexts:
        raise ValueError('mark-successful already installed')
    label = b'/vendor/bin/a9-mark-successful\\.sh u:object_r:vendor_file:s0\n'
    return {'bin/a9-mark-successful.sh': (HERE/'mark-successful.sh').read_bytes(),
            'etc/init/init.a9-mark-successful.rc': (HERE/'init.a9-mark-successful.rc').read_bytes(),
            'etc/selinux/vendor_file_contexts': contexts.rstrip()+b'\n'+label}


def ion_changes(contexts, ueventd, policy):
    """Own the compatibility ION label; Android 17 dropped the platform entry."""
    label = b'/dev/ion u:object_r:ion_device:s0'
    if any(line.split() and line.split()[0] == b'/dev/ion' for line in contexts.splitlines()):
        raise ValueError('ION context already present; inspect it before changing')
    # The inherited mainline permissions are already correct. Normalize the
    # existing entry, keeping all other nodes and ordering untouched.
    lines = ueventd.splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines) if line.split() and line.split()[0] == b'/dev/ion']
    if len(matches) != 1 or lines[matches[0]].split() != [b'/dev/ion', b'0664', b'system', b'system']:
        raise ValueError('expected mainline ION permissions 0664 system system')
    lines[matches[0]] = b'/dev/ion 0664 system system\n'
    return (contexts.rstrip()+b'\n# A9 compatibility ION; no platform label in Android 17.\n'+label+b'\n',
            b''.join(lines), policy.rstrip()+b'\n'+(HERE/'ion.cil').read_bytes())


def firmware_payload(source=TA_SOURCE):
    """Split the saved device's signed ELF64 TA; preserve every original byte.

    The modem FAT has no Keymaster MDT. ABL normally loads keymaster_a/b.
    Cold-load QSEECom expects MDT plus each indexed program-header segment.
    """
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != TA_PIN:
        raise ValueError('saved-device Keymaster TA differs')
    h = struct.unpack_from('<16sHHIQQQIHHHHHH', raw)
    if raw[:6] != b'\x7fELF\x02\x01' or h[2] != 183 or (h[5], h[9], h[10]) != (64, 56, 8):
        raise ValueError('expected signed device ARM64 TA program headers')
    ph = [struct.unpack_from('<IIQQQQQQ', raw, h[5]+i*h[9]) for i in range(h[10])]
    if ph[0][2] != 0 or ph[0][5] != h[5]+h[9]*h[10] or (ph[1][1] >> 24) & 7 != 2:
        raise ValueError('expected ELF metadata and Qualcomm signed hash segment')
    files = {}
    for i, row in enumerate(ph):
        offset, size = row[2], row[5]
        if not size or offset+size > len(raw):
            raise ValueError('invalid TA segment extent')
        files[f'keymaster64.b{i:02d}'] = raw[offset:offset+size]
    files['keymaster64.mdt'] = files['keymaster64.b00']+files['keymaster64.b01']
    return {'firmware_mnt/image/'+n: b for n, b in files.items()}


def firmware_changes(script, policy, hardware, contexts):
    """Read-only vendor TA fallback, for the same stock QSEECom cold-load path."""
    if b'firmware_ready()' in script or b'/vendor/firmware_mnt' in contexts:
        raise ValueError('firmware fallback already installed')
    if script.count(b'case "$1" in\n') != 1 or script.count(b'\ndata)\n') != 1:
        raise ValueError('one wrapped command dispatcher/data branch required')
    script = script.replace(b'case "$1" in\n', (HERE/'firmware-ready.sh.inc').read_bytes()+b'case "$1" in\n')
    script = script.replace(b'\ndata)\n', b'\ndata)\n    firmware_ready || { log "read-only Keymaster firmware unavailable"; exit 1; }\n')
    # Broad list fetches every HAL's debug PID information and fails on
    # binderfs/debugfs denials. Resolve and call the requested HAL only.
    old = b"""            hals=$(/system/bin/timeout -s KILL 3 /system/bin/lshal list --neat --types=binderized --interface 2>/dev/null) &&
            printf '%s\\n' "$hals" | grep -qx 'android.hardware.keymaster@4.1::IKeymasterDevice/default' &&
"""
    new = b"""            /system/bin/timeout -s KILL 3 /system/bin/lshal debug android.hardware.keymaster@4.1::IKeymasterDevice/default >/dev/null 2>&1 &&
"""
    if old in script:
        script = script.replace(old, new).replace(
            b'    # Properties below are read, never manufactured. lshal lists only live\n    # binderized registrations, not the manifest\'s merely declared interfaces.\n',
            b'    # Properties below are read, never manufactured. Targeted lshal debug\n    # resolves a live HAL and calls IBase::debug, without binder PID logs.\n')
    contexts = contexts.rstrip()+b'\n/vendor/firmware_mnt(/.*)? u:object_r:a9ml_firmware_file:s0\n'
    return script, policy.rstrip()+b'\n'+(HERE/'firmware.cil').read_bytes(), hardware, contexts


def metadata_changes(script, policy):
    """Shared metadata repair, including fresh TWRP ext4 without SELinux xattrs."""
    old = b'    bounded /system/bin/restorecon /metadata || exit 1\n'
    if script.count(old) != 1 or b'restorecon /metadata/lost+found' in script:
        raise ValueError('one nonrecursive metadata restorecon required')
    script = script.replace(old, old + b'''    # mke2fs also leaves lost+found unlabeled. Do not walk vold/key trees.
    if [ -d /metadata/lost+found ]; then
        bounded /system/bin/restorecon /metadata/lost+found || exit 1
    fi
''')
    return script, policy.rstrip() + b'\n' + (HERE/'metadata.cil').read_bytes()


def initializer_changes(changes):
    """Replace the data action; metadata/persist and all unrelated actions stay."""
    text = changes['bin/a9ml-wrapped-start.sh'].decode()
    start, end = text.index('\ndata)') + len('\ndata)'), text.index('\n*) exit')
    text = text[:start] + '\n' + (HERE/'initialize-data.sh.inc').read_text() + '    ;;\n' + text[end:]
    hw = changes['etc/init/hw/init.hlte556n.rc'].decode()
    if hw.count('exec_start a9ml_wrapped_mount') != 1 or hw.count('service a9ml_wrapped_mount ') != 1:
        raise ValueError('one mount action/service required')
    hw = hw.replace('a9ml_wrapped_mount', 'a9ml_initialize')
    # Existing service bounds cover mount-only. The initializer also checks
    # real service registration before claiming its durable attempt.
    marker = 'service a9ml_initialize '
    at = hw.index(marker)
    before, service = hw[:at], hw[at:]
    service = service.replace('    timeout_period 75\n', '    timeout_period 150\n', 1)
    return {'bin/a9ml-wrapped-start.sh': text.encode(),
            'etc/init/hw/init.hlte556n.rc': (before+service).encode(),
            'etc/selinux/vendor_sepolicy.cil': changes['etc/selinux/vendor_sepolicy.cil'] +
                b'\n' + (HERE/'initialize.cil').read_bytes()}


def build_marker(out):
    hal = common.load('initializer_toolchain', common.REPO/'scripts/mainline/android/check-hal-needed.py')
    cc = hal.READELF.with_name('aarch64-linux-android30-clang')
    target = out/'a9-initialize-marker'
    argv = [str(cc), '-O2', '-Wall', '-Wextra', '-Werror', '-static',
            str(HERE/'initialize-marker.c'), '-o', str(target)]
    sp.run(argv, check=True)
    (out/'marker-build.json').write_text(json.dumps(dict(argv=argv,
        source_sha256=common.sha(HERE/'initialize-marker.c'), sha256=common.sha(target)), indent=2)+'\n')
    return target.read_bytes()


def apply_vendor(base, changes, removals, out, meta, name, overrides=None, directories=None):
    out.mkdir(parents=True, exist_ok=True)
    vendor = out.parent/name
    sp.run(['cp', '--reflink=auto', '--sparse=always', str(base), str(vendor)], check=True)
    script = common.write_changes(base, changes, removals, out, meta, overrides)
    prefix = []
    for index, (path, info) in enumerate((directories or {}).items()):
        if not re.fullmatch(r'[A-Za-z0-9_/-]+', path) or '..' in Path(path).parts or path.startswith('/') or 'Inode:' in meta.debug(base, 'stat /'+path):
            raise ValueError('fresh relative directory required: '+path)
        label = out/('dir-label-'+str(index))
        label.write_bytes(info['label'].encode()+b'\0')
        prefix += [f'mkdir /{path}', f'sif /{path} mode 040{info["mode"]}',
                   f'sif /{path} uid {info["uid"]}', f'sif /{path} gid {info["gid"]}',
                   f'ea_set -f {label} /{path} security.selinux']
    script.write_text('\n'.join(prefix)+'\n'+script.read_text())
    (out/'vendor-los24-a-ram.CHANGES.md').rename(out/'vendor.CHANGES.md')
    diff = out/'vendor.CHANGES.md'
    diff.write_text(diff.read_text().replace('# LOS24 A RAM vendor changes', '# LOS24 persistent vendor changes', 1))
    with (out/'apply.log').open('wb') as log:
        sp.run(['debugfs', '-w', '-f', str(script), str(vendor)], stdout=log, stderr=sp.STDOUT, check=True)
    for path, data in changes.items():
        if common.read(vendor, path) != data:
            raise ValueError('readback failed: '+path)
        source = path if path in meta.vendor_files_cache else 'etc/fstab.hlte556n'
        expected = meta.metadata(base, source)
        expected.update((overrides or {}).get(path, {}))
        actual = meta.metadata(vendor, path)
        for field in ('label', 'mode', 'uid', 'gid'):
            if actual[field] != expected[field]:
                raise ValueError('changed-file metadata differs: '+path+' '+field)
    for path in removals:
        if 'Inode:' in meta.debug(vendor, 'stat /'+path):
            raise ValueError('removal failed: '+path)
    for path, expected in (directories or {}).items():
        stat = meta.debug(vendor, 'stat /'+path)
        if 'Type: directory' not in stat:
            raise ValueError('new mountpoint is not a directory: '+path)
        actual = dict(mode=re.search(r'Mode:\s+(0[0-7]+)', stat)[1],
                      uid=re.search(r'User:\s+(\d+)', stat)[1],
                      gid=re.search(r'Group:\s+(\d+)', stat)[1],
                      label=re.search(r'u:object_r:[A-Za-z0-9_]+:s0', stat)[0])
        for field in ('label', 'mode', 'uid', 'gid'):
            if actual[field] != expected[field]:
                raise ValueError('new-directory metadata differs: '+path+' '+field)
    with (out/'fsck.log').open('wb') as log:
        sp.run(['e2fsck', '-fn', str(vendor)], stdout=log, stderr=sp.STDOUT, check=True)
    return vendor


def storage_paths(kind, data=None, metadata=None):
    if kind == 'physical':
        if data or metadata:
            raise ValueError('physical uses the exact userdata/metadata pair')
        return PHYSICAL
    # Deliberately limited to dedicated SD partitions; no UFS aliases/loop files.
    if not all(p and re.fullmatch(r'/dev/block/mmcblk1p[1-9][0-9]*', p)
               for p in (data, metadata)) or data == metadata:
        raise ValueError('external requires two distinct /dev/block/mmcblk1pN targets')
    return data, metadata


def persistent_fstab(text, targets):
    fbe = common.load('persistent_fbe', common.REPO/'scripts/mainline/reboot/fbe-config.py')
    text, _ = fbe.render(text, '')  # Validate exact donor ciphers/filesystems.
    for old, new in zip(PHYSICAL, targets):
        text = text.replace(old, new)
    return '# LOS24 persistent candidate; initialization is a separate decision.\n' + text


def persistent_mount(text, targets):
    # Retain the donor's read-only persist/RPMB handling verbatim. Data keys
    # must already exist; rendering does not add a formatter or RAM fallback.
    start = text.index('    # Existing keys: mount only.')
    end = text.index('    awk \'$2=="/data"', start)
    text = text[:start] + '''    [ -d /metadata/vold/metadata_encryption/key ] || {
        log "persistent keys absent; initialization must be performed separately"; exit 1;
    }
    trace data mount_request
    /system/bin/timeout -s KILL 60 /system/bin/vdc cryptfs mountFstab /dev/block/by-name/userdata /data false ""
    status=$?
    trace data_rc "$status"
    [ "$status" = 0 ] || { fbe_failure_trace; exit "$status"; }
''' + text[end:]
    # No early /data bootstrap in this profile, so reject any existing layer.
    start = text.index('    # early-fs starts adbd')
    end = text.index('    [ -d /metadata/vold/', start)
    text = text[:start] + '''    if awk '$2=="/data" {found=1} END {exit !found}' /proc/mounts; then
        log "unexpected initial data mount"; exit 1;
    fi
''' + text[end:]
    for old, new in zip(PHYSICAL, targets):
        text = text.replace(old, new)
    return text


def persistent_hardware(text):
    # Keep the donor's metadata -> QSEE -> Keymaster -> vold handoff, USB,
    # real-data readiness and power services. Remove only bootstrap RAM Data.
    start = text.index('    mount tmpfs tmpfs /data ')
    end = text.index('    setprop sys.usb.configfs 1', start)
    text = text[:start] + text[end:]
    marker = '    mkdir /data/local/tmp 0771 shell shell\n'
    if text.count(marker) != 1:
        raise ValueError('one real-data USB setup expected')
    text = text.replace(marker, marker + '    setprop sys.usb.config adb\n    start adbd\n')
    # aconfigd early-init wrote to the rootfs before real metadata appeared.
    marker = '    exec_start a9ml_metadata_mount\n'
    text = text.replace(marker, marker + '''    mkdir /metadata/aconfig 0775 root system
    mkdir /metadata/aconfig/flags 0770 root system
    mkdir /metadata/aconfig/maps 0775 root system
    mkdir /metadata/aconfig/boot 0775 root system
    exec_start early_system_aconfigd_platform_init
''')
    # Suspend listener is profile-independent; keep its actual A-only slot gate.
    return text.replace('property:ro.boot.slot_suffix=_b', 'property:ro.boot.slot_suffix=_a')


def persistent_wifi(data, controller=False):
    # Reuse A17's FD-race/regulatory fixes, then replace only its RAM admission.
    text = (common.ram_wifi_controller(data) if controller else common.ram_wifi_script(data)).decode()
    start = text.index('    [ "$(getprop ro.a9ml.aram)" = 1 ]')
    end = text.index(" /proc/mounts", start) + len(' /proc/mounts')
    text = text[:start] + '''    [ "$(getprop vendor.a9.data.ready)" = 1 ] &&
    awk '$2=="/data" {n++; if ($3!="f2fs") bad=1}
         END {exit !(n==1 && !bad)}' /proc/mounts''' + text[end:]
    return radio.persistent_slots(text.replace('slot A RAM data required', 'slot A persistent data required').encode())


def persistent_fingerprint(data):
    """Enable the retained physical HAL after its real-data setup, not Magisk."""
    marker = b'    restorecon_recursive /data/vendor_de/0/fpdata\n'
    if data.count(marker) != 1 or b'setprop vendor.a9.fingerprint.enable' in data:
        raise ValueError('expected one stock fingerprint data setup without enablement')
    return data.replace(marker, marker + b'''    # Persistent LOS24 uses the real sensor; retain the QSEE listener start gate.
    setprop vendor.a9.fingerprint.enable 1
''')


def render(base, files, targets):
    changes = {}
    def put(path, data):
        if path not in files or common.read(base, path) != data:
            changes[path] = data
    put('etc/vintf/manifest.xml', common.ram_manifest(common.read(base, 'etc/vintf/manifest.xml')))
    fstab = persistent_fstab(common.read(base, 'etc/fstab.hlte556n').decode(), targets).encode()
    put('etc/fstab.hlte556n', fstab)
    # TWRP GetFstabPath probes default/qcom, not the Android suffix hlte556n.
    put('etc/fstab.default', fstab)
    for name in RECOVERY_LIBS:
        path = 'lib64/'+name
        stock = common.read(base, 'lib64/a9-wrapped-stock/'+name)
        if path in files and common.read(base, path) != stock:
            raise ValueError('refuse replacing an unrelated recovery library: '+path)
        put(path, stock)
    put('etc/init/hw/init.hlte556n.rc', persistent_hardware(common.read(base, 'etc/init/hw/init.hlte556n.rc').decode()).encode())
    put('etc/init/init.a9-fingerprint.rc', persistent_fingerprint(common.read(base, 'etc/init/init.a9-fingerprint.rc')))
    changes.update(radio.changes(lambda path: common.read(base, path)))
    put('bin/a9ml-wrapped-start.sh', persistent_mount(common.read(base, 'bin/a9ml-wrapped-start.sh').decode(), targets).encode())
    rc, script = common.ram_wifi_android(common.read(base, 'etc/init/init.a9ml-wifi-android.rc'),
                                         common.read(base, 'bin/a9ml-wifi-android-start.sh'))
    put('etc/init/init.a9ml-wifi-android.rc', rc)
    put('bin/a9ml-wifi-android-start.sh', script)
    for path, controller in [('bin/a9ml-wifi-session.sh', False),
                             ('etc/a9-wifi/session/tools/coordinator-target.sh', True)]:
        put(path, persistent_wifi(common.read(base, path), controller))
    sums = common.read(base, 'etc/a9-wifi/session/tools/SHA256SUMS').decode()
    digest = hashlib.sha256(changes['etc/a9-wifi/session/tools/coordinator-target.sh']).hexdigest()
    sums, count = re.subn(r'^[0-9a-f]{64}  coordinator-target.sh$', digest+'  coordinator-target.sh', sums, flags=re.M)
    if count != 1:
        raise ValueError('one controller checksum required')
    put('etc/a9-wifi/session/tools/SHA256SUMS', sums.encode())
    adbd = common.read(base, 'etc/init/init.a9ml-early-adbd.rc')
    setting = b'    setenv LD_LIBRARY_PATH /vendor/lib64/a9ml-adbd\n'
    if adbd.count(setting) != 1:
        raise ValueError('one obsolete adbd environment override expected')
    put('etc/init/init.a9ml-early-adbd.rc', adbd.replace(setting, b''))
    put('bin/a9-camera-load', common.ram_camera_script(common.read(base, 'bin/a9-camera-load')))
    put('etc/init/init.a9-audio-output.rc', common.ram_audio_rc(common.read(base, 'etc/init/init.a9-audio-output.rc')))
    put('etc/selinux/vendor_sepolicy.cil', common.trim_policy(common.read(base, 'etc/selinux/vendor_sepolicy.cil')))
    script, policy = metadata_changes(changes['bin/a9ml-wrapped-start.sh'],
                                     changes['etc/selinux/vendor_sepolicy.cil'])
    put('bin/a9ml-wrapped-start.sh', script)
    put('etc/selinux/vendor_sepolicy.cil', policy)
    script, policy, hardware, contexts = firmware_changes(
        changes['bin/a9ml-wrapped-start.sh'], changes['etc/selinux/vendor_sepolicy.cil'],
        changes['etc/init/hw/init.hlte556n.rc'], common.read(base, 'etc/selinux/vendor_file_contexts'))
    put('bin/a9ml-wrapped-start.sh', script)
    put('etc/selinux/vendor_sepolicy.cil', policy)
    put('etc/init/hw/init.hlte556n.rc', hardware)
    contexts, ueventd, policy = ion_changes(contexts, common.read(base, 'etc/ueventd.rc'), policy)
    put('etc/selinux/vendor_file_contexts', contexts)
    put('etc/ueventd.rc', ueventd)
    put('etc/selinux/vendor_sepolicy.cil', policy)
    changes.update(mark_successful_changes(changes['etc/selinux/vendor_file_contexts']))
    for path, payload in firmware_payload().items():
        put(path, payload)
    props = common.read(base, 'build.prop').decode()
    values = {'ro.a9ml.wifi.android': '1', 'ro.a9ml.wifi.session': '1',
              'ro.vendor.a9ml.cellular': '1', 'ro.vendor.a9ml.sensors': '1',
              'persist.a9.sensors': '1', 'media.c2.hal.selection': 'hidl',
              'ro.crypto.dm_default_key.options_format.version': '2',
              'external_storage.casefold.enabled': 'false'}
    props = '\n'.join(l for l in props.splitlines() if l.split('=', 1)[0] not in values
                      and not l.startswith(('ro.a9ml.aram=', 'ro.frp.pst=')))
    put('build.prop', (props+'\n'+''.join(k+'='+v+'\n' for k, v in values.items())).encode())
    # Gatekeeper must not race QSEE listeners; class_start early_hal cannot
    # bypass the listener trigger. Fingerprint already has the matching gate.
    gate = common.read(base, 'etc/init/init.a9-stock-gatekeeper.rc')
    put('etc/init/init.a9-stock-gatekeeper.rc', gate + b'''    disabled

on property:vendor.sys.listeners.registered=true
    start vendor.gatekeeper-1-0
''')
    removals = {p for p in files if p.startswith('etc/selinux/precompiled_sepolicy')}
    # An A16 client may never shadow A17's client. Keep the QTI HAL/plugin;
    # normal A17 framework/vold owns checkpoint commit/markBootSuccessful.
    removals.update(p for p in ('etc/init/init.a9-boot-client.rc',
                               'lib64/a9-boot-client/libboot_control_client.so') if p in files)
    return changes, removals


def argument_parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('system', type=Path)
    p.add_argument('--source', type=Path, default=common.SOURCE)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--storage', choices=('physical', 'external'), default='physical',
                   help='storage target (default: physical, selected option A)')
    p.add_argument('--data-device')
    p.add_argument('--metadata-device')
    p.add_argument('--aidl-bootctl-payload', type=Path, default=aidl.DEFAULT_PAYLOAD,
                   help='built CAF QTI AIDL payload; required by persistent LOS24')
    p.add_argument('--initializer', action='store_true',
                   help='also render a separate physical one-shot initializer (offline only)')
    return p


def main():
    p = argument_parser()
    a = p.parse_args()
    targets = storage_paths(a.storage, a.data_device, a.metadata_device)
    if a.initializer and a.storage != 'physical':
        p.error('initializer requires the exact physical option-A targets')
    out = a.out.resolve()
    if not out.is_relative_to(OUT) or out == OUT or out.exists() or re.search(r'\s', str(out)):
        p.error('use a fresh named directory under '+str(OUT)+' without whitespace')
    os.umask(0o077)
    if any(common.sha(a.source/n) != pin for n, pin in common.PINS.items()):
        raise ValueError('original donor tuple differs')
    system_pin = common.sha(a.system)
    out.mkdir(parents=True)
    raw = (a.source/'boot.img').read_bytes()
    boot = out/'boot-los24-a-persistent.img'
    patched, offset = common.boot_a(raw)
    boot.write_bytes(patched)
    dtbo = out/'dtbo.img'
    at = struct.unpack_from('<Q', raw, 1636)[0]
    dtbo.write_bytes(raw[at:at+struct.unpack_from('<I', raw, 1632)[0]])
    if common.sha(dtbo) != common.DTBO_PIN:
        raise ValueError('DTBO differs')
    with (out/'abl-check.log').open('wb') as log:
        sp.run([str(common.REPO/'scripts/abl-check.sh'), str(boot), 'boot', '--dtbo', str(dtbo), '--json'],
               stdout=log, stderr=sp.STDOUT, check=True)
    base = a.source/'vendor.img'
    meta = common.load('persistent_meta', common.REPO/'scripts/mainline/android/refresh-integrated-vendor.py')
    files = set(meta.vendor_files(base))
    meta.vendor_files_cache = files
    changes, removals = render(base, files, targets)
    changes.update(timekeeping.build(out/'time-payload'))
    native, retired = aidl.changes(lambda path: changes[path] if path in changes else common.read(base, path),
                                  aidl.payload(a.aidl_bootctl_payload))
    changes.update(native)
    removals.update(retired)
    recovery_metadata = {'lib64/'+name: {field: meta.metadata(base, 'lib64/a9-wrapped-stock/'+name)[field]
                         for field in ('mode', 'uid', 'gid', 'label')} for name in RECOVERY_LIBS}
    changes['lib64/a9-camera/libc++.so'] = common.read(a.system, 'system/lib64/libc++.so')
    recovery_metadata.update({path: dict(mode='0644', uid='0', gid='0', label='u:object_r:a9ml_firmware_file:s0')
                              for path in changes if path.startswith('firmware_mnt/image/')})
    recovery_metadata.update({path: dict(mode='0644', uid='0', gid='0', label='u:object_r:vendor_file:s0')
                              for path in ('bin/a9-mark-successful.sh', 'etc/init/init.a9-mark-successful.rc')})
    recovery_metadata.update(aidl.metadata(native))
    recovery_metadata.update(timekeeping.METADATA)
    directories = FIRMWARE_DIRS | aidl.DIRECTORIES
    vendor = apply_vendor(base, changes, removals, out/'mount-only', meta,
                          'vendor-los24-a-persistent.img', recovery_metadata, directories)
    initializer = None
    if a.initializer:
        extra = initializer_changes(changes)
        extra['bin/a9-initialize-marker'] = build_marker(out)
        extra['etc/selinux/vendor_file_contexts'] = changes['etc/selinux/vendor_file_contexts'] + (
            b'\n/metadata/a9-los24-initialize(/.*)? u:object_r:a9_initialize_metadata_file:s0\n')
        overrides = recovery_metadata | {'bin/a9-initialize-marker': dict(mode='0755', uid='0', gid='0',
                        label='u:object_r:vendor_file:s0')}
        initializer = apply_vendor(base, changes | extra, removals, out/'initialize', meta,
                                   'vendor-los24-a-initialize.img', overrides, directories)
    for candidate in (vendor, *([initializer] if initializer else [])):
        persistent_plan.recovery_vendor(candidate, same_fstab=True)
    # Retain and independently read back the restored donor stack, including
    # its original labels/modes. Nothing is recovered from a stripped A-RAM.
    retained = {path for path in files if
                (path.startswith('etc/init/') and Path(path).name in common.REMOVE_RC) or
                (path.startswith('etc/vintf/') and path.endswith('.xml')) or
                path.startswith(('lib64/a9-boot/', 'lib64/a9-fingerprint/', 'lib64/a9-wrapped-stock/')) or
                path in {'bin/qseecomd', 'bin/hw/android.hardware.keymaster@4.1-service-qti',
                         'bin/hw/android.hardware.gatekeeper@1.0-service-qti',
                         'lib64/hw/android.hardware.gatekeeper@1.0-impl-qti.so',
                         'bin/hw/android.hardware.biometrics.fingerprint@2.1-service',
                         'lib64/hw/fingerprint.default.so', 'lib/modules/a9-sunwave.ko',
                         'bin/hw/android.hardware.boot@1.1-service',
                         'lib64/hw/android.hardware.boot@1.0-impl-1.1-qti.so',
                         'bin/hw/qcrild', 'bin/a9-time'}} - set(changes) - removals
    retained_records = {}
    for path in sorted(retained):
        before = common.read(base, path)
        if before != common.read(vendor, path):
            raise ValueError('retained stack changed: '+path)
        if initializer and before != common.read(initializer, path):
            raise ValueError('initializer retained stack changed: '+path)
        expected, actual = meta.metadata(base, path), meta.metadata(vendor, path)
        for field in ('label', 'mode', 'uid', 'gid'):
            if expected[field] != actual[field]:
                raise ValueError('retained stack metadata changed: '+path)
        retained_records[path] = dict(sha256=hashlib.sha256(before).hexdigest(),
                                     **{key: actual[key] for key in ('label', 'mode', 'uid', 'gid')})
    (out/'retained-stack.json').write_text(json.dumps(retained_records, indent=2)+'\n')
    policy = common.load('persistent_policy', common.REPO/'scripts/mainline/release/boot-policy.py')
    inputs = policy.collect(lambda n: policy.image_read(a.system, n), lambda n: policy.image_read(vendor, n))
    policy.compile_policy(inputs, out/'system-policy-check', common.LOS/'out/host/linux-x86/bin/secilc')
    if initializer:
        inputs = policy.collect(lambda n: policy.image_read(a.system, n), lambda n: policy.image_read(initializer, n))
        policy.compile_policy(inputs, out/'initializer-policy-check', common.LOS/'out/host/linux-x86/bin/secilc')
    records = {x.name: {'sha256': common.sha(x), 'size': x.stat().st_size} for x in
               (boot, vendor, dtbo, *([initializer] if initializer else []))}
    result = dict(profile='los24-a-persistent-offline', install_ready=False, phone_access=False,
                  storage=dict(kind=a.storage, data=targets[0], metadata=targets[1],
                               crypto='stock wrapped-key policy; external hardware support unqualified'),
                  source=common.PINS, system=dict(path=str(a.system.resolve()), sha256=system_pin, size=a.system.stat().st_size),
                  images=records, boot_only_changed_byte_offset=offset,
                  changed_files=sorted(changes), removed_files=sorted(removals),
                  retained_stack_files=len(retained_records),
                  policy='combined image policy compiles; donor permissive declarations retained',
                  pending=['Exact tuple VINTF and namespace/symbol checks pending',
                           *([] if initializer else ['Separate initializer not rendered'])])
    if initializer:
        result['initializer'] = dict(protocol=INIT_PROTOCOL, marker='/metadata/a9-los24-initialize',
            service='a9ml_initialize', durable_start='exclusive mkdir + fsync(started, directory, metadata)',
            retry='refuse any existing marker directory, including complete or partial',
            changed_files=sorted(extra), marker_sha256=hashlib.sha256(extra['bin/a9-initialize-marker']).hexdigest())
    result['aidl_bootctl'] = dict(service='android.hardware.boot.IBootControl/default', version=1,
        backend='CAF QTI GPT/libboot_control_qti',
        payload_manifest=json.loads((a.aidl_bootctl_payload/'MANIFEST.json').read_text()), runtime_qualified=False)
    result['runtime_qualified'] = False
    result['qualification_pending'] = ['Independent changed-storage source/artifact review',
        'Coordinator-owned initialization, cold reopen, credentials, backup/return qualification']
    (out/'MANIFEST.json').write_text(json.dumps(result, indent=2)+'\n')
    for name, record in records.items():
        (out/(name+'.sha256')).write_text(record['sha256']+'  '+name+'\n')
    if common.sha(a.system) != system_pin or any(common.sha(a.source/n) != pin for n, pin in common.PINS.items()):
        raise ValueError('immutable input changed during rendering')
    print(json.dumps(dict(out=str(out), images=records, install_ready=False), indent=2))


if __name__ == '__main__':
    main()

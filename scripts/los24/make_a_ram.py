#!/usr/bin/env python3
"""Build a private A-only RAM-data derivative; missing SYSTEM leaves validation pending."""
import argparse
import difflib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess as sp
import sys
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[2]
SOURCE = Path('/home/user/A9-build/mainline/dogfood-20261029-eink-cap/renewable')
OUT = Path('/share/build/los24-out/aram')
LOS = Path('/share/build/los24')
PINS = {'boot.img': 'e1b95ce844c8ccb507ebfe9fd145bc6055f650d8a897a80e8dde31c4a5d6db51',
        'vendor.img': 'c00d3c615a3f930facc660a6e4a9859b5065ce5d1ea775ce28976a5ba9a4517f'}
DTBO_PIN = 'cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0'
RAM = '/dev/block/ram0 /data ext4 noatime,nosuid,nodev,discard wait,latemount,formattable'
PROVIDERS = ['android.hardware.security.keymint-service.nonsecure', 'com.android.hardware.gatekeeper.nonsecure']
# These init files contain all physical boot/security start/interface requests.
REMOVE_RC = {'android.hardware.boot@1.1-service.rc', 'init.a9-boot-client.rc',
             'init.a9-wrapped-keymaster.rc', 'init.a9-stock-gatekeeper.rc',
             'init.a9-fingerprint.rc', 'init.a9-persist-ro.rc', 'init.a9-rpmb-diag.rc',
             'init.a9-time.rc', 'init.a9ml-vold-diagnostic.rc',
             'init.a9ml-stock-radio.rc', 'qcrild.rc', 'ims_rtp_daemon.rc',
             'imsdatadaemon.rc', 'imsqmidaemon.rc', 'imsrcsd.rc', 'netmgrd.rc',
             'android.hardware.radio-service.a9.rc'}
REMOVE_HAL = {'android.hardware.boot', 'android.hardware.keymaster', 'android.hardware.gatekeeper',
              'android.hardware.biometrics.fingerprint', 'vendor.sw.swfingerprint',
              'android.hardware.radio', 'android.hardware.radio.config'}

def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


def read(image, name):
    r = sp.run(['debugfs', '-R', 'cat /' + name, str(image)], capture_output=True, check=True)
    if not r.stdout and b'File not found' in r.stderr:
        raise ValueError('missing image file: ' + name)
    return r.stdout


def boot_a(raw):
    if raw[:8] != b'ANDROID!' or struct.unpack_from('<I', raw, 40)[0] != 2:
        raise ValueError('expected boot v2')
    field = raw[64:576]
    if field.count(b'androidboot.slot_suffix=_b') != 1:
        raise ValueError('one B pin expected in effective primary field')
    result = raw[:64] + field.replace(b'androidboot.slot_suffix=_b', b'androidboot.slot_suffix=_a') + raw[576:]
    changed = [i for i, pair in enumerate(zip(raw, result)) if pair[0] != pair[1]]
    if len(changed) != 1 or raw[changed[0]] != ord('b') or result[changed[0]] != ord('a'):
        raise ValueError('slot patch must change exactly one byte')
    return result, changed[0]


def new_hardware(old):
    # Preserve daily configfs USB actions, but remove its early /data underlay.
    sections = re.split(r'(?=^(?:on|service|import) )', old, flags=re.M)
    usb = next(s for s in sections if s.startswith('on early-fs\n'))
    usb = usb.split('    mount tmpfs tmpfs /data', 1)[0]
    usb += '    setprop sys.usb.controller ${ro.boot.usbcontroller:-4e00000.usb}\n    setprop sys.usb.configfs 1\n'
    service = next(s for s in sections if s.startswith('service a9ml_usb '))
    return '''# LOS24 A-only RAM-data milestone 1; never mounts physical Data/metadata.
import /vendor/etc/init/hw/init.a9.usb.rc

on early-init
    mkdir /metadata 0755 root root
    mount tmpfs tmpfs /metadata nosuid nodev noexec mode=0755,uid=0,gid=0
    restorecon /metadata
    # System aconfigd.rc's early-init runs first and writes the boot flag maps
    # under the rootfs /metadata, which this tmpfs then hides: redo it here.
    mkdir /metadata/aconfig 0775 root system
    mkdir /metadata/aconfig/flags 0770 root system
    mkdir /metadata/aconfig/maps 0775 root system
    mkdir /metadata/aconfig/boot 0775 root system
    exec_start early_system_aconfigd_platform_init

on fs
    mount tmpfs tmpfs /cache nosuid nodev noexec mode=0770,uid=1000,gid=2001
    restorecon /cache

on late-fs
    mount_all /vendor/etc/fstab.hlte556n --late

on post-fs-data
    # These existing APEX services lack lazy interfaces; SystemServer waits
    # before class_start hal. Preserve the daily vendor's early start order.
    start vendor.power-default
    start vendor.power.stats-default
    start vendor.memtrack-default
    mkdir /data/misc 01771 system misc
    mkdir /data/misc/adb 02750 system shell
    copy /vendor/etc/adb_keys /data/misc/adb/adb_keys
    chown system shell /data/misc/adb/adb_keys
    chmod 0640 /data/misc/adb/adb_keys
    restorecon /data/misc/adb/adb_keys
    mkdir /data/local/tmp 0771 shell shell
    setprop sys.usb.config adb
    start adbd
    start a9ml_usb

on early-boot && property:ro.boot.a9ml.eink=0
    start vendor.hwcomposer-3

''' + usb + '\n' + service


def trim_policy(data):
    removed = []
    out = []
    for line in data.decode().splitlines(keepends=True):
        if re.match(r'^\(allow phhsu_daemon\b', line):
            if line.count('(') != line.count(')'):
                raise ValueError('unexpected multiline PHH rule')
            removed.append(line); continue
        if not line.lstrip().startswith(';') and re.search(r'\bphhsu_daemon\b', line):
            raise ValueError('unhandled PHH policy reference')
        out.append(line)
    if len(removed) != 9:
        raise ValueError('expected nine pinned PHH allow rules')
    policy=''.join(out)
    if not re.search(r'\(type\s+a9ml_compat\s*\)',policy):
        raise ValueError('expected vendor-owned a9ml_compat listener type')
    # los24-device 8680465 exports this public system_ext attribute.
    # Attach the actual vendor listener; do not redeclare the public symbol
    # or phhsu_daemon here. Final combined-policy validation checks its export.
    policy=policy.rstrip()+'\n; LOS24 Parts compat socket/frontlight integration\n'
    policy+='(typeattributeset a9_eink_compat_domain (a9ml_compat))\n'
    # Vendor rc insmods (pmi632-battery, a9-usb-compat) run as vendor_init.
    # LOS24's system policy no longer grants module loading there, so without
    # this dwc3 never gets its USB power supply and USB stays dead.
    policy+='; LOS24 vendor rc insmod\n'
    policy+='(allow vendor_init self (capability (sys_module)))\n'
    policy+='(allow vendor_init vendor_kernel_modules (system (module_load)))\n'
    # A17 enables netlink_xperm: the daily A16 nlmsg_read/nlmsg_write
    # permissions no longer authorize these messages. Observed image2 AVCs:
    # ip RTM_NEWLINK (16), for link flags/factory MAC; image6 also needs
    # RTM_GETLINK (18), the link query used by ip. strace SOCK_DIAG (20),
    # for socket metadata in the existing private evidence collector.
    policy+='; LOS24 Wi-Fi netlink message permissions (runtime MAC remains private)\n'
    policy+='(allow a9_wifi_radio self (netlink_route_socket (nlmsg)))\n'
    policy+='(allowx a9_wifi_radio self (nlmsg netlink_route_socket (0x10 0x12)))\n'
    policy+='(allow a9_wifi_radio self (netlink_tcpdiag_socket (nlmsg)))\n'
    policy+='(allowx a9_wifi_radio self (nlmsg netlink_tcpdiag_socket (0x14)))\n'
    # cmd gpu vkjson runs inside gpuservice, not the calling adb shell.
    # Turnip's libdrm discovers platform GPUs through their uevent files.
    # The daily vendor labels those as a9ml_sysfs_eink_uevent and already
    # grants this reader attribute read/open/getattr; include the query service
    # alongside apps/SF. No generic sysfs or panel-control access is needed.
    policy+='; LOS24 Vulkan capability discovery in the GPU service\n'
    policy+='(typeattributeset a9ml_drm_metadata_reader (gpuservice_202504))\n'
    return policy.encode()


def ram_wifi_script(data):
    """Adapt daily-B launchers to this A-only RAM-data derivative."""
    text = data.decode()
    old = '[ "$(getprop ro.boot.slot_suffix)" = _b ]'
    if text.count(old) != 1:
        raise ValueError('expected exactly one daily slot gate')
    gate = '''[ "$(getprop ro.boot.slot_suffix)" = _a ] &&
    [ "$(getprop ro.a9ml.aram)" = 1 ] &&
    awk '$2=="/data" {n++; if ($1!="/dev/block/ram0" || $3!="ext4") bad=1}
         END {exit !(n==1 && !bad)}' /proc/mounts'''
    return text.replace(old, gate).replace('slot B required', 'slot A RAM data required').encode()


def ram_wifi_controller(data):
    """Wait on live FD/regulatory conditions in the pinned daily controller."""
    text = ram_wifi_script(data).decode()
    def change(old, new):
        nonlocal text
        if text.count(old) != 1:
            raise ValueError('one daily controller block expected: ' + old[:60])
        text = text.replace(old, new, 1)

    # TFTP opens per-transfer descriptors after the initial stat snapshot.
    # Reacquire and validate the ENTIRE inventory on that specific race;
    # never skip an unknown FD, or retry a denied/invalid capability.
    change('descriptors() {\n        descriptor_inventory || die "$role descriptor inventory unavailable"',
           '''descriptors() {
    for descriptor_attempt in 1 2 3 4 5; do
        descriptor_rc=0
        descriptors_once || descriptor_rc=$?
        case "$descriptor_rc" in
            0) return 0;;
            2) ( freshness ) || die 'companion lifetime lost during descriptor inventory';;
            *) die "$role descriptor inventory unavailable";;
        esac
    done
    die "$role descriptor inventory did not settle"
}
descriptors_once() {
        descriptor_inventory || {
            [ "$inventory_error" != 2 ] || return 2
            die "$role descriptor inventory unavailable"
        }''')
    change('fd_record "$fd" || die "$role descriptor changed during inventory"',
           'fd_record "$fd" || return 2 # New FD: reacquire the full inventory.')
    # A successful netlink hint is queued work, not proof of the active
    # domain. Replace both fixed sleeps with bounded readback polling. Keep
    # the image country and every monitor/modem/failure check authoritative.
    change('''    sleep 1
    timeout --foreground -s KILL 10 "$TOOLS/iw" reg set "$sr_country" > "$D/reg-set.txt" 2>&1 || die 'regulatory country hint refused'
    sleep 1
    timeout --foreground -s KILL 10 "$TOOLS/iw" reg get > "$D/reg-get.txt" 2>&1 || die 'regulatory state unreadable'
''', '''    timeout --foreground -s KILL 10 "$TOOLS/iw" reg set "$sr_country" > "$D/reg-set.txt" 2>&1 || die 'regulatory country hint refused'
    clock_now || die 'regulatory clock unavailable'
    sr_end=$((clock_value + 10))
    while :; do
        monitors || die 'monitor/fault loss while waiting for regulatory country'
        [ "$(cat "$m/state")" = running ] || die 'MPSS stopped while waiting for regulatory country'
        clock_now && [ "$clock_value" -lt "$sr_end" ] || die 'requested country is not an active regulatory domain (10-second timeout)'
        sr_remaining=$((sr_end - clock_value))
        timeout --foreground -s KILL "$sr_remaining" "$TOOLS/iw" reg get > "$D/reg-get.txt" 2>&1 || die 'regulatory state unreadable'
        if awk -v c="$sr_country" '$1=="country" && $2==c":" {ok=1} END {exit !ok}' "$D/reg-get.txt"; then
            clock_now && [ "$clock_value" -lt "$sr_end" ] || die 'regulatory readback exceeded deadline'
            break
        fi
        sleep 1
    done
''')
    return text.encode()


def ram_camera_script(data):
    # vendor_init already has kmsg write/open; O_APPEND is denied on A17.
    # kmsg is a character device, so ordinary output preserves its ring buffer.
    text = data.decode()
    if text.count('set -eu\n') != 1:
        raise ValueError('one camera loader setup expected')
    text = text.replace('set -eu\n', 'set -eu\nexec > /dev/kmsg 2>&1\nset -x\n', 1)
    return text.replace('ls -l /dev/media* /dev/v4l-subdev* /dev/video*',
        'for attempt in 1 2 3 4 5; do\n    [ ! -e /dev/media0 ] || break\n    sleep 1\ndone\n'
        'ls -l /dev/media* /dev/v4l-subdev* /dev/video*').encode()


def ram_audio_rc(data):
    """Keep the daily FAST backend, with its existing confined loader domain."""
    text = data.decode()
    if text.count('    seclabel u:r:phhsu_daemon:s0\n') != 1:
        raise ValueError('one legacy audio loader domain expected')
    text = text.replace('    seclabel u:r:phhsu_daemon:s0\n',
                        '    seclabel u:r:a9ml_audio:s0\n')
    service = 'service vendor.audio-hal-aidl /vendor/bin/hw/android.hardware.audio.service-aidl.a9\n'
    if text.count(service) != 1:
        raise ValueError('one daily audio HAL service expected')
    # Wait for ADSP and the actual card before AudioFlinger can open primary.
    # The ready=1 restart action starts this disabled service. Vendor init is
    # parsed before APEX init; its later non-override example service is ignored.
    return text.replace(service, service+'    disabled\n').encode()


def ram_wifi_android(rc, script):
    """Keep system sh/getprop clean until each fixed vendor executable starts."""
    rc = rc.decode()
    script = script.decode()
    roles = [('android.hardware.wifi-service', 'hal'),
             ('wpa_supplicant', 'supplicant'), ('hostapd', 'supplicant')]
    for binary, directory in roles:
        path = '/vendor/lib64/a9-wifi/' + directory + ':/vendor/lib64'
        setting = '    setenv LD_LIBRARY_PATH ' + path + '\n'
        if setting not in rc:
            raise ValueError('expected Wi-Fi init library path: ' + binary)
        rc = rc.replace(setting, '', 1)
        command = 'exec /vendor/bin/hw/' + binary
        if script.count(command) != 1:
            raise ValueError('one fixed Wi-Fi exec expected: ' + binary)
        # An assignment on exec changes the environment of that executable;
        # it does not affect the earlier property reads or readiness loop.
        script = script.replace(command, 'LD_LIBRARY_PATH=' + path + ' ' + command)
    if 'setenv LD_LIBRARY_PATH' in rc:
        raise ValueError('unexpected Wi-Fi service library path')
    return rc.encode(), script.encode()


def ram_manifest(data):
    """Retain the donor's FCM 7 HIDL contracts without reserializing its XML."""
    root = ET.fromstring(data)
    if root.tag != 'manifest' or root.get('type') != 'device' or root.get('target-level') != '8':
        raise ValueError('expected inherited device manifest with target-level 8')
    # Skip comments/processing instructions so only the actual root attribute
    # changes. Preserve SEPolicy, HALs, comments, quoting and whitespace bytewise.
    opening = re.match(rb'\s*(?:(?:<\?.*?\?>|<!--.*?-->)\s*)*<manifest\s[^>]*>', data, re.S)
    if opening is None:
        raise ValueError('expected manifest root opening tag')
    tag_start = opening.group().rfind(b'<manifest')
    target = re.search(rb'\s+target-level\s*=\s*([\'"])(?P<level>8)\1',
                       data[tag_start:opening.end()])
    if target is None:
        raise ValueError('expected manifest target-level attribute')
    offset = tag_start + target.start('level')
    return data[:offset] + b'7' + data[offset + 1:]


def render(base, files):
    changes = {}
    removals = set()
    def replace(path, value):
        if read(base, path) != value:
            changes[path] = value
    replace('etc/vintf/manifest.xml', ram_manifest(read(base, 'etc/vintf/manifest.xml')))
    fstab = read(base, 'etc/fstab.hlte556n').decode()
    rows = [l for l in fstab.splitlines() if l and not l.startswith('#') and l.split()[1] in ('/system', '/vendor')]
    if len(rows) != 2 or any(l.split()[2] != 'ext4' for l in rows):
        raise ValueError('two ext4 logical first-stage rows required')
    replace('etc/fstab.hlte556n', ('# LOS24 A-only RAM Data. Metadata is tmpfs from early-init.\n' + '\n'.join(rows) + '\n' + RAM + '\n').encode())
    replace('etc/init/hw/init.hlte556n.rc', new_hardware(read(base, 'etc/init/hw/init.hlte556n.rc').decode()).encode())
    for path in files:
        if path.startswith('etc/init/') and Path(path).name in REMOVE_RC:
            removals.add(path)
        if path.startswith('etc/vintf/manifest/') and path.endswith('.xml'):
            text = read(base, path).decode()
            root = ET.fromstring(text)
            drop = [h for h in root.findall('hal') if h.findtext('name') in REMOVE_HAL
                    or (h.findtext('name') or '').startswith(('vendor.qti.hardware.radio.', 'com.qualcomm.qti.', 'vendor.qti.ims'))]
            if drop:
                for h in drop: root.remove(h)
                replace(path, ET.tostring(root, encoding='utf-8') + b'\n')
    # Restore firmware/modules/session definitions, excluding cellular prep.
    # RAM init never sets the daily real-data readiness property.
    text = read(base, 'etc/init/init.a9ml-wifi.rc').decode()
    blocks = re.split(r'(?=^(?:on|service) )', text, flags=re.M)
    blocks = [b for b in blocks if not b.startswith('on post-fs-data && property:ro.a9ml.wifi=1 && property:ro.a9ml.wifi.session=1 && property:ro.vendor.a9ml.cellular=1')]
    wifi = ''.join(blocks).replace('property:vendor.a9.data.ready=1', 'property:ro.a9ml.aram=1')
    replace('etc/init/init.a9ml-wifi.rc', wifi.encode())
    android_rc, android_script = ram_wifi_android(
        read(base, 'etc/init/init.a9ml-wifi-android.rc'),
        read(base, 'bin/a9ml-wifi-android-start.sh'))
    replace('etc/init/init.a9ml-wifi-android.rc', android_rc)
    replace('bin/a9ml-wifi-android-start.sh', android_script)
    # This daemon launches system-shell children with a copy of its env.
    # Its ELF already has $ORIGIN/../lib64/a9ml-adbd RUNPATH and every private
    # DSO has $ORIGIN RUNPATH; no inherited override is needed for linking.
    adbd = read(base, 'etc/init/init.a9ml-early-adbd.rc').decode()
    setting = '    setenv LD_LIBRARY_PATH /vendor/lib64/a9ml-adbd\n'
    if adbd.count(setting) != 1:
        raise ValueError('one redundant early-adbd library path expected')
    replace('etc/init/init.a9ml-early-adbd.rc', adbd.replace(setting, '').encode())
    replace('bin/a9ml-wifi-session.sh', ram_wifi_script(read(base, 'bin/a9ml-wifi-session.sh')))
    target = 'etc/a9-wifi/session/tools/coordinator-target.sh'
    replace(target, ram_wifi_controller(read(base, target)))
    sums = read(base, 'etc/a9-wifi/session/tools/SHA256SUMS').decode()
    target = 'etc/a9-wifi/session/tools/coordinator-target.sh'
    sums, count = re.subn(r'^[0-9a-f]{64}  coordinator-target.sh$',
                         hashlib.sha256(changes[target]).hexdigest()+'  coordinator-target.sh', sums, flags=re.M)
    if count != 1: raise ValueError('one controller tool checksum expected')
    replace('etc/a9-wifi/session/tools/SHA256SUMS', sums.encode())
    replace('bin/a9-camera-load', ram_camera_script(read(base, 'bin/a9-camera-load')))
    replace('etc/init/init.a9-audio-output.rc',
            ram_audio_rc(read(base, 'etc/init/init.a9-audio-output.rc')))
    # Strip entry scripts too, so an explicit old interface request cannot start
    # physical security/boot/radio/WLAN after removing init declarations.
    for path in ('bin/hw/android.hardware.boot@1.1-service',
                 'bin/hw/android.hardware.keymaster@4.1-service-qti',
                 'bin/hw/android.hardware.gatekeeper@1.0-service-qti',
                 'bin/hw/android.hardware.biometrics.fingerprint@2.1-service',
                 'bin/qseecomd', 'bin/a9ml-wrapped-start.sh',
                 'lib64/hw/android.hardware.boot@1.0-impl-1.1-qti.so',
                 'lib64/hw/gatekeeper.default.so', 'lib64/hw/fingerprint.default.so'):
        if path in files: removals.add(path)
    prop = read(base, 'build.prop').decode()
    props = {'ro.a9ml.wifi.android': '1', 'ro.a9ml.wifi.session': '1',
             'ro.vendor.a9ml.cellular': '0', 'ro.vendor.a9ml.sensors': '1',
             'persist.a9.sensors': '1', 'ro.a9ml.aram': '1',
             # Select the retained Venus HIDL 1.2 service before any client
             # caches Codec2 service names (A17 still supports this selector).
             'media.c2.hal.selection': 'hidl'}
    prop = '\n'.join(l for l in prop.splitlines() if l.split('=', 1)[0] not in props and not l.startswith('ro.frp.pst='))
    prop += '\n' + ''.join(k + '=' + v + '\n' for k,v in props.items())
    replace('build.prop', prop.encode())
    replace('etc/selinux/vendor_sepolicy.cil', trim_policy(read(base, 'etc/selinux/vendor_sepolicy.cil')))
    # A17 must compile/select policy from its actual inputs; old binary/sidecar
    # identifiers may never force the A16 cache to load.
    removals.update(p for p in files if p.startswith('etc/selinux/precompiled_sepolicy'))
    # References to actual upstream software providers; only metadata until
    # the build owner packages their executable/APEX and dependency closure.
    root = ET.Element('manifest', version='1.0', type='device')
    for rel in ['hardware/interfaces/security/keymint/aidl/default/android.hardware.security.keymint-service.xml',
                'hardware/interfaces/security/keymint/aidl/default/android.hardware.security.sharedsecret-service.xml',
                'hardware/interfaces/security/keymint/aidl/default/android.hardware.security.secureclock-service.xml']:
        for h in ET.parse(LOS / rel).getroot().findall('hal'): root.append(h)
    changes['etc/vintf/manifest/los24-ram-security.xml'] = ET.tostring(root, encoding='utf-8') + b'\n'
    # Gatekeeper APEX supplies its own fragment; avoid a duplicate declaration.
    return changes, removals


def write_changes(base, changes, removals, out, meta, overrides=None):
    scratch = out / 'inputs'; scratch.mkdir()
    commands = []; diff = ['# LOS24 A RAM vendor changes\n',
        'Generated unified diffs show exact before/after file line ranges. Deleted executables are listed with hashes; no binary bytes or private provisioning are printed.\n']
    reference = 'etc/fstab.hlte556n'
    for i, path in enumerate(sorted(set(changes) | removals)):
        old = read(base, path) if path in set(meta.vendor_files_cache) else b''
        info = meta.metadata(base, path if old else reference)
        info.update((overrides or {}).get(path, {}))
        if path in removals:
            commands.append('rm /' + path)
            if old.startswith(b'\x7fELF') or path == 'etc/selinux/precompiled_sepolicy':
                diff.append(f'\n## {path}:1 — removed binary SHA256 {hashlib.sha256(old).hexdigest()}\n')
            else:
                diff += ['\n```diff\n', *difflib.unified_diff(old.decode().splitlines(True), [], fromfile=path+':before', tofile=path+':removed'), '```\n']
            continue
        data = changes[path]; src = scratch / str(i); src.write_bytes(data)
        if old: commands.append('rm /' + path)
        label = info['label']
        if path.endswith('los24-ram-security.xml'): label = 'u:object_r:vendor_configs_file:s0'
        label_file = scratch / (str(i)+'.label'); label_file.write_bytes(label.encode()+b'\0')
        commands += [f'write {src} /{path}', f'sif /{path} mode 0{0o100000 | int(info["mode"], 8):o}',
                     f'sif /{path} uid {info["uid"]}', f'sif /{path} gid {info["gid"]}',
                     f'ea_set -f {label_file} /{path} security.selinux']
        for field in ('atime', 'mtime', 'ctime', 'crtime'):
            commands.append(f'sif /{path} {field} @{int(info[field],16)}')
        try:
            before,after=old.decode(),data.decode()
            if '\0' in after: raise UnicodeError('binary')
            diff += ['\n```diff\n', *difflib.unified_diff(before.splitlines(True), after.splitlines(True), fromfile=path+':before', tofile=path+':after'), '```\n']
        except UnicodeError:
            diff.append(f'\n## {path}:1 — binary before SHA256 {hashlib.sha256(old).hexdigest() if old else "ABSENT"}; after SHA256 {hashlib.sha256(data).hexdigest()}, {len(data)} bytes; label {label}, mode {info["mode"]}\n')
    (out / 'apply.debugfs').write_text('\n'.join(commands)+'\n')
    (out / 'vendor-los24-a-ram.CHANGES.md').write_text(''.join(diff))
    return out / 'apply.debugfs'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('system', type=Path, help='final raw ext4 system.img; may not exist yet')
    p.add_argument('--source', type=Path, default=SOURCE)
    p.add_argument('--out', type=Path, default=OUT)
    p.add_argument('--providers',type=Path,help='LOS product output directory with explicit vendor module installs')
    p.add_argument('--no-gatekeeper',action='store_true',help='experimental first-glass only, no credentials')
    a = p.parse_args(); os.umask(0o077)
    system_pin = sha(a.system) if a.system.is_file() else None
    if a.no_gatekeeper and not a.providers: p.error('--no-gatekeeper requires --providers')
    out = a.out.resolve()
    if not out.is_relative_to(OUT) or out.exists():
        p.error('use a fresh output directory at /share/build/los24-out/aram or a child')
    if any(sha(a.source / n) != h for n,h in PINS.items()): raise ValueError('source tuple differs')
    out.mkdir(parents=True)
    raw = (a.source / 'boot.img').read_bytes(); patched,offset = boot_a(raw)
    boot = out / 'boot-los24-a-ram.img'; boot.write_bytes(patched)
    dtbo_at = struct.unpack_from('<Q', raw, 1636)[0]; dtbo_size = struct.unpack_from('<I', raw, 1632)[0]
    dtbo = out / 'dtbo.img'; dtbo.write_bytes(raw[dtbo_at:dtbo_at+dtbo_size])
    if sha(dtbo) != DTBO_PIN: raise ValueError('DTBO differs')
    with (out / 'abl-check.log').open('wb') as log:
        sp.run([str(REPO/'scripts/abl-check.sh'), str(boot), 'boot', '--dtbo', str(dtbo), '--json'],
               stdout=log, stderr=sp.STDOUT, check=True)
    base = a.source / 'vendor.img'
    meta = load('aram_meta', REPO/'scripts/mainline/android/refresh-integrated-vendor.py')
    files = set(meta.vendor_files(base)); meta.vendor_files_cache = files
    changes, removals = render(base, files)
    if system_pin:
        # The native IPA child inherits a9-camera's private libc++. Android
        # 17 liblog imports __hash_memory, absent in the daily A16 copy.
        # Use this SYSTEM's runtime in that private directory only.
        changes['lib64/a9-camera/libc++.so'] = read(a.system, 'system/lib64/libc++.so')
    overrides={}; providers=None
    if a.providers:
        provider=load('aram_providers', Path(__file__).with_name('aram_providers.py'))
        extra,overrides,providers=provider.collect(a.providers,base,files,read,a.no_gatekeeper)
        changes.update(extra)
        # Generated fragments replace the round-4 placeholder, never duplicate.
        del changes['etc/vintf/manifest/los24-ram-security.xml']
        (out/'provider-closure.json').write_text(json.dumps(providers,indent=2)+'\n')
    vendor = out / 'vendor-los24-a-ram.img'
    sp.run(['cp', '--reflink=auto', '--sparse=always', str(base), str(vendor)], check=True)
    script = write_changes(base, changes, removals, out, meta, overrides)
    with (out/'apply.log').open('wb') as log:
        sp.run(['debugfs', '-w', '-f', str(script), str(vendor)], stdout=log, stderr=sp.STDOUT, check=True)
    for path,data in changes.items():
        if read(vendor, path) != data: raise ValueError('readback failed: '+path)
    for path,want in overrides.items():
        actual=meta.metadata(vendor,path)
        if actual['label']!=want['label'] or int(actual['mode'],8)!=int(want['mode'],8) or any(actual[k]!=want[k] for k in ('uid','gid')):
            raise ValueError('provider label/mode/ownership readback failed: '+path)
    for path in removals:
        if 'Inode:' in meta.debug(vendor, 'stat /'+path): raise ValueError('remove failed: '+path)
    with (out/'fsck.log').open('wb') as log:
        sp.run(['e2fsck', '-fn', str(vendor)], stdout=log, stderr=sp.STDOUT, check=True)
    # Copy preserves unmodified regular files; independently compare key display inputs.
    unaffected = files - set(changes) - removals
    check = ['lib/modules/a9_eink.ko','bin/a9ml-eink.sh','etc/init/init.a9ml-eink.rc',
             'etc/init/init.a9ml-gpu.rc','bin/a9ml-wifi-firmware.sh']
    for path in check:
        if read(base,path) != read(vendor,path): raise ValueError('display input changed: '+path)
    requirements = ['# Build owner: explicit m targets install modules, not a vendor image.',
                    '# Include vendor_sepolicy.cil vendor_file_contexts if absent.',
                    '# LLNDK list must be from the same final system build.',
                    'PRODUCT_PACKAGES += android.hardware.security.keymint-service.nonsecure' +
                    ('' if a.no_gatekeeper else ' com.android.hardware.gatekeeper.nonsecure'),
                    '# --providers consumes installed vendor outputs and preserves the Gatekeeper APEX.',
                    '# Generated KeyMint fragments replace the placeholder; Gatekeeper APEX owns its VINTF.',
                    '# Status: ' + ('provider payloads injected; see provider-closure.json' if providers else 'provider outputs not supplied')]
    (out/'SYSTEM_REQUIREMENTS.mk').write_text('\n'.join(requirements)+'\n')
    pending = ['A17 nonsecure KeyMint executable/dependencies/RC/labels not available',
               'A17 nonsecure Gatekeeper APEX not available',
               'final SYSTEM policy replay, generated namespaces and symbols not validated']
    if providers:
        pending=pending[2:]
        if a.no_gatekeeper: pending.append('Gatekeeper omitted experimentally: no lock-screen/credential support; boot not proved')
    if a.system.is_file():
        # Read and record it; never claim module/provider readiness from a hash.
        system = {'path':str(a.system.resolve()),'sha256':sha(a.system),'size':a.system.stat().st_size}
        policy = load('aram_policy', REPO/'scripts/mainline/release/boot-policy.py')
        try:
            inputs = policy.collect(lambda n:policy.image_read(a.system,n),lambda n:policy.image_read(vendor,n))
            binary,_ = policy.compile_policy(inputs, out/'system-policy-check', policy.TOOLS/'secilc', enforcing=False)
            pending[0 if providers else 2] = 'A17 policy compiles; generated namespace/symbol and VINTF validation still pending'
        except Exception as e:
            (out/'system-validation-error.txt').write_text(str(e)+'\n')
    else:
        system = {'path':str(a.system),'available':False}
    records = {x.name:{'sha256':sha(x),'size':x.stat().st_size} for x in (boot,vendor,dtbo)}
    manifest = {'schema':1,'profile':'los24-a-ram-milestone1','install_ready':False,
                'source':PINS,'images':records,'system':system,'pending':pending,
                'boot_only_changed_byte_offset':offset,'display_inputs_identical':check,
                'unaffected_regular_files':len(unaffected),'changed_files':sorted(changes),
                'removed_files':sorted(removals),'providers':providers,'phone_access':False}
    (out/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (out/'MANIFEST').write_text('STATUS: PREPARATORY; NOT INSTALL READY\n' +
        ''.join(f'{d["sha256"]}  {d["size"]}  {n}\n' for n,d in records.items()) +
        '\nPending:\n'+'\n'.join(pending)+'\n')
    for name,d in records.items(): (out/(name+'.sha256')).write_text(d['sha256']+'  '+name+'\n')
    # Confirm immutable inputs after completion. No binaries enter the worktree.
    if any(sha(a.source / n) != h for n,h in PINS.items()): raise ValueError('source changed during build')
    if system_pin and sha(a.system) != system_pin:
        raise ValueError('SYSTEM changed during bundle generation; discard this candidate')
    print(json.dumps({'out':str(out),'images':records,'install_ready':False,'pending':pending},indent=2))

if __name__ == '__main__': main()

#!/usr/bin/env python3
"""Pure RC1-A transforms of the retained R131 payload. No image/device access."""
from pathlib import Path
import hashlib
import json
import struct

HERE = Path(__file__).resolve().parent
SEEDS = ('modemst1', 'modemst2', 'fsg', 'fsc')
SOC0 = ('hw_platform', 'platform_subtype', 'platform_subtype_id', 'platform_version', 'revision', 'soc_id')


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError('RC1-A input layout changed')
    return text.replace(old, new)


def strip_dtb(blob):
    """Replace identity/calibration PROP records by FDT_NOPs; no dtc required.

    Keep offsets/header/reservations/strings unchanged. Unused property names
    may remain in strings; their actual data bytes are zeroed with NOP tokens.
    """
    raw = bytearray(blob)
    if len(raw) < 40:
        raise ValueError('short DTB')
    magic, total, off, strings, _, _, _, _, slen, tlen = struct.unpack_from('>10I', raw)
    if magic != 0xd00dfeed or total > len(raw) or off+tlen > total or strings+slen > total:
        raise ValueError('invalid DTB')
    names = raw[strings:strings+slen]
    pos, stack, removed = off, [], []
    while pos < off+tlen:
        begin = pos
        tok = struct.unpack_from('>I', raw, pos)[0]; pos += 4
        if tok == 1:
            end = raw.index(0, pos, off+tlen)
            stack.append(raw[pos:end].decode()); pos = (end+4)&~3
        elif tok == 2:
            stack.pop()
        elif tok == 3:
            size, nameoff = struct.unpack_from('>II', raw, pos); pos += 8
            name = names[nameoff:names.index(0, nameoff)].decode()
            end = (pos+size+3)&~3
            if end > off+tlen:
                raise ValueError('DTB property bounds')
            if name in ('local-bd-address', 'local-mac-address', 'fitipower,vcom-millivolt'):
                raw[begin:end] = struct.pack('>I', 4)*((end-begin)//4)
                removed.append('/'.join(stack)+'/'+name)
            # A baked bootargs calibration is as invalid as a fixed DT fallback.
            if name == 'bootargs' and b'androidboot.eink_vcom=' in raw[pos:pos+size]:
                raise ValueError('fixed VCOM in DT bootargs')
            pos = end
        elif tok == 9:
            if stack:
                raise ValueError('unbalanced DTB')
            return bytes(raw), removed
        elif tok != 4:
            raise ValueError('invalid DTB token')
    raise ValueError('missing DTB end')


def boot_delta(raw):
    if raw[:8] != b'ANDROID!' or struct.unpack_from('<I', raw, 40)[0] != 2:
        raise ValueError('boot v2 required')
    page = struct.unpack_from('<I', raw, 36)[0]
    if page != 4096:
        raise ValueError('boot page layout')
    header, pos, blobs = bytearray(raw[:page]), page, []
    for field in (8, 16, 24, 1632, 1648):
        n = struct.unpack_from('<I', raw, field)[0]
        blobs.append(raw[pos:pos+n]); pos += (n+page-1)//page*page
    if b'androidboot.eink_vcom=' in raw[64:576]+raw[608:1632]:
        raise ValueError('fixed VCOM in header cmdline')
    original = blobs.copy()
    blobs[4], removed = strip_dtb(blobs[4])
    body, digest = bytearray(), hashlib.sha1()
    for field, data in zip((8, 16, 24, 1632, 1648), blobs):
        if field == 1632:
            struct.pack_into('<Q', header, 1636, page+len(body))
        struct.pack_into('<I', header, field, len(data))
        digest.update(data); digest.update(struct.pack('<I', len(data)))
        body += data; body += bytes(-len(body)%page)
    header[576:608] = digest.digest()+bytes(12)
    assert blobs[:4] == original[:4]
    return bytes(header+body), {'removed_dt_properties': removed,
        'kernel_ramdisk_second_recovery_dtbo_identical': True,
        'power_or_freeze_latch_code_changed': False, 'cmdlines_identical': True}


def vendor_delta(tree, bt_gate, mount_helper):
    """Return changed bytes/removals; runtime RAM overlay keeps sandbox+HAL ABI."""
    tree = Path(tree)
    changes = {}
    removals = {'etc/a9-wifi/seeds/'+n+'.bin' for n in SEEDS}
    removals |= {'etc/a9-sensors/registry-seed.tar', 'etc/a9-sensors/registry.sha256',
                 'etc/a9-sensors/SHA256SUMS'}
    removals |= {'etc/a9-sensors/soc0/'+n for n in SOC0}
    # HAL's fixed path remains as a ZERO-LENGTH mount point; runtime RAM address
    # is mounted here before the setup script / HAL can be admitted.
    changes['etc/bluetooth/local-bd-address'] = b''
    changes['bin/a9-bt-identity'] = bt_gate
    changes['bin/a9-owner-mount'] = mount_helper
    changes['bin/a9-owner-inputs.sh'] = (HERE/'a9-owner-inputs.sh').read_bytes()
    changes['etc/a9-identity/identity-lib.sh'] = (HERE/'identity-lib.sh').read_bytes()
    changes['etc/init/init.a9-owner-inputs.rc'] = (HERE/'init.a9-owner-inputs.rc').read_bytes()
    changes['etc/selinux/vendor_sepolicy.cil'] = (tree/'etc/selinux/vendor_sepolicy.cil').read_bytes()+b'\n'+(HERE/'owner-inputs.cil').read_bytes()
    # Only immutable, non-private asset hashes belong to the image. The runtime
    # helper prefixes the four owner-local hashes in the RAM-mounted manifest.
    rows = (tree/'etc/a9-wifi/assets.sha256').read_text().splitlines(True)
    changes['etc/a9-wifi/assets.sha256'] = ''.join(r for r in rows if r.split()[0] not in SEEDS).encode()
    path = 'bin/a9ml-wifi-session.sh'
    text = (tree/path).read_text()
    begin = text.index('# ---- this phone\'s factory WLAN MAC')
    end = text.index('# Autonomous owner.', begin)
    text = text[:begin]+'''# Runtime acquisition completed synchronously by init, before owner startup.
/system/bin/sh /vendor/bin/a9-owner-inputs.sh wifi || fail 'owner inputs acquisition failed'
[ -f /mnt/vendor/a9-identity/wifi/ready ] || fail 'owner inputs unavailable'
cp /mnt/vendor/a9-identity/wifi/factory-mac "$STATE/factory-mac" || fail 'factory MAC unavailable'
chmod 0600 "$STATE/factory-mac"

'''+text[end:]
    changes[path] = text.encode()
    path = 'etc/init/init.a9ml-wifi-session.rc'
    text = (tree/path).read_text()
    text = replace(text, '    start a9ml_wifi_session\n', '    exec_start a9_owner_wifi\n    start a9ml_wifi_session\n')
    changes[path] = text.encode()
    path = 'etc/init/init.a9ml-wifi.rc'
    changes[path] = replace((tree/path).read_text(), '    start a9ml_wifi_session\n',
        '    exec_start a9_owner_wifi\n    start a9ml_wifi_session\n').encode()
    path = 'etc/init/init.a9-bluetooth.rc'
    changes[path] = replace((tree/path).read_text(), '    start vendor.a9-bt-setup\n',
        '    # Preparation and setup run at boot, after post-fs-data.\n').encode()
    path = 'bin/a9ml-bluetooth.sh'
    text = (tree/path).read_text()
    text = replace(text, "[ -f /vendor/etc/bluetooth/local-bd-address ] || fail 'private identity absent'",
        "[ \"$(getprop vendor.a9.bt.inputs.ready)\" = 1 ] && [ -s /vendor/etc/bluetooth/local-bd-address ] || fail 'owner identity absent'")
    text = replace(text, 'deadline=$(($(seconds)+30))\n', 'deadline=$(($(seconds)+30))\nconfigured=0\n')
    text = replace(text, '''        */4a8c000.serial/*)
            if /vendor/bin/a9-bt-identity \\
                /vendor/etc/bluetooth/local-bd-address \\
                /sys/class/bluetooth/hci0/device/of_node/local-bd-address 2>/dev/null; then''',
        '''        */4a8c000.serial/*)
            # Linux queues configuration from its unconfigured state; only the
            # subsequent ready + exact live identity check opens the HAL gate.
            if [ "$configured" = 0 ]; then
                if /vendor/bin/a9-bt-identity --configure /vendor/etc/bluetooth/local-bd-address 2>/dev/null; then configured=1; fi
            fi
            if [ "$configured" = 1 ] && /vendor/bin/a9-bt-identity \\
                /vendor/etc/bluetooth/local-bd-address --runtime 2>/dev/null; then''')
    # Preserve the gate but make every early/setup exit attributable without
    # addresses. Native diagnostics contain only fixed stages / numeric codes.
    text = replace(text, 'set -eu\n', 'set +x\nset -eu\nBT_STEP=begin\n')
    text = replace(text, 'fail() { setprop vendor.a9.bt.ready 0; log -t a9-bt "$1"; exit 1; }',
        'fail() { setprop vendor.a9.bt.ready 0; log -t a9-bt "step=$BT_STEP reason=$1"; exit 1; }\n'
        'trap \'rc=$?; log -t a9-bt "step=$BT_STEP state=exited code=$rc" || :; exit "$rc"\' EXIT')
    text = replace(text, 'M=/vendor/lib/modules\n', 'BT_STEP=identity-input\nM=/vendor/lib/modules\n')
    text = replace(text, 'FWD=/data/local/tmp/a9fw Q=', 'BT_STEP=firmware-path\nFWD=/data/local/tmp/a9fw Q=')
    text = replace(text, 'fw_ok "$Q" ||', 'BT_STEP=vendor-firmware\nfw_ok "$Q" ||')
    text = replace(text, 'if [ "$BRIDGE" = 1 ]; then\n    /vendor/bin/a9ml-wifi-firmware.sh',
        'if [ "$BRIDGE" = 1 ]; then\n    BT_STEP=firmware-bridge\n    /vendor/bin/a9ml-wifi-firmware.sh')
    text = replace(text, 'while IFS= read -r ko; do', 'BT_STEP=modules\nwhile IFS= read -r ko; do')
    text = replace(text, 'configured=0\n', 'configured=0\nlast_diagnostic=\n')
    text = replace(text, '                if /vendor/bin/a9-bt-identity --configure /vendor/etc/bluetooth/local-bd-address 2>/dev/null; then configured=1; fi',
        '                BT_STEP=runtime-configure\n'
        '                if diagnostic=$(/vendor/bin/a9-bt-identity --configure /vendor/etc/bluetooth/local-bd-address 2>&1); then configured=1; fi\n'
        '                if [ "$diagnostic" != "$last_diagnostic" ]; then\n'
        '                    case "$diagnostic" in A9_BT_IDENTITY*) log -t a9-bt "$diagnostic";; esac\n'
        '                    last_diagnostic=$diagnostic\n'
        '                fi')
    text = replace(text, '            if [ "$configured" = 1 ] && /vendor/bin/a9-bt-identity',
        '            [ "$configured" = 0 ] || BT_STEP=runtime-verify\n'
        '            if [ "$configured" = 1 ] && /vendor/bin/a9-bt-identity')
    text = replace(text, '                setprop vendor.a9.bt.ready 1',
        '                BT_STEP=ready\n                setprop vendor.a9.bt.ready 1')
    text = replace(text, "fail 'controller setup/identity deadline; HAL remains stopped'",
        'diagnostic=$(/vendor/bin/a9-bt-identity --diagnose /vendor/etc/bluetooth/local-bd-address 2>&1) || :\n'
        'case "$diagnostic" in A9_BT_IDENTITY*) log -t a9-bt "$diagnostic";; esac\n'
        'fail \'controller setup/identity deadline; HAL remains stopped\'')
    changes[path] = text.encode()
    path = 'bin/a9ml-wifi-firmware.sh'
    # This successful bridge call is the actual producer completion (including
    # the later Wi-Fi prepare call), not the boot event or network connection.
    text = replace((tree/path).read_text(),
        "echo 'A9_WIFI_FIRMWARE_READY path=/mnt/a9-wifi/firmware'",
        "if [ -d /vendor/firmware/qca ] && [ -L /mnt/a9-wifi/firmware/qca ] && [ \"$(readlink /mnt/a9-wifi/firmware/qca)\" = /vendor/firmware/qca ]; then\n"
        '    setprop vendor.a9.bt.firmware.ready 1 || :\n'
        "fi\necho 'A9_WIFI_FIRMWARE_READY path=/mnt/a9-wifi/firmware'")
    changes[path] = text.encode()
    path = 'etc/init/init.a9-sensors.rc'
    changes[path] = replace((tree/path).read_text(), '    start vendor.a9-sensors\n',
        '    # Owner preparation and sensors run at early-boot, after post-fs-data.\n').encode()
    path = 'etc/init/android.hardware.sensors-service.a9.rc'
    # Class startup must not spend the HAL's 20-second readiness wait while
    # owner acquisition is still in progress. No interface option: servicemanager
    # must not bypass this producer gate via ctl.interface_start.
    text = replace((tree/path).read_text(), '    class hal\n', '    class hal\n    disabled\n')
    text += '''
# Ready means ADSP running, registry listener ready and SNS 400 advertised.
on property:vendor.a9.sensors.ready=1
    start vendor.sensors-a9

# Failed setup must release framework startup with the HAL's existing empty
# list behavior. state=* requires a nonempty setup state, so the initial
# init.svc=stopped value cannot start the HAL before setup has run.
on property:init.svc.vendor.a9-sensors=stopped && property:vendor.a9.sensors.state=*
    start vendor.sensors-a9

# R131 builds sensors in by default. Preserve the HAL's immediate empty list
# when the boolean kill switch is off or absent (default-off semantics).
on boot && property:persist.a9.sensors=0
    start vendor.sensors-a9

on boot && property:persist.a9.sensors=
    start vendor.sensors-a9
'''
    changes[path] = text.encode()
    path = 'bin/a9-sensors.sh'
    text = (tree/path).read_text()
    text = replace(text, 'CFG=$VND/etc/a9-sensors', 'CFG=/mnt/vendor/a9-identity/sensors')
    text = replace(text, '# 0. vendor payload integrity', '[ -f "$CFG/ready" ] || fail owner-inputs\n# 0. runtime payload integrity')
    text = replace(text, '''(cd / && sed "s#  /mnt/vendor/persist/#  ${MNT#/}/#" "$CFG/registry.sha256" | sha256sum -c >/dev/null 2>&1) || fail seed-hash''',
        '''(cd "$MNT" && sha256sum -c "$CFG/registry.sha256" >/dev/null 2>&1) || fail seed-hash''')
    changes[path] = text.encode()
    # Regenerate every changed path in the retained Wi-Fi session manifest.
    path = 'etc/a9-wifi/session/manifest.json'
    manifest = json.loads((tree/path).read_text())
    for name in manifest['files']:
        if name in changes:
            manifest['files'][name] = hashlib.sha256(changes[name]).hexdigest()
    for name in ('etc/init/init.a9ml-wifi.rc', 'bin/a9ml-wifi-firmware.sh', 'bin/a9-owner-inputs.sh', 'bin/a9-owner-mount',
                 'etc/a9-identity/identity-lib.sh', 'etc/init/init.a9-owner-inputs.rc'):
        manifest['files'][name] = hashlib.sha256(changes[name]).hexdigest()
    manifest['owner_inputs'] = 'runtime read-only owner snapshots; no image seeds'
    changes[path] = (json.dumps(manifest, indent=2)+'\n').encode()
    # Donor source/build receipts may contain private seed digests or file
    # inventory; replace with a source-only description, never retain them.
    if (tree/'etc/a9-wifi/build-manifest.json').exists():
        changes['etc/a9-wifi/build-manifest.json'] = b'{"owner_inputs":"runtime-only","source":"scripts/los24/runtime-identity"}\n'
    return changes, removals

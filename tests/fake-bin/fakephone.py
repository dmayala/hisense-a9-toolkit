#!/usr/bin/env python3
"""Fake adb / fastboot / lsusb for offline tests of the A9 scripts.

One script, dispatched on argv[0]. State lives in $FAKE_STATE (JSON):
  mode: android|bootloader|fastbootd|edl|absent, slot: a|b, boot_ok: {a: bool, b: bool}
Every call is appended to $FAKE_LOG, so tests can assert what was (not) done.
$FAKE_FILES: dir with framework-res.apk and plat_mac_permissions.xml served to the scripts.
"""
import base64, json, os, re, shutil, sys

st_path, log_path, files = os.environ['FAKE_STATE'], os.environ['FAKE_LOG'], os.environ.get('FAKE_FILES', '')
st = json.load(open(st_path))
tool = os.path.basename(sys.argv[0]); args = sys.argv[1:]
while args[:1] == ['-s']: args = args[2:]
open(log_path, 'a').write(tool + ' ' + ' '.join(args) + '\n')
save = lambda: json.dump(st, open(st_path, 'w'))
out = lambda s='': print(s)

def parse_persist(raw):
    def vi(b, i):
        n = sh = 0
        while True:
            c = b[i]; i += 1; n |= (c & 0x7f) << sh; sh += 7
            if not c & 0x80: return n, i
    recs, i = {}, 0
    while i < len(raw):
        k, i = vi(raw, i); n, i = vi(raw, i); body = raw[i:i + n]; i += n
        d, j = {}, 0
        while j < len(body):
            k, j = vi(body, j); m, j = vi(body, j); d[k >> 3] = body[j:j + m]; j += m
        recs[d.get(1, b'').decode()] = d.get(2, b'').decode()
    return recs

def settings_file(g, ns, abx):
    names = {'global': ('adb_enabled', 'device_provisioned'), 'secure': ('user_setup_complete',)}[ns]
    rows = [(n, str(g.get('settings', {})[n])) for n in names if n in g.get('settings', {})]
    if not abx:
        return ('<?xml version=\'1.0\' encoding=\'UTF-8\' standalone=\'yes\' ?>\n<settings version="-1">\n' + ''.join('  <setting id="%d" name="%s" value="%s" package="android" />\n' % (i, n, v) for i, (n, v) in enumerate(rows)) + '</settings>\n').encode()
    import struct
    interned = []
    def utf(x): b = x.encode(); return struct.pack('>H', len(b)) + b
    def intern(x):
        if x in interned: return struct.pack('>H', interned.index(x))
        interned.append(x); return b'\xff\xff' + utf(x)
    o = b'ABX\0' + bytes([0x10]) + bytes([0x02 | 0x30]) + intern('settings')
    o += bytes([15 | 0x60]) + intern('version') + struct.pack('>i', -1)
    for i, (n, v) in enumerate(rows):
        o += bytes([0x02 | 0x30]) + intern('setting')
        o += bytes([15 | 0x60]) + intern('id') + struct.pack('>i', i)
        o += bytes([15 | 0x20]) + intern('name') + utf(n)
        o += bytes([15 | 0x20]) + intern('value') + utf(v)
        o += bytes([15 | 0x30]) + intern('package') + intern('android')
        o += bytes([0x03 | 0x30]) + intern('setting')
    return o + bytes([0x03 | 0x30]) + intern('settings') + bytes([0x11])

def boot():
    st['mode'] = 'android' if st['boot_ok'].get(st['slot'], True) else 'bootloader'

if tool == 'lsusb':
    if st['mode'] == 'edl' and '05c6:9008' in ' '.join(args): out('Bus 001 Device 009: ID 05c6:9008 Qualcomm HS-USB QDLoader 9008'); sys.exit(0)
    sys.exit(1 if args else 0)

if tool == 'fastboot':
    fb = st['mode'] in ('bootloader', 'fastbootd')
    if args[:1] == ['devices']:
        if fb: out(os.environ.get('FAKE_SERIAL', 'FAKE0001') + '\tfastboot')
        sys.exit(0)
    if not fb: print('< waiting for any device >', file=sys.stderr); sys.exit(1)
    if args[:1] == ['getvar']:
        v = args[1]
        val = {'is-userspace': 'yes' if st['mode'] == 'fastbootd' else 'no', 'current-slot': st['slot'],
               'snapshot-update-status': 'none', 'unlocked': 'yes'}.get(v, '')
        if v.startswith('slot-unbootable:'): val = 'yes' if st.get('unbootable', {}).get(v[-1]) else 'no'
        print(f'{v}: {val}', file=sys.stderr); sys.exit(0)
    if args[:1] == ['set_active']: st['slot'] = args[1]; save(); sys.exit(0)
    if args[:1] == ['flash']:
        part = args[1]
        if part == 'system': part = 'system_' + st['slot']
        if part.startswith('boot') and st['mode'] != 'bootloader': print('FAILED (remote: boot from fastbootd)', file=sys.stderr); sys.exit(1)
        if part.startswith('system') and st['mode'] != 'fastbootd': print('FAILED (remote: logical partition needs fastbootd)', file=sys.stderr); sys.exit(1)
        if part.startswith('recovery') and st['mode'] == 'fastbootd':
            print(f'Writing {part} OKAY', file=sys.stderr); sys.exit(0)   # the real trap: OKAY, nothing written
        if part.startswith('recovery'):
            st['recovery_bad'] = 'bad' in os.path.basename(args[2])
        st.setdefault('written', []).append(part)
        sha = args[2] + '.sha256'
        st.setdefault('hash', {})[part] = open(sha).read().split()[0] if os.path.exists(sha) else 'unknown'
        st.setdefault('size', {})[part] = os.path.getsize(args[2]); save(); print(f'Writing {part} OKAY', file=sys.stderr); sys.exit(0)
    if args[:1] == ['reboot']:
        if args[1:] == ['fastboot']: st['mode'] = 'fastbootd'
        elif args[1:] == ['recovery']: st['mode'] = 'recovery_unauth' if st.get('recovery_bad') else 'recovery'
        elif args[1:] == ['bootloader']: st['mode'] = 'bootloader'
        else: boot()
        save(); sys.exit(0)
    sys.exit(0)

if tool == 'adb':
    android = st['mode'] in ('android', 'recovery')
    if args[:1] == ['get-state']:
        if st['mode'] == 'recovery': out('recovery'); sys.exit(0)
        if android: out('device'); sys.exit(0)
        print('error: no devices/emulators found', file=sys.stderr); sys.exit(1)
    if args[:1] == ['devices']:
        out('List of devices attached')
        if st['mode'] == 'recovery_unauth': out(os.environ.get('FAKE_SERIAL', 'FAKE0001') + '\tunauthorized usb:1-1')
        elif android: out(os.environ.get('FAKE_SERIAL', 'FAKE0001') + '\t' + ('recovery' if st['mode'] == 'recovery' else 'device') + ' usb:1-1 product:HLTE556N model:HLTE556N device:HLTE556N')
        for extra in os.environ.get('FAKE_EXTRA_A9', '').split():
            out(extra + '\tdevice usb:1-2 product:HLTE556N model:HLTE556N device:HLTE556N')
        sys.exit(0)
    if not android: sys.exit(1)
    if args[:1] == ['reboot']:
        st['mode'] = {'bootloader': 'bootloader', 'fastboot': 'fastbootd', 'edl': 'edl', 'recovery': 'android'}.get(args[1] if len(args) > 1 else '', 'android')
        if st['mode'] == 'android': boot()
        save(); sys.exit(0)
    if args[:1] == ['push']:
        import hashlib
        data = open(args[1], 'rb').read()
        st.setdefault('pushed', {})[args[2]] = hashlib.sha256(data).hexdigest()
        st.setdefault('pushed_head', {})[args[2]] = base64.b64encode(data[:2048]).decode()
        st.setdefault('pushed_text', {})[args[2]] = data.decode('latin1'); save(); sys.exit(0)
    if args[:1] == ['pull']:
        src, dst = args[1], args[2]
        name = os.path.basename(src)
        p = os.path.join(files, name)
        if os.path.exists(p): shutil.copy(p, dst if not os.path.isdir(dst) else os.path.join(dst, name)); sys.exit(0)
        sys.exit(1)
    if args[:1] == ['shell']:
        c = ' '.join(args[1:])
        g = st.get('gate')
        if g is not None:
            def gp(): # persistent_properties protobuf
                def v(n):
                    o = b''
                    while True:
                        b = n & 0x7f; n >>= 7
                        o += bytes([b | (0x80 if n else 0)])
                        if not n: return o
                def ld(f, b): return v(f << 3 | 2) + v(len(b)) + b
                out = b''
                for k, val in g.get('persist', {}).items(): out += ld(1, ld(1, k.encode()) + ld(2, val.encode()))
                return base64.b64encode(out).decode()
            if c == 'id -u': out(str(g.get('uid', 0))); sys.exit(0)
            if c.startswith('[ -f /data/property/persistent_properties'): out('' if g.get('fresh') else 'yes'); sys.exit(0)
            if c.startswith('base64 /data/property/persistent_properties'): out(gp()); sys.exit(0)
            m = re.fullmatch(r'settings get (global|secure) (\w+)', c.strip())
            if m: out(str(g.get('settings', {}).get(m.group(2), 'null'))); sys.exit(0)
            m = re.fullmatch(r'settings put (global|secure) (\w+) (\S+)', c.strip())
            if m: g.setdefault('settings', {})[m.group(2)] = m.group(3); save(); sys.exit(0)
            if c.strip() == 'cat /data/misc/adb/adb_keys': sys.stdout.write(g.get('keys', '')); sys.exit(0)
            if c.startswith("stat -c '%u %g %a %C' /data/property"): out(g.get('pmeta', '0 0 600 u:object_r:property_data_file:s0')); sys.exit(0)
            if c.startswith("stat -c '%u %g %a %C'"): out(g.get('key_meta', '')); sys.exit(0)
            if c.startswith('[ -e /metadata/tradeinmode/wipe'): out('armed' if g.get('wipe_marker') else ''); sys.exit(0)
            m = re.fullmatch(r'base64 /data/system/users/0/settings_(global|secure)\.xml', c.strip())
            if m: out(base64.b64encode(settings_file(g, m.group(1), g.get('abx'))).decode()); sys.exit(0)
            if c.startswith('cat /tmp/a9-persist.new > /data/property/persistent_properties'):
                recs = parse_persist(st.get('pushed_text', {})['/tmp/a9-persist.new'].encode('latin1'))
                g['persist'] = recs; g['persist_writes'] = g.get('persist_writes', 0) + 1; save(); sys.exit(0)
            if c.startswith('d=$(grep'): # data_id: f2fs superblock bytes 1024.. (magic, then uuid at +108)
                import hashlib
                out('1020f5f2' + '00' * 104 + hashlib.md5(g.get('data_id', '100-200').encode()).hexdigest()); sys.exit(0)
            if c.startswith('tradeinmode getstatus'): out(g.get('tradein', 'Command not available')); sys.exit(0)
            if c.strip() == 'cat /proc/sys/kernel/random/boot_id': out(g.get('boot_id', 'boot-1')); sys.exit(0)
            if c.strip() == 'getprop persist.sys.usb.config': out(g.get('live_usb', '')); sys.exit(0)
            if c.strip() == 'getprop ro.boot.a9_deadline': out(g.get('deadline', '')); sys.exit(0)
            m = re.fullmatch(r'setprop (persist\.\S+) (\S+)', c.strip())
            if m: g.setdefault('persist', {})[m.group(1)] = m.group(2); save(); sys.exit(0)
            if '>> /data/misc/adb/adb_keys' in c:
                g['keys'] = g.get('keys', '') + st.get('pushed_text', {}).get('/data/local/tmp/a9-hostkey.pub', ''); save(); sys.exit(0)
            if c.startswith('chown 1000:2000'): g['key_meta'] = '1000 2000 640 u:object_r:adb_keys_file:s0'; save(); sys.exit(0)
            if c.startswith('dumpsys power'): out(g.get('wake', 'mWakefulness=Asleep')); sys.exit(0)
            if c.startswith('dumpsys audio'): out('1' if g.get('muted', True) else '0'); sys.exit(0)
            if c.strip() == 'sync': sys.exit(0)
            m = re.search(r'dd if=/dev/block/bootdevice/by-name/(boot_\w) bs=2048 count=1.*base64', c)
            if m:
                part = m.group(1); out(st.get('pushed_head_by_part', {}).get(part) or base64.b64encode(b'ANDROID!' + bytes(2040)).decode()); sys.exit(0)
            m = re.search(r'dd if=(/tmp/\S+) of=/dev/block/bootdevice/by-name/(\w+)', c)
            if m:
                src, part = m.groups()
                st.setdefault('hash', {})[part] = st['pushed'][src]; st.setdefault('written', []).append(part)
                st.setdefault('pushed_head_by_part', {})[part] = st['pushed_head'][src]; save(); sys.exit(0)
            m = re.fullmatch(r'bootctl is-slot-bootable (\d) >/dev/null 2>&1; echo rc=\$\?', c.strip())   # real TWRP: no output, exit 0 / 70
            if m: out('rc=70' if st.get('unbootable', {}).get('ab'[int(m.group(1))]) else 'rc=0'); sys.exit(0)
            if c.startswith('bootctl get-active-boot-slot'):
                if g.get('hal12'): out('ab'.index(st['slot']))
                sys.exit(0)
            m = re.fullmatch(r'bootctl set-slot-as-unbootable (\d)', c.strip())
            if m: st.setdefault('unbootable', {})['ab'[int(m.group(1))]] = True; save(); sys.exit(0)
            m = re.fullmatch(r'bootctl set-active-boot-slot (\d)', c.strip())
            if m: st['slot'] = 'ab'[int(m.group(1))]; st.get('unbootable', {}).pop(st['slot'], None); save(); sys.exit(0)
            if c.strip() == 'twrp format data': st['formatted'] = True; g['data_id'] = '999-999'; save(); sys.exit(0)
        if 'su -c id' in c or c.endswith("'id'"): out('uid=0(root) gid=0(root)'); sys.exit(0)
        if 'plat_mac_permissions' in c: sys.stdout.write(open(os.path.join(files, 'plat_mac_permissions.xml')).read()); sys.exit(0)
        if 'service call SurfaceFlinger 1010' in c: out("Result: Parcel(\n  0x00000000: 00000000 00000000 00000000 00000000 \n  0x00000010: 00000001 ')"); sys.exit(0)
        m = re.search(r'head -c (\d+) /dev/block/(?:bootdevice/)?(?:mapper|by-name)/(\w+) \| sha256sum', c)
        if m: out(st.get('hash', {}).get(m.group(2), '0' * 64) + '  -'); sys.exit(0)
        m = re.search(r'blockdev --getsize64 /dev/block/(?:bootdevice/)?(?:mapper|by-name)/(\w+)\W*$', c)
        if m and 'super' not in c: out(str(st.get('size', {}).get(m.group(1), 3569733632))); sys.exit(0)
        if 'blockdev' in c and 'super' in c:
            out('super 10737418240')
            for p, s in (('product', 190722048), ('system', 3569733632), ('system_ext', 413605888), ('vendor', 1154674688)):
                for sl in 'ab': out(f'{p}_{sl} {s}')
            sys.exit(0)
        if 'ro.build.version.sdk_full' in c and 'for p in' in c:
            out('ro.build.version.sdk_full=36.1'); out('ro.build.version.sdk=36'); out('ro.build.version.security_patch=2026-05-01'); out('ro.build.fingerprint=fake'); sys.exit(0)
        props = {'ro.boot.slot_suffix': '_' + (st.get('gate', {}).get('booted') or st['slot']), 'sys.boot_completed': '1' if st['mode'] == 'android' else '', 'ro.lineage.version': 'fake', 'ro.twrp.version': '3.7.1_12-0',
                 'vendor.gralloc.disable_ubwc': '1'}
        m = re.fullmatch(r'getprop (\S+)', c.strip())
        if m: out(props.get(m.group(1), '')); sys.exit(0)
        if 'enabled_accessibility_services' in c: out('com.lmqr.ha9_comp_service/.A9AccessibilityService'); sys.exit(0)
        if 'echo "slot=' in c:  # a9-health android block
            out(f"slot=_{st['slot']}"); out('boot_completed=1'); out('lineage=fake'); out('display_id=fake'); out('fingerprint=fake')
            out('provisioned=1'); out('setup_complete=1'); out('wizard=disabled'); out('wakefulness=Awake'); out('focus=fake'); sys.exit(0)
        sys.exit(0)
    sys.exit(0)

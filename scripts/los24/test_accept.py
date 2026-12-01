#!/usr/bin/env python3
"""Focused fake-adb rehearsal; no device tools are executed by these tests."""
import json
import hashlib
import importlib.util
import os
from pathlib import Path
import re
import shlex
import signal
import struct
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
R17_LABELS = ['Standby background', 'Show roots', 'Downloads', 'Search', 'fixture', 'Frontlight', 'Increase Brightness', 'Brightness', 'Preview power-off image', 'Display controls, page 1 of 2']
LABELS = ['Balanced', 'Clear', 'Smooth', 'Speed', 'Dark text', 'Clear screen', 'Preview power-off image', 'Display controls, page 1 of 2', 'Keys, page 2 of 2', 'Recommended', 'Fast', 'Custom', 'Clear every', 'Remember', 'Dynamic refresh', '4', '8', 'Off', '16']


def mp4_fixture(audio=False):
    def box(kind, payload):
        return struct.pack('>I4s', len(payload) + 8, kind) + payload
    ftyp = box(b'ftyp', b'isom' + b'\0' * 4 + b'isommp42')
    mdat = box(b'mdat', b'\0\0\0\1\x65abcd')
    hdlr = box(b'hdlr', b'\0' * 8 + (b'soun' if audio else b'vide') + b'\0' * 12)
    avc = box(b'avc1', b'\0' * 78 + box(b'avcC', b'\1\x64\0\x1f\xff\xe1\0'))
    stsd = box(b'stsd', b'\0' * 4 + struct.pack('>I', 1) + avc)
    stsz = box(b'stsz', b'\0' * 4 + struct.pack('>II', len(mdat) - 8, 1))
    stco = box(b'stco', b'\0' * 4 + struct.pack('>II', 1, len(ftyp) + 8))
    stbl = box(b'stbl', stsd + stsz + stco)
    trak = box(b'trak', box(b'mdia', hdlr + box(b'minf', stbl)))
    return ftyp + mdat + box(b'moov', trak)


def normalized_fixture():
    spec = importlib.util.spec_from_file_location('accept_helper', HERE/'accept_phone.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    with tempfile.TemporaryDirectory() as temp:
        p = Path(temp)/'fixture.png'
        helper.fixture(p)
        raw = p.read_bytes()
    # Model Bitmap.compress: remove fixture metadata, retain valid pixel data.
    offset, chunks = 8, [raw[:8]]
    while offset < len(raw):
        size = struct.unpack_from('>I', raw, offset)[0] + 12
        if raw[offset + 4:offset + 8] != b'tEXt':
            chunks.append(raw[offset:offset + size])
        offset += size
    return b''.join(chunks)


def fake_profile(s):
    fields = [s['settings'].get('system/a9_eink_default_mode', '2'),
              s['settings'].get('system/a9_eink_preset', 'recommended'),
              s['settings'].get('system/a9_eink_clear_every', '0'),
              s['settings'].get('system/a9_eink_dark_text', '0'),
              s['settings'].get('system/a9_eink_dynamic_refresh', '0')]
    for entry in s['settings'].get('system/a9_eink_app_modes', '').split(';'):
        pkg, _, value = entry.partition('=')
        if pkg == s.get('focused', 'org.example.launcher') and len(value.split(',')) == 5:
            fields = value.split(',')
    return fields


def fake_save_profile(s, fields):
    pkg = s.get('focused', 'org.example.launcher')
    entries = [e for e in s['settings'].get('system/a9_eink_app_modes', '').split(';') if not e.startswith(pkg + '=')]
    entries.append(pkg + '=' + ','.join(fields))
    s['settings']['system/a9_eink_app_modes'] = ';'.join(entries)
    if s['scenario'] == 'profile_leak' and pkg == 'com.android.settings':
        s['settings']['system/a9_eink_app_modes'] += ';com.android.deskclock=' + ','.join(fields)


def fake():
    state_file = Path(os.environ['FAKE_STATE'])
    s = json.loads(state_file.read_text())
    argv = sys.argv[1:]
    assert argv[:2] == ['-s', 'test-device'], argv
    argv = argv[2:]
    s['commands'].append(argv)
    cmd = argv[1] if argv[0] == 'shell' else ''
    words = shlex.split(cmd)
    result = ''
    rc = 0
    # A fake adb which would drain a caller's heredoc/loop without r()'s /dev/null.
    if argv[0] == 'shell' and not cmd.startswith('content write '):
        assert sys.stdin.buffer.read() == b'', 'adb shell consumed caller stdin'
    r17 = bool(s.get('r17'))
    if r17 and argv[0] == 'push':
        assert argv[2].startswith('/sdcard/Download/a9-accept-')
        s['image_name'] = Path(argv[2]).name
        s['folder_name'] = Path(argv[2]).parent.name
        s['fixture'] = True
        assert b'A9Accept' in Path(argv[1]).read_bytes()
    elif r17 and argv[0] == 'pull':
        assert argv[1] == '/data/user_de/0/org.a9.parts/files/standby.png'
        assert s.get('imported') and s['files']['standby.png'] == 'fixture'
        raw = normalized_fixture()
        Path(argv[2]).write_bytes(raw[:-1] if s['scenario'] == 'bad_png' else raw)
    elif r17 and cmd.startswith('test -d /data/user_de/0/org.a9.parts/files '):
        rc = int(s['scenario'] == 'image_unreadable')
    elif r17 and cmd.startswith('for name in standby.png poweroff.png;'):
        result = '\n'.join(hashlib.sha256(value.encode()).hexdigest() + '  /data/user_de/0/org.a9.parts/files/' + name if (value := s['files'].get(name)) else name + ' absent' for name in ('standby.png', 'poweroff.png'))
    elif r17 and (words[:1] == ['mkdir'] or cmd.startswith('umask 077; mkdir ')):
        if words[-1].startswith('/data/user_de/'):
            s['backup'] = {}
        else:
            assert words[1].startswith('/sdcard/Download/a9-accept-')
            s['fixture_dir'] = True
    elif r17 and cmd.startswith('if test -f /data/user_de/'):
        name = 'standby.png' if '/standby.png' in cmd else 'poweroff.png'
        if 'mv -f ' in cmd:
            old = s['backup'].pop(name, None)
            if old is not None:
                s['files'][name] = old
            else:
                s['files'].pop(name, None)
        else:
            s['backup'][name] = s['files'].pop(name, None)
    elif r17 and cmd.startswith('rmdir /data/user_de/'):
        assert s['backup'] == {}
        s.pop('backup')
    elif r17 and cmd.startswith('rm -f /sdcard/Download/a9-accept-'):
        s['fixture'] = s['fixture_dir'] = False
    elif r17 and words[:2] == ['content', 'call']:
        assert s.get('fixture') and not s.get('picker'), 'scan must precede opening picker'
        assert words == ['content', 'call', '--user', '0', '--uri', 'content://media',
                         '--method', 'scan_file', '--arg', '/storage/emulated/0/Download/' + s['folder_name'] + '/' + s['image_name']]
        s['scanned'] = s['scenario'] != 'scan_unavailable'
        result = 'Result: Bundle[{android.intent.extra.STREAM=' + ('content://media/external_primary/images/media/43' if s['scanned'] else 'null') + '}]'
    elif r17 and words[:2] == ['content', 'delete']:
        assert words == ['content', 'delete', '--user', '0', '--uri', 'content://media/external/file',
                         '--where', "_data='/storage/emulated/0/Download/" + s['folder_name'] + '/' + s['image_name'] + "'"]
        s['scanned'] = False
    elif r17 and cmd.startswith('input text '):
        assert words[2] == s['image_name'] and s['picker'] == 'Search'
        s['picker'] = 'results'
    elif r17 and cmd == 'date +%s; cat /sys/class/rtc/rtc0/since_epoch; date +%s':
        # Every preceding section must finish restoring before RTC starts.
        assert s['settings'] == s['initial_settings']
        assert not s.get('down') and not s.get('backup')
        s['rtc_reads'] = s.get('rtc_reads', 0) + 1
        elapsed = s.get('elapsed', 0)
        delta = 0 if s['scenario'] == 'rtc_stopped' else elapsed + (2 if elapsed else 0)
        result = 'bad' if s['scenario'] == 'rtc_denied' else f'{1800000000 + elapsed}\n{1000000 + delta}\n{1800000000 + elapsed}'
    elif argv[0] == 'pull':
        assert argv[1] == '/data/local/tmp/a9-enc.mp4' and s.get('recorded'), argv
        data = mp4_fixture(audio=s['scenario'] == 'audio_track')
        Path(argv[2]).write_bytes(data[:-3] if s['scenario'] == 'bad_mp4' else data)
    elif cmd == 'test ! -e /data/local/tmp/a9-enc.mp4':
        rc = int(s['scenario'] == 'existing')
    elif cmd.startswith('log -t A9Accept '):
        s['logs'].append('I/A9Accept( 123): ' + words[-1])
    elif words[:1] == ['screenrecord']:
        assert words == ['screenrecord', '--time-limit', '5', '--bit-rate', '2000000', '/data/local/tmp/a9-enc.mp4']
        assert s['volumes'] == {'1': 0, '3': 0, '5': 0} and s['ringer'] == 'SILENT'
        s['recorded'] = True
        name = 'c2.android.avc.encoder' if s['scenario'] == 'software' else 'c2.v4l2.avc.encoder'
        s['logs'].append(f'I/CCodec( 123): Created component [{name}] for [{name}]')
    elif cmd.startswith('logcat -d '):
        result = '\n'.join(s['logs']) + '\nDO_NOT_LEAK_NETWORK'
    elif cmd == 'command -v stagefright':
        if s['scenario'] in ('player', 'no_player'):
            rc = 1
        else:
            result = '/system_ext/bin/stagefright'
    elif words[:1] == ['stagefright']:
        assert words == ['stagefright', '-N', 'c2.v4l2.avc.decoder', '-m', '60', '/data/local/tmp/a9-enc.mp4']
        assert s.get('recorded')
        s['logs'].append('I/CCodec( 234): Created component [c2.v4l2.avc.decoder] for [c2.v4l2.avc.decoder]')
        result = 'decoded a total of 0 frame(s).' if s['scenario'] == 'no_frames' else 'decoded a total of 30 frame(s).'
    elif words[:2] == ['content', 'insert']:
        assert 'video/mp4' in cmd and '_display_name:s:a9-accept-a9accept-' in cmd
        assert s.get('recorded')
        s['published'] = True
    elif words[:2] == ['content', 'query']:
        assert words[words.index('--projection')+1] == '_id'
        assert words[-1].startswith("_display_name='a9-accept-a9accept-")
        result = 'Row: 0 _id=42'
    elif words[:2] == ['content', 'write']:
        assert words[-1] == 'content://media/external/video/media/42'
        assert sys.stdin.buffer.read() == mp4_fixture()
        s['written'] = True
    elif words[:3] == ['cmd', 'package', 'resolve-activity']:
        assert s.get('written')
        result = 'No activity found' if s['scenario'] == 'no_player' else 'org.example.player/.VideoActivity'
    elif words[:2] == ['content', 'delete']:
        assert words[-1].startswith("_display_name='a9-accept-a9accept-")
        s['published'] = False
    elif words[:2] == ['am', 'force-stop']:
        assert words[-1] == 'org.example.player'
        s['player'] = False
    elif cmd == 'rm -f /data/local/tmp/a9-enc.mp4':
        assert s['scenario'] != 'existing'
        s['recorded'] = False
    elif cmd == 'cmd gpu vkjson':
        result = json.dumps({'devices': [] if s['scenario'] == 'no_devices' else [{
            'properties': {'deviceName': 'Adreno (TM) 610', 'driverVersion': 12345.0},
            'driverProperties': {'driverName': 'turnip', 'driverInfo': 'Mesa test'}}]})
    elif cmd == 'service list':
        result = 'android.hardware.gnss.IGnss/default\nandroid.hardware.drm.IDrmFactory/clearkey\nDO_NOT_LEAK_NETWORK'
        if s['scenario'] == 'absent_inventory':
            result = 'android.hardware.drm.IDrmFactory/widevine'
    elif cmd == 'lshal --interface':
        result = 'android.hardware.gnss@2.1::IGnss/default' if s['scenario'] != 'absent_inventory' else ''
    elif cmd == 'dumpsys location':
        result = 'Location Manager State:\n  Location Setting: true\n  gps provider:\n    enabled=false\n    last location=DO_NOT_LEAK_NETWORK 12:34:56:78:9a:bd'
    elif cmd == 'dumpsys media.drm':
        result = 'Drm service: plugin: ClearKey' if s['scenario'] != 'absent_inventory' else 'No DRM plugins'
    elif argv[:2] == ['exec-out', 'screencap']:
        result = 'fake PNG'
    elif words[:1] == ['settings']:
        action, ns, key = words[3:6]
        ident = f'{ns}/{key}'
        if action == 'get':
            result = s['settings'].get(ident, 'null')
        elif action == 'put':
            s['settings'][ident] = words[6]
            if key == 'a9_eink_standby':
                s['settings']['secure/doze_enabled'] = s['settings']['secure/doze_always_on'] = '1' if words[6] == 'overlay' else '0'
        elif action == 'delete':
            s['settings'].pop(ident, None)
        else:
            raise AssertionError(words)
    elif words[:3] == ['cmd', 'audio', 'set-ringer-mode']:
        assert words[3:] == ['SILENT']
        s['ringer'] = 'SILENT'
    elif words[:3] == ['cmd', 'audio', 'set-volume']:
        assert words[3] in ('1', '3', '5') and words[4] == '0'
        s['volumes'][words[3]] = 0
    elif words[:3] == ['cmd', 'audio', 'get-stream-volume']:
        result = f'AudioManager.getStreamVolume({words[3]}) -> {s["volumes"][words[3]]}'
    elif cmd == 'dumpsys audio':
        result = f'- mode (internal) = {s["ringer"]}\n- mode (external) = {s["ringer"]}'
    elif cmd == 'id -u':
        result = '0'
    elif cmd == 'am get-current-user':
        result = '0'
    elif cmd == 'dumpsys power':
        result = f'mWakefulness={s["power"]}'
    elif cmd in ('dumpsys window windows', 'dumpsys window'):
        if s['preview'] and s['scenario'] != 'no_preview':
            result = 'Window #1 Window{abcd u0 A9 standby}'
        elif s['power'] == 'Dozing' and s['settings'].get('system/a9_eink_standby') == 'overlay':
            result = 'Window #1 Window{abcd u0 A9 standby}'
        else:
            result = 'Window #0 Window{home}\n' + ('mCurrentFocus=Window{abcd u0 org.a9.parts/.SheetActivity}' if s['sheet'] else ('mCurrentFocus=Window{abcd u0 org.a9.parts/.EInkSettingsActivity}' if s.get('parts') and not s.get('picker') else 'mCurrentFocus=Window{abcd u0 ' + s.get('focused', 'org.example.launcher') + '/.Home}'))
    elif words[:2] == ['am', 'start']:
        if 'android.intent.action.VIEW' in cmd:
            assert s.get('written') and s.get('published')
            assert 'content://media/external/video/media/42' in cmd and '-t video/mp4' in cmd
            s['player'] = True
            s['logs'].append('I/CCodec( 345): Created component [c2.v4l2.avc.decoder] for [c2.v4l2.avc.decoder]')
            result = 'Status: ok'
        else:
            if 'android.settings.SETTINGS' in cmd:
                s['focused'] = 'com.android.settings'
            elif 'com.android.deskclock/.DeskClock' in cmd:
                s['focused'] = 'com.android.deskclock'
            s['sheet'] = 'SheetActivity' in cmd
            if s['sheet']:
                s['page'] = 'display'
                s['sheet_scroll'] = 0
            s['parts'] = 'EInkSettingsActivity' in cmd
            s['picker'] = None
    elif cmd.startswith('sendevent '):
        for part in cmd.split(' && '):
            pw = shlex.split(part)
            if pw[0] == 'sleep':
                if s['down'] and float(pw[1]) >= .5:
                    s['held'] = True
                continue
            if pw[1:4] == ['/dev/input/event3', '0', '0']:
                continue
            assert pw[1:4] == ['/dev/input/event3', '1', '766'], pw
            s['down'] = pw[4] == '1'
            if not s['down']:
                s['sheet'] = not s.get('held', False)
                s['held'] = False
            if s['down'] and s['scenario'] == 'term':
                s['signal_ready'] = True
    elif cmd.startswith('uiautomator dump /data/local/tmp/a9-accept-ui.xml'):
        if r17:
            picker = s.get('picker')
            labels = {'opened': ['Show roots'], 'Show roots': ['Downloads'],
                      'Downloads': ['Show roots', 'Search'] + ([] if s['scenario'] in ('picker_missing', 'picker_search_only') else [s.get('folder_name', 'none')]),
                      'folder': [] if s['scenario'] == 'folder_file_missing' else [s.get('image_name', 'none')],
                      'Search': [], 'results': [s.get('image_name', 'none')] if s['scenario'] != 'picker_missing' and s.get('scanned') else []}.get(picker,
                      (['Display controls, page 1 of 2', 'Increase Brightness'] if s['sheet']
                       else ['Brightness'] if s.get('shade') else ['Standby background', 'Preview power-off image']))
            if s['scenario'] == 'no_page':
                labels = [label for label in labels if label != 'Display controls, page 1 of 2']
            if s['scenario'] == 'no_increase':
                labels = [label for label in labels if label != 'Increase Brightness']
            package = 'com.android.documentsui' if picker else 'org.a9.parts'
            nodes = []
            s['tap_labels'] = {}
            for label in labels:
                index = 10 if label == s.get('folder_name') else R17_LABELS.index(label if label != s.get('image_name') else 'fixture')
                y = 100 + index * 70
                s['tap_labels'][str(y + 20)] = label
                attrs = ''
                text = label
                if label in ('Frontlight', 'Display controls, page 1 of 2', 'Increase Brightness'):
                    text = '+' if label == 'Increase Brightness' else '●' if (label == 'Frontlight') == (s.get('page') == 'light') else '○'
                    attrs = f'class="android.widget.Button" content-desc="{label}"'
                if label == 'Brightness':
                    text = ''
                    package = 'com.android.systemui'
                    attrs = f'class="android.widget.Switch" content-desc="Brightness" checkable="true" checked="{str(s["settings"].get("secure/eink_frontlight_enabled") == "1").lower()}"'
                    if s['scenario'] == 'no_switch':
                        attrs = 'class="android.widget.SeekBar" content-desc="Brightness"'
                nodes.append(f'<node package="{package}" text="{text}" {attrs} clickable="true" enabled="true" bounds="[0,{y}][200,{y+40}]"/>')
            if s.get('page') == 'light':
                nodes.insert(0, '<node package="org.a9.parts" class="android.widget.TextView" text="Frontlight" clickable="false" enabled="true" bounds="[0,80][200,100]"/>')
            # A matching SeekBar appears before/after the switch on the real page.
            nodes.insert(0, '<node package="org.a9.parts" class="android.widget.SeekBar" content-desc="Brightness" clickable="true" enabled="true" bounds="[0,1500][200,1550]"/>')
            result = '<hierarchy>' + ''.join(nodes) + '</hierarchy>'
            if s['scenario'] == 'bad_ui' and s['sheet']:
                result = '<hierarchy><node'
        else:
            labels = [label for label in LABELS if not (s['scenario'] == 'disconnected' and label == 'Preview power-off image')]
            if s['sheet'] and s['scenario'] in ('sheet_fold', 'sheet_missing') and not s.get('focused'):
                labels = [label for label in labels if label in ('Display controls, page 1 of 2', 'Keys, page 2 of 2', 'Clear screen')
                          or s.get('sheet_scroll', 0) >= 2 and not (label == 'Dark text' and s['scenario'] == 'sheet_missing')]
            nodes = []
            fields = fake_profile(s)
            app = {'com.android.settings': 'Settings', 'com.android.deskclock': 'Clock'}.get(s.get('focused'), 'Home')
            header = 'E Ink · ' + ('Wrong app' if s['scenario'] == 'bad_header' else app)
            nodes.append(f'<node package="org.a9.parts" text="{header}"/>')
            nodes.append('<node package="org.a9.parts" text="Refresh"/>')
            cadence_rows = []
            for label in labels:
                if label in ('4', '8', 'Off', '16') and not s.get('cadence_dialog'):
                    continue
                i = LABELS.index(label)
                text = label
                attrs = ('class="android.widget.Button" content-desc="' + label + '"') if label in ('Display controls, page 1 of 2', 'Keys, page 2 of 2') else ''
                if label in ('Recommended', 'Fast', 'Custom') + tuple(LABELS[:4]):
                    selected = label.lower() == fields[1] if label in ('Recommended', 'Fast', 'Custom') else label == ('Clear', 'Balanced', 'Smooth', 'Speed')[int(fields[0])]
                    attrs = f'class="android.widget.RadioButton" checkable="true" checked="{str(selected).lower()}"'
                if label == 'Dark text':
                    text = 'Dark text on' if fields[3] == '1' else 'Dark text off'
                    attrs = f'class="android.widget.ToggleButton" checkable="true" checked="{str(fields[3] == "1").lower()}"'
                if label == 'Clear every':
                    text = 'Clear every   ' + ('Off' if fields[2] == '0' else fields[2])
                    attrs = 'class="android.widget.Button"'
                if label == 'Remember':
                    text = f'Remember for {app} only'
                    remembered = s.get('remember_apps', {}).get(s.get('focused'), True)
                    attrs = f'class="android.widget.CheckBox" checkable="true" checked="{str(remembered).lower()}"'
                if label == 'Dynamic refresh':
                    if s.get('sheet') and s.get('page') == 'keys':
                        continue
                    text = ''
                    attrs = f'class="android.widget.Switch" content-desc="Dynamic refresh" checkable="true" checked="{str(fields[4] == "1").lower()}"'
                if label in ('4', '8', 'Off', '16'):
                    # Measured image27 AlertDialog: ListView dispatches item
                    # clicks despite clickable=false on the row and list.
                    cadence_rows.append(f'<node package="org.a9.parts" text="{text}" class="android.widget.CheckedTextView" checkable="true" clickable="false" enabled="true" bounds="[0,{10+i*50}][200,{50+i*50}]"/>')
                else:
                    nodes.append(f'<node package="org.a9.parts" text="{text}" {attrs} clickable="true" enabled="true" bounds="[0,{10+i*50}][200,{50+i*50}]"/>')
            if s.get('cadence_dialog'):
                nodes = ['<node package="org.a9.parts" text="Clear every"/>',
                         '<node package="org.a9.parts" class="android.widget.ListView" clickable="false" enabled="true">'
                         + ''.join(cadence_rows) + '</node>']
            result = ('<hierarchy><node package="org.a9.parts" class="android.widget.ScrollView" enabled="true" bounds="[24,500][800,1480]">'
                      + ''.join(nodes) + '</node></hierarchy>UI hierarchy dumped')
    elif words[:2] == ['input', 'tap']:
        label = s['tap_labels'][words[3]] if r17 else LABELS[(int(words[3])-30)//50]
        if r17 and label == 'Standby background':
            s['picker'] = 'opened'
        elif r17 and label in ('Show roots', 'Downloads', 'Search'):
            s['picker'] = label
        elif r17 and label == s.get('folder_name'):
            assert s.get('picker') == 'Downloads'
            s['picker'] = 'folder'
        elif r17 and label == s.get('image_name'):
            assert s.get('fixture') and s.get('picker') in ('folder', 'results')
            s['picker'] = None
            if s['scenario'] != 'import_failed':
                s['files']['standby.png'] = 'fixture'
                s['settings']['system/a9_eink_image_revision'] = str(int(s['settings'].get('system/a9_eink_image_revision', '0')) + 1)
                s['imported'] = True
            if s['scenario'] == 'image_term':
                s['signal_ready'] = True
        elif r17 and label == 'Brightness':
            if s['scenario'] != 'enable_failed':
                s['settings']['secure/eink_frontlight_enabled'] = '1'
        elif r17 and label == 'Increase Brightness':
            assert s.get('page') == 'display'
            s['brightness_edits'] = s.get('brightness_edits', 0) + 1
            s['level'] += .05
            s['settings']['system/screen_brightness_float'] = str(s['level'])
        elif r17 and label in ('Frontlight', 'Display controls, page 1 of 2'):
            s['page'] = 'display'
            s['light_page_taps'] = s.get('light_page_taps', 0) + 1
        elif label in ('Display controls, page 1 of 2', 'Keys, page 2 of 2'):
            s['page'] = 'display' if label == 'Display controls, page 1 of 2' else 'keys'
            s['sheet_scroll'] = 0
        elif label in LABELS[:4]:
            s['mode'] = {'Balanced': '513', 'Clear': '515', 'Smooth': '518', 'Speed': '521'}[label]
            fields = fake_profile(s)
            fields[0] = str({'Balanced': 1, 'Clear': 0, 'Smooth': 2, 'Speed': 3}[label])
            fields[1] = 'custom'
            fake_save_profile(s, fields)
        elif label == 'Dark text':
            fields = fake_profile(s)
            if s['scenario'] != 'dark_no_toggle':
                fields[3] = '0' if fields[3] == '1' else '1'
            fields[1] = 'custom'
            fake_save_profile(s, fields)
        elif label == 'Remember':
            remembered = s.setdefault('remember_apps', {})
            pkg = s.get('focused')
            remembered[pkg] = not remembered.get(pkg, True)
            s['settings']['system/a9_eink_sheet_global_apps'] = ''
            fake_save_profile(s, fake_profile(s))
        elif label == 'Clear every':
            s['cadence_dialog'] = True
        elif label in ('4', '8', 'Off', '16'):
            assert s.get('cadence_dialog')
            fields = fake_profile(s)
            fields[2] = '0' if label == 'Off' else label
            fields[1] = 'custom'
            fake_save_profile(s, fields)
            s['cadence_dialog'] = False
        elif label == 'Preview power-off image':
            s['preview'] = True
        if s['sheet'] and label not in ('Display controls, page 1 of 2', 'Keys, page 2 of 2'):
            s['sheet_scroll'] = 0  # Real control handlers rebuild the sheet.
    elif cmd == 'cmd statusbar expand-settings':
        s['shade'] = True
    elif cmd == 'cmd statusbar collapse':
        s['shade'] = False
    elif words[:2] == ['input', 'keyevent']:
        key = words[2]
        assert key in ('KEYCODE_HOME', 'KEYCODE_BACK', 'KEYCODE_SLEEP', 'KEYCODE_WAKEUP')
        if key in ('KEYCODE_HOME', 'KEYCODE_BACK'):
            s['sheet'] = False
        if key in ('KEYCODE_SLEEP', 'KEYCODE_WAKEUP'):
            s['power'] = 'Dozing' if key == 'KEYCODE_SLEEP' else 'Awake'
    elif words[:2] == ['input', 'swipe']:
        if s['sheet'] and s['scenario'] in ('sheet_fold', 'sheet_missing'):
            assert words[2:] == ['412', '1284', '412', '696', '350'], words
            s['sheet_scroll'] = s.get('sheet_scroll', 0) + 1
    elif '/eink/mode;' in cmd:
        result = s['mode']
    elif '/eink/black_threshold;' in cmd:
        dark = fake_profile(s)[3] == '1'
        result = '50' if dark and s['scenario'] != 'dark_stuck_threshold' else '30'
    elif '/eink/status;' in cmd:
        result = 'status=idle'
    elif words[:3] == ['cmd', 'display', 'set-brightness']:
        if s['scenario'] in ('failure', 'frontlight_command_failed'):
            rc = 1
        s['level'] = float(words[3])
        s['settings']['system/screen_brightness_float'] = words[3]
        s['settings']['system/screen_brightness'] = str(int(float(words[3])*255))
    elif cmd.startswith('getprop sys.linevibrator_open;'):
        light = s['power'] == 'Awake' and s['settings'].get('secure/eink_frontlight_enabled') == '1'
        v = int(s['level'] * 1000) if light else 0
        temp = int(s['settings'].get('secure/night_display_color_temperature', '4082'))
        warm = int(v * min(1, max(0, (4082-temp)/1486))) if s['settings'].get('secure/night_display_activated') == '1' else 0
        white = v - warm
        result = f'{warm}\n{white}\n{warm}\n{white}'
    elif cmd == 'cmd wifi status':
        result = 'Wifi is enabled\n' + ('Wifi is disconnected' if s['scenario'] == 'disconnected' else 'Wifi is connected to "DO_NOT_LEAK_NETWORK"\nWifiInfo SSID: DO_NOT_LEAK_NETWORK, BSSID: 12:34:56:78:9a:bc, MAC: 12:34:56:78:9a:bd, Supplicant state: COMPLETED')
    elif cmd == 'cmd wifi list-scan-results':
        result = 'BSSID Frequency SSID\n12:34:56:78:9a:bc 2412 DO_NOT_LEAK_NETWORK'
    elif cmd.startswith('ping '):
        assert words[1:3] == ['-I', 'wlan0']
        result = '3 packets transmitted, 3 received, 0% packet loss'
    elif cmd.startswith("printf 'GET /generate_204"):
        assert 'toybox nc -s ' in cmd
        result = 'HTTP/1.1 204 No Content\r\n\r\n'
    elif cmd == 'cmd media.camera help':
        result = 'Camera service commands: help'
    elif cmd == 'dumpsys media.camera':
        result = 'Number of camera devices: 2\nDO_NOT_LEAK_NETWORK'
    elif cmd == 'dumpsys media.player':
        result = '\n'.join(f'c2.v4l2.{c}.{d}' for c in ('avc', 'hevc') for d in ('encoder', 'decoder'))
    elif cmd == 'dumpsys media.audio_flinger':
        result = 'FastMixer thread 0x1234 tid=321\nFastMixer command=COLD_IDLE writeSequence=0\n12:34:56:78:9a:bd'
    else:
        raise AssertionError(f'Unexpected fake command: {argv!r}')
    state_file.write_text(json.dumps(s))
    if s.get('signal_ready') and (s['down'] or s['scenario'] == 'image_term'):
        time.sleep(.3)
    print(result)
    return rc


def fake_sleep():
    p = Path(os.environ['FAKE_STATE'])
    s = json.loads(p.read_text())
    duration = float(sys.argv[1])
    if s['down'] and duration >= .5:
        s['held'] = True
    if duration >= 10 and s['scenario'] != 'stuck_preview':
        s['preview'] = False
    if duration == 60:
        s['elapsed'] = s.get('elapsed', 0) + 60
    p.write_text(json.dumps(s))


class AcceptanceSmoke(unittest.TestCase):
    def test_r26_cadence_list_choices(self):
        # Sanitized image27 dialog structure and measured row bounds.
        rows = ''.join(f'<node package="org.a9.parts" text="{label}" class="android.widget.CheckedTextView" checkable="true" clickable="false" enabled="true" bounds="[20,{top}][803,{bottom}]"/>'
                       for label, top, bottom in (('Off', 670, 754), ('4', 755, 839), ('8', 840, 924), ('16', 925, 1009)))
        listing = '<node package="org.a9.parts" class="android.widget.ListView" clickable="false" enabled="true">' + rows + '</node>'
        for label, expected in (('Off', '411 712'), ('4', '411 797'), ('8', '411 882'), ('16', '411 967')):
            result = subprocess.run([sys.executable, str(HERE/'accept_phone.py'), 'ui_target', 'cadence_option', label],
                                    input='<hierarchy>' + listing + '</hierarchy>', text=True, capture_output=True)
            self.assertEqual((result.returncode, result.stdout.strip()), (0, expected))
        for invalid in (listing.replace('enabled="true"', 'enabled="false"'),
                        listing.replace('CheckedTextView', 'TextView'),
                        listing.replace('org.a9.parts', 'other.package'),
                        listing.replace('ListView', 'LinearLayout'),
                        listing + listing.replace('[20,755][803,839]', '[30,755][803,839]')):
            result = subprocess.run([sys.executable, str(HERE/'accept_phone.py'), 'ui_target', 'cadence_option', '4'],
                                    input='<hierarchy>' + invalid + '</hierarchy>', text=True, capture_output=True)
            self.assertEqual(result.returncode, 1, result.stdout)

    def test_r25_context_headers_isolation_and_restore(self):
        for scenario in ('remember_optout', 'bad_header', 'profile_leak'):
            with self.subTest(scenario=scenario):
                summary, after = self.run_case(scenario, 'eink')
                if scenario == 'bad_header':
                    self.assertIn('FAIL\tClock contextual header/profile unavailable', summary)
                else:
                    self.assertIn('PASS\tsheet header names focused app: E Ink · Settings', summary)
                    self.assertIn('PASS\tSettings per-app mode and Clear every changed', summary)
                    status = 'FAIL' if scenario == 'profile_leak' else 'PASS'
                    self.assertIn(f'{status}\tSettings per-app edit preserves all Clock profile values', summary)
                self.assertIn('restore\tPASS', summary)
                if scenario == 'remember_optout':
                    self.assertTrue(after['remember_apps']['com.android.settings'])
                    # This is the EXIT restoration, not a direct test setting.
                    self.assertTrue(any('put system a9_eink_sheet_global_apps' in str(c) for c in after['commands']))

    def test_r25_control_selectors(self):
        toggle = '<node package="org.a9.parts" text="Dark text off" class="android.widget.ToggleButton" checkable="true" checked="false" clickable="true" enabled="true" bounds="[0,20][100,60]"/>'
        cc = '<node package="com.android.systemui" content-desc="Brightness" class="android.widget.Switch" checkable="true" checked="false" clickable="true" enabled="true" bounds="[0,20][100,60]"/>'
        # Exact control types/package/state reject the old switch, a stale
        # toggle label and the unrelated slider with the same description.
        for node, kind, label, state, expected in (
                (toggle, 'toggle', 'Dark text', 'false', 0),
                (toggle.replace('ToggleButton', 'Switch'), 'toggle', 'Dark text', 'false', 1),
                (toggle.replace('Dark text off', 'Dark text'), 'toggle', 'Dark text', 'false', 1),
                (cc, 'cc_switch', 'Brightness', 'false', 0),
                (cc.replace('com.android.systemui', 'org.a9.parts'), 'cc_switch', 'Brightness', 'false', 1)):
            result = subprocess.run([sys.executable, str(HERE/'accept_phone.py'), 'ui_target', kind, label, state],
                                    input='<hierarchy>' + node + '</hierarchy>', text=True, capture_output=True)
            self.assertEqual(result.returncode, expected)

    def test_r24_sheet_scroll_and_limit(self):
        # Measured image26 bounds, replayed without reading any phone. Both
        # endpoints must stay inside the visible scrolling body, above the dots.
        hierarchy = '<hierarchy><node package="org.a9.parts" class="android.widget.ScrollView" enabled="true" bounds="[32,519][792,1532]"/></hierarchy>'
        result = subprocess.run([sys.executable, str(HERE/'accept_phone.py'), 'sheet_swipe'],
                                input=hierarchy, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '412 1330 412 721'))
        for scenario in ('sheet_fold', 'sheet_missing'):
            with self.subTest(scenario=scenario):
                summary, after = self.run_case(scenario, 'eink')
                self.assertEqual(summary.count('Dark text control unavailable'), 2 if scenario == 'sheet_missing' else 0)
                swipes = [c for c in after['commands'] if c[0] == 'shell' and c[1].startswith('input swipe')]
                # Four modes each need two swipes; each Dark text attempt either
                # succeeds after two or stops after exactly five. R31 apps fit.
                self.assertEqual(len(swipes), 18 if scenario == 'sheet_missing' else 12)
                commands = after['commands']
                for i, command in enumerate(commands):
                    if command[0] == 'shell' and command[1].startswith('input swipe'):
                        self.assertEqual(command[1], 'input swipe 412 1284 412 696 350')
                        # The next search reads the new hierarchy, rather than
                        # querying the pre-swipe XML or changing pages again.
                        self.assertTrue(commands[i + 1][1].startswith('uiautomator dump '))

    def test_r24_all_sheet_controls_choose_page(self):
        source = (HERE/'accept-phone.sh').read_text()
        function = source[source.index('sheet_target() {'):source.index('\nopen_sheet()')]
        display = ['Balanced', 'Clear', 'Smooth', 'Speed', 'Recommended', 'Fast', 'Custom',
                   'Dark text', 'Clear every', 'Temperature', 'Dynamic refresh']
        keys = ['Volume keys turn pages', 'Hold volume keys for shortcuts', 'Use volume keys while screen is off']
        # Exercise the actual shell helper, retaining its real bounds parser.
        # The mock rejects a wrong page and hides the control until two swipes.
        script = '''
set -euo pipefail
swipes_done=0
target() {
    if [[ $1 == button ]]; then [[ $2 == "$expected_page" ]]; return; fi
    (( swipes_done >= 2 ))
}
sleep() { :; }
note() { :; }
r() {
    if [[ $1 == uiautomator* ]]; then
        printf '%s' '<hierarchy><node package="org.a9.parts" class="android.widget.ScrollView" enabled="true" bounds="[24,500][800,1480]"/></hierarchy>'
    else
        [[ $1 == 'input swipe 412 1284 412 696 350' ]]
        swipes_done=$((swipes_done+1))
    fi
}
'''
        for label in display + keys:
            with self.subTest(label=label):
                env = dict(os.environ, expected_page='Keys, page 2 of 2' if label in keys else 'Display controls, page 1 of 2',
                           helper=str(HERE/'accept_phone.py'), wanted=label)
                result = subprocess.run(['bash', '-c', script + function + '\nsheet_target parts "$wanted"\n[[ $swipes_done == 2 ]]'],
                                        env=env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)

    def run_case(self, scenario, sections=None, use_env=False):
        with tempfile.TemporaryDirectory(prefix='accept-r14-') as temp:
            root = Path(temp)
            for name in ('adb', 'sleep'):
                (root / name).symlink_to(Path(__file__).resolve())
            state = {'scenario': scenario, 'commands': [], 'logs': ['I/CCodec: Created component [c2.v4l2.avc.encoder]', 'I/CCodec: Created component [c2.v4l2.avc.decoder]'], 'settings': {
                'system/a9_eink_app_modes': "org.example=0;org.test=3'quote",
                'system/a9_eink_default_mode': '2', 'system/a9_eink_preset': 'recommended',
                'system/a9_eink_dark_text': '0', 'system/screen_brightness': '90',
                'system/a9_eink_sheet_global_apps': 'org.example.global',
                'system/a9_eink_clear_every': '8', 'system/a9_eink_dynamic_refresh': '1',
                'system/screen_brightness_float': '0.35', 'secure/eink_frontlight_enabled': '1',
                'secure/doze_enabled': '0', 'secure/doze_always_on': '0',
                'system/a9_eink_standby': 'last'}, 'mode': '518', 'power': 'Awake',
                'sheet': False, 'down': False, 'preview': False, 'level': .35, 'volumes': {}, 'ringer': 'SILENT'}
            state['r17'] = bool(sections and set(sections.split(',')) & {'standby_image', 'frontlight', 'rtc'})
            state['files'] = {} if scenario == 'images_absent' else {'standby.png': 'original-background', 'poweroff.png': 'original-poweroff'}
            before_files = state['files'].copy()
            if scenario == 'revision_existing':
                state['settings']['system/a9_eink_image_revision'] = '7'
            if scenario == 'remember_optout':
                state['remember_apps'] = {'com.android.settings': False}
            if scenario.startswith('dark_'):
                state['profile_dark'] = 0
                state['settings']['system/a9_eink_app_modes'] = 'org.other=3,custom,0,1,0;org.example.launcher=3,custom,0,0,0'
                if scenario == 'dark_null_global':
                    state['settings'].pop('system/a9_eink_dark_text')
                else:
                    state['settings']['system/a9_eink_dark_text'] = '1'
            before = state['settings'].copy()
            state['initial_settings'] = before
            state_path = root/'state.json'
            state_path.write_text(json.dumps(state))
            env = dict(os.environ, PATH=f'{root}:{os.environ["PATH"]}', FAKE_STATE=str(state_path), A9_SERIAL='test-device')
            env.pop('ACCEPT_SECTIONS', None)
            args = ['bash', str(HERE/'accept-phone.sh')]
            if sections:
                if use_env:
                    env['ACCEPT_SECTIONS'] = sections
                else:
                    args += ['--only', sections]
            process = subprocess.Popen(args + [str(root/'out')], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.PIPE, text=True)
            if scenario in ('term', 'image_term'):
                deadline = time.monotonic()+20
                while time.monotonic() < deadline:
                    try:
                        if json.loads(state_path.read_text()).get('signal_ready'):
                            process.send_signal(signal.SIGTERM)
                            break
                    except json.JSONDecodeError:
                        pass
                    time.sleep(.01)
                else:
                    process.kill()
                    self.fail('did not reach signal injection')
            # Full executable-fake cases include restoration and can exceed
            # 55s on the shared build host. This is only the host test budget.
            stdout, stderr = process.communicate(input='caller heredoc must survive\nsecond loop line\n', timeout=120)
            after = json.loads(state_path.read_text())
            summary = (root/'out/summary.tsv').read_text()
            self.assertEqual(process.returncode, 1 if scenario in ('failure', 'term', 'audio_track', 'bad_mp4', 'software', 'no_frames', 'existing', 'no_devices', 'absent_inventory', 'picker_missing', 'folder_file_missing', 'import_failed', 'bad_png', 'no_preview', 'stuck_preview', 'no_switch', 'enable_failed', 'rtc_stopped', 'rtc_denied', 'image_unreadable', 'image_term', 'no_page', 'no_increase', 'bad_ui', 'frontlight_command_failed', 'dark_no_toggle', 'dark_stuck_threshold', 'sheet_missing', 'bad_header', 'profile_leak') else 0, (stdout, stderr, summary))
            self.assertEqual(before, after['settings'])
            self.assertFalse(after['down'])
            self.assertEqual(after['power'], 'Awake')
            self.assertFalse(after['preview']) if scenario != 'stuck_preview' else None
            self.assertEqual(before_files, after['files'])
            self.assertNotIn('backup', after)
            self.assertFalse(after.get('fixture', False))
            self.assertFalse(after.get('fixture_dir', False))
            self.assertFalse(after.get('scanned', False))
            self.assertFalse(after.get('recorded', False))
            self.assertFalse(after.get('published', False))
            self.assertFalse(after.get('player', False))
            self.assertIn('restore\tPASS', summary)
            self.assertEqual(after['volumes'], {'1': 0, '3': 0, '5': 0})
            for argv in after['commands']:
                cmd = ' '.join(argv)
                self.assertIsNone(re.search(r'\b(?:play|reboot|shutdown|KEYCODE_VOLUME_UP|RAISE|UNMUTE)\b', cmd), cmd)
                self.assertNotIn('media_session dispatch', cmd)
                self.assertNotIn('service call', cmd)
                if 'cmd audio set-volume' in cmd:
                    self.assertTrue(cmd.endswith(' 0'), cmd)
            evidence = '\n'.join(p.read_text() for p in (root/'out').glob('*.txt')) + summary
            dumps = list((root/'out').glob('frontlight-ui-failure-*.xml'))
            if scenario in ('no_page', 'no_increase', 'bad_ui', 'no_switch', 'enable_failed'):
                self.assertTrue(dumps, summary)
                for dump in dumps:
                    self.assertEqual(dump.stat().st_mode & 0o777, 0o600)
                    self.assertTrue(dump.read_text().startswith('<hierarchy>'))
                    self.assertIn(dump.name, evidence)
                if scenario == 'bad_ui':
                    self.assertEqual(dumps[0].read_text(), '<hierarchy><node\n')
            elif scenario not in ('picker_missing', 'folder_file_missing'):
                self.assertFalse(dumps)
            for secret in ('DO_NOT_LEAK_NETWORK', '12:34:56:78:9a:bc', '12:34:56:78:9a:bd'):
                self.assertNotIn(secret, evidence+stdout+stderr)
            if scenario == 'disconnected':
                self.assertFalse(any('ping -I' in str(c) or "printf 'GET" in str(c) for c in after['commands']))
            if sections is None and scenario in ('connected', 'disconnected'):
                for name in ('eink', 'light', 'standby', 'wifi', 'camera_codec'):
                    self.assertTrue((root/f'out/{name}.txt').exists())
                for name in ('sheet.png', 'aod-last.png', 'aod-overlay.png'):
                    self.assertTrue((root/f'out/{name}').exists())
            if sections and not state['r17'] and sections != 'eink':
                commands = '\n'.join(str(c) for c in after['commands'])
                self.assertNotIn('uiautomator', commands)
                self.assertNotIn('sendevent', commands)
                self.assertNotIn('cmd display', commands)
                self.assertNotIn('cmd wifi', commands)
                self.assertNotIn('settings', commands)
                if scenario in ('audio_track', 'bad_mp4', 'existing'):
                    self.assertNotIn('stagefright -N', commands)
                    self.assertNotIn('content insert', commands)
                self.assertNotIn('gnss start', commands)
            elif sections is None:
                self.assertNotIn('media\t', summary)
                self.assertFalse(any('screenrecord' in str(c) or 'vkjson' in str(c) for c in after['commands']))
            return summary, after

    def test_r21_dark_text_profiles_and_flip(self):
        for scenario in ('dark_null_global', 'dark_conflicting_global', 'dark_no_toggle', 'dark_stuck_threshold'):
            with self.subTest(scenario=scenario):
                summary, after = self.run_case(scenario, 'eink')
                status = 'FAIL' if scenario in ('dark_no_toggle', 'dark_stuck_threshold') else 'PASS'
                for i in (1, 2):
                    self.assertIn(f'eink\t{status}\tdark text toggle {i} flips threshold', summary)
                if status == 'PASS':
                    self.assertEqual(summary.count('eink\tPASS\tdark text threshold\n'), 2)
                writes = [c for c in after['commands'] if 'settings --user 0 put system a9_eink_app_modes' in str(c)]
                self.assertEqual(len(writes), 1)  # Restoration, never a direct test mutation.

    def test_r21_dark_text_parser_fallback(self):
        cases = [
            ('org.other=3,custom,0,1,0;org.example=3,custom,0,0,0', '1', '0'),
            ('org.other=3,custom,0,0,0', '1', '1'),
            ('org.example=3', '1', '1'),
            ('org.example=3,custom,0,invalid,0', '1', '1'),
            ('null', 'null', '0'),
        ]
        for entries, global_dark, expected in cases:
            result = subprocess.run([sys.executable, str(HERE/'accept_phone.py'), 'dark_text', 'org.example', global_dark],
                                    input=entries, text=True, capture_output=True)
            self.assertEqual((result.returncode, result.stdout.strip()), (0, expected))

    def test_r19_real_frontlight_page_and_controls(self):
        summary, after = self.run_case('hardware', 'frontlight,rtc')
        self.assertEqual(after['light_page_taps'], 2)
        self.assertEqual(after['brightness_edits'], 1)
        self.assertIn('frontlight\tPASS\tE21 explicit UI enable relights', summary)
        self.assertIn('rtc\tPASS\tY03 RTC advances', summary)
        self.assertEqual(after['rtc_reads'], 2)
        self.assertEqual(summary.count('restore\tPASS'), 2)
        dot = '<node package="org.a9.parts" text="○" content-desc="Display controls, page 1 of 2" class="android.widget.Button" clickable="true" enabled="true" bounds="[0,20][100,60]"/>'
        for nodes, expected in ((dot, 0), (dot + dot.replace('[0,20][100,60]', '[100,20][200,60]'), 1),
                                (dot.replace('android.widget.Button', 'android.widget.TextView'), 1),
                                (dot.replace('org.a9.parts', 'other.package'), 1),
                                (dot.replace('content-desc="Display controls, page 1 of 2"', 'content-desc="Display controls"'), 1)):
            result = subprocess.run([sys.executable, str(HERE/'accept_phone.py'), 'ui_target', 'button', 'Display controls, page 1 of 2'],
                                    input='<hierarchy>' + nodes + '</hierarchy>', text=True, capture_output=True)
            self.assertEqual(result.returncode, expected, result.stdout)

    def test_r19_frontlight_failures_still_run_rtc(self):
        for scenario in ('no_page', 'no_increase', 'bad_ui', 'frontlight_command_failed', 'no_switch', 'enable_failed'):
            with self.subTest(scenario=scenario):
                summary, after = self.run_case(scenario, 'frontlight,rtc')
                self.assertIn('frontlight\tFAIL', summary)
                self.assertIn('rtc\tPASS\tY03 RTC advances', summary)
                self.assertEqual(after['rtc_reads'], 2)
                self.assertEqual(summary.count('restore\tPASS'), 2)
                self.assertLess(summary.index('restore\tPASS'), summary.index('rtc\tPASS'))
                if scenario == 'frontlight_command_failed':
                    self.assertIn('command failed; interrupted section', summary)
                    self.assertNotIn('E21 explicit UI enable', summary)

    def test_r19_other_section_failure_and_signal(self):
        summary, after = self.run_case('image_unreadable', 'standby_image,rtc')
        self.assertIn('standby_image\tFAIL', summary)
        self.assertIn('rtc\tPASS', summary)
        self.assertEqual(after['rtc_reads'], 2)
        summary, after = self.run_case('image_term', 'standby_image,rtc')
        self.assertNotIn('rtc\t', summary)
        self.assertNotIn('rtc_reads', after)
        self.assertNotIn('E18 preview window shown', summary)

    def test_r17_picker_preview_and_restore(self):
        for scenario in ('revision_existing', 'images_absent'):
            with self.subTest(scenario=scenario):
                summary, after = self.run_case(scenario, 'standby_image,frontlight,rtc')
                for expected in ('private normalized PNG matches', 'E18 preview window shown',
                                 'E18 preview window removed', 'explicit UI enable relights', 'Y03 RTC advances'):
                    self.assertIn(expected, summary)
                self.assertEqual(after['rtc_reads'], 2)
                cmds = [c[1] for c in after['commands'] if c[0] == 'shell']
                self.assertTrue(any('content call ' in c and '--method scan_file' in c for c in cmds))
                self.assertFalse(any('input text ' in c for c in cmds))
                self.assertFalse(any('cp ' in c or 'PREVIEW_POWEROFF' in c for c in cmds))

    def test_r17_picker_failure_and_signal_restore(self):
        for scenario in ('picker_missing', 'import_failed', 'image_term', 'bad_png', 'image_unreadable'):
            with self.subTest(scenario=scenario):
                summary, after = self.run_case(scenario, 'standby_image')
                self.assertNotIn('E18 preview window shown', summary)
                if scenario == 'picker_missing':
                    self.assertIn('exact fixture folder and PNG search result unavailable (media_scan_confirmed=1)', summary)
                if scenario == 'image_unreadable':
                    self.assertFalse(any(c[0] == 'push' for c in after['commands']))

    def test_r18_picker_direct_and_indexed_fallback(self):
        for scenario in ('scan_unavailable', 'picker_search_only', 'folder_file_missing'):
            with self.subTest(scenario=scenario):
                summary, after = self.run_case(scenario, 'standby_image')
                cmds = [c[1] for c in after['commands'] if c[0] == 'shell']
                searched = any('input text a9-accept-' in c for c in cmds)
                self.assertEqual(searched, scenario == 'picker_search_only')
                if scenario == 'folder_file_missing':
                    self.assertIn('fixture folder opened but exact PNG row unavailable', summary)
                    self.assertFalse(after.get('imported'))
                else:
                    self.assertIn('private normalized PNG matches fixture pixels', summary)

    def test_r18_scan_uri_parser(self):
        for raw, expected in [('Result: Bundle[{android.intent.extra.STREAM=content://media/external_primary/images/media/43}]', 0),
                              ('Result: Bundle[{android.intent.extra.STREAM=null}]', 1),
                              ('Exception: DO_NOT_LEAK_NETWORK', 1)]:
            p = subprocess.run([sys.executable, str(HERE/'accept_phone.py'), 'scan_uri'],
                               input=raw, text=True, capture_output=True)
            self.assertEqual(p.returncode, expected)
            self.assertEqual(p.stdout, '')

    def test_r17_preview_and_switch_refusals(self):
        for scenario, section in [('no_preview', 'standby_image'), ('stuck_preview', 'standby_image'),
                                  ('no_switch', 'frontlight'), ('enable_failed', 'frontlight')]:
            with self.subTest(scenario=scenario):
                summary, _ = self.run_case(scenario, section)
                self.assertIn(section + '\tFAIL', summary)
                if scenario == 'no_switch':
                    self.assertIn('unchecked Command Center Brightness Switch unavailable', summary)

    def test_r17_rtc_and_parser_failures(self):
        for scenario in ('rtc_stopped', 'rtc_denied'):
            self.run_case(scenario, 'rtc')
        for raw in ('1\n2', '100\n9\n101\n160\n69\n164',
                    '160\n100\n160\n100\n160\n100'):
            result = subprocess.run([sys.executable, str(HERE/'accept_phone.py'), 'rtc'], input=raw, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
        raw = '1000\n50\n1000\n1060\n112\n1060'
        result = subprocess.run([sys.executable, str(HERE/'accept_phone.py'), 'rtc'], input=raw, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn('drift_seconds=2', result.stdout)

    def test_new_sections_independent(self):
        for section in ('media', 'vulkan', 'gnss', 'clearkey'):
            with self.subTest(section=section):
                summary, after = self.run_case('hardware', section, use_env=section == 'gnss')
                self.assertIn(section + '\t', summary)
                for other in {'media', 'vulkan', 'gnss', 'clearkey'} - {section}:
                    self.assertNotIn(other + '\t', summary)
                if section == 'media':
                    self.assertIn('H09 stagefright decoded', summary)
                    self.assertIn('H10 c2.v4l2.avc.encoder', summary)
                    self.assertIn('H10 HEVC untested', summary)

    def test_media_refusals(self):
        for scenario in ('audio_track', 'bad_mp4', 'software', 'no_frames', 'existing'):
            with self.subTest(scenario=scenario):
                self.run_case(scenario, 'media')

    def test_player_and_missing_player(self):
        for scenario in ('player', 'no_player'):
            with self.subTest(scenario=scenario):
                summary, after = self.run_case(scenario, 'media,vulkan,gnss,clearkey')
                self.assertIn('vulkan\tPASS', summary)
                self.assertIn('clearkey\tPASS', summary)
                self.assertIn('H09 player opened' if scenario == 'player' else 'H09 no video player', summary)

    def test_inventory_and_new_parser_negatives(self):
        for scenario, sections in [('no_devices', 'vulkan'), ('absent_inventory', 'gnss,clearkey')]:
            with self.subTest(scenario=scenario):
                self.run_case(scenario, sections)
        for mode, args, raw in [
            ('codec_event', ['new', 'encoder'], 'I/A9Accept: old\nI/CCodec: Created component [c2.v4l2.avc.encoder]'),
            ('codec_event', ['new', 'encoder'], 'I/CCodec: Created component [c2.v4l2.avc.encoder]\nI/A9Accept: new'),
            ('codec_event', ['new', 'encoder'], 'I/A9Accept: new\nI/CCodec: listed c2.v4l2.avc.encoder'),
            ('codec_event', ['new', 'encoder'], 'I/A9Accept: new\nI/CCodec: Created component [c2.v4l2.avc.encoder]\nI/CCodec: Created component [c2.android.avc.encoder]'),
            ('clearkey', [], 'No ClearKey plugin found'),
            ('vulkan', [], '{"devices": []}'),
            ('decoded', [], 'decoded a total of 0 frame(s).'),
            ('player', [], 'android/com.android.internal.app.ResolverActivity'),
        ]:
            result = subprocess.run([sys.executable, str(HERE/'accept_phone.py'), mode] + args, input=raw, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0, (mode, result.stdout))
        for gps_state in ('enabled=false', 'no state reported'):
            raw = f'Location Setting: true\n  gps provider:\n    {gps_state}\n  network provider:\n    enabled=true\n'
            result = subprocess.run([sys.executable, str(HERE/'accept_phone.py'), 'location'], input=raw, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            self.assertIn('location_enabled=true', result.stdout)
            self.assertIn('gps_provider_enabled=' + ('false' if gps_state.startswith('enabled') else 'unknown'), result.stdout)

    def test_parsers_refuse_false_positives(self):
        for mode, raw in [('fastmixer', 'No FastMixer'), ('fastmixer', 'FastMixer not initialized'),
                          ('wifi', 'Unknown command'), ('standby', 'service unavailable'),
                          ('http', 'HTTP/1.1 200 OK')]:
            r = subprocess.run([sys.executable, str(HERE/'accept_phone.py'), mode], input=raw, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0, (mode, r.stdout))

    def test_connected(self):
        self.run_case('connected')

    def test_disconnected_no_preview(self):
        self.run_case('disconnected')

    def test_command_failure_restores(self):
        self.run_case('failure')

    def test_term_releases_held_key(self):
        self.run_case('term')


if __name__ == '__main__':
    if Path(sys.argv[0]).name == 'adb':
        sys.exit(fake())
    elif Path(sys.argv[0]).name == 'sleep':
        fake_sleep()
    else:
        unittest.main()

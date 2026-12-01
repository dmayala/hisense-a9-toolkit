#!/usr/bin/env python3
"""Small host parsers for accept-phone.sh. Never persist raw adb inventories."""
import json
from pathlib import Path
import re
import struct
import sys
import zlib
import xml.etree.ElementTree as ET


def mp4(path):
    """Check screenrecord's unfragmented ISO BMFF layout before any decode.

    Structural validation is not a bitstream conformance/decode claim. Accept
    one AVC video track only, and bound sample tables by their containing boxes.
    """
    data = Path(path).read_bytes()

    def boxes(start, end):
        result = []
        while start < end:
            if end - start < 8:
                raise ValueError('short box')
            size, kind = struct.unpack_from('>I4s', data, start)
            header = 8
            if size == 1:
                if end - start < 16:
                    raise ValueError('short large box')
                size = struct.unpack_from('>Q', data, start + 8)[0]
                header = 16
            elif size == 0:
                size = end - start
            if size < header or start + size > end:
                raise ValueError('invalid box bounds')
            result.append((kind, start + header, start + size))
            start += size
        return result

    def one(entries, kind):
        matches = [(a, b) for k, a, b in entries if k == kind]
        if len(matches) != 1:
            raise ValueError('missing/duplicate box')
        return matches[0]

    top = boxes(0, len(data))
    fa, fb = one(top, b'ftyp')
    if fb - fa < 8 or (fb - fa) % 4:
        raise ValueError('bad ftyp')
    ma, mb = one(top, b'moov')
    mdat = [(a, b) for k, a, b in top if k == b'mdat' and b > a]
    if not mdat or any(k == b'moof' for k, _, _ in top):
        raise ValueError('missing media/fragmented recording')
    # A17 screenrecord adds timed-metadata ('meta') tracks next to the video track.
    tracks = [(a, b) for k, a, b in boxes(ma, mb) if k == b'trak']
    video, handlers = [], []
    for track in tracks:
        a, b = one(boxes(*track), b'mdia')
        ha, hb = one(boxes(a, b), b'hdlr')
        if hb - ha < 24:
            raise ValueError('short hdlr')
        handlers.append(data[ha + 8:ha + 12])
        if handlers[-1] == b'vide':
            video.append((a, b))
    if len(video) != 1 or any(h not in (b'vide', b'meta') for h in handlers):
        raise ValueError('require exactly one video track and no audio/other tracks')
    a, b = video[0]
    mdia = boxes(a, b)
    a, b = one(mdia, b'minf')
    a, b = one(boxes(a, b), b'stbl')
    table = boxes(a, b)
    a, b = one(table, b'stsd')
    if b - a < 8 or data[a:a + 4] != b'\0' * 4 or struct.unpack_from('>I', data, a + 4)[0] != 1:
        raise ValueError('invalid sample description')
    entries = boxes(a + 8, b)
    if len(entries) != 1 or entries[0][0] not in (b'avc1', b'avc3'):
        raise ValueError('not AVC')
    _, a, b = entries[0]
    if b - a < 78:
        raise ValueError('short video sample entry')
    ca, cb = one(boxes(a + 78, b), b'avcC')
    if cb - ca < 7 or data[ca] != 1:
        raise ValueError('missing AVC configuration')
    a, b = one(table, b'stsz')
    if b - a < 12:
        raise ValueError('short size table')
    fixed, count = struct.unpack_from('>II', data, a + 4)
    if not count or b - a != (12 if fixed else 12 + 4 * count):
        raise ValueError('invalid/empty sample sizes')
    total = fixed * count if fixed else sum(struct.unpack_from('>I', data, a + 12 + i * 4)[0] for i in range(count))
    if not total or total > sum(b - a for a, b in mdat):
        raise ValueError('invalid media size')
    offsets = [e for e in table if e[0] in (b'stco', b'co64')]
    if len(offsets) != 1:
        raise ValueError('missing chunk offsets')
    kind, a, b = offsets[0]
    width, fmt = (4, '>I') if kind == b'stco' else (8, '>Q')
    if b - a < 8:
        raise ValueError('short offset table')
    chunks = struct.unpack_from('>I', data, a + 4)[0]
    if not chunks or b - a != 8 + chunks * width:
        raise ValueError('invalid chunk offsets')
    for i in range(chunks):
        offset = struct.unpack_from(fmt, data, a + 8 + i * width)[0]
        if not any(start <= offset < end for start, end in mdat):
            raise ValueError('chunk outside media')
    print(f'mp4_bytes={len(data)}\nvideo_tracks=1\naudio_tracks=0\nvideo_codec=avc\nsamples={count}')
    return 0


def fixture_pixels():
    # A recognizable, generated checker pattern; no display/user content.
    return [bytes(v for x in range(128) for v in
                  ([0, 0, 0] if (x // 16 + y // 32) % 2 else [255, 255, 255]))
            for y in range(256)]


def fixture(path):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    Path(path).write_bytes(b'\x89PNG\r\n\x1a\n' +
        chunk(b'IHDR', struct.pack('>IIBBBBB', 128, 256, 8, 2, 0, 0, 0)) +
        chunk(b'tEXt', b'A9Accept\0disposable fixture metadata; importer must normalize') +
        chunk(b'IDAT', zlib.compress(b''.join(b'\0' + row for row in fixture_pixels()))) + chunk(b'IEND', b''))


def normalized_png(path):
    data = Path(path).read_bytes()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        return 1
    pos, chunks = 8, []
    while pos < len(data):
        if pos + 12 > len(data):
            return 1
        size, kind = struct.unpack_from('>I4s', data, pos)
        end = pos + 8 + size
        if end + 4 > len(data) or zlib.crc32(data[pos + 4:end]) != struct.unpack_from('>I', data, end)[0]:
            return 1
        chunks.append((kind, data[pos + 8:end]))
        pos = end + 4
    if not chunks or chunks[0][0] != b'IHDR' or chunks[-1] != (b'IEND', b'') or any(k == b'tEXt' for k, _ in chunks):
        return 1
    width, height, depth, color, compression, filtering, interlace = struct.unpack('>IIBBBBB', chunks[0][1])
    if (width, height, depth, compression, filtering, interlace) != (128, 256, 8, 0, 0, 0) or color not in (2, 6):
        return 1
    channels = 3 if color == 2 else 4
    stride = width * channels
    raw = zlib.decompress(b''.join(v for k, v in chunks if k == b'IDAT'))
    if len(raw) != (stride + 1) * height:
        return 1
    previous = bytearray(stride)
    for y, expected in enumerate(fixture_pixels()):
        start = y * (stride + 1)
        filt, row = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        if filt not in range(5):
            return 1
        for x in range(stride):
            a = row[x - channels] if x >= channels else 0
            b, c = previous[x], previous[x - channels] if x >= channels else 0
            p = a + b - c
            distances = [abs(p - a), abs(p - b), abs(p - c)]
            paeth = (a, b, c)[distances.index(min(distances))]
            row[x] = (row[x] + (0, a, b, (a + b) // 2, paeth)[filt]) % 256
        if channels == 4:
            if any(row[x] != 255 for x in range(3, stride, 4)):
                return 1
            rgb = bytes(v for x, v in enumerate(row) if x % 4 != 3)
        else:
            rgb = bytes(row)
        if rgb != expected:
            return 1
        previous = row
    print('normalized_png=128x256\nfixture_pixels=match\nfixture_metadata=removed')
    return 0


def text_value(value):
    # JSON strings escape newlines/control characters in driver descriptions.
    return json.dumps(value, ensure_ascii=True)


def main():
    mode, *args = sys.argv[1:]
    if mode == 'fixture':
        fixture(args[0])
        return 0
    if mode == 'normalized_png':
        return normalized_png(args[0])
    if mode == 'mp4':
        return mp4(args[0])
    raw = sys.stdin.read().replace('\r', '')
    if mode == 'focused_package':
        match = re.search(r'mCurrentFocus=Window\{[^\n]*\bu0 ([\w.]+)/', raw)
        if not match:
            return 1
        pkg = match.group(1)
        print('' if pkg in ('org.a9.parts', 'com.android.systemui') else pkg)
        return 0
    if mode == 'dark_text':
        pkg, global_dark = args
        dark = global_dark if global_dark in ('0', '1') else '0'  # Store defaults false.
        # Store.appEntries: pkg=mode,preset,cadence,dark,dynamic; legacy
        # mode-only entries inherit global settings. Last valid entry wins.
        for entry in raw.strip().split(';'):
            name, sep, value = entry.partition('=')
            fields = value.split(',')
            if (sep and name == pkg and len(fields) == 5
                    and fields[0] in ('0', '1', '2', '3')
                    and fields[1] in ('recommended', 'fast', 'custom')
                    and re.fullmatch(r'[0-9]+', fields[2])
                    and fields[3] in ('0', '1') and fields[4] in ('0', '1')):
                dark = fields[3]
        print(dark)
        return 0
    if mode == 'scan_uri':
        # Only report success/failure, never echo provider diagnostics/URIs.
        return 0 if re.search(r'android\.intent\.extra\.STREAM=content://media/[A-Za-z0-9_/]+/[0-9]+(?=[}\],\s])', raw) else 1
    if mode == 'rtc':
        values = raw.splitlines()
        if len(values) != 6 or not all(re.fullmatch(r'[0-9]+', v) for v in values):
            return 1
        before1, rtc1, after1, before2, rtc2, after2 = map(int, values)
        if not (0 <= after1 - before1 <= 2 and 0 <= after2 - before2 <= 2):
            return 1
        elapsed = (before2 + after2 - before1 - after1) / 2
        delta = rtc2 - rtc1
        print(f'system_elapsed_seconds={elapsed:g}\nrtc_elapsed_seconds={delta}')
        print(f'rtc_minus_system_initial_seconds={rtc1 - (before1 + after1) / 2:g}')
        print(f'rtc_minus_system_final_seconds={rtc2 - (before2 + after2) / 2:g}')
        print(f'drift_seconds={delta - elapsed:g}\nsample_uncertainty_seconds={(after1-before1+after2-before2)/2 + 1:g}')
        return 0 if elapsed >= 59 and delta > 0 else 1
    if mode == 'sheet_state':
        label, page = args
        root = ET.fromstring(raw[raw.index('<hierarchy'):raw.index('</hierarchy>') + len('</hierarchy>')])
        nodes = [n for n in root.iter('node') if n.get('package') == 'org.a9.parts']
        if sum(n.get('text') == 'E Ink · ' + label for n in nodes) != 1:
            return 1

        def one(predicate):
            matches = [n for n in nodes if predicate(n)]
            if len(matches) != 1:
                raise ValueError('missing/ambiguous sheet control')
            return matches[0]

        if page == 'Keys':
            if any(n.get('content-desc') == 'Dynamic refresh' for n in nodes):
                return 1
            state = {}
        else:
            dynamic = one(lambda n: n.get('class') == 'android.widget.Switch'
                          and n.get('content-desc') == 'Dynamic refresh'
                          and n.get('checkable') == 'true')
            state = {'dynamic': dynamic.get('checked')}
            one(lambda n: n.get('text') == 'Refresh')
            for field, choices in (('mode', ('Balanced', 'Clear', 'Smooth', 'Speed')),
                                   ('preset', ('Recommended', 'Fast', 'Custom'))):
                state[field] = one(lambda n: n.get('text') in choices
                                  and n.get('class') == 'android.widget.RadioButton'
                                  and n.get('checked') == 'true').get('text')
            dark = one(lambda n: n.get('class') == 'android.widget.ToggleButton'
                       and n.get('checkable') == 'true' and n.get('text') in ('Dark text on', 'Dark text off'))
            if dark.get('text') != ('Dark text on' if dark.get('checked') == 'true' else 'Dark text off'):
                return 1
            state['dark'] = dark.get('checked')
            state['cadence'] = one(lambda n: n.get('class') == 'android.widget.Button'
                                   and re.fullmatch(r'Clear every\s+(Off|[0-9]+)', n.get('text', ''))).get('text').split()[-1]
            state['remember'] = one(lambda n: n.get('class') == 'android.widget.CheckBox'
                                     and n.get('text') == f'Remember for {label} only'
                                     and n.get('checkable') == 'true').get('checked')
        if any(v not in ('true', 'false') for k, v in state.items() if k in ('dark', 'remember', 'dynamic')):
            return 1
        print(json.dumps(state, sort_keys=True))
        return 0
    if mode == 'sheet_swipe':
        start, end = raw.index('<hierarchy'), raw.index('</hierarchy>') + len('</hierarchy>')
        root = ET.fromstring(raw[start:end])
        nodes = [n for n in root.iter('node') if n.get('package') == 'org.a9.parts'
                 and n.get('class') == 'android.widget.ScrollView' and n.get('enabled') == 'true']
        if len(nodes) != 1:
            return 1
        match = re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', nodes[0].get('bounds', ''))
        if not match:
            return 1
        left, top, right, bottom = map(int, match.groups())
        if right - left < 40 or bottom - top < 80:
            return 1
        x = (left + right) // 2
        margin = (bottom - top) // 5
        print(x, bottom - margin, x, top + margin)
        return 0
    if mode == 'ui_target':
        kind, label, *state = args
        start, end = raw.index('<hierarchy'), raw.index('</hierarchy>') + len('</hierarchy>')
        root = ET.fromstring(raw[start:end])
        parents = {child: parent for parent in root.iter() for child in parent}
        packages = (('com.android.documentsui', 'com.google.android.documentsui') if kind == 'picker'
                    else ('com.android.systemui',) if kind == 'cc_switch' else ('org.a9.parts',))
        targets = []
        for node in root.iter('node'):
            matches_label = label in (node.get('text'), node.get('content-desc'))
            if kind == 'toggle' and label == 'Dark text':
                matches_label = node.get('text') in ('Dark text on', 'Dark text off')
            if kind == 'cadence':
                matches_label = bool(re.fullmatch(r'Clear every\s+(Off|[0-9]+)', node.get('text', '')))
            if node.get('package') not in packages or not matches_label:
                continue
            if kind == 'button' and (node.get('class') != 'android.widget.Button' or node.get('content-desc') != label):
                continue
            if kind in ('switch', 'cc_switch', 'toggle', 'checkbox'):
                expected_class = {'switch': 'Switch', 'cc_switch': 'Switch', 'toggle': 'ToggleButton', 'checkbox': 'CheckBox'}[kind]
                if node.get('checkable') != 'true' or node.get('class') != 'android.widget.' + expected_class:
                    continue
                if state and node.get('checked') != state[0]:
                    continue
            if kind == 'cadence_option':
                # AlertDialog ListView handles item clicks; image27 exposes
                # both the row and all its ancestors as clickable=false.
                # Tap the enabled choice's own bounds, never the list center.
                parent = parents.get(node)
                if (node.get('text') != label or label not in ('Off', '4', '8', '16')
                        or node.get('class') != 'android.widget.CheckedTextView'
                        or node.get('checkable') != 'true' or parent is None
                        or parent.get('class') != 'android.widget.ListView'
                        or parent.get('package') not in packages or parent.get('enabled') != 'true'):
                    continue
            else:
                while node is not None and node.get('clickable') != 'true':
                    node = parents.get(node)
            if node is None or node.get('enabled') != 'true':
                continue
            match = re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', node.get('bounds', ''))
            if match:
                x1, y1, x2, y2 = map(int, match.groups())
                if x2 > x1 and y2 > y1:
                    targets.append(((x1 + x2) // 2, (y1 + y2) // 2))
        targets = list(dict.fromkeys(targets))
        if len(targets) != 1:
            return 1
        print(*targets[0])
        return 0
    if mode == 'parts_focus':
        return 0 if re.search(r'mCurrentFocus=.*org\.a9\.parts/[^\n]*EInkSettingsActivity', raw) else 1
    if mode == 'codec_event':
        marker, direction = args
        if direction not in ('encoder', 'decoder'):
            return 1
        # A fresh marker avoids credit from old logs/listed codec names. Raw
        # logcat is consumed in the pipe and never saved or printed.
        lines = raw.splitlines()
        indices = [i for i, line in enumerate(lines) if 'A9Accept' in line and re.search(r'(?<![\w-])' + re.escape(marker) + r'(?![\w-])', line)]
        name = f'c2.v4l2.avc.{direction}'
        creations = []
        for line in lines[indices[-1] + 1:] if indices else []:
            match = re.search(r'\bCCodec\b.*Created component \[(c2\.[^]\s]+\.' + direction + r')\]', line)
            if match:
                creations.append(match.group(1))
        present = bool(creations) and all(component == name for component in creations)
        print(f'{name}_fresh_creation={str(present).lower()}')
        return 0 if present else 1
    if mode == 'decoded':
        match = re.search(r'decoded a total of ([1-9][0-9]*) frame\(s\)\.', raw)
        print(f'decoded_frames={match.group(1) if match else 0}')
        return 0 if match else 1
    if mode == 'media_uri':
        match = re.fullmatch(r'Row: 0 _id=([0-9]+)\s*', raw)
        if not match:
            return 1
        print('content://media/external/video/media/' + match.group(1))
        return 0
    if mode == 'player':
        components = re.findall(r'^([a-zA-Z][\w.]*/[a-zA-Z.][\w.$]*)$', raw, re.M)
        if len(components) != 1 or re.search(r'ResolverActivity|ChooserActivity', components[0]):
            return 1
        print(components[0])
        return 0
    if mode == 'activity':
        return 0 if re.search(r'^Status: ok\s*$', raw, re.M) else 1
    if mode == 'vulkan':
        parsed = json.loads(raw)
        devices = parsed.get('devices', [])
        if not devices:
            return 1
        for dev in devices:
            props = dev['properties']
            version = props.get('driverVersion')
            # vkjson serializes uint32_t through Json::Value(double).
            if (not isinstance(props.get('deviceName'), str) or not props['deviceName'] or
                    type(version) not in (int, float) or not 0 <= version <= 0xffffffff or int(version) != version):
                return 1
            driver = dev.get('driverProperties', dev.get('VK_KHR_driver_properties', {}))
            print('device_name=' + text_value(props['deviceName']))
            print('driver_version=' + str(int(version)))
            print('driver_name=' + text_value(driver.get('driverName', 'not reported')))
            print('driver_info=' + text_value(driver.get('driverInfo', 'not reported')))
        return 0
    if mode == 'gnss_hal':
        present = bool(re.search(r'android\.hardware\.gnss(?:\.IGnss/|@[0-9.]+::IGnss/)', raw))
        print(f'gnss_hal_listed={str(present).lower()}')
        return 0
    if mode == 'location':
        # Never emit locations, listeners, identities, last fixes or satellite data.
        lines = raw.splitlines()
        provider = False
        state = None
        for index, line in enumerate(lines):
            header = re.fullmatch(r'([ \t]*)(?:gps|gnss) provider(?: \[mock\])?:', line, re.I)
            if not header:
                continue
            provider = True
            for child in lines[index + 1:]:
                if child.strip() and len(child) - len(child.lstrip()) <= len(header.group(1)):
                    break
                state = re.match(r'^\s*(?:mEnabled|enabled)=(true|false)\b', child)
                if state:
                    break
            break
        enabled = re.search(r'(?mi)^\s*location (?:enabled=|setting: )(true|false)\b', raw)
        print(f'gps_provider_listed={str(provider).lower()}')
        print(f'location_enabled={enabled.group(1).lower() if enabled else "unknown"}')
        print(f'gps_provider_enabled={state.group(1).lower() if state else "unknown"}')
        return 0
    if mode == 'clearkey':
        factory = bool(re.search(r'android\.hardware\.drm(?:\.IDrmFactory/|@[0-9.]+::IDrmFactory/)clearkey\b', raw, re.I))
        plugin = bool(re.search(r'(?mi)^\s*(?:plugin|vendor|description)\s*[:=]\s*.*\bclearkey\b', raw))
        print(f'clearkey_factory_listed={str(factory).lower()}\nclearkey_plugin_listed={str(plugin).lower()}')
        return 0 if factory or plugin else 1
    if mode == 'ui':
        # uiautomator appends a status message to its XML on stdout.
        start, end = raw.index('<hierarchy'), raw.index('</hierarchy>') + len('</hierarchy>')
        root = ET.fromstring(raw[start:end])
        parents = {child: parent for parent in root.iter() for child in parent}
        nodes = [n for n in root.iter('node') if n.get('package') == 'org.a9.parts'
                 and args[0] in (n.get('text'), n.get('content-desc'))]
        for node in nodes:
            while node is not None and node.get('clickable') != 'true':
                node = parents.get(node)
            if node is None or node.get('enabled') != 'true':
                continue
            x1, y1, x2, y2 = map(int, re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', node.get('bounds', '')).groups())
            if x2 > x1 and y2 > y1:
                print((x1 + x2) // 2, (y1 + y2) // 2)
                return 0
        return 1
    if mode == 'interactive':
        return 0 if re.search(r'mWakefulness=Awake\b', raw) else 1
    if mode == 'focus':
        return 0 if re.search(r'mCurrentFocus=.*org\.a9\.parts/[^\n]*SheetActivity', raw) else 1
    if mode == 'power':
        match = re.search(r'mWakefulness=(\w+)', raw)
        print(match.group(1) if match else 'UNKNOWN')
    elif mode in ('standby', 'standby_count'):
        # Match actual window headers only, not stale references elsewhere in dumpsys.
        if not re.search(r'Window #\d+ Window\{', raw):
            return 1
        count = len(re.findall(r'Window #\d+ Window\{[^\n]*\bA9 standby\}', raw))
        print(count if mode == 'standby_count' else int(bool(count)))
    elif mode == 'leds':
        values = raw.splitlines()
        if len(values) != 4 or not all(re.fullmatch(r'\d+', v) for v in values):
            return 1
        p, q, w, c = map(int, values)
        return 0 if all(0 <= v <= 2047 for v in (p, q, w, c)) and (w + c == 0 if args[0] == 'off' else w + c > 0) else 1
    elif mode == 'wifi':
        if not re.search(r'Wifi is (?:enabled|disabled)', raw, re.I):
            return 1
        enabled = bool(re.search(r'Wifi is enabled', raw, re.I))
        connected = enabled and bool(re.search(r'Wifi is connected to|Supplicant state:\s*COMPLETED', raw, re.I))
        print(f'enabled={"yes" if enabled else "no"}\nconnected={"yes" if connected else "no"}')
    elif mode == 'scans':
        # Only count MAC-shaped scan rows, never echo their contents (even malformed rows).
        count = len(re.findall(r'^\s*(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}\s', raw, re.M))
        print(f'scan_count={count}')
        return 0 if re.search(r'BSSID|no scan results', raw, re.I) else 1
    elif mode == 'ping':
        ok = bool(re.search(r'3 (?:packets )?transmitted,\s*3 (?:packets )?received', raw))
        print(f'ping_3_of_3={str(ok).lower()}')
        return 0 if ok else 1
    elif mode == 'http':
        match = re.match(r'HTTP/1\.[01] (\d{3})(?:\s|$)', raw)
        code = match.group(1) if match else 'UNKNOWN'
        print(f'http_status={code}')
        return 0 if code == '204' else 1
    elif mode == 'camera_help':
        # The only cmd media.camera invocation is help. No stream-opening subcommand.
        print(f'camera_cmd_help_available={str("camera" in raw.lower() and "Unknown" not in raw).lower()}')
    elif mode == 'cameras':
        match = re.search(r'Number of camera devices:\s*(\d+)', raw)
        print(match.group(1) if match else 'UNKNOWN')
    elif mode == 'codecs':
        names = [f'c2.v4l2.{coding}.{direction}' for coding in ('avc', 'hevc') for direction in ('decoder', 'encoder')]
        for name in names:
            print(f'{name}={"present" if name in raw else "absent"}')
        return 0 if all(name in raw for name in names) else 1
    elif mode == 'fastmixer':
        present = bool(re.search(r'FastMixer thread \S+ tid=[1-9][0-9]*', raw) and
                       re.search(r'FastMixer command=(?:COLD_IDLE|HOT_IDLE|MIX|WRITE|MIX_WRITE)\b', raw))
        print(f'FastMixer_present={str(present).lower()}')
        return 0 if present else 1
    elif mode == 'ringer':
        silent = all(re.search(rf'- mode \({owner}\)\s*=\s*SILENT', raw) for owner in ('internal', 'external'))
        print(f'ringer_silent={str(silent).lower()}')
        return 0 if silent else 1
    else:
        raise ValueError('unknown parser')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, ET.ParseError, AttributeError, OSError, struct.error, KeyError, TypeError, zlib.error):
        # No raw input in diagnostics, including a failed XML parse.
        sys.exit(1)

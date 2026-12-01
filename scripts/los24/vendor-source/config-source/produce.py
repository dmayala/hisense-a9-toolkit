#!/usr/bin/env python3
"""Pure source producer: public Git blobs and hash-pinned exported toolkit files."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import types
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


def blob(entry, los, a9):
    if entry['project'] == 'a9':
        # Exported toolkit trees need no .git or historical A9 commit object.
        relative = Path(entry['path'])
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('invalid toolkit source path')
        root = a9.resolve(strict=True)
        source = (root / relative).resolve(strict=True)
        if not source.is_relative_to(root) or not source.is_file():
            raise ValueError('toolkit source escapes public root')
        data = source.read_bytes()
    else:
        repo = los / entry['project']
        tree = subprocess.check_output(['git', '-C', str(repo), 'ls-tree', '-z',
                                        '--full-tree', entry['revision'], '--', entry['path']])
        records = tree.split(b'\0')
        if len(records) != 2 or records[-1] != b'' or b'\t' not in records[0]:
            raise ValueError('upstream source is not one exact Git entry')
        metadata, path = records[0].split(b'\t', 1)
        fields = metadata.split()
        if (len(fields) != 3 or fields[0] not in [b'100644', b'100755']
                or fields[1] != b'blob' or path.decode() != entry['path']):
            raise ValueError('upstream source is not a regular Git blob: ' + entry['role'])
        if fields[2].decode() != entry['git_blob']:
            raise ValueError('upstream Git blob identity differs: ' + entry['role'])
        data = subprocess.check_output(['git', '-C', str(repo), 'show',
                                        entry['revision'] + ':' + entry['path']])
    if sha(data) != entry['sha256']:
        raise ValueError('pinned source hash differs: ' + entry['role'])
    return data


def bluetooth(data):
    """Published build.py transform: disable only unsupported BLE broadcast."""
    root = ET.fromstring(data)
    for section, attr, value in [
            ('mixPorts', 'name', 'le audio broadcast output'),
            ('devicePorts', 'tagName', 'BLE Broadcast Out'),
            ('routes', 'sink', 'BLE Broadcast Out')]:
        parent = root.find(section)
        found = [n for n in parent if n.get(attr) == value]
        if len(found) != 1:
            raise ValueError('unexpected broadcast input shape: ' + section)
        parent.remove(found[0])
    ET.indent(root)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' +
            ET.tostring(root, encoding='unicode') + '\n').encode()


def legacy_assistant(volumes, tables):
    """Restore legacy Assistant aliases using existing public curve definitions.

    These four aliases are the only volume-policy base semantic differences.
    Remove the two newly unused Assistant references without reformatting tables.
    """
    root = ET.fromstring(volumes)
    for node in root.findall('volume'):
        if node.get('stream') == 'AUDIO_STREAM_ASSISTANT':
            category = node.get('deviceCategory')
            if category != 'DEVICE_CATEGORY_HEARING_AID':
                node.set('ref', 'DEFAULT_DEVICE_CATEGORY_SPEAKER_VOLUME_CURVE'
                         if category == 'DEVICE_CATEGORY_SPEAKER' else 'DEFAULT_MEDIA_VOLUME_CURVE')
    ET.indent(root)
    text = volumes.decode()
    volumes = (text[:text.index('<volumes>')] + ET.tostring(root, encoding='unicode') + '\n').encode()
    # Delete whole exact public reference elements, including their own comments.
    text = tables.decode()
    for name in ['DEFAULT_ASSISTANT_VOLUME_CURVE',
                 'DEFAULT_DEVICE_CATEGORY_HEADSET_ASSISTANT_VOLUME_CURVE']:
        start = text.index('    <reference name="' + name + '">')
        end = text.index('</reference>\n', start) + len('</reference>\n')
        text = text[:start] + text[end:]
    return volumes, text.encode()


# Explicit legacy front-camera output-size parameters, in advertised order.
FRONT_SIZES = [(1920, 1440), (1920, 1080), (1920, 960), (1600, 1200),
               (1440, 1080), (1280, 960), (1280, 720), (1024, 768),
               (800, 600), (720, 480), (640, 480), (640, 360),
               (352, 288), (320, 240), (176, 144)]


def front_tables(camera, format_grouped=False):
    """Expand public stream tables from compact legacy size/duration parameters.

    Existing per-size format order and input/raw entries stay intact. New sizes
    use the public 1920x1080 format pattern: 54, then 34/35/33. Minimum duration
    is 33331760 ns; JPEG stall duration is 6.5 ns/pixel. Existing special raw
    duration values stay intact, including the 2048x1536 raw/JPEG exception.
    """
    sizes = FRONT_SIZES[:]
    key = 'android.scaler.availableMinFrameDurations'
    if camera[key][:3] == ['54', '2048', '1536']:
        sizes.insert(0, (2048, 1536))
    for key in ['android.scaler.availableMinFrameDurations',
                'android.scaler.availableStallDurations',
                'android.scaler.availableStreamConfigurations']:
        values = camera[key]
        assert len(values) % 4 == 0
        rows = [values[i:i+4] for i in range(0, len(values), 4)]
        grouped = {}
        for row in rows:
            dims = (int(row[1]), int(row[2]))
            grouped.setdefault(dims, []).append(row)
        result = []
        if key.endswith('availableStallDurations'):
            for w, h in sizes:
                existing = grouped.get((w, h), [])
                if existing:
                    for row in existing:
                        # Legacy correction of the public 1024x768 JPEG stall.
                        if row[:3] == ['33', '1024', '768']:
                            row = row[:3] + [str(w*h*13//2)]
                        result.append(row)
                else:
                    result.append(['33', str(w), str(h), str(w*h*13//2)])
        else:
            suffix = '33331760' if key.endswith('availableMinFrameDurations') else 'OUTPUT'
            result.extend([['54', str(w), str(h), suffix] for w, h in sizes])
            if format_grouped and key.endswith('availableStreamConfigurations'):
                # The first logical camera advertises format blocks, while
                # physical cameras advertise size blocks. Preserve both orders.
                result.extend(row for row in rows if row[0] == '32')
                for fmt in ['35', '34', '33']:
                    result.extend(row for row in rows if row[0] == fmt and row[3] == 'INPUT')
                    # The public/legacy logical table omits 33 at 176x144.
                    result.extend([[fmt, str(w), str(h), 'OUTPUT'] for w, h in sizes
                                   if not (fmt == '33' and (w, h) == (176, 144))])
            else:
                for w, h in sizes:
                    existing = [row for row in grouped.get((w, h), []) if row[0] != '54']
                    result.extend(existing or [[fmt, str(w), str(h), suffix] for fmt in ['34', '35', '33']])
        camera[key] = [value for row in result for value in row]


def camera_config(data, name):
    config = json.loads(data)
    cameras = config if isinstance(config, list) else [config]
    for camera in cameras:
        # Do not introduce newer virtual-device metadata into the legacy config.
        assert camera.pop('android.info.deviceType') == ['VIRTUAL']
        for key in ['android.request.availableCharacteristicsKeys',
                    'android.request.availableResultKeys']:
            assert camera[key].count('1376262') == 1
            camera[key].remove('1376262')
    if name == 'emu_camera_back.json':
        assert config['android.request.availableDynamicRangeProfilesMap'] == ['2', '0', '0', '8192', '0', '0', '16384', '0', '0']
        config['android.request.availableDynamicRangeProfilesMap'] = ['2', '3', '0']
    if name == 'emu_camera_front.json':
        assert len(cameras) == 3
        first = cameras[0]
        assert first.pop('android.scaler.concurrentMultiResolutionFormats') == ['34']
        for key in ['android.request.availableRequestKeys', 'android.request.availableResultKeys']:
            assert first[key].count('1703940') == 1
            first[key].remove('1703940')
        for index, camera in enumerate(cameras):
            front_tables(camera, format_grouped=index == 0)
    return (json.dumps(config, indent=1) + '\n').encode()


def produce(los, a9, out):
    recipe = json.loads((HERE / 'source-map.json').read_text())
    # Acquire and verify all source inputs before writing generated outputs.
    src = {e['role']: blob(e, los, a9) for e in recipe['inputs']}
    notices = {e['role']: blob(e, los, a9) for e in recipe['notices']}
    declarations = {e['role']: blob(e, los, a9) for e in recipe['licensing']}
    etc = out / 'vendor/etc'
    etc.mkdir(parents=True, exist_ok=True)
    volumes, tables = legacy_assistant(src['audio_policy_volumes.xml'], src['default_volume_tables.xml'])
    (etc / 'audio_policy_volumes.xml').write_bytes(volumes)
    (etc / 'default_volume_tables.xml').write_bytes(tables)
    # Execute only the exact hash-pinned public transform; __main__ stays inert.
    module = types.ModuleType('pinned_volume_policy')
    exec(compile(src['volume-policy.py'], 'pinned-volume-policy.py', 'exec'), module.__dict__)
    module.stage(etc, etc)
    (etc / 'bluetooth_with_le_audio_policy_configuration_7_0.xml').write_bytes(
        bluetooth(src['bluetooth_with_le_audio_policy_configuration_7_0.xml']))
    for name in ['emu_camera_back.json', 'emu_camera_depth.json', 'emu_camera_front.json',
                 'boringssl_self_test.rc']:
        dest = out / recipe['outputs'][name]
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(camera_config(src[name], name) if name.startswith('emu_camera_') else src[name])
    for collection, dirname in [(notices, 'notices'), (declarations, 'license-declarations')]:
        directory = out / dirname
        directory.mkdir(exist_ok=True)
        for name, data in collection.items():
            (directory / name).write_bytes(data)
    outputs = {dest: sha((out / dest).read_bytes()) for dest in recipe['outputs'].values()}
    result = dict(kind='pure-source-generation', native_build=False, device_test=False,
                  source_map_sha256=sha((HERE / 'source-map.json').read_bytes()),
                  producer_sha256=sha(Path(__file__).read_bytes()), outputs=outputs,
                  notices={name: sha(data) for name, data in notices.items()})
    (out / 'generation.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--los', type=Path, required=True, help='local pinned public LOS checkout')
    parser.add_argument('--a9', type=Path, default=HERE.parents[3])
    parser.add_argument('--out', type=Path, required=True, help='pure generation output directory')
    args = parser.parse_args()
    print(json.dumps(produce(args.los, args.a9, args.out), indent=2))

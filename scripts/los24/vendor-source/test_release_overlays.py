# SPDX-License-Identifier: Apache-2.0
"""Finite image additions, actual white pixels and the one-rule policy boundary."""
import copy
from pathlib import Path
import struct
import subprocess
import unittest
import xml.etree.ElementTree as ET
import zlib

import assemble
import release_overlays as rro

H = Path(__file__).resolve().parent
ROOT = H.parents[2]


class ReleaseOverlays(unittest.TestCase):
    def test_only_two_regular_overlay_files_with_existing_label(self):
        catalog = assemble.load(H/'producer-catalog.json')
        selected = {n: r for n, r in catalog['files'].items()
                    if r.get('addition', {}).get('kind') == 'release-overlay'}
        ref = {'files': {'overlay': {'kind': 'directory'},
                         'overlay/A9Jack.apk': copy.deepcopy(rro.METADATA)}}
        actual = rro.additions(ref, catalog)
        self.assertEqual(set(actual), {n.removeprefix('vendor/') for n in rro.TARGETS})
        for change in ('path', 'label', 'mode', 'exists'):
            bad, old = copy.deepcopy(catalog), copy.deepcopy(ref)
            if change == 'path':
                bad['files']['vendor/bin/extra.apk'] = bad['files'].pop(next(iter(selected)))
            elif change == 'label':
                old['files']['overlay/A9Jack.apk']['xattrs'] = {}
            elif change == 'mode':
                old['files']['overlay/A9Jack.apk']['mode'] = '4755'
            else:
                old['files']['overlay/A9WhiteWallpaper.apk'] = rro.METADATA
            with self.assertRaises(ValueError):
                rro.additions(old, bad)

    def test_png_has_exact_dimensions_and_all_white_rgb_pixels(self):
        paths = sorted((H/'release-overlays/A9WhiteWallpaper/res').glob('drawable*/*.png'))
        self.assertEqual(len(paths), 3)
        first = paths[0].read_bytes()
        for path in paths:
            self.assertEqual(path.read_bytes(), first)
        self.assertEqual(first[:8], b'\x89PNG\r\n\x1a\n')
        pos, packed, header = 8, b'', None
        while pos < len(first):
            size = struct.unpack('>I', first[pos:pos+4])[0]
            kind = first[pos+4:pos+8]
            data = first[pos+8:pos+8+size]
            crc = struct.unpack('>I', first[pos+8+size:pos+12+size])[0]
            self.assertEqual(crc, zlib.crc32(kind+data) & 0xffffffff)
            if kind == b'IHDR':
                header = struct.unpack('>IIBBBBB', data)
            if kind == b'IDAT':
                packed += data
            pos += 12+size
        self.assertEqual(header, (824, 1648, 8, 2, 0, 0, 0))
        self.assertEqual(zlib.decompress(packed), (b'\0'+b'\xff'*(824*3))*1648)
        item = ET.parse(H/'release-overlays/A9WhiteWallpaper/res/values/drawables.xml').find('item')
        self.assertEqual((item.get('name'), item.text), ('default_lock_wallpaper', '@drawable/default_wallpaper'))

    def test_only_measured_bluetooth_fmq_allow_is_added(self):
        path = 'scripts/los24/vendor-source/integration/etc/selinux/vendor_sepolicy.cil'
        before = subprocess.check_output(['git', '-C', str(ROOT), 'show',
                    '8a4e2ff17967c7d96c56ea9b3792eeea5a8c4707:'+path], text=True)
        after = (ROOT/path).read_text()
        delta = ('; HFP/A2DP/LE software FMQs originate in this same hal_audio_default service.\n'
                 '(allow bluetooth_202504 a9ml_audio_memfd_file (file (read write getattr map)))\n')
        self.assertEqual(after.count(delta), 1)
        self.assertEqual(after.replace(delta, ''), before)
        canonical = (ROOT/'scripts/mainline/android/sepolicy/integration-audio-memfd.cil').read_text()
        self.assertIn(canonical, after)


if __name__ == '__main__':
    unittest.main()

#!/usr/bin/env python3
"""Check incremental HAL/tuning delivery without a camera or phone."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('camera_payload', HERE/'android/native-payload.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


class Payload(unittest.TestCase):
    def test_matching_hal_and_af_tuning_are_required_and_shipped(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            patchset = hashlib.sha256(b''.join(p.read_bytes() for p in sorted((HERE/'android/patches').glob('*.patch')))).hexdigest()
            (root/'.patched').write_text(patchset)
            names = ('lib64/a9-camera/libcamera.so', 'lib64/libcamera/ipa/ipa_soft_simple.so',
                     'libexec/libcamera/soft_ipa_proxy', 'lib64/hw/camera.default.so',
                     'share/libcamera/ipa/simple/s5k3l6.yaml')
            for name in names:
                p = root/'overlay'/name; p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b'fixture android_fdsan_set_error_level')
            self.assertEqual(set(m.verify(root)), set(names))
            for name in names[-2:]:
                p = root/'overlay'/name; p.unlink()
                with self.assertRaises(AssertionError): m.verify(root)
                p.write_bytes(b'fixture')


if __name__ == '__main__': unittest.main(verbosity=2)

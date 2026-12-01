#!/usr/bin/env python3
"""Full Mesa bundle selection tests, host files only; no vendor image builds."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('dogfood_builder', HERE/'build-dogfood-vendor.py')
b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)
vk = b.load('mesa_test_selector', HERE.parent/'android/gpu/vulkan.py')
STAGE = Path('/home/user/A9-build/mainline/dogfood-vulkan-mesa-20261027/out/mesa')
PROPS = b'ro.vendor.a9ml.gpu=1\nro.vendor.a9ml.retain=1\nro.hardware.vulkan=adreno\nuntouched=value\n'


def old_read(name):
    if name == 'build.prop': return PROPS
    raise AssertionError('selector read old vendor GL instead of stage: '+name)


def fixture(root):
    data = {n: ('new '+n).encode() for n in (*vk.GLES, vk.DRIVER)}
    data['lib64/libglapi.so'] = b'same-build companion'
    data['BUILDINFO'] = ('mesa mesa-26.2.5 '+vk.REVISION+' dirty=0\n').encode()
    for n,d in data.items():
        p = root/n; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(d)
    (root/'SHA256SUMS').write_text(''.join(hashlib.sha256(d).hexdigest()+'  ./'+n+'\n' for n,d in data.items()))
    return data


class MesaBundle(unittest.TestCase):
    def test_real_patched_bundle_reads_new_gallium_and_keeps_vulkan_on(self):
        files, removed, record = b.mesa_payload(STAGE, old_read)
        for p in (STAGE/'lib64').rglob('*'):
            if p.is_file(): self.assertEqual(files[str(p.relative_to(STAGE))],p.read_bytes())
        self.assertEqual(hashlib.sha256(files[vk.DRIVER]).hexdigest(),
                         '606c5a56517ce40a4515947270828c23ebd70a24845c6cc6144beb3a135010d6')
        self.assertIn(b'ro.hardware.vulkan=adreno\n',files['build.prop'])
        self.assertIn(b'untouched=value\n',files['build.prop'])
        self.assertTrue(set(vk.FEATURES).issubset(files))
        self.assertEqual(removed, vk.REMOVE)
        self.assertFalse(record['emergency_hide'])
        self.assertIn(vk.ANDROID_LINEAR_DIFF,record['buildinfo'])

    def test_companion_library_is_installed_and_corruption_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); data=fixture(root)
            files,_,_=b.mesa_payload(root,old_read)
            self.assertEqual(files['lib64/libglapi.so'],data['lib64/libglapi.so'])
            (root/'lib64/libglapi.so').write_bytes(b'mixed build')
            with self.assertRaises(AssertionError): b.mesa_payload(root,old_read)

    def test_missing_gallium_never_falls_back_to_old_vendor(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); fixture(root)
            p=root/'SHA256SUMS'
            p.write_text(''.join(l+'\n' for l in p.read_text().splitlines() if 'libgallium_dri.so' not in l))
            with self.assertRaises(AssertionError): b.mesa_payload(root,old_read)


if __name__ == '__main__': unittest.main(verbosity=2)

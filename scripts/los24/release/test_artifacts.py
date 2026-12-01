#!/usr/bin/env python3
"""Focused orchestration smoke: no actual debugfs/compiler/container commands."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import artifacts
import package


def varint(value):
    result = bytearray()
    while value > 127:
        result.append((value & 127) | 128)
        value >>= 7
    return bytes(result)+bytes([value])


def field(number, value):
    if isinstance(value, int):
        return varint(number << 3)+varint(value)
    return varint((number << 3) | 2)+varint(len(value))+value


class ArtifactSmoke(unittest.TestCase):
    def test_strict_policy_command_keeps_inputs_and_checks_neverallows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            policy = artifacts.load('fixture_strict_policy', artifacts.KIT/'scripts/mainline/release/boot-policy.py')
            inputs = {'a.cil': b'(typepermissive fixture)\n', 'b.cil': b';mapping\n'}
            commands = []
            def compiler(command, **kwargs):
                commands.append(command)
                Path(command[command.index('-o')+1]).write_bytes(b'compiler-fixture')
            with patch.object(policy.sp, 'run', side_effect=compiler):
                policy.compile_policy(inputs, root/'old-mode', root/'secilc')
                _, removed = policy.compile_policy(inputs, root/'strict-mode', root/'secilc', check_neverallows=True)
            self.assertIn('-N', commands[0])
            self.assertNotIn('-N', commands[1])
            self.assertEqual(removed, [])
            self.assertEqual((root/'strict-mode/0-a.cil').read_bytes(), inputs['a.cil'])

    def test_exact_policy_refuses_permissive_without_normalizing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # This is a policy-header fixture, not a native SELinux compile.
            # Exercise the real binary count reader with an injected compiler.
            policy = artifacts.load('fixture_policy', artifacts.KIT/'scripts/mainline/release/boot-policy.py')
            counter = policy.load_release()
            original = {'input.cil': b'(typepermissive fixture_domain)\n'}
            seen = []
            def compile_fixture(inputs, out, compiler, enforcing=False, check_neverallows=False):
                seen.append((dict(inputs), enforcing, check_neverallows))
                out.mkdir()
                data = struct.pack('<II', 0xf97cff8c, 8)+b'SE Linux'+struct.pack('<4I', 30, 0, 8, 0)
                data += struct.pack('<3I', 64, 0, 0)
                data += struct.pack('<3I', 64, 64, 1)+struct.pack('<IQ', 0, 1)
                (out/'policy').write_bytes(data)
                return data, []
            policy.collect = lambda sr,vr: original
            policy.compile_policy = compile_fixture
            with patch.object(artifacts, 'load', side_effect=[policy, counter]):
                with self.assertRaisesRegex(ValueError, 'permissive domains'):
                    artifacts.policy_payload(root/'system', root/'vendor', root/'compile', root/'secilc')
            self.assertEqual(seen, [(original, False, True)])

    def test_full_target_files_preserve_signed_members(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); images = root/'images'; images.mkdir()
            bodies = {'boot': b'boot', 'system': b'system', 'vendor': b'vendor',
                      'dtbo': Path('/share/build/los24-r131/recovery_dtbo.img').read_bytes()}
            for name, data in bodies.items():
                (images/(name+'.img')).write_bytes(data)
            hashes = {n: artifacts.sha(images/(n+'.img')) for n in bodies}
            artifacts.save(images/'assembly.json', {'images': hashes})
            native = root/'native.zip'
            signed = b'fixture signed bytes remain unchanged'
            with zipfile.ZipFile(native, 'w') as z:
                z.writestr('SYSTEM/app/Example/Example.apk', signed)
                z.writestr('META/apkcerts.txt', 'unchanged cert role metadata\n')
                z.writestr('META/misc_info.txt', 'build_type=user\nsuper_old=obsolete\nvirtual_ab=true\n')
                z.writestr('META/postinstall_config.txt', 'do not ship')
                z.writestr('IMAGES/system.img', bodies['system'])
                z.writestr('IMAGES/vbmeta.img', 'do not ship')
            args = argparse.Namespace(images=images, native_target_files=native, out=root/'package')
            def fake_rdump(command, log, cwd=None):
                dest = args.out/'vendor-config/etc/vintf'
                dest.mkdir(parents=True, exist_ok=True)
                (dest/'manifest.xml').write_text('<manifest/>')
                Path(log).write_text('fake debugfs rdump\n')
            with patch.object(artifacts, 'run', side_effect=fake_rdump), patch.object(artifacts, 'image_read', return_value=b'ro.vendor.build.type=user\n'):
                package.prepare(args)
            with zipfile.ZipFile(args.out/'rc1-target_files.zip') as z:
                self.assertEqual(z.read('SYSTEM/app/Example/Example.apk'), signed)
                self.assertEqual(z.read('META/apkcerts.txt'), b'unchanged cert role metadata\n')
                self.assertEqual(z.read('META/ab_partitions.txt'), b'boot\ndtbo\nsystem\nvendor\n')
                self.assertNotIn('IMAGES/vbmeta.img', z.namelist())
                self.assertNotIn('META/postinstall_config.txt', z.namelist())
                for name in ('boot', 'system', 'vendor'):
                    self.assertEqual(z.read('IMAGES/'+name+'.img'), bodies[name])
                self.assertEqual(z.read('IMAGES/dtbo.img'), bodies['dtbo']+bytes(4096-391))
                misc = package.kv(z.read('META/misc_info.txt').decode())
                self.assertEqual(misc['build_type'], 'user')
                self.assertEqual(misc['virtual_ab'], 'false')
                self.assertEqual(misc['dynamic_partition_list'], 'system vendor')
                self.assertNotIn('super_old', misc)
            # Completed preparation is idempotent and runs no image tool again.
            with patch.object(artifacts, 'run', side_effect=AssertionError('must reuse completed artifact')):
                package.prepare(args)

    def test_full_payload_contract_and_unsupported_partition(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bodies = {'boot': b'boot', 'dtbo': b'dtbo', 'system': b'system', 'vendor': b'vendor'}
            hashes = {n: hashlib.sha256(d).hexdigest() for n,d in bodies.items()}
            artifacts.save(root/'prepared.json', {'images': hashes, 'dtbo_payload_sha256': hashes['dtbo']})
            group = field(1, b'qti_dynamic_partitions')+field(2, 4*1024**3)+field(3, b'system')+field(3, b'vendor')
            dynamic = field(1, group)+field(2, 0)+field(3, 0)
            def make_payload(extra=False):
                rows = dict(bodies)
                if extra:
                    rows['persist'] = b'forbidden'
                manifest = field(12, 0)+field(15, dynamic)
                for name, data in rows.items():
                    info = field(1, len(data))+field(2, hashlib.sha256(data).digest())
                    part = field(1, name.encode())+field(7, info)+field(8, field(1, 0))
                    manifest += field(13, part)
                return struct.pack('>4sQQI', b'CrAU', 2, len(manifest), 0)+manifest
            def write_package(payload):
                props = {'FILE_SIZE': len(payload), 'FILE_HASH': package.base64.b64encode(hashlib.sha256(payload).digest()).decode(),
                         'METADATA_SIZE': len(payload), 'METADATA_HASH': package.base64.b64encode(hashlib.sha256(payload).digest()).decode()}
                with zipfile.ZipFile(root/'ota.zip', 'w') as z:
                    z.writestr('payload.bin', payload)
                    z.writestr('payload_properties.txt', package.serialize(props))
                    z.writestr('META-INF/com/android/metadata', 'ota-type=AB\npre-device=HLTE556N\n')
            write_package(make_payload())
            args = argparse.Namespace(out=root, otatools=Path('/fixture/tools'))
            calls = []
            def fake_tools(command, log, cwd=None):
                calls.append(list(map(str, command)))
                if Path(command[0]).name == 'delta_generator':
                    values = dict(str(x).split('=', 1) for x in command[1:])
                    for name, path in zip(values['--partition_names'].split(':'), values['--new_partitions'].split(':')):
                        Path(path).write_bytes(bodies[name])
                Path(log).write_text('synthetic transport tool\n')
            with patch.object(artifacts, 'run', side_effect=fake_tools):
                result = package.validate_payload(args, root/'ota.zip')
            self.assertEqual({r['name'] for r in result}, set(bodies))
            self.assertEqual(Path(calls[-1][0]).name, 'check_ota_package_signature')
            self.assertTrue(calls[-1][1].endswith('/security/testkey.x509.pem'))
            write_package(make_payload(extra=True))
            with patch.object(artifacts, 'run', side_effect=AssertionError('must reject before tooling')):
                with self.assertRaisesRegex(ValueError, 'unexpected partition'):
                    package.validate_payload(args, root/'ota.zip')
            for bad in (b'\x00', b'\x0a\x05x', b'\x80'*12):
                with self.assertRaises(ValueError):
                    package.wire(bad)


if __name__ == '__main__':
    unittest.main()

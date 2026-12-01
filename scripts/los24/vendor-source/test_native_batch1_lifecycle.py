# SPDX-License-Identifier: Apache-2.0
"""Owned source restoration fixtures; no actual build lock or container."""
import importlib.util
from pathlib import Path
import signal
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
sys.dont_write_bytecode=True
spec=importlib.util.spec_from_file_location('batch1_native',Path(__file__).parent/'audio-source/batch1_native.py')
native=importlib.util.module_from_spec(spec);spec.loader.exec_module(native)

class Lifecycle(unittest.TestCase):
    def test_partial_device_install_restores_original(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);device=root/'device';device.mkdir();snapshot=root/'snapshot';snapshot.mkdir();backup=root/'backup'
            original=native.DeviceSwap.identity(device)
            swap=native.DeviceSwap(device,snapshot,backup);rename=Path.rename;seen=[]
            def fail_second(path,target):
                seen.append(signal.getsignal(signal.SIGTERM))
                if path==snapshot:raise OSError('injected second rename failure')
                return rename(path,target)
            with mock.patch.object(Path,'rename',fail_second):
                with self.assertRaises(OSError):swap.install()
            self.assertEqual(seen,[signal.SIG_IGN,signal.SIG_IGN])
            swap.restore();self.assertEqual(native.DeviceSwap.identity(device),original)
            self.assertFalse(backup.exists());self.assertTrue(snapshot.exists())
            swap=native.DeviceSwap(device,snapshot,backup);swap.install();swap.restore()
            self.assertEqual(native.DeviceSwap.identity(device),original)

    def test_unowned_directory_refuses_restore(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);device=root/'device';device.mkdir();snapshot=root/'snapshot';snapshot.mkdir();backup=root/'backup'
            swap=native.DeviceSwap(device,snapshot,backup);swap.install()
            device.rename(root/'selected-retained');device.mkdir()
            with self.assertRaisesRegex(RuntimeError,'identity changed'):swap.restore()
            self.assertTrue(backup.exists())

    def test_terminal_container_precedes_all_source_restoration(self):
        calls=[]
        stack=SimpleNamespace(restore=lambda:calls.append('patch-reverse'))
        guard=SimpleNamespace(restore=lambda:calls.append('sourceguard-restore'))
        with self.assertRaisesRegex(RuntimeError,'terminal'):native.restore_sources(False,stack,guard)
        self.assertEqual(calls,[])
        native.restore_sources(True,stack,guard)
        self.assertEqual(calls,['patch-reverse','sourceguard-restore'])

if __name__=='__main__':unittest.main()

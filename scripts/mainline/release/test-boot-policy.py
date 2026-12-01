#!/usr/bin/env python3
"""Focused init-selector controls, with real-image replay handled by boot-policy.py."""
import importlib.util
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('policy_replay', HERE/'boot-policy.py')
b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)


class Selection(unittest.TestCase):
    def fixture(self):
        system, vendor = {}, {'etc/selinux/precompiled_sepolicy': b'binary'}
        for part, directory in [('plat', 'system'), ('system_ext', 'system/system_ext'),
                                ('product', 'system/product')]:
            name = part+'_sepolicy_and_mapping.sha256'
            system[directory+'/etc/selinux/'+name] = b'build-id\nignored second line'
            vendor['etc/selinux/precompiled_sepolicy.'+name] = b'build-id\n'
        return system, vendor

    def test_matching_first_lines_select_precompiled(self):
        system, vendor = self.fixture()
        self.assertEqual(b.select(system.get, vendor.get)[0], 'precompiled')

    def test_mismatch_or_one_missing_counterpart_forces_compile(self):
        system, vendor = self.fixture()
        name = 'etc/selinux/precompiled_sepolicy.product_sepolicy_and_mapping.sha256'
        vendor[name] = b'other-id\n'
        self.assertEqual(b.select(system.get, vendor.get)[0], 'compile')
        del vendor[name]
        self.assertEqual(b.select(system.get, vendor.get)[0], 'compile')
        del system['system/product/etc/selinux/product_sepolicy_and_mapping.sha256']
        self.assertEqual(b.select(system.get, vendor.get)[0], 'precompiled')

    def test_empty_ids_or_missing_binary_never_select_precompiled(self):
        system, vendor = self.fixture()
        del vendor['etc/selinux/precompiled_sepolicy']
        self.assertEqual(b.select(system.get, vendor.get)[0], 'compile')
        vendor['etc/selinux/precompiled_sepolicy'] = b'binary'
        vendor['etc/selinux/precompiled_sepolicy.plat_sepolicy_and_mapping.sha256'] = b'\n'
        self.assertEqual(b.select(system.get, vendor.get)[0], 'compile')


if __name__ == '__main__':
    unittest.main(verbosity=2)

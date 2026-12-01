#!/usr/bin/env python3
"""Comment-only fragment updates preserve settings; native changes stay rejected."""
from pathlib import Path
import importlib.util
import unittest
s=importlib.util.spec_from_file_location('kernel_reuse',Path(__file__).with_name('build14-kernel.py'))
m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Config(unittest.TestCase):
 def test_comments_and_blank_lines_only(self):
  self.assertEqual(m.config_settings(b'# old note\nCONFIG_A=y\n\n# CONFIG_B is not set\n'),m.config_settings(b'# corrected note\n\nCONFIG_A=y\n# CONFIG_B is not set\n'))
 def test_setting_changes_remain_visible(self):
  original=m.config_settings(b'CONFIG_A=y\n# CONFIG_B is not set\n')
  for changed in (b'CONFIG_A=n\n# CONFIG_B is not set\n',b'CONFIG_A=y\nCONFIG_B=y\n',b'CONFIG_A=y\n',b'CONFIG_A=y\nCONFIG_A=y\n# CONFIG_B is not set\n'):
   with self.subTest(changed=changed):self.assertNotEqual(original,m.config_settings(changed))
if __name__=='__main__':unittest.main(verbosity=2)

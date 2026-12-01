# SPDX-License-Identifier: GPL-2.0-only
import unittest
from common import dependency_failures


class ModuleDependencies(unittest.TestCase):
    def test_filename_hyphens_and_modinfo_name_underscores_resolve_both_directions(self):
        rows={'a9_eink.ko':{'name':'a9_eink','depends':'panel-hisense-hlte556n-eink'},
            'panel-hisense-hlte556n-eink.ko':{'name':'panel_hisense_hlte556n_eink','depends':None},
            'camera.ko':{'name':'camera','depends':'v4l2-async,v4l2_fwnode'},
            'v4l2-async.ko':{'name':'v4l2_async','depends':''},
            'v4l2-fwnode.ko':{'name':'v4l2-fwnode','depends':'v4l2_async'}}
        self.assertEqual(dependency_failures(rows),[])

    def test_real_missing_module_still_fails_and_is_not_r7_abi_waived(self):
        rows={'camera.ko':{'name':'camera','depends':'v4l2-async'},
            'different.ko':{'name':'v4l2_async_other','depends':None}}
        self.assertEqual(dependency_failures(rows),['camera.ko:unpackaged-dependency:v4l2-async'])

    def test_canonical_name_collision_and_missing_native_name_are_rejected(self):
        rows={'one.ko':{'name':'one-name','depends':None},
            'alias.ko':{'name':'one_name','depends':None},'bad.ko':{'name':None,'depends':None}}
        self.assertEqual(dependency_failures(rows),
            ['alias.ko:ambiguous-module-name:one_name','bad.ko:missing-module-name'])


if __name__=='__main__':unittest.main()

# SPDX-License-Identifier: Apache-2.0
import unittest
from abi_check import verify
from stage import relative

def obj(name, exports=(), imports=(), needed=()):
    return dict(path=name, soname=name, machine=183, **{'class':64},
                exports=list(exports), strong_undefined=list(imports), needed=list(needed))

class Checks(unittest.TestCase):
    def test_versioned_closure(self):
        self.assertEqual(verify([obj('consumer',imports=['foo@V1'],needed=['lib.so']),
                                 obj('lib.so',exports=['foo@@V1'])])['status'],'NATIVE_LINK_CLOSURE_PASS')
    def test_wrong_version_refuses(self):
        with self.assertRaises(ValueError):verify([obj('consumer',imports=['foo@V1']),obj('lib.so',exports=['foo@@V2'])])
    def test_missing_dependency_refuses(self):
        with self.assertRaises(ValueError):verify([obj('consumer',needed=['lib.so'])])
    def test_duplicate_soname_refuses(self):
        with self.assertRaises(ValueError):verify([obj('lib.so'),obj('lib.so')])
    def test_path_escape_refuses(self):
        for s in ('../source','/source','a//b','a/./b'):
            with self.assertRaises(ValueError):relative(s)

if __name__=='__main__':unittest.main()

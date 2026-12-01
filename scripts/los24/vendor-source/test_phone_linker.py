# SPDX-License-Identifier: Apache-2.0
import importlib.util
from pathlib import Path
import unittest
p=Path(__file__).resolve().parents[2]/'mainline/android/linker-namespace.py'
s=importlib.util.spec_from_file_location('phone_namespace_test',p);ns=importlib.util.module_from_spec(s);s.loader.exec_module(ns)
class Namespace(unittest.TestCase):
    def test_plugin_uses_service_section_and_each_parent_runpath_and_secure_env(self):
        cfg=ns.Config('dir.vendor=/vendor/bin\n[vendor]\nnamespace.default.isolated=true\nnamespace.default.search.paths=/vendor/lib64\nnamespace.default.permitted.paths=/vendor\n')
        root='/vendor/private/plugin.so';child='/vendor/private/child.so';leaf='/vendor/private/leaf.so'
        def row(path,needed,runpath=()):return dict(path=path,abi=(2,183),needed=needed,runpath=runpath)
        rows={root:row(root,['child.so'],['$ORIGIN']),child:row(child,['leaf.so']),leaf:row(leaf,[])}
        class FS:
            def locate(self,p):return (p,None,None,'file') if p in rows else None
        class Audit:
            fs=FS()
            def elf(self,p):return rows.get(p)
        r=ns.check(Audit(),cfg,root,executable='/vendor/bin/service')
        self.assertEqual(r['section'],'vendor');self.assertEqual(r['failures'][0]['needed'],'leaf.so')
        rows[child]['runpath']=['$ORIGIN']
        self.assertEqual(ns.check(Audit(),cfg,root,executable='/vendor/bin/service')['failures'],[])
        rows[root]['runpath']=[]
        self.assertTrue(ns.check(Audit(),cfg,root,['/vendor/private'],True,executable='/vendor/bin/service')['failures'])
        self.assertEqual(ns.check(Audit(),cfg,root,['/vendor/private'],False,executable='/vendor/bin/service')['failures'],[])
if __name__=='__main__':unittest.main()

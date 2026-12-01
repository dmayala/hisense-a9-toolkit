# SPDX-License-Identifier: Apache-2.0
import unittest
from kernel_bundle import dependency_closure

class Dependencies(unittest.TestCase):
    def test_direct_edges_expand_to_modules_dep_prerequisites(self):
        graph={'a.ko':{'b.ko'},'b.ko':{'c.ko'},'c.ko':set()}
        self.assertEqual(dependency_closure(graph),{'a.ko':{'b.ko','c.ko'},'b.ko':{'c.ko'},'c.ko':set()})
        self.assertEqual(graph['a.ko'],{'b.ko'})
    def test_cycle_and_foreign_module_refuse(self):
        for graph in [{'a':{'a'}},{'a':{'b'},'b':{'a'}},{'a':{'missing'}}]:
            with self.assertRaises(ValueError):dependency_closure(graph)

if __name__=='__main__':unittest.main()

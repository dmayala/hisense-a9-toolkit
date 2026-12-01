"""Five focused graph fixtures; no real LOS output tree reads."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import notice_graph as ng


class Graph(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base/'los'; self.root.mkdir()
        self.counter = 0

    def meta(self, name, body):
        path = self.root/'out'/name/'meta_lic'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('module_name: "'+name+'"\n'+body)
        return dict(original='out/'+name+'/meta_lic', path=path)

    def load(self, name):
        self.assertEqual(name, 'project/LICENSE')
        return dict(data=b'complete license\n', provenance=dict(project='project', revision='abc', blob='def'))

    def snap(self, roots, loader=None):
        self.counter += 1
        return ng.snapshot(self.root, self.base/('snapshot'+str(self.counter)), roots, loader or self.load)

    def test_static_closure(self):
        a = self.meta('a', 'license_texts: "project/LICENSE:attribution"\ndeps: { file: "out/b/meta_lic" }\nis_container: true\ninstall_map: { from_path: "a" container_path: "b" }')
        self.meta('b', 'license_conditions: "notice"\nlicense_texts: "project/LICENSE:attribution"')
        result = self.snap([a])
        self.assertEqual(result['status'], 'PASS')
        self.assertIn('no final vendor NOTICE or license approval', result['qualification'])
        self.assertEqual(set(result['nodes']), {'out/a/meta_lic', 'out/b/meta_lic'})
        license_row = next(iter(result['licenses'].values()))
        self.assertEqual(license_row['attribution'], 'attribution')
        output = self.base/'snapshot1'
        self.assertEqual((output/license_row['snapshot']).read_bytes(), b'complete license\n')
        self.assertEqual(json.loads((output/'graph.json').read_text())['status'], 'PASS')
        self.assertFalse(list(output.rglob('*NOTICE*')))

    def test_dynamic_skip_and_strict_unknown(self):
        a = self.meta('a', 'deps: { file: "out/absent/meta_lic" annotations: "dynamic" }')
        self.assertEqual(self.snap([a])['status'], 'PASS')
        a = self.meta('tool-user', 'deps: { file: "out/absent-tool/meta_lic" annotations: "toolchain" }')
        result = self.snap([a])
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(result['nodes']['out/tool-user/meta_lic']['skipped_toolchain'], ['out/absent-tool/meta_lic'])
        self.assertEqual(result['nodes']['out/tool-user/meta_lic']['static_deps'], [])
        for body in ('unknown: "x"', 'deps: { file: "out/b/meta_lic" annotations: "unexpected" }',
                     'module_types: bare', 'deps: { file: "out/b/meta_lic" mystery: true }',
                     'sources: "bad\\q"', 'module_types: "x" @'):
            with self.subTest(body=body), self.assertRaises(ValueError): self.snap([self.meta('a', body)])

    def test_missing_root_and_dependency(self):
        a = self.meta('a', 'deps: { file: "out/no_dep/meta_lic" }')
        result = self.snap([a, dict(original='out/no_root/meta_lic', path=self.root/'out/no_root/meta_lic')])
        self.assertEqual(result['status'], 'PENDING')
        self.assertEqual(result['missing'], [dict(kind='metadata', path='out/no_dep/meta_lic'), dict(kind='metadata', path='out/no_root/meta_lic')])
        a = self.meta('a', 'license_texts: "project/LICENSE"')
        def missing(_): raise FileNotFoundError()
        self.assertEqual(self.snap([a], missing)['missing'], [dict(kind='license_text', path='project/LICENSE')])

    def test_hash_drift_empty_and_forbidden(self):
        a = self.meta('a', 'license_texts: "project/LICENSE"')
        with self.assertRaises(ValueError): self.snap([dict(a, sha256='0'*64)])
        self.assertEqual(self.snap([dict(a, sha256=hashlib.sha256(a['path'].read_bytes()).hexdigest())])['status'], 'PASS')
        with self.assertRaises(ValueError): self.snap([a], lambda _: dict(data=b' \n', provenance={'pin': 'abc'}))
        for condition in ('proprietary', 'not_allowed'):
            with self.assertRaises(ValueError): self.snap([self.meta('a', 'license_conditions: "'+condition+'"')])

    def test_duplicates_cycles_and_path_scope(self):
        a = self.meta('a', 'deps: { file: "out/b/meta_lic" }\ndeps: { file: "out/b/meta_lic" }')
        self.meta('b', 'deps: { file: "out/a/meta_lic" }')
        result = self.snap([a, a])
        self.assertEqual(len(result['nodes']), 2)
        self.assertEqual(result['nodes']['out/a/meta_lic']['static_deps'], ['out/b/meta_lic'])
        other = self.base/'old-copy'; other.write_text('module_name: "different"')
        with self.assertRaises(ValueError): self.snap([a, dict(a, path=other)])
        for path in ('../escape/meta_lic', '/absolute/meta_lic', 'other-tree/a/meta_lic'):
            with self.assertRaises(ValueError): self.snap([self.meta('a', 'deps: { file: "'+path+'" }')])


if __name__ == '__main__': unittest.main()

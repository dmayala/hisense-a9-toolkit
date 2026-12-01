# SPDX-License-Identifier: Apache-2.0
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

import sys
sys.dont_write_bytecode = True
import closure
import collect_reads
import rebuild

HERE=Path(__file__).resolve().parent


class ClosureChecks(unittest.TestCase):
    def test_source_walk_finds_transitive_host_input_and_changed_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'start.py').write_text('import helper\n')
            (root/'helper.py').write_text('from pathlib import Path\np=Path("/home/example/A9-build/retained/input")\np.read_bytes()\n')
            result=closure.walk_sources(['toolkit:start.py'],{'toolkit':root})
            self.assertEqual(len(result['files']),2)
            self.assertTrue(result['external_literals']);self.assertTrue(result['dynamic_read_sites'])
            self.assertFalse(result['static_is_complete_runtime_proof'])
            before=closure.tree_identity(root)[0];(root/'helper.py').write_text('changed')
            self.assertNotEqual(before,closure.tree_identity(root)[0])

    def test_access_boundaries_reject_alias_escape_unknown_and_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);allowed=base/'allowed';allowed.mkdir();work=base/'fresh';work.mkdir()
            outside=base/'outside';outside.write_text('synthetic')
            alias=allowed/'alias';alias.symlink_to(outside)
            good=closure.check_accesses([{'path':str(allowed/'input')}],{'export':allowed},work)
            self.assertEqual(good['status'],'PASS')
            for events in ([{'path':str(outside)}],[{'path':str(alias)}],[{'unresolved':True}],[]):
                self.assertEqual(closure.check_accesses(events,{'export':allowed},work)['status'],'FAIL')
            bindings=base/'bindings.json';bindings.write_text('{}')
            command=[sys.executable,'-B',str(HERE/'rebuild.py'),'check-reads',
                '--bindings',str(bindings),'--events',str(base/'absent.json'),
                '--out',str(base/'out.json')]
            result=subprocess.run(command,text=True,capture_output=True)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('all five frozen public exports are required',result.stderr)

    def test_collector_tracks_child_cwd_and_canonical_fd_and_refuses_unknown(self):
        trace='''10 1.0 chdir("/inputs/source") = 0
10 2.0 clone(child_stack=NULL, flags=SIGCHLD) = 11
11 3.0 openat(AT_FDCWD, "alias", O_RDONLY) = 3</outside/actual>
11 4.0 fchdir(4</inputs/second>) = 0
11 5.0 newfstatat(AT_FDCWD, "header", {}, 0) = 0
'''
        result=collect_reads.normalize(trace,'/work','system')
        self.assertTrue(result['collector_complete'])
        paths=[r['path'] for r in result['events']]
        self.assertIn('/outside/actual',paths);self.assertIn('/inputs/second/header',paths)
        failed=collect_reads.normalize('10 1.0 renameat2(AT_FDCWD, "a", AT_FDCWD, "b", 0) = 0\n','/work','system')
        self.assertFalse(failed['collector_complete'])
        partial=collect_reads.normalize('10 1.0 openat(AT_FDCWD, "x", O_RDONLY <unfinished ...>\n','/work','system')
        self.assertFalse(partial['collector_complete'])

    def test_pins_real_preflight_and_no_unexplained_binary_font_patch(self):
        manifest=rebuild.load('manifest.json')
        self.assertEqual(closure.sha(HERE/'lineage-24-pinned.xml'),manifest['lineage_manifest']['sha256'])
        projects=ET.parse(HERE/'lineage-24-pinned.xml').getroot().findall('project')
        self.assertEqual(len(projects),1239)
        self.assertTrue(all(len(p.get('revision',''))==40 for p in projects))
        order=rebuild.load('patch-order.json');proof=rebuild.load('patch-preflight.json')
        self.assertEqual(len(order),7);self.assertFalse(proof['native_compilation_or_tuple_tested'])
        self.assertTrue(all(r['result']=='applies in declared order' for r in proof['results']))
        for row in order:
            if row['source'].startswith('recipe:'):
                path=closure.resolve(row['source'],{'recipe':HERE})
                self.assertEqual(closure.sha(path),row['sha256']);self.assertNotIn(b'GIT binary patch',path.read_bytes())
        self.assertEqual(manifest['owner']['selection_entries'],659)

    def test_source_plan_is_pinned_and_refuses_existing_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            work=Path(tmp)/'fresh'
            script=rebuild.source_plan(work,rebuild.load('manifest.json'))
            data=script.read_text()
            self.assertIn('fetch_sources.py',data);self.assertIn('USE_CCACHE=0',data)
            self.assertEqual(rebuild.load('manifest.json')['lineage_manifest']['repo_tool']['commit'],
                '338ddb7d83ea35d5aef94d3c5d95c74fa3845780')
            self.assertNotIn('/share/build/los24',data)
            subprocess.run(['bash','-n',str(script)],check=True)
            with self.assertRaises(ValueError):rebuild.source_plan(work,rebuild.load('manifest.json'))


if __name__=='__main__':unittest.main()

# SPDX-License-Identifier: Apache-2.0
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import audit_pins
import fetch_sources
import rebuild

HERE=Path(__file__).resolve().parent


class PublicSources(unittest.TestCase):
    def test_every_declared_pin_is_in_audit_and_health_has_public_base_and_patch(self):
        manifest=rebuild.load('manifest.json');rows=audit_pins.pins(HERE,manifest)
        self.assertEqual(len(rows),1246)
        android=[r for r in rows if r['id'].startswith('android:')];self.assertEqual(len(android),1239)
        health=next(r for r in android if r['id']=='android:packages/modules/HealthFitness')
        self.assertEqual(health['commit'],'a292a16a8ac82667b65d763c00fa935cc44e9925')
        self.assertEqual(health['url'],'https://android.googlesource.com/platform/packages/modules/HealthFitness')
        self.assertEqual(sum(r['project']=='packages/modules/HealthFitness' for r in rebuild.load('patch-order.json')),1)
        self.assertNotIn('e793a539cb2e62dc5131b9364a3702a65d9442c2',[r['commit'] for r in rows])

    def test_remote_proofs_do_not_confuse_transport_failure_with_nonpublic_pin(self):
        row={'id':'fixture','url':'https://example.invalid/project','commit':'1'*40,'ref':'refs/tags/release'}
        cases=[([(0,'1'*40+'\trefs/tags/release^{}\n','')],'PUBLIC'),
            ([(128,'','DNS failed')],'INCOMPLETE'),
            ([(0,'',''),(0,'',''),(128,'','upload-pack: not our ref '+'1'*40)],'UNREACHABLE'),
            ([(0,'',''),(0,'',''),(0,'',''),(0,'commit\n','')],'PUBLIC')]
        for replies,status in cases:
            with tempfile.TemporaryDirectory() as temporary,mock.patch.object(audit_pins,'git',side_effect=replies) as git:
                result=audit_pins.check(row,Path(temporary));self.assertEqual(result['status'],status)
                self.assertTrue(all(str(call.args[0][0]) in ('ls-remote','init') or str(call.args[0][0]).startswith('--git-dir=') for call in git.call_args_list))

    def test_all_rows_get_a_result_and_duplicate_pins_share_public_proof(self):
        rows=[{'id':str(i),'url':'https://example.invalid/'+str(i%2),'commit':str(i%2)*40} for i in range(3)]
        def check(row,out):return dict(row,status='PUBLIC' if row['id']=='2' else 'INCOMPLETE')
        with tempfile.TemporaryDirectory() as temporary,mock.patch.object(audit_pins,'pins',return_value=rows), \
             mock.patch.object(audit_pins,'check',side_effect=check) as checked,redirect_stdout(io.StringIO()):
            report=audit_pins.audit(HERE,{},Path(temporary),2)
        self.assertEqual(checked.call_count,2);self.assertEqual(report['checked'],3)
        self.assertEqual(report['status'],'FAIL');self.assertFalse(report['non_public_pins']);self.assertEqual(len(report['incomplete']),1)

    def test_upstreams_and_full_remote_audit_run_even_when_android_sync_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            work=Path(temporary);(work/'android/.repo/manifests').mkdir(parents=True)
            (work/'workspace.json').write_text(json.dumps({'manifest_sha256':fetch_sources.sha(HERE/'manifest.json')}))
            calls=[]
            def command(argv,log,cwd=None):
                calls.append(argv)
                if 'sync' in argv:raise ValueError('synthetic Android sync failure')
            with mock.patch.object(fetch_sources,'checkout') as checkout,mock.patch.object(fetch_sources,'run',side_effect=command), \
                 mock.patch.object(audit_pins,'audit',return_value={'status':'PASS'}) as audited,redirect_stdout(io.StringIO()):
                self.assertEqual(fetch_sources.fetch(work,HERE,2),1)
            self.assertEqual(checkout.call_count,5);audited.assert_called_once()
            self.assertEqual({call.args[-1] for call in checkout.call_args_list},{'repo-tool','linux','libcamera','mesa','libdrm'})
            self.assertTrue(any('sync' in cmd and '--no-clone-bundle' in cmd for cmd in calls))
            self.assertEqual(json.loads((work/'fetch-result.json').read_text())['errors'][0]['stage'],'android-sync')

    def test_resume_migrates_only_known_plan_and_reuses_downloaded_checkouts(self):
        manifest=rebuild.load('manifest.json')
        with tempfile.TemporaryDirectory() as temporary:
            work=Path(temporary);(work/'android').mkdir();(work/'android/downloaded').write_text('retain')
            (work/'workspace.json').write_text(json.dumps(manifest['workspace_migrations'][0]))
            (work/'fetch-sources.sh').write_text('old failed script\n')
            script=rebuild.source_plan(work,manifest,True)
            self.assertIn('fetch_sources.py',script.read_text());self.assertEqual((work/'android/downloaded').read_text(),'retain')
            self.assertTrue(list(work.glob('workspace-before-*.json')))
            (work/'workspace.json').write_text(json.dumps({'manifest_sha256':'unknown'}))
            with self.assertRaises(ValueError):rebuild.source_plan(work,manifest,True)
            source=work/'upstream';(source/'.git/objects/info').mkdir(parents=True)
            replies=[(0,'https://example.invalid/public\n',''),(0,'',''),(0,'1'*40+'\n','')]
            with mock.patch.object(audit_pins,'git',side_effect=replies),mock.patch.object(fetch_sources,'run') as run:
                fetch_sources.checkout(source,'https://example.invalid/public','1'*40,work,'source')
                run.assert_not_called()


if __name__=='__main__':unittest.main()

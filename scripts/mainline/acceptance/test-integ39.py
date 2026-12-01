#!/usr/bin/env python3
"""Boot diagnostic attribution, with inert snapshots and transport only."""
import copy
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('integ39_fake', HERE/'selftest.py')
fake = importlib.util.module_from_spec(spec); spec.loader.exec_module(fake)


def bootstrap(slot=1, size=117425):
    return (f'trace_begin {slot} 4 {size} 0\ntrace_section system_server\n'
            'trace_frame 1 android.view.SurfaceControl.nativeGetCompositionDataspaces\n'
            'trace_frame 1 com.android.server.display.DisplayManagerService.<init>\n'
            'trace_frame 1 com.android.server.SystemServer.startBootstrapServices\n'
            'trace_frame 1 com.android.server.SystemServer.run\n'
            'trace_frame 1 com.android.server.SystemServer.main\n'
            'trace_frame_limit 1\ntrace_end\n')


class Integ39(unittest.TestCase):
    setUp = fake.Tests.setUp

    def fixture(self, crash=False):
        s = fake.Fake(); original_native = s.native; original_shell = s.shell
        event = ('event 123.4 123 456 I am_crash : [0,111,com.google.android.apps.wellbeing,999,'
                 'Exception,Cannot access credential-protected data from direct boot PRIVATE]\n')
        state = dict(extra='', rc=0, missing=False, change=False)
        def native(source, **kwargs):
            if source == fake.sweep.ANR_TRACES:
                text = bootstrap()
                if s.rebooted: text = bootstrap(size=117840) + bootstrap(slot=2)
                text += state['extra']
                count = 2 if s.rebooted else 1
                return state['rc'], text + f'trace_files {count}\ntrace_errors 0\ntrace_truncated 0\n'
            return original_native(source, **kwargs)
        def shell(source, **kwargs):
            if source == fake.sweep.EVENTS:
                return (0, event+'crash_events 1\n') if crash and not s.rebooted else (0, 'crash_events 0\n')
            return original_shell(source, **kwargs)
        original_snapshot = s.snapshot
        def snapshot():
            d = original_snapshot()
            d.update(anrs=2 if s.rebooted else 1,
                     anrs_signature=2 if s.rebooted or state['change'] else 1)
            if state['missing']: d['anrs'] += 1
            return d
        for name, function in (('native',native),('shell',shell),('snapshot',snapshot)):
            p = patch.object(s, name, side_effect=function); p.start(); self.addCleanup(p.stop)
        p = patch.object(fake.sweep.sp, 'run', side_effect=AssertionError('real transport forbidden'))
        p.start(); self.addCleanup(p.stop)
        return s, state

    def test_boot_diagnostics_survive_reboot_without_becoming_incidents(self):
        s, _ = self.fixture()
        s.monitor(force=True); s.monitor(force=True)
        self.assertTrue(s.restart())
        s.monitor(force=True); s.finish_stability()
        row = s.results['A_stability']; d = row['evidence']
        self.assertEqual(row['status'], 'PASS')
        self.assertEqual(d['anr_files'], 2)
        self.assertEqual(d['bootstrap_dump_files'], 2)
        self.assertEqual(d['anr_events'], 0)
        self.assertEqual(d['crash_or_rotation_observations'], 2)
        self.assertEqual(d['boot_diagnostic_only_observations'], 2)
        self.assertEqual(d['failure_observations'], 0)
        self.assertEqual(d['reboot_artifact_changes'], 1)
        self.assertEqual(d['signature_changes'], dict(anrs=0,tombstones=0,crash_events=0))

    def test_integ39_wellbeing_crash_remains_failure_with_exact_cause(self):
        s, _ = self.fixture(crash=True)
        s.monitor(force=True); s.monitor(force=True); self.assertTrue(s.restart())
        s.finish_stability()
        row = s.results['A_stability']; d = row['evidence']
        self.assertEqual(row['status'], 'FAIL')
        self.assertEqual(d['failure_observations'], 1)
        self.assertEqual(d['boot_diagnostic_only_observations'], 1)
        self.assertEqual(d['anr_events'], 0)
        self.assertEqual(d['crash_events'], 1)
        self.assertEqual(d['crash_event_details'], {'com.google.android.apps.wellbeing':
                                                  [dict(boot=0,cause_code=3,count=1)]})
        self.assertNotIn('PRIVATE', str(d))

    def test_new_dump_at_final_observation_is_not_baselined_away(self):
        s, state = self.fixture()
        s.monitor(force=True); s.monitor(force=True)
        state['change'] = True
        s.finish_stability()
        d = s.results['A_stability']['evidence']
        self.assertEqual(s.results['A_stability']['status'], 'FAIL')
        self.assertEqual(d['signature_changes']['anrs'], 1)
        self.assertEqual(d['failure_observations'], 1)
        self.assertEqual(d['bootstrap_dump_files'], 0)

    def test_unknown_and_incomplete_inventories_do_not_get_exemption(self):
        for damage in ('primary', 'main', 'prefix', 'read', 'inventory'):
            with self.subTest(damage=damage):
                s = fake.Fake(); d = dict(snapshot_ok=1,anrs=1,tombstones=0,crash_events=0,
                                          anrs_signature=1,tombstones_signature=1,crash_signature=1)
                text = bootstrap()
                if damage == 'primary': text = text.replace('trace_section system_server','trace_section com.android.phone')
                if damage == 'main': text = text.replace('trace_frame 1 ', 'trace_frame 0 ')
                if damage == 'prefix': text = text.replace('117425 0\n','117425 1\n')
                rc = int(damage == 'read')
                count = 2 if damage == 'inventory' else 1
                with patch.object(s,'native',return_value=(rc,text+f'trace_files {count}\ntrace_errors 0\ntrace_truncated 0\n')):
                    s.collect_anr_evidence(force=True)
                with patch.object(s,'collect_anr_evidence'):
                    s.observe_stability_snapshot(d)
                self.assertEqual(d['bootstrap_dump_files'], 0)
                self.assertEqual(s.crashes-s.boot_diagnostic_only_observations, 1)

    def test_event_or_tombstone_still_vetoes_recognized_bootstrap_dump(self):
        s, _ = self.fixture()
        s.monitor(force=True); s.monitor(force=True)
        s.record_crash_events(['123.4 123 456 I am_anr : [0,111,system_server,999,PRIVATE]'])
        s.finish_stability()
        self.assertEqual(s.results['A_stability']['status'], 'FAIL')
        self.assertEqual(s.results['A_stability']['evidence']['anr_events'], 1)
        s = fake.Fake(); d = dict(snapshot_ok=1,anrs=1,tombstones=1,crash_events=0,
                                 anrs_signature=1,tombstones_signature=1,crash_signature=1)
        s.trace_inventory = s.record_trace_details(bootstrap(),0)
        s.trace_inventory_boot = 0; s.trace_inventory_ok = True
        with patch.object(s,'collect_anr_evidence'):
            s.observe_stability_snapshot(copy.deepcopy(d))
        self.assertEqual(s.boot_diagnostic_only_observations, 0)
        self.assertEqual(s.crashes, 1)


if __name__ == '__main__': unittest.main(verbosity=2)

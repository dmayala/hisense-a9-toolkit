#!/usr/bin/env python3
"""Inert regressions for integ31's missing diagnostics and duplicate verdicts."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module

drain = load('integ31_drain_fixture', HERE/'test-drain.py')
fake = load('integ31_sweep_fixture', HERE/'selftest.py')


class DrainDiagnostics(unittest.TestCase):
    def rejection(self, reason):
        clock = drain.Clock(); native = drain.Native(clock)
        native.context = {'counter_kind': 1}
        original = native.snapshot
        def snapshot():
            d = original(); ms = int(clock.t*1000)
            d.update(counter_sample_ms=ms, counter_elapsed_ms=ms, counter_wakeups=0)
            if clock.t >= 3600:
                if reason == 1: d['boot_ns'] -= 1  # End just short of the full hour.
                if reason == 2: d['charge_counter'] = 3000001
                if reason == 3: d['counter_sample_ms'] = ms*980//1000
            return d
        native.snapshot = snapshot; watch = drain.Watch(native)
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            result, restored = drain.m.measure(native, lambda *a: watch, out, 5000,
                                               clock.now, clock.sleep)
            self.assertTrue(restored); self.assertFalse(native.paused)
            self.assertEqual(result['measured'], 0)
            self.assertEqual(result['failed_phase'], 7)
            self.assertEqual(result['validation_error'], reason)
            endpoints = json.loads((out/'drain-samples.json').read_text())
            self.assertEqual(endpoints['samples'], 61)
            self.assertEqual((out/'drain-samples.json').stat().st_mode & 0o777, 0o600)
            self.assertEqual(result['elapsed_ms'], (endpoints['end']['boot_ns']-endpoints['start']['boot_ns'])//10**6)
            return result

    def test_clock_rejection_retains_endpoints(self):
        self.rejection(1)

    def test_counter_rejection_retains_delta(self):
        self.assertEqual(self.rejection(2)['charge_delta_uah'], -1)

    def test_coverage_rejection_retains_sampled_and_elapsed_time(self):
        d = self.rejection(3)
        self.assertEqual(d['counter_covered_ms'], 3528000)
        self.assertEqual(d['counter_elapsed_ms'], 3600000)


class RestartVerdict(unittest.TestCase):
    setUp = fake.Tests.setUp

    def test_offline_after_request_is_observation_loss_not_root_failure(self):
        s = fake.Fake(); original = s.shell
        def shell(source, **kw):
            if s.rebooted and source.startswith('cat /proc/sys/kernel/random/boot_id;'):
                return 1, 'error: device offline PRIVATE_DEVICE'
            return original(source, **kw)
        with patch.object(s, 'shell', side_effect=shell), \
                patch.object(fake.sweep.sp, 'run', side_effect=AssertionError('real transport forbidden')), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(s.restart())
        d = s.results['01_restart']['evidence']
        self.assertEqual(d['request_count'], 1)
        self.assertEqual(d['request_rc'], 0)
        self.assertEqual(d['boot_observation_missing'], 1)
        self.assertEqual(d['boot_probe_successes'], 0)
        self.assertGreater(d['boot_probe_offline'], 0)
        self.assertEqual(d['boot_probe_reads'], d['boot_probe_offline'])
        self.assertEqual(sum(c == ['FAKE_ADB', 'reboot'] for c in s.calls), 1)
        self.assertNotIn('PRIVATE_DEVICE', (s.out/'acceptance.json').read_text())

    def test_one_request_pending_then_final_health_verdict(self):
        for broken in (False, True):
            s = fake.Fake(); s.broken_health = broken
            with patch.object(fake.sweep.sp, 'run', side_effect=AssertionError('real transport forbidden')):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertTrue(s.restart())
                    self.assertEqual(s.results['01_restart']['status'], 'NOT_RUN')
                    self.assertEqual(s.results['01_restart']['evidence']['health_pending'], 1)
                    self.assertNotIn('01_restart FAIL', output.getvalue())
                    s.restart_health(True, True)
                self.assertEqual(s.results['01_restart']['status'], 'FAIL' if broken else 'PASS')
                self.assertNotIn('health_pending', s.results['01_restart']['evidence'])
                self.assertEqual(sum(c == ['FAKE_ADB', 'reboot'] for c in s.calls), 1)
                self.assertEqual(output.getvalue().count('01_restart '), 1)


class PersistentArtifacts(unittest.TestCase):
    setUp = fake.Tests.setUp

    def test_warm_reboot_compares_persistent_inventory_once(self):
        for added in (False, True):
            s = fake.Fake(); original = s.snapshot
            def snapshot():
                d = original()
                d.update(anrs=3 if added and s.rebooted else 2,
                         anrs_signature=2 if added and s.rebooted else 1)
                return d
            with patch.object(s, 'snapshot', side_effect=snapshot), patch.object(s, 'collect_anr_evidence'), \
                    patch.object(fake.sweep.sp, 'run', side_effect=AssertionError('real transport forbidden')), \
                    contextlib.redirect_stdout(io.StringIO()):
                s.monitor(force=True)
                self.assertEqual(s.crashes, 1)  # Initial ANRs must still fail.
                self.assertTrue(s.restart())
                self.assertEqual(s.crashes, 2 if added else 1)
                self.assertEqual(s.reboot_artifact_changes, int(added))
                self.assertEqual(s.signature_changes, dict(anrs=0, tombstones=0, crash_events=0))
                s.finish_stability()
                self.assertEqual(s.results['A_stability']['status'], 'FAIL')
                self.assertEqual(s.results['A_stability']['evidence']['reboot_artifact_changes'], int(added))

    def test_row_distinguishes_anr_events_from_retained_dump_files(self):
        s = fake.Fake(); original = s.snapshot
        def snapshot():
            d = original(); d.update(anrs=2, anrs_signature=1)
            return d
        event = '123.4 123 456 I am_anr : [0,111,com.android.phone,999,android.safetycenter.action.REFRESH_SAFETY_SOURCES PRIVATE]'
        with patch.object(s, 'snapshot', side_effect=snapshot), patch.object(s, 'collect_anr_evidence'), \
                contextlib.redirect_stdout(io.StringIO()):
            s.record_crash_events([event, event])
            # The same phone dump persists across the deliberate warm reboot;
            # system_server's bootstrap dump has supporting service sections.
            for boot in (0,1):
                s.evidence_boot = boot
                s.record_trace_details('trace_begin 1 4 67294 0\ntrace_section com.android.phone\ntrace_end\n', 0)
            s.record_trace_details('trace_begin 2 4 119614 0\ntrace_section system_server\ntrace_section servicemanager\ntrace_end\n', 0)
            s.monitor(force=True); s.monitor(force=True); s.finish_stability()
        row = s.results['A_stability']; d = row['evidence']
        self.assertEqual(row['status'], 'FAIL')  # Startup ANR remains a failure.
        self.assertEqual(d['anr_files'], 2)
        self.assertNotIn('anrs', d)
        self.assertEqual(d['anr_events'], 1)
        self.assertEqual(d['anr_event_details'], {'com.android.phone': [dict(boot=0,cause_code=2,count=1)]})
        self.assertEqual(d['anr_dump_subjects'], {'com.android.phone':1,'system_server':1})
        self.assertEqual(d['signature_changes']['anrs'], 0)
        self.assertNotIn('PRIVATE', json.dumps(d))


if __name__ == '__main__': unittest.main(verbosity=2)

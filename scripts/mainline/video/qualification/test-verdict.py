#!/usr/bin/env python3
"""Host-only qualification verdict regressions; no transports."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('verdict', HERE/'verdict.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
RESULT = ('HVENC_RESULT status=0 avc_frames=20 avc_eos=1 avc_named=1 hevc_frames=20 '
          'hevc_eos=1 hevc_named=1 encoder_named=1 surface_frames=30 encoded_frames=30 '
          'encoder_eos=1 muxer_ok=1 mp4_frames=30 duration_us=3000000 pts_span_us=2900000 '
          'roundtrip_frames=30 roundtrip_eos=1 roundtrip_named=1 bytes=40000')


class Verdict(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run = Path(self.temp.name)
        self.boots = [self.run/'boot-1', self.run/'boot-2']
        self.clean = dict(probe_seen=0, native_pass=0, diagnostics_ok=0,
                          firmware_timeouts=0, firmware_errors=0, firmware_watchdog_records=0,
                          kernel_splat_lines=0, record_limit_reached=0)
        for boot in self.boots:
            boot.mkdir()
            self.diagnostics(boot)
        self.host = dict(m.v.parse(RESULT, 0), qualification=1, attempted=1,
                         bundle_verified=1, slot_b=1, budget_ok=1, staged=1,
                         native_pass=1, host_mp4_ok=1, cleanup=1, cpu_read_requested=1,
                         cpu_read_applied=1, cpu_read_restored=1)
        self.evidence()

    def diagnostics(self, boot, **overrides):
        (boot/'hvenc-diagnostics.json').write_text(json.dumps(dict(self.clean, **overrides)))

    def evidence(self, status='PASS', **overrides):
        self.host.update(overrides)
        (self.run/'hvenc-qualification.json').write_text(json.dumps(self.host))
        (self.run/'acceptance.json').write_text(json.dumps({
            '18_hardware_encoder': dict(status=status, evidence=self.host)}))

    def test_no_probe_uses_passing_row(self):
        self.assertTrue(m.verdict(self.run, self.boots))

    def test_failed_missing_mismatched_or_incomplete_row_cannot_qualify(self):
        for status, change in (('FAIL', {}), ('NOT_RUN', {}), ('PASS', {'cleanup': 0}),
                               ('PASS', {'cpu_read_restored': 0}), ('PASS', {'encoded_frames': 0})):
            with self.subTest(status=status, change=change):
                original = dict(self.host)
                self.evidence(status, **change)
                self.assertFalse(m.verdict(self.run, self.boots))
                self.host = original
        self.evidence()
        (self.run/'hvenc-qualification.json').write_text('{"native_pass":1}')
        self.assertFalse(m.verdict(self.run, self.boots))

    def test_latest_captured_probe_supersedes_host_and_earlier_probe(self):
        self.diagnostics(self.boots[0], probe_seen=1, native_pass=1, diagnostics_ok=1)
        self.assertTrue(m.verdict(self.run, self.boots))
        self.diagnostics(self.boots[1], probe_seen=1)
        self.assertFalse(m.verdict(self.run, self.boots))

    def test_faults_in_unprobed_boot_and_before_later_success_stay_fatal(self):
        for key in ('firmware_timeouts', 'firmware_errors', 'firmware_watchdog_records',
                    'kernel_splat_lines', 'record_limit_reached'):
            with self.subTest(key=key):
                self.diagnostics(self.boots[0], **{key: 1})
                self.assertFalse(m.verdict(self.run, self.boots))
                self.diagnostics(self.boots[1], probe_seen=1, native_pass=1, diagnostics_ok=1)
                self.assertFalse(m.verdict(self.run, self.boots))
                self.diagnostics(self.boots[1])

    def test_missing_or_malformed_diagnostics_fail(self):
        self.assertFalse(m.verdict(self.run, []))
        self.diagnostics(self.boots[1], firmware_errors='0')
        self.assertFalse(m.verdict(self.run, self.boots))
        (self.boots[1]/'hvenc-diagnostics.json').unlink()
        with self.assertRaises(OSError):
            m.verdict(self.run, self.boots)


if __name__ == '__main__':
    unittest.main(verbosity=2)

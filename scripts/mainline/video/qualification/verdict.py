#!/usr/bin/env python3
"""Resolve saved probe evidence, or the encoder row when probe capture is absent."""
import argparse
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location('hvenc_validation', Path(__file__).with_name('validation.py'))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


def read(path):
    if path.is_symlink():
        raise ValueError('symlink evidence')
    return json.loads(path.read_text())


def verdict(run, boots):
    latest = None
    for boot in boots:
        d = read(boot/'hvenc-diagnostics.json')
        for key in ('probe_seen', 'native_pass', 'diagnostics_ok', 'firmware_timeouts',
                    'firmware_errors', 'firmware_watchdog_records', 'kernel_splat_lines',
                    'record_limit_reached'):
            if type(d.get(key)) is not int or d[key] < 0:
                return False
        # Faults anywhere in the retained boots remain fatal, even when that
        # boot has no qualification tag or a later probe succeeded.
        if any(d[key] for key in ('firmware_timeouts', 'firmware_errors',
                                 'firmware_watchdog_records', 'kernel_splat_lines',
                                 'record_limit_reached')):
            return False
        if d['probe_seen']:
            latest = d
    if not boots:
        return False
    if latest is not None:
        return latest['native_pass'] == 1 and latest['diagnostics_ok'] == 1
    # Log rotation/logger loss is not a failed encode. Use this run's actual
    # row, requiring its separately saved numeric evidence to agree exactly.
    host = read(run/'hvenc-qualification.json')
    row = read(run/'acceptance.json')['18_hardware_encoder']
    required = ('qualification', 'attempted', 'bundle_verified', 'slot_b', 'budget_ok',
                'staged', 'native_pass', 'host_mp4_ok', 'cleanup')
    return (isinstance(host, dict) and row['status'] == 'PASS'
            and row['evidence'] == host
            and all(type(x) is int for x in host.values())
            and all(host.get(key) == 1 for key in required)
            and host.get('cpu_read_restored', 1) == 1
            and (not host.get('cpu_read_requested') or host.get('cpu_read_applied') == 1)
            and v.passed(host))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run', type=Path, required=True)
    ap.add_argument('--boot', type=Path, action='append', required=True)
    a = ap.parse_args()
    try:
        ok = verdict(a.run, a.boot)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        ok = False
    print(f'HVENC_VERDICT passed={int(ok)}')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())

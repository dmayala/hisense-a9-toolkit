#!/usr/bin/env python3
"""Replay the old STATUS_7 bug against the current live-value host regression."""
import argparse
from pathlib import Path
import resource
import shutil
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
OLD = 'ad49031800230aa9955fcdf723ebbebece5e5312'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--log', type=Path, help='optional full expected-failure log')
args = parser.parse_args()
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
with tempfile.TemporaryDirectory(prefix='a9-old-status-') as tmp:
    stage = Path(tmp)
    (stage / 'battery').mkdir()
    shutil.copyfile(HERE.parent / 'pmi632-policy.h', stage / 'pmi632-policy.h')
    # Keep every current test dependency; only the status helper is old.
    for name in ('pmi632-battery.c', 'profile.h', 'policy.h',
                 'input-policy.h', 'test-status.py'):
        shutil.copyfile(HERE / name, stage / 'battery' / name)
    old = sp.check_output(['git', '-C', str(ROOT), 'show',
                          OLD + ':scripts/mainline/pmic/battery/status.h'])
    (stage / 'battery/status.h').write_bytes(old)
    result = sp.run([sys.executable, str(stage / 'battery/test-status.py')],
                    capture_output=True, text=True)
    if args.log:
        args.log.write_text(result.stdout + result.stderr)
    # Require a runtime assertion at the live CHARGING check. A missing
    # header/compiler failure must not be accepted as a negative result.
    expected = "Assertion `a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_CHARGING' failed."
    if result.returncode == 0 or expected not in result.stderr:
        raise RuntimeError('negative control missed the live CHARGING assertion:\n'
                           + result.stdout + result.stderr)
    print('PASS: old STATUS_7 helper fails the live CHARGING assertion after successful compilation')

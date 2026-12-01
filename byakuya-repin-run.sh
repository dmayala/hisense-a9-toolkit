#!/usr/bin/env bash
# Run explicitly with bash after review. Source edits and host C fixtures only.
# No kernel/module build, device access, network fetch, commit or image write.
set -euo pipefail

task_root=/home/user/A9-wt/byakuya-battery-transient-r9
toolchain=/share/build/los24-rc1g-toshiro-r9/offline-toolchain.nix
cd "$task_root"
export PYTHONDONTWRITEBYTECODE=1

# Materialize only the two battery sources from this worktree's pinned recipe,
# repair the refresh insertion, then regenerate its explicit delta and hashes.
# This does not depend on any earlier /tmp scratch file.
python3 - <<'PY'
import ast
import difflib
import hashlib
import json
from pathlib import Path
import subprocess as sp
import tempfile

root = Path.cwd()
recipe = root / 'scripts/mainline/kernel/rc1g'
patch = recipe / 'r9-hang-gauge.patch'
ledger_path = recipe / 'r9-hang-gauge.json'
record = json.loads(ledger_path.read_text())
sha = lambda data: hashlib.sha256(data).hexdigest()
if sha(patch.read_bytes()) != record['source_patch_sha256']:
    raise RuntimeError('current r9 patch does not match its ledger')

relative = 'drivers/a9-fix11/pmi632-battery.c'
drain_relative = 'drivers/a9-fix11/pmi632-drain.h'
inputs = {
    relative: root / 'scripts/mainline/pmic/battery/pmi632-battery.c',
    drain_relative: root / 'scripts/mainline/pmic/battery/pmi632-drain.h',
}
with tempfile.TemporaryDirectory(prefix='byakuya-repin-') as temporary:
    stage = Path(temporary)
    for name, source in inputs.items():
        data = source.read_bytes()
        if sha(data) != record['files'][name]['before_sha256']:
            raise RuntimeError('historical canonical baseline differs: ' + name)
        target = stage / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    command = ['git', '-C', str(stage), 'apply',
               '--include=drivers/a9-fix11/pmi632-battery.c',
               '--include=drivers/a9-fix11/pmi632-drain.h']
    sp.run([*command, '--check', str(patch)], check=True)
    sp.run([*command, str(patch)], check=True)
    for name in inputs:
        if sha((stage / name).read_bytes()) != record['files'][name]['after_sha256']:
            raise RuntimeError('effective source differs from current pin: ' + name)
    source = (stage / relative).read_text()

before = '''\tb->usb_sample_valid = !ret;
\tif (!ret) {
\t\tb->s = s;'''
after = '''\tb->usb_sample_valid = !ret;
\tif (ret && b->sample_fault)
\t\tb->fault = true;
\tif (!ret) {
\t\tb->sample_valid = true;
\t\tb->s = s;'''
if source.count(before) == 1:
    source = source.replace(before, after, 1)
elif source.count(after) != 1:
    raise RuntimeError('refresh insertion context differs; inspect before editing')

separator = 'diff --git a/drivers/clk/qcom/gdsc.c'
current_patch = patch.read_text()
if current_patch.count(separator) != 1:
    raise RuntimeError('r9 patch boundary differs')
unchanged_tail = separator + current_patch.split(separator, 1)[1]
delta = 'diff --git a/' + relative + ' b/' + relative + '\n'
delta += ''.join(difflib.unified_diff(
    inputs[relative].read_text().splitlines(True), source.splitlines(True),
    fromfile='a/' + relative, tofile='b/' + relative))
updated_patch = delta + unchanged_tail
record['files'][relative]['after_sha256'] = sha(source.encode())
record['source_patch_sha256'] = sha(updated_patch.encode())

# The preexisting gauge tests also compile reconciliation code using the new
# plausibility constant. Extract the production definition for every fixture.
test_path = recipe / 'test_r9.py'
test = test_path.read_text()
old = "piece(src, '/* Plausibility only:', '/* Optional known stock percentage') if actual_sample else ''"
new = "piece(src, '/* Plausibility only:', '/* Optional known stock percentage')"
if test.count(old) == 1:
    test = test.replace(old, new, 1)
elif test.count('body = ' + new) != 1:
    raise RuntimeError('host fixture constant context differs')
ast.parse(test)

# Check the complete revised battery patch against fresh canonical copies
# before publishing the new recipe hashes. Other r9 sections stay byte exact.
with tempfile.TemporaryDirectory(prefix='byakuya-repin-check-') as temporary:
    stage = Path(temporary)
    for name, canonical in inputs.items():
        target = stage / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(canonical.read_bytes())
    candidate = stage / 'candidate.patch'
    candidate.write_text(updated_patch)
    sp.run(['git', '-C', str(stage), 'apply',
            '--include=drivers/a9-fix11/pmi632-battery.c',
            '--include=drivers/a9-fix11/pmi632-drain.h', str(candidate)], check=True)
    for name in inputs:
        if sha((stage / name).read_bytes()) != record['files'][name]['after_sha256']:
            raise RuntimeError('repinned source differs: ' + name)

patch.write_text(updated_patch)
ledger_path.write_text(json.dumps(record, indent=2) + '\n')
test_path.write_text(test)
print('REPIN READY battery=' + record['files'][relative]['after_sha256'], flush=True)
print('REPIN READY patch=' + record['source_patch_sha256'], flush=True)
PY

# Use only the installed offline r9 toolchain. These tests compile host C
# excerpts with fake I/O; they never call kernel Kbuild or any device command.
cd "$task_root/scripts/mainline/kernel/rc1g"
nix-shell --pure --option substituters '' --option builders '' --option max-jobs 0 \
  "$toolchain" --run 'python3 -B -m unittest test_r9.R9.test_1_source_alias_and_release_policy test_r9.R9.test_3_unplugged_qg_accounting_and_rtc test_r9.R9.test_4_gap_stale_ocv_and_qualified_reseed test_r9.R9.test_6_transient_sample_recovery_and_hardware_latch -v'

git -C "$task_root" diff --check
printf '%s\n' 'BYAKUYA REPIN AND HOST REGRESSION PASS'

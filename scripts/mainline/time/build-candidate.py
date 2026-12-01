#!/usr/bin/env python3
"""Host-only time overlay: no mounts, target execution, keys or device tools."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def metadata(debug, image, name):
    """Compare timestamps/DAC/xattrs without disclosing attribute contents."""
    info = debug(image, 'stat /' + name)
    fields = {k: re.search(pattern, info).group(1) for k, pattern in {
        'mode': r'Mode:\s+([0-7]+)', 'uid': r'User:\s+(\d+)',
        'gid': r'Group:\s+(\d+)', 'links': r'Links:\s+(\d+)',
        **{t: r'\b' + t + r':\s+(0x[0-9a-f]+:[0-9a-f]+)'
           for t in ('atime', 'mtime', 'ctime', 'crtime')},
    }.items()}
    attrs = re.findall(r'^\s+([\w.]+) \(\d+\)', debug(image, 'ea_list /' + name), re.M)
    fields['xattrs'] = {n: hashlib.sha256(debug(image, 'ea_get /' + name + ' ' + n).encode()).hexdigest()
                       for n in attrs}
    return fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('base-vendor', 'system', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    base, system, out = args.base_vendor.resolve(), args.system.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    image = out / 'image/vendor.img'
    if image.exists() or (out / 'stage').exists():
        parser.error('candidate output already used')
    # Sparse copy size, plus a bounded policy/compiler scratch allowance.
    budget = base.stat().st_blocks * 512 + 64 * 1024**2
    if shutil.disk_usage(out).free < 15 * 1024**3 + budget:
        parser.error('need 15 GiB free plus sparse vendor and 64 MiB scratch')
    release = load('time_release', MAIN / 'release/build.py')
    policy = load('time_policy', MAIN / 'release/boot-policy.py')
    time = load('time_builder', HERE / 'build.py')
    before = {str(p): sha(p) for p in (base, system)}
    commit = sp.check_output(['git', '-C', HERE, 'rev-parse', 'HEAD'], text=True).strip()
    if sp.check_output(['git', '-C', HERE, 'status', '--porcelain']):
        parser.error('freeze the source worktree before building')
    read = lambda n: release.read(base, n)
    if b'vendor.a9.data.ready=1' not in read('etc/init/hw/init.hlte556n.rc'):
        parser.error('real wrapped-data handoff required')
    # Reproduce the live cache first: the time update must not accidentally
    # replace unrelated policy with an older bundled platform snapshot.
    inputs = policy.collect(lambda n: policy.image_read(system, n),
                            lambda n: policy.image_read(base, n))
    original, _ = policy.compile_policy(inputs, out / 'baseline-policy',
                                        policy.TOOLS / 'secilc', enforcing=True,
                                        disable_dontaudit=True)
    if original != read('etc/selinux/precompiled_sepolicy'):
        raise ValueError('paired SYSTEM does not reproduce the live policy cache')
    payload = time.stage(out / 'stage', read, system, base)
    overlay = out / 'overlay'
    for name, data in payload.items():
        dest = overlay / name
        dest.parent.mkdir(parents=True, exist_ok=True); dest.write_bytes(data)
    command = ['python3', '-B', str(MAIN / 'android/refresh-integrated-vendor.py'),
               '--overlay-only', '--base-vendor', str(base), '--overlay', str(overlay),
               '--out', str(image.parent)]
    (out / 'build-command.json').write_text(json.dumps(command, indent=2) + '\n')
    with (out / 'refresh.log').open('w') as log:
        sp.run(command, check=True, stdout=log, stderr=sp.STDOUT)
    if image.stat().st_size != base.stat().st_size:
        raise ValueError('time overlay must fit the existing vendor partition')
    for name, data in payload.items():
        assert release.read(image, name) == data, name
    assert release.metadata(image, time.BINARY)['label'] == 'u:object_r:a9_time_exec:s0'
    assert release.metadata(image, time.BINARY)['mode'] == '0755'
    # Verify every pre-existing regular payload, including private inputs, by
    # hash only. Never put firmware contents or identifiers into a report.
    old_files = set(release.meta.vendor_files(base))
    new_files = set(release.meta.vendor_files(image))
    added = new_files - old_files
    assert added == {time.BINARY, time.RC}
    assert not old_files - new_files
    changed = []
    for name in sorted(old_files):
        old, new = read(name), release.read(image, name)
        if old != new:
            assert name in payload, name
            changed.append(name)
        assert metadata(release.meta.debug, base, name) == metadata(release.meta.debug, image, name), name
    assert set(changed) == {'etc/selinux/vendor_file_contexts',
                            'etc/selinux/vendor_sepolicy.cil',
                            'etc/selinux/precompiled_sepolicy'}
    replay = policy.replay(system, image, out / 'policy-replay')
    assert replay['selection'] == 'precompiled' and replay['selected_permissive_domains'] == 0
    launch = load('time_policy_launch', HERE / 'check-policy.py').check(image, out / 'policy-launch')
    for p in (base, system):
        assert sha(p) == before[str(p)], 'immutable input changed'
    free = shutil.disk_usage(out).free
    assert free >= 15 * 1024**3
    result = dict(host_only=True, hardware_tested=False, source_commit=commit,
                  base=str(base), base_sha256=before[str(base)],
                  system=str(system), system_sha256=before[str(system)],
                  vendor=str(image), sha256=sha(image), image_bytes=image.stat().st_size,
                  added=sorted(added), changed=changed, removed=[],
                  other_regular_payloads_and_metadata_unchanged=True,
                  baseline_policy_reproduced=True, policy=replay, launch_policy=launch,
                  rtc_write=False, persist_write=False, qmi_required=False, free_bytes=free)
    (out / 'verification.json').write_text(json.dumps(result, indent=2) + '\n')
    (out / 'SHA256SUMS').write_text(result['sha256'] + '  image/vendor.img\n')
    (out / 'ROLLBACK.txt').write_text(
        'Host-built candidate only; no phone access or runtime qualification.\n'
        'Vendor-only change. Keep the current boot, SYSTEM and DTBO.\n'
        'Rollback vendor to the original image (no userdata wipe):\n' + str(base) +
        '\nSHA256 ' + before[str(base)] + '\n'
        'The service writes only /data/vendor/time/ats_1, ats_2 and ats_16 after Android clock steps.\n'
        'Rollback stops that service; offsets may remain as inert Qualcomm-compatible data.\n'
        'No PMIC RTC, physical persist, modem/EFS/NV or partition offset writes.\n'
        'Fresh data or an RTC reset needs network/manual time once before offline retention.\n')
    print('CANDIDATE ' + str(image) + '\nSHA256 ' + result['sha256'])


if __name__ == '__main__':
    main()

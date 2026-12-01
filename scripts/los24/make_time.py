#!/usr/bin/env python3
"""R54 offline time-only vendor derivative of the pinned R53 bundle."""
import argparse
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import make_a_ram as common
import make_persistent as persistent
import persistent_plan as plan
import timekeeping as time
import audit_time

SOURCE = Path('/home/user/A9-build/los24/kenpachi-r53/r53-img35-aidl-bootctl')
OUT = Path('/home/user/A9-build/los24/toshiro-r54')
PINS = {
    'boot-los24-a-persistent.img': 'dcf420b40ea1b293d24d635a3c2b681994b6bf4590f1e85035b6559a286d38d9',
    'vendor-los24-a-persistent.img': 'd27d7f9ce167a46559607f29c93ce92616517bf764a1b2cb9b9c6cad20ef5804',
    'vendor-los24-a-initialize.img': '0d1ddfc31c3c01dfb0ea847596a03d476884152ff162fa0164986635fa85207d',
    'dtbo.img': common.DTBO_PIN,
}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args(); out = a.out.resolve()
    if out.parent != OUT or out.exists() or not out.name.startswith('r54-'):
        ap.error('fresh r54-* child of '+str(OUT)+' required')
    if shutil.disk_usage(OUT).free < 18*1024**3:
        ap.error('15 GiB floor plus 3 GiB scratch required')
    _, manifest = plan.bundle(SOURCE, ready=True)
    for name, pin in PINS.items():
        if common.sha(SOURCE/name) != pin: raise ValueError('R53 pin differs: '+name)
    os.umask(0o077); out.mkdir()
    payload = time.build(out/'payload')
    tool = common.LOS/'out/host/linux-x86/bin/host_init_verifier'
    with (out/'init-verifier.log').open('w') as log:
        sp.run([str(tool), str(time.HERE/'init.a9-time.rc')], check=True, stdout=log, stderr=sp.STDOUT)
    for name in ('boot-los24-a-persistent.img', 'dtbo.img'):
        shutil.copyfile(SOURCE/name, out/name)
    meta = common.load('r54_meta', common.REPO/'scripts/mainline/android/refresh-integrated-vendor.py')
    verification = {}
    for name, profile, policy in [(plan.A_IMAGES['vendor_a'], 'mount-only', 'system-policy-check'),
                                  (plan.INIT_NAME, 'initialize', 'initializer-policy-check')]:
        base = SOURCE/name
        meta.vendor_files_cache = set(meta.vendor_files(base))
        candidate = persistent.apply_vendor(base, payload, set(), out/profile, meta, name,
                                            overrides=time.METADATA)
        # Reuse the exact R53 policy/VINTF/linkage inputs. No policy or HAL change.
        files = set(meta.vendor_files(candidate))
        if files != meta.vendor_files_cache: raise ValueError('unexpected file set')
        changed = []
        for path in sorted(files):
            before, after = common.read(base, path), common.read(candidate, path)
            if before != after:
                if path not in payload: raise ValueError('unrelated bytes changed: '+path)
                changed.append(path)
        if set(changed) != set(payload): raise ValueError('expected both time payload files changed')
        shutil.copytree(SOURCE/policy, out/policy)
        verification[profile] = dict(changed_files=changed, regular_files_compared=len(files),
            metadata={p: meta.metadata(candidate,p) for p in payload},
            inherited_policy_sha256=common.sha(out/policy/'policy'),
            unrelated_regular_file_bytes_equal=True, fsck='PASS',
            r53_tuple_evidence=str(SOURCE/'tuple-check/RESULT.json'),
            tuple_reuse_basis='Only static a9-time ELF and init RC differ; VINTF, policy, libraries, contexts, boot and SYSTEM byte-identical')
    result = copy.deepcopy(manifest)
    result.update(images={n: dict(sha256=common.sha(out/n), size=(out/n).stat().st_size) for n in PINS},
        parent_bundle=dict(path=str(SOURCE), images=PINS), phone_access=False,
        offline_ready=False, install_ready=False, runtime_qualified=False,
        pending=['R54 exact-policy time runtime audit pending'],
        qualification_pending=['Coordinator manual/network set, reboot and pre-network host comparison'],
        timekeeping=dict(protocol='rtc-relative-qcom-ats-r54', changed_files=sorted(payload),
            restore='synchronous post-fs-data after DE setup, before zygote',
            save='clock step, trusted 60s periodic and synchronous shutdown',
            files=['/data/vendor/time/ats_1', '/data/vendor/time/ats_2', '/data/vendor/time/ats_16'],
            rtc_writes=False, physical_persist_writes=False,
            source_commit=sp.check_output(['git','-C',common.REPO,'rev-parse','HEAD'],text=True).strip()))
    result['changed_files'] = sorted(set(result['changed_files']) | set(payload))
    (out/'verification.json').write_text(json.dumps(verification,indent=2)+'\n')
    (out/'MANIFEST.json').write_text(json.dumps(result,indent=2)+'\n')
    for name, record in result['images'].items():
        (out/(name+'.sha256')).write_text(record['sha256']+'  '+name+'\n')
    audit_time.audit(out, out/'time-policy-audit')
    # Static ELF introduces no new linker/APEX/VINTF dependency. The complete
    # byte comparison above proves those R53 inputs and policies unchanged.
    (out/'r53-tuple-check.json').write_bytes((SOURCE/'tuple-check/RESULT.json').read_bytes())
    result.update(offline_ready=False, install_ready=False,
                  pending=['Exact tuple VINTF and namespace/symbol checks pending'])
    (out/'MANIFEST.json').write_text(json.dumps(result,indent=2)+'\n')
    sp.run(['python3', '-B', str(common.REPO/'scripts/los24/check_persistent.py'),
        '--bundle', str(out), '--scratch', '/tmp/toshiro-'+out.name+'-tuple',
        '--checkvintf', '/tmp/kenpachi-r30-vintf/tool/checkvintf', '--publish'], check=True,
        stdout=(out/'tuple-check.log').open('w'), stderr=sp.STDOUT)
    result = json.loads((out/'MANIFEST.json').read_text())
    for name,pin in PINS.items():
        if common.sha(SOURCE/name)!=pin: raise ValueError('immutable R53 changed: '+name)
    print(json.dumps(dict(bundle=str(out), images=result['images'], runtime_qualified=False),indent=2))


if __name__ == '__main__': main()

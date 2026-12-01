#!/usr/bin/env python3
"""Host-only retaining development dogfood from frozen boot/vendor + LOS v8.

Keep development adb and original package signatures. Reuse the immutable GSI
by a verified absolute link instead of a redundant multi-GB copy. No phone I/O.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


r = load('release', HERE/'build.py')
retain = load('retaining', HERE/'retaining.py')
daily = load('daily_wifi', HERE/'daily-wifi.py')
idle = load('idle_wifi', HERE/'idle-wifi.py')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def changes(vendor):
    files = set(r.meta.vendor_files(vendor)); changed = {}
    hardware = 'etc/init/hw/init.hlte556n.rc'
    for path in sorted(files):
        if path.endswith('.rc') and '/init/' in path:
            old = r.read(vendor, path).decode(); new = retain.init_rc(old)
            if new != old:
                changed[path] = new.encode()
    old = r.read(vendor, 'build.prop').decode()
    dev = {'ro.debuggable':'1', 'ro.secure':'0', 'ro.adb.secure':'0',
           'ro.force.debuggable':'0', 'persist.sys.usb.config':'adb',
           'ro.vendor.a9ml.release':'0', 'ro.vendor.a9ml.retain':'1'}
    keep = [l for l in old.splitlines() if l.partition('=')[0] not in dev]
    changed['build.prop'] = ('\n'.join(keep)+'\n'+''.join(k+'='+v+'\n' for k,v in dev.items())).encode()
    # Retire the test console/fallback timer; the daily init migration below
    # keeps early adbd and the USB state/wake compatibility helper.
    changed['bin/a9ml-usb.sh'] = (HERE/'a9ml-usb-release.sh').read_bytes()
    watcher = 'bin/a9ml-eink.sh'
    changed[watcher] = idle.eink_watcher(r.read(vendor, watcher).decode()).encode()
    starter = 'bin/a9ml-wifi-session.sh'
    ctl = 'etc/a9-wifi/session/tools/coordinator-target.sh'
    changed[starter] = daily.starter(retain.wifi_starter(r.read(vendor, starter).decode())).encode()
    changed[ctl] = idle.controller(daily.controller(retain.wifi_controller(r.read(vendor, ctl).decode()))).encode()
    with tempfile.TemporaryDirectory(prefix='a9-daily-lifetime-') as temporary:
        binary = Path(temporary)/'a9-wifi-lifetime'
        idle.build(binary)
        changed['bin/a9-wifi-lifetime'] = binary.read_bytes()
    contexts = 'etc/selinux/vendor_file_contexts'
    text = r.read(vendor, contexts).decode()
    entry = '/vendor/bin/a9-wifi-lifetime u:object_r:a9_wifi_radio_exec:s0'
    if entry not in text.splitlines():
        text += '\n' + entry + '\n'
    changed[contexts] = text.encode()
    for path, render in (
        ('etc/init/init.a9ml-wifi.rc', retain.wifi_boot_rc),
        ('etc/init/init.a9ml-wifi-android.rc', daily.android_rc),
        ('bin/a9ml-wifi-android-start.sh', daily.android_starter),
        ('etc/init/init.a9ml-wifi-session.rc', daily.session_rc)):
        changed[path] = render(changed.get(path, r.read(vendor, path)).decode()).encode()
    usb = load('daily_usb_init', HERE.parent/'usb/stage-init-switching.py')
    changed.update(usb.payload(lambda name: changed[name] if name in changed else r.read(vendor, name)))
    conf = 'etc/a9-wifi/session/session.conf'
    text = r.read(vendor, conf).decode()
    assert len(re.findall(r'^seconds=\d+$', text, re.M)) == 1
    text = re.sub(r'^(?:ack_start|ack_risk|preliminary_sha256)=.*\n?', '', text, flags=re.M)
    changed[conf] = re.sub(r'^seconds=\d+$', 'seconds=0', text, flags=re.M).encode()
    sums = 'etc/a9-wifi/session/tools/SHA256SUMS'
    text = r.read(vendor, sums).decode()
    text, count = re.subn(r'^[0-9a-f]{64}(\s+coordinator-target.sh)$', digest(changed[ctl])+r'\1', text, flags=re.M)
    assert count == 1; changed[sums] = text.encode()
    manifest = 'etc/a9-wifi/session/manifest.json'
    data = json.loads(r.read(vendor, manifest)); data.update(mode='autonomous-daily', seconds=0, automatic_recovery=True, attended_review=False, trial_lifetime=False)
    for path in data['files']:
        data['files'][path] = digest(changed.get(path, r.read(vendor, path)))
    data['post_run_full_trace_audit'] = False
    data['syscall_tracing'] = False
    data['lifetime_owner'] = 'a9-wifi-lifetime (PTRACE_O_EXITKILL, no syscall stops)'
    data['diagnostic_files_max_before_rotation'] = 1048576
    changed[manifest] = (json.dumps(data, indent=2)+'\n').encode()
    # No boot deadline, beacon override, temporary wake lock or Android deadman.
    for path, payload in changed.items():
        if path.endswith('.rc'):
            for token in (b'a9ml_test_awake', b'stay_on_while_plugged_in', b'a9ml_deadman',
                          b'/sys/module/qcom_pon/parameters/beacon',
                          b'/sys/module/a9_boot_deadline/parameters/boot_completed'):
                assert token not in payload, (path, token)
    rc = changed.get(hardware, r.read(vendor, hardware))
    assert b'setprop external_storage.casefold.enabled false' in rc
    assert b'setprop external_storage.casefold.enabled true' not in rc
    assert b'external_storage.casefold.enabled=false\n' in changed['build.prop']
    assert b'start adbd' in rc and b'copy /vendor/etc/adb_keys /data/misc/adb/adb_keys' in rc
    assert b'/metadata/securize_disable' in rc
    for token in (b'service a9ml_metadata_mount ', b'service a9ml_wrapped_mount '):
        assert token in rc
    return changed, {'bin/a9ml-deadman.sh', 'bin/a9ml-ctl.sh'} & files


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ('boot', 'vendor', 'system', 'dtbo', 'out'):
        ap.add_argument('--'+name, type=Path, required=True)
    a = ap.parse_args(); os.umask(0o077)
    if a.out.exists():
        ap.error('fresh output required')
    profile = json.loads((HERE/'los-v8-trust.json').read_text())
    if r.sha(a.system) != profile['system_sha256']:
        ap.error('exact audited LOS v8 SYSTEM required')
    before = {n:r.sha(getattr(a,n)) for n in ('boot','vendor','system','dtbo')}
    for key, value in {'ro.debuggable':'1','ro.secure':'0','ro.adb.secure':'0',
                       'persist.sys.usb.config':'adb'}.items():
        text = r.read(a.system, 'system/build.prop').decode()
        assert key+'='+value in text.splitlines(), key
    budget = a.vendor.stat().st_size+a.boot.stat().st_size+128*1024**2
    if shutil.disk_usage(a.out.parent).free < 15*1024**3+budget:
        ap.error('15 GiB reserve plus actual new image/workspace budget required')
    a.out.mkdir(parents=True)
    changed, removed = changes(a.vendor)
    time = load('retaining_time', HERE.parent/'time/build.py')
    changed.update(time.stage(a.out/'time', lambda n: changed.get(n, r.read(a.vendor, n)),
                              a.system, a.vendor))
    work = a.out/'vendor'; work.mkdir()
    r.install(a.vendor, a.out/'vendor.img', changed, removed, work,
              new_templates={'etc/init/hw/init.a9.usb.rc': 'etc/init/hw/init.hlte556n.rc',
                             'bin/a9ml-usb-state': 'bin/a9ml-usb.sh',
                             'bin/a9-wifi-lifetime': 'bin/a9-wifi-sandbox',
                             time.BINARY: 'bin/a9ml-usb.sh',
                             time.RC: 'etc/init/hw/init.hlte556n.rc'})
    time.label(a.out/'vendor.img', work)
    assert r.metadata(a.out/'vendor.img', time.BINARY)['label'] == 'u:object_r:a9_time_exec:s0'
    assert r.read(a.out/'vendor.img', time.RC) == (time.HERE/'init.a9-time.rc').read_bytes()
    (a.out/'boot.img').write_bytes(retain.commandline(a.boot.read_bytes()))
    r.check_boot(a.out/'boot.img')
    shutil.copyfile(a.dtbo, a.out/'dtbo.img')
    # This image is deliberately not re-signed or rewritten; the daily LOS v8
    # already has the requested development properties and platform identity.
    (a.out/'system.img').symlink_to(a.system.resolve())
    policy = r.read(a.out/'vendor.img', 'etc/selinux/precompiled_sepolicy')
    assert r.permissive_count(policy) == 0
    for name in ('boot','vendor','system','dtbo'):
        assert r.sha(getattr(a,name)) == before[name], 'immutable input changed'
    sums = {n+'.img':r.sha(a.out/(n+'.img')) for n in ('boot','vendor','system','dtbo')}
    for n,h in sums.items():
        (a.out/(n+'.sha256')).write_text(h+'  '+n+'\n')
    (a.out/'SHA256SUMS').write_text(''.join(h+'  '+n+'\n' for n,h in sums.items()))
    result = dict(host_only=True, hardware_tested=False, retaining=True, development=True,
                  input_sha256=before, sha256=sums, system_link=str(a.system.resolve()),
                  platform_signer=profile['platform_certificate_sha256'],
                  changed=sorted(changed), removed=sorted(removed), policy_permissive_domains=0,
                  package_signatures='unchanged development input signatures',
                  kernel_ramdisk_dtb_bytes_unchanged=True, kernel_boot_deadline=0,
                  pon_beacon=0, android_deadman=False, test_wakelock=False,
                  wifi_session_seconds=0, wifi_automatic_recovery=True, wifi_trial_lifetime=False,
                  wifi_attended_review=False, test_slot_return=False)
    (a.out/'retaining-build.json').write_text(json.dumps(result, indent=2)+'\n')
    print('Retaining development dogfood assembled; host-only, no device access.')


if __name__ == '__main__':
    main()

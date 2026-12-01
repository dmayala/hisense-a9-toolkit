#!/usr/bin/env python3
"""Stage a vendor-only dev10 Wi-Fi readiness/scanning update, entirely offline.

The emitted vendor-overlay is input to refresh-integrated-vendor.py. The exact
SYSTEM is read for the Wi-Fi resources/idmap test and is never modified.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess as sp
import zipfile

HERE = Path(__file__).resolve().parent
BUILD = Path('/home/user/A9-build/mainline')
SOURCE = HERE.parent/'wifi/autojoin'
TOOLS = Path('/nix/store/iqyx3zkviyc1ik9snyhhw77aanc4b3zx-android-sdk-build-tools-36.0.0/libexec/android-sdk/build-tools/36.0.0')
JAVA = Path('/home/user/A9-build/tools/jdk21')
SDK = Path('/nix/store/ynv47k6r22z1x1062cyqvxyvxwmbv42h-android-sdk-platforms-36/libexec/android-sdk/platforms/android-36/android.jar')
KEY = BUILD/'agent-headphone-20261024/overlay.p12'
BASE_SHA = '2b516961fae42464e818c548469a4cca62438d91065ff61bdf0a6293146d36c5'
SYSTEM_SHA = '14525f4852a3c56f816a6de15fd45b93bdf390503b5c8e01b47b2ff6331ef793'
APEX_SHA = 'c60e514198a2512a69556486c0f16b7d7057b383e7b7943d69cb8c3538d455cd'
RESOURCES_SHA = 'f07d67d6371adfe1fb50209dc68a07b0d82626a3f747b0740a6144de14ce93a5'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def digest(data):
    return hashlib.sha256(data).hexdigest()


def payload(read, apk):
    daily = load('wifi_daily_update', HERE/'daily-wifi.py')
    ctl = 'etc/a9-wifi/session/tools/coordinator-target.sh'
    files = {ctl: daily.wlan_readiness(read(ctl).decode()).encode(),
             'overlay/A9Wifi.apk': apk,
             'bin/a9ml-wifi-scan-config.sh': (SOURCE/'a9ml-wifi-scan-config.sh').read_bytes(),
             'etc/init/init.a9ml-wifi-scan.rc': (SOURCE/'init.a9ml-wifi-scan.rc').read_bytes()}
    sums = 'etc/a9-wifi/session/tools/SHA256SUMS'
    text, count = re.subn(r'^[0-9a-f]{64}(\s+coordinator-target.sh)$',
                         digest(files[ctl])+r'\1', read(sums).decode(), flags=re.M)
    assert count == 1
    files[sums] = text.encode()
    manifest = 'etc/a9-wifi/session/manifest.json'
    data = json.loads(read(manifest))
    assert ctl in data['files']
    for path in data['files']:
        data['files'][path] = digest(files[path] if path in files else read(path))
    files[manifest] = (json.dumps(data, indent=2)+'\n').encode()
    return files


def build(base, system, out):
    release = load('wifi_boot_release', HERE/'build.py')
    assert release.sha(base) == BASE_SHA, 'exact immutable dev10 vendor required'
    assert release.sha(system) == SYSTEM_SHA, 'exact installed LOS v8 SYSTEM required'
    assert not out.exists(), 'fresh output directory required'
    assert KEY.is_file(), 'existing local development overlay signing key required'
    out.mkdir(parents=True)
    env = dict(os.environ, JAVA_HOME=str(JAVA), PATH=str(JAVA/'bin')+':'+os.environ['PATH'])
    def run(args, name, **kw):
        result = sp.run(list(map(str, args)), env=env, capture_output=True, text=True, **kw)
        (out/(name+'.log')).write_text(result.stdout+result.stderr)
        if result.returncode:
            raise RuntimeError(name+' failed; see '+str(out/(name+'.log')))
        return result.stdout
    apex = out/'wifi.apex'; apex.write_bytes(release.read(system, 'system/apex/com.android.wifi.apex'))
    assert release.sha(apex) == APEX_SHA
    with zipfile.ZipFile(apex) as archive:
        (out/'wifi.img').write_bytes(archive.read('apex_payload.img'))
    root = '/priv-app/ServiceWifiResources@BP4A.251205.006/ServiceWifiResources.apk'
    resources = out/'ServiceWifiResources.apk'
    run(['debugfs', '-R', f'dump {root} {resources}', out/'wifi.img'], 'resources-extract')
    assert release.sha(resources) == RESOURCES_SHA
    run([TOOLS/'aapt2', 'compile', '--dir', SOURCE/'res', '-o', out/'resources.zip'], 'overlay-compile')
    run([TOOLS/'aapt2', 'link', '-I', SDK, '--manifest', SOURCE/'AndroidManifest.xml',
         '-o', out/'unsigned.apk', out/'resources.zip'], 'overlay-link')
    apk = out/'A9Wifi.apk'
    run([TOOLS/'apksigner', 'sign', '--ks', KEY, '--ks-pass', 'pass:android', '--ks-key-alias',
         'overlay', '--out', apk, out/'unsigned.apk'], 'overlay-sign')
    run([TOOLS/'apksigner', 'verify', apk], 'overlay-verify')
    # Use the actual image's idmap2. Enforce WifiCustomization/vendor policy;
    # never bypass overlayable restrictions or patch the target resources.
    sysroot = BUILD/'adsp/d2-v8-20261017/system-image/system'
    manifest_root = BUILD/'adsp/review77/manifest-sysroot/system'
    qemu = '/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'
    idmap = out/'idmap2'; idmap.write_bytes(release.read(system, 'system/bin/idmap2')); idmap.chmod(0o700)
    libs = ':'.join(map(str, [sysroot/'lib64/bootstrap', sysroot/'lib64']))
    prefix = [qemu, '-L', '/', '-E', 'LD_LIBRARY_PATH='+libs,
              manifest_root/'bin/linker64', idmap]
    run([*prefix, 'create', '--target-apk-path', resources, '--overlay-apk-path', apk,
         '--idmap-path', out/'wifi.idmap', '--policy', 'vendor'], 'idmap-create')
    lookup = run([*prefix, 'lookup', '--idmap-path', out/'wifi.idmap', '--config', '',
                  '--resid', 'com.android.wifi.resources:bool/config_wifiSwPnoEnabled'], 'idmap-lookup')
    assert 'value=true' in lookup
    files = payload(lambda p: release.read(base, p), apk.read_bytes())
    overlay = out/'vendor-overlay'
    for name, data in files.items():
        target = overlay/name; target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(data)
    policy = load('wifi_boot_policy', HERE/'boot-policy.py')
    run([policy.TOOLS/'host_init_verifier', overlay/'etc/init/init.a9ml-wifi-scan.rc'], 'init-verify')
    for name in ['etc/a9-wifi/session/tools/coordinator-target.sh', 'bin/a9ml-wifi-scan-config.sh']:
        run([qemu, '-L', '/', '-E', 'LD_LIBRARY_PATH='+str(manifest_root/'lib64'),
             manifest_root/'bin/linker64', manifest_root/'bin/sh', '-n', overlay/name], Path(name).name+'-syntax')
    record = dict(host_only=True, hardware_tested=False, base_vendor_sha256=BASE_SHA,
                  system_sha256=SYSTEM_SHA, target_resources_sha256=RESOURCES_SHA,
                  source_commit=sp.check_output(['git','rev-parse','HEAD'],cwd=HERE,text=True).strip(),
                  source_sha256={str(p.relative_to(HERE.parent)):release.sha(p) for p in
                                 [Path(__file__), HERE/'daily-wifi.py', *sorted(SOURCE.rglob('*.xml')),
                                  SOURCE/'a9ml-wifi-scan-config.sh', SOURCE/'init.a9ml-wifi-scan.rc']},
                  payload_sha256={n:digest(d) for n,d in files.items()}, idmap_vendor_policy=True,
                  required_new_labels={'overlay/A9Wifi.apk':'u:object_r:vendor_overlay_file:s0',
                                       'bin/a9ml-wifi-scan-config.sh':'u:object_r:vendor_file:s0'})
    (out/'stage.json').write_text(json.dumps(record,indent=2)+'\n')
    (out/'SHA256SUMS').write_text(''.join(digest(d)+'  vendor-overlay/'+n+'\n' for n,d in files.items()))
    print('PASS host-only Wi-Fi payload, vendor-policy idmap, Android shell syntax and init verification')
    return record


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ['base-vendor', 'system', 'out']: ap.add_argument('--'+name, type=Path, required=True)
    a = ap.parse_args(); build(a.base_vendor, a.system, a.out)

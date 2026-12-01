#!/usr/bin/env python3
"""Host-only retaining vendor update: private E Ink firmware and stock boot HAL.

Apply to an existing retaining dogfood vendor. Keep its autonomous Wi-Fi, USB
wake module, time service, Data layout and image size. No phone I/O or mounts.
Firmware inputs and resulting images stay local and must never enter git.
"""
import argparse
import importlib.util
import hashlib
import gzip
import re
import json
import os
from pathlib import Path
import shutil
import subprocess as sp

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent
BUILD = Path('/home/user/A9-build/mainline')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def mesa_payload(mesa, read):
    """Install the whole matching GL/Turnip stage before running its selector."""
    mesa = Path(mesa)
    vk = load('dogfood_vulkan', MAIN/'android/gpu/vulkan.py')
    manifest = (mesa/'SHA256SUMS').read_bytes()
    files = {}
    for line in manifest.decode().splitlines():
        digest, name = line.split(maxsplit=1); name = name.lstrip('*')
        if name.startswith('./'): name = name[2:]
        assert not Path(name).is_absolute() and '..' not in Path(name).parts
        if name.startswith('lib64/'):
            data = (mesa/name).read_bytes()
            assert hashlib.sha256(data).hexdigest() == digest, name
            files[name] = data
    # EGL/GLES wrappers can be unchanged while Gallium changes. The selector
    # must inspect this complete new bundle, never GL bytes from the old image.
    selected, removed = vk.payload(lambda n: files[n] if n in files else read(n), mesa=mesa)
    assert selected, 'Mesa update requires ro.vendor.a9ml.gpu=1'
    files.update(selected)
    record = dict(stage=str(mesa.resolve()), manifest_sha256=hashlib.sha256(manifest).hexdigest(),
                  buildinfo=(mesa/'BUILDINFO').read_text(),
                  installed_libraries_sha256={n:hashlib.sha256(d).hexdigest()
                                              for n,d in files.items() if n.startswith('lib64/')},
                  vulkan='adreno', emergency_hide=False)
    return files, removed, record


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--base-vendor', type=Path, required=True)
    ap.add_argument('--system', type=Path, required=True, help='exact installed system-as-root image')
    ap.add_argument('--firmware', type=Path, required=True, help='private hisense directory')
    ap.add_argument('--usb-build', type=Path, required=True, help='validated current USB compatibility build directory')
    ap.add_argument('--mesa', type=Path, help='complete same-build GLES/Gallium/Turnip stage')
    ap.add_argument('--kernel', type=Path, default=BUILD/'integ-20261027-43')
    ap.add_argument('--stock', type=Path, default=BUILD/'android/ref/vendor_a.img')
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args(); os.umask(0o077)
    if a.out.exists():
        ap.error('fresh output directory required')
    r = load('dogfood_release', HERE/'build.py')
    prepare = load('dogfood_policy', MAIN/'credentials/prepare-vendor.py')
    boot = load('dogfood_boot', MAIN/'boot-control/config.py')
    refresh = load('dogfood_refresh', MAIN/'android/refresh-integrated-vendor.py')
    boot_policy = load('dogfood_boot_policy', HERE/'boot-policy.py')
    base_sha = r.sha(a.base_vendor)
    props = r.read(a.base_vendor, 'build.prop').splitlines()
    assert b'ro.vendor.a9ml.retain=1' in props, 'retaining base required'
    assert shutil.disk_usage(a.out.parent).free > 15*1024**3+a.base_vendor.stat().st_size
    a.out.mkdir(parents=True)
    read = lambda name: r.read(a.base_vendor, name)
    payload = boot.payload(read, lambda name: r.read(a.stock, name))
    payload.update(boot.interfaces(prepare.VNDK_APEX, a.out))
    time = load('dogfood_time', MAIN/'time/build.py')
    payload.update(time.payload(a.out/'time', lambda n: payload[n] if n in payload else read(n)))
    # Use the image actually paired with this vendor, rather than the older
    # bundled platform snapshot. Include init's optional genfs/compat inputs.
    policy = a.out/'policy'
    payload.update(boot_policy.build_policy(a.system, a.base_vendor, policy,
        (MAIN/'boot-control/boot-control.cil').read_bytes() + b'\n' +
        (MAIN/'time/time.cil').read_bytes(), prepare.TOOLS/'secilc'))
    for dest, source in {
        'bin/a9ml-eink.sh': MAIN/'android/vendor/bin/a9ml-eink.sh',
        'bin/a9ml-wifi-firmware.sh': MAIN/'wifi/a9ml-wifi-firmware.sh',
        'etc/init/init.a9ml-eink.rc': MAIN/'android/vendor/etc/init/init.a9ml-eink.rc',
    }.items():
        data = source.read_bytes()
        if dest.endswith('.rc'):
            data = refresh.keep_service_contexts(data, read(dest))
        payload[dest] = data
    usb = json.loads((a.usb_build/'build.json').read_text())
    module = a.usb_build/'a9-usb-compat.ko'
    assert usb['source_sha256'] == r.sha(MAIN/'usb/a9-usb-compat.c')
    assert usb['module_sha256'] == r.sha(module)
    assert read('lib/modules/kernel-image.sha256').strip().decode() == r.sha(a.kernel/'Image.gz')
    abi = load('dogfood_module_abi', MAIN/'pmic/battery/module-payload.py')
    exports = {s[1]:int(s[0],16) for line in (a.kernel/'Module.symvers').read_text().splitlines()
               if len(s:=line.split()) >= 4}
    imports = abi.imports(module)
    assert imports and all(exports.get(n) == crc for n,crc in imports.items())
    release = re.search(rb'Linux version ([^ ]+)', gzip.decompress((a.kernel/'Image.gz').read_bytes())).group(1)
    assert b'vermagic='+release+b' ' in module.read_bytes()
    payload['lib/modules/a9-usb-compat.ko'] = module.read_bytes()
    payload['bin/a9ml-usb.sh'] = (HERE/'a9ml-usb-release.sh').read_bytes()
    for name in ['a9-waveform.bin', 'a9-ctrl-template.bin']:
        data = (a.firmware/name).read_bytes()
        assert data, 'empty private firmware: '+name
        payload['firmware/hisense/'+name] = data
    mesa_record = None
    if a.mesa:
        mesa_files, removed, mesa_record = mesa_payload(a.mesa, read)
        # Dev5 already removed the CF bootstrap APEX. Keep that absence rather
        # than silently restoring it or changing the shared refresh recipe.
        for name in removed:
            assert 'Inode:' not in refresh.debug(a.base_vendor, 'stat /'+name), name+' must remain absent'
        payload.update(mesa_files)
    usb_init = load('daily_usb_init', MAIN/'usb/stage-init-switching.py')
    payload.update(usb_init.payload(lambda name: payload[name] if name in payload else read(name)))
    expected_props = payload.get('build.prop', read('build.prop'))
    overlay = a.out/'overlay'
    for name, data in payload.items():
        dest = overlay/name; dest.parent.mkdir(parents=True, exist_ok=True); dest.write_bytes(data)
    sp.run(['python3', '-B', MAIN/'android/refresh-integrated-vendor.py',
        '--base-vendor', a.base_vendor, '--overlay-only', '--overlay', overlay,
        '--out', a.out/'image'], check=True)
    image = a.out/'image/vendor.img'
    assert r.read(image, 'build.prop') == expected_props, 'overlay changed unexpected properties'
    assert image.stat().st_size == a.base_vendor.stat().st_size, 'vendor-only update must fit existing partition'
    assert r.metadata(image, boot.SERVICE)['label'] == 'u:object_r:hal_bootctl_default_exec:s0'
    assert r.metadata(image, time.BINARY)['label'] == 'u:object_r:a9_time_exec:s0'
    for name, data in payload.items():
        assert r.read(image, name) == data, 'payload readback: '+name
    assert r.permissive_count(r.read(image, 'etc/selinux/precompiled_sepolicy')) == 0
    # Replace the old compile-success-only check with init's actual selector
    # plus its exact fallback compile. A matching cache must be selected here:
    # the upstream GSI fallback still contains permissive declarations.
    policy_replay = boot_policy.replay(a.system, image, a.out/'policy-replay')
    assert policy_replay['selection'] == 'precompiled'
    assert policy_replay['selected_permissive_domains'] == 0
    assert policy_replay['selected_sha256'] == r.sha(policy/'policy')
    assert r.sha(a.base_vendor) == base_sha, 'immutable base changed'
    with (a.out/'fsck.log').open('w') as log:
        sp.run(['e2fsck', '-fn', image], stdout=log, stderr=sp.STDOUT, check=True)
    target = a.out/'vendor.img'; image.rename(target)
    digest = r.sha(target)
    (a.out/'vendor.img.sha256').write_text(digest+'  vendor.img\n')
    (a.out/'SHA256SUMS').write_text(digest+'  vendor.img\n')
    result = dict(host_only=True, hardware_tested=False, base_vendor_sha256=base_sha,
        source_commit=sp.check_output(['git','-C',HERE,'rev-parse','HEAD'],text=True).strip(),
        vendor_sha256=digest, vendor_bytes=target.stat().st_size,
        payload_sha256={n:hashlib.sha256(d).hexdigest() for n,d in payload.items()},
        boot_control_commit='bc8fe587ee4bd0d3da22104d7a4f42ef5970b33c',
        auto_open=dict(retain=1, ready=1, bins='0-13', hv_hold='default', fault_watch=True),
        usb_wake=dict(source_sha256=usb['source_sha256'], module_sha256=usb['module_sha256'], imports_checked=len(imports), vermagic_verified=True),
        mesa=mesa_record, policy_permissive_domains=0,
        policy_recipe=json.loads((policy/'build-policy.json').read_text()), policy_replay=policy_replay)
    (a.out/'vendor-build.json').write_text(json.dumps(result,indent=2)+'\n')
    # Keep only the final image plus receipts, not duplicate private payloads.
    shutil.rmtree(overlay); shutil.rmtree(a.out/'image/inputs')
    print('PASS retaining vendor update: private E Ink firmware, auto-open, stock boot HAL; host-only')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Offline VINTF and scoped restored-stack linkage checks; no phone I/O.

Metadata/APEX extraction is read-only. All extracted image files go under the
supplied fresh /tmp scratch. APEX selection models shipped artifacts, not an
observed active or updated APEX state.
"""
import argparse
import gzip
import hashlib
import io
import json
import os
import re
from pathlib import Path
import shutil
import struct
import subprocess as sp
import xml.etree.ElementTree as ET
import zipfile
import make_a_ram as common


def dump(image, command):
    return sp.run(['debugfs', '-R', command, str(image)], capture_output=True, check=True).stdout


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def vintf(system, vendor, boot, out, tool):
    root = out/'vintf'
    for label, image, source in [('system', system, '/system'), ('system_ext', system, '/system/system_ext'),
                                 ('product', system, '/system/product'), ('vendor', vendor, '')]:
        dest = root/label/'etc'
        dest.mkdir(parents=True)
        sp.run(['debugfs', '-R', f'rdump {source}/etc/vintf {dest}', str(image)], capture_output=True, check=True)
        for prop in ('build.prop', 'etc/build.prop', 'etc/prop.default', 'default.prop'):
            data = dump(image, 'cat '+source+'/'+prop)
            if data: save(root/label/prop, data)
    (root/'odm').mkdir()
    info = ET.Element('apex-info-list')
    packages = []
    fsck_erofs = common.LOS/'out/host/linux-x86/bin/fsck.erofs'
    hal = common.load('persistent_hal', common.REPO/'scripts/mainline/android/check-hal-needed.py')
    for origin, image, directory in [('vendor', vendor, '/apex'), ('system', system, '/system/apex'),
                                      ('system_ext', system, '/system/system_ext/apex'), ('product', system, '/system/product/apex')]:
        for name in hal.Image(image).names(directory):
            if not name.endswith(('.apex', '.capex')): continue
            data = dump(image, 'cat '+directory+'/'+name)
            z = zipfile.ZipFile(io.BytesIO(data))
            if 'original_apex' in z.namelist(): z = zipfile.ZipFile(io.BytesIO(z.read('original_apex')))
            module = hal.manifest_name(z.read('apex_manifest.pb'))
            package = dict(origin=origin, path=directory+'/'+name, module=module, sha256=hashlib.sha256(data).hexdigest())
            payload = out/'current-apex.img'
            with z.open('apex_payload.img') as src, payload.open('wb') as dest: shutil.copyfileobj(src, dest)
            try:
                with payload.open('rb') as src:
                    src.seek(1080); ext4 = src.read(2) == b'\x53\xef'
                dest = root/'apex'/module/'etc'
                dest.mkdir(parents=True, exist_ok=True)
                if ext4:
                    sp.run(['debugfs', '-R', f'rdump /etc/vintf {dest}', str(payload)], capture_output=True, check=True)
                else:
                    unpack = out/'current-erofs'
                    sp.run([str(fsck_erofs), '--extract='+str(unpack), str(payload)], capture_output=True, check=True)
                    if (unpack/'etc/vintf').exists(): shutil.copytree(unpack/'etc/vintf', dest/'vintf')
                    shutil.rmtree(unpack)
                if module == 'com.android.hardware.biometrics.fingerprint.virtual':
                    if ext4:
                        package['init_rc'] = dump(payload, 'cat /etc/fingerprint-virtual.rc').decode()
                    else:
                        raise ValueError('inspect virtual fingerprint EROFS init before claiming no competing default')
                package['vintf_files'] = sorted(str(p.relative_to(dest)) for p in dest.rglob('*') if p.is_file())
            finally:
                payload.unlink()
            ET.SubElement(info, 'apex-info', moduleName=module, modulePath='/apex/'+module+'.apex',
                          preinstalledModulePath=directory+'/'+name, versionCode='1', versionName='artifact-model',
                          isFactory='true', isActive='true', lastUpdateMillis='0', provideSharedApexLibs='false', partition=origin.upper())
            packages.append(package)
    save(root/'apex/apex-info-list.xml', ET.tostring(info))
    (out/'apex-inventory.json').write_text(json.dumps(packages, indent=2)+'\n')
    raw = boot.read_bytes()
    size = struct.unpack_from('<I', raw, 8)[0]
    page = struct.unpack_from('<I', raw, 36)[0]
    kernel = raw[page:page+size]
    if kernel.startswith(b'\x1f\x8b'): kernel = gzip.decompress(kernel)
    start, end = kernel.index(b'IKCFG_ST')+8, kernel.index(b'IKCFG_ED')
    config = gzip.decompress(kernel[start:end])
    release = re.search(rb'Linux version ([^\s\x00]+)', kernel)[1]
    save(out/'kernel.config', config)
    save(out/'kernel.release', release+b'\n')
    argv = [str(tool), '--check-compat']
    for part in ('system', 'system_ext', 'product', 'vendor', 'odm', 'apex'):
        argv += ['--dirmap', '/'+part+':'+str(root/part)]
    argv += ['--kernel', str(out/'kernel.release')+':'+str(out/'kernel.config'),
             '--property', 'ro.product.first_api_level=30', '--property', 'ro.boot.product.hardware.sku=',
             '--property', 'ro.boot.product.vendor.sku=']
    env = dict(os.environ, LD_LIBRARY_PATH=str(tool.parent/'lib64'))
    result = sp.run(argv, env=env, capture_output=True)
    save(out/'checkvintf.stdout', result.stdout); save(out/'checkvintf.stderr', result.stderr)
    record = dict(argv=argv, tool_sha256=common.sha(tool), rc=result.returncode,
                  status='PASS' if result.returncode==0 else 'FAIL', kernel_release=release.decode(),
                  apex_packages=len(packages), apex_vintf_files=sum(len(p['vintf_files']) for p in packages),
                  limitations='Shipped APEX artifact model; no measured active APEX/SKU/policyvers/device state')
    (out/'checkvintf.json').write_text(json.dumps(record, indent=2)+'\n')
    return record


def startup_checks(audit, configs, roots, linkerconfig, ns, work, policy):
    # Use the current A17 host libsepol archive and headers; the older helper's
    # hard-coded Nix paths were garbage-collected. Query the actual binary
    # without masking policycaps or changing any selected-policy bytes.
    cc = next(Path('/nix/store').glob('*gcc-wrapper-14.3.0/bin/gcc'))
    lib = common.LOS/'out/soong/.intermediates/external/selinux/libsepol/libsepol/linux_glibc_x86_64_static/libsepol.a'
    query = work/'init-secure'
    argv = [str(cc), '-B'+str(common.LOS/'prebuilts/clang/host/linux-x86/clang-r596125/bin'),
            '-fuse-ld=lld', '-O2', '-I'+str(common.LOS/'external/selinux/libsepol/include'),
            str(common.REPO/'scripts/mainline/android/check-init-secure.c'), str(lib), '-o', str(query)]
    sp.run(argv, check=True, capture_output=True)
    (work/'query-tool.json').write_text(json.dumps(dict(argv=argv, library_sha256=common.sha(lib),
        query_sha256=common.sha(query), policy_sha256=common.sha(policy)), indent=2)+'\n')
    rows = []
    for path, service in roots.items():
        if audit.fs.read(path) is None or service not in configs: continue
        cfg = configs[service]
        exe = cfg['exe']
        if not ns.interpreter(audit.fs.read(exe)): continue
        located = audit.fs.locate(exe)
        metadata = located[1].debug('ea_get '+located[2]+' security.selinux').decode(errors='replace')
        label = re.search(r'(u:object_r:[A-Za-z0-9_]+:s0)', metadata)[1]
        override = '-'
        active = False
        for line in audit.fs.read(cfg['rc']).decode().splitlines():
            if line.startswith('service '): active = line.split()[1] == service
            elif line and not line[0].isspace(): active = False
            elif active and line.strip().startswith('seclabel '): override = line.split()[1]
        answer = sp.check_output([str(query), str(policy)], input=label+' '+override+'\n', text=True).split()
        context, secure = answer[-2], answer[-1]=='1'
        config = ns.Config((linkerconfig/'ld.config.txt').read_text())
        # Executables use the actual service selection. dlopen DSOs are checked
        # in that same executable's section, not their own directory section.
        if path != exe:
            section, values = config.section(exe)
            class PluginConfig:
                def section(self, ignored): return section, values
            config = PluginConfig()
        row = ns.check(audit, config, path, cfg['paths'], secure)
        row.update(service=service, service_exe=exe, selinux_context=context)
        rows.append(row)
    return rows


def linkage(system, vendor, out, policy):
    generator = common.REPO/'scripts/mainline/boot-control/prepare-linkerconfig.py'
    with (out/'linker-generator.log').open('wb') as log:
        run = sp.run(['python3', '-B', str(generator), '--system', str(system), '--vendor', str(vendor),
                      '--out', str(out/'linker')], stdout=log, stderr=sp.STDOUT)
    if run.returncode:
        return dict(status='BLOCKED', reason='exact linkerconfig generator failed; see linker-generator.log')
    gate = common.load('persistent_symbols', common.REPO/'scripts/mainline/android/check-vendor-symbols.py')
    hal = gate.hal
    work = out/'symbols'
    work.mkdir()
    fs = hal.Files(work)
    fs.mount('/vendor', hal.Image(vendor))
    fs.mount('/system', gate.Subimage(system, '/system'))
    for name in ('system_ext', 'product'): fs.mount('/'+name, gate.Subimage(system, '/system/'+name))
    try:
        for directory in ('/system/apex', '/system_ext/apex', '/product/apex', '/vendor/apex'):
            for path in fs.walk(directory):
                if path.endswith(('.apex', '.capex')):
                    fs.apex(fs.read(path), path, platform=not path.startswith('/vendor/'))
        llndk = fs.read('/system/etc/llndk.libraries.txt').decode().splitlines()
        audit = gate.Audit(fs, work, [n for n in llndk if n and not n.startswith('#')])
        configs = hal.services(fs, [p for p in fs.walk('/vendor/etc/init') if p.endswith('.rc')])
        roots = {
            '/vendor/bin/qseecomd': 'vendor.qseecomd',
            '/vendor/bin/hw/android.hardware.keymaster@4.1-service-qti': 'vendor.keymaster-4-1',
            '/vendor/bin/hw/android.hardware.gatekeeper@1.0-service-qti': 'vendor.gatekeeper-1-0',
            '/vendor/lib64/hw/android.hardware.gatekeeper@1.0-impl-qti.so': 'vendor.gatekeeper-1-0',
            '/vendor/bin/hw/android.hardware.biometrics.fingerprint@2.1-service': 'vendor.fps_hal',
            '/vendor/lib64/hw/fingerprint.default.so': 'vendor.fps_hal',
            '/vendor/bin/hw/android.hardware.boot@1.1-service': 'vendor.boot-hal-1-1',
            '/vendor/lib64/hw/android.hardware.boot@1.0-impl-1.1-qti.so': 'vendor.boot-hal-1-1',
            '/vendor/bin/hw/qcrild': 'vendor.qcrild',
            '/vendor/bin/a9-time': 'a9_time_restore',
            '/vendor/lib64/a9-wrapped-stock/liba9-attest-fs.so': 'vendor.qseecomd',
            '/vendor/lib64/a9-wrapped-stock/liba9-fbe-trace.so': 'vendor.keymaster-4-1',
        }
        if fs.read('/vendor/bin/hw/android.hardware.boot-service.qti') is not None:
            del roots['/vendor/bin/hw/android.hardware.boot@1.1-service']
            del roots['/vendor/lib64/hw/android.hardware.boot@1.0-impl-1.1-qti.so']
            roots['/vendor/bin/hw/android.hardware.boot-service.qti'] = 'vendor.boot-qti'
        if fs.read('/vendor/etc/init/init.a9-mark-successful.rc') is not None:
            # R51 invokes the paired SYSTEM client in the rootsh script's
            # service context. Include its executable and timeout launcher.
            roots['/system/bin/bootctl'] = 'a9ml_mark_successful'
            roots['/system/bin/timeout'] = 'a9ml_mark_successful'
        rows = []
        for path, service in roots.items():
            if fs.read(path) is None:
                audit.failures.append(dict(root=path, error='restored_root_missing'))
                continue
            if service not in configs:
                audit.failures.append(dict(root=path, error='service_missing', service=service))
                continue
            context = 'platform' if path.startswith('/system/') else 'vendor'
            rows.append(audit.check_symbols(path, configs[service]['paths'], context))
        ns = common.load('persistent_namespace', common.REPO/'scripts/mainline/android/linker-namespace.py')
        (out/'symbol-closure-before-startup.json').write_text(json.dumps(dict(roots=rows, failures=audit.failures), indent=2)+'\n')
        startup = startup_checks(audit, configs, roots, out/'linker/root/linkerconfig', ns, work, policy)
        for row in startup: audit.failures += row['failures']
        result = dict(status='FAIL' if audit.failures else 'PASS', roots=rows, startup=startup,
                      failures=audit.failures, edges=audit.edges,
                      scope='Restored security/fingerprint/boot/QCRIL/ATS roots and listed preloads/plugins only; static strong-symbol closure plus generated startup namespace/noatsecure check. No constructors, TAs, Binder, GPT or hardware operations executed. dlopen plugins use the named service context; not an exhaustive runtime dlopen or namespace symbol-scope simulation.')
        (out/'restored-linkage.json').write_text(json.dumps(result, indent=2)+'\n')
        return dict(status=result['status'], roots=len(rows), failures=len(audit.failures),
                    details=str(out/'restored-linkage.json'))
    finally:
        for source in fs.mounts.values():
            if isinstance(source, hal.Image) and source.path.parent==work: source.path.unlink()
        for name in ('inspect.elf', 'symbols.elf'): (work/name).unlink(missing_ok=True)


def publication_status(manifest, result):
    """Retire only known preparation blockers; never discard unrelated ones."""
    pending = [s for s in manifest.get('pending', []) if s not in {
        'Exact tuple VINTF and namespace/symbol checks pending',
        'Exact tuple VINTF or namespace/symbol checks failed',
        'Separate initializer not rendered', 'Separate physical initializer not integrated'}]
    if not result['offline_ready']:
        pending.append('Exact tuple VINTF or namespace/symbol checks failed')
    if ('vendor-los24-a-initialize.img' not in manifest['images'] or
        manifest.get('initializer', {}).get('protocol') != 'physical-vold-encryptFstab-once-v1'):
        pending.append('Separate physical initializer not integrated')
    return dict(offline_ready=result['offline_ready'], install_ready=not pending, pending=pending)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle', type=Path, required=True)
    p.add_argument('--scratch', type=Path, required=True)
    p.add_argument('--checkvintf', type=Path, required=True)
    p.add_argument('--publish', action='store_true',
                   help='copy exact results to bundle/tuple-check and update truthful offline status')
    a = p.parse_args()
    out = a.scratch.resolve()
    if not out.is_relative_to(Path('/tmp')) or out.exists() or re_space(str(out)):
        p.error('use a fresh /tmp scratch directory without whitespace')
    os.umask(0o077)
    out.mkdir(parents=True)
    manifest = json.loads((a.bundle/'MANIFEST.json').read_text())
    system = Path(manifest['system']['path'])
    vendor = a.bundle/'vendor-los24-a-persistent.img'
    boot = a.bundle/'boot-los24-a-persistent.img'
    pins = [(system, manifest['system']), *[(a.bundle/n, record) for n, record in manifest['images'].items()]]
    def verify_pins():
        for path, expected in pins:
            if path.stat().st_size != expected['size'] or common.sha(path) != expected['sha256']:
                raise ValueError('input hash/size differs: '+str(path))
    verify_pins()
    result = dict(system=manifest['system'], images=manifest['images'], phone_access=False,
                  vintf=vintf(system, vendor, boot, out, a.checkvintf.resolve()),
                  linkage=linkage(system, vendor, out, a.bundle/'system-policy-check/policy'))
    init_name = 'vendor-los24-a-initialize.img'
    if init_name in manifest['images']:
        initial = out/'initializer'
        initial.mkdir()
        result['initializer'] = dict(
            vintf=vintf(system, a.bundle/init_name, boot, initial, a.checkvintf.resolve()),
            linkage=linkage(system, a.bundle/init_name, initial, a.bundle/'initializer-policy-check/policy'))
        # The new native journal helper is statically linked, has no interpreter
        # or DT_NEEDED dependency and runs inside the existing rootsh service.
        helper = common.read(a.bundle/init_name, 'bin/a9-initialize-marker')
        elf = initial/'marker.elf'; elf.write_bytes(helper)
        hal = common.load('initializer_elf', common.REPO/'scripts/mainline/android/check-hal-needed.py')
        headers = sp.check_output([str(hal.READELF), '-l', '-d', str(elf)], text=True)
        result['initializer']['marker'] = dict(sha256=hashlib.sha256(helper).hexdigest(),
            static='INTERP' not in headers and '(NEEDED)' not in headers)
        elf.unlink()
        if not result['initializer']['marker']['static']:
            raise ValueError('initializer marker must have no dynamic startup dependencies')
        for check in ('vintf', 'linkage'):
            if result['initializer'][check]['status'] != 'PASS':
                result[check]['status'] = result['initializer'][check]['status']
    verify_pins()
    result['offline_ready'] = all(result[k]['status']=='PASS' for k in ('vintf', 'linkage'))
    result['runtime_qualified'] = False
    (out/'RESULT.json').write_text(json.dumps(result, indent=2)+'\n')
    if a.publish:
        dest = a.bundle/'tuple-check'
        # Preserve detailed extraction evidence in scratch; publish a compact
        # durable result plus exact tool/stdout/stderr/linkage records.
        dest.mkdir(exist_ok=False)
        names = ('RESULT.json', 'checkvintf.json', 'checkvintf.stdout', 'checkvintf.stderr',
                 'apex-inventory.json', 'restored-linkage.json')
        for origin, target in [(out, dest), *([(out/'initializer', dest/'initializer')] if 'initializer' in result else [])]:
            target.mkdir(exist_ok=True)
            for name in names:
                if (origin/name).is_file(): shutil.copyfile(origin/name, target/name)
        # Readiness here means R35's prepared INPUT contract, after checking
        # actual artifacts. It is not device authorization or qualification.
        manifest.update(publication_status(manifest, result))
        (a.bundle/'MANIFEST.json').write_text(json.dumps(manifest, indent=2)+'\n')
    print(json.dumps(result, indent=2))
    return int(result['vintf']['status']!='PASS' or result['linkage']['status']!='PASS')


def re_space(text):
    return any(c.isspace() for c in text)


if __name__ == '__main__': raise SystemExit(main())

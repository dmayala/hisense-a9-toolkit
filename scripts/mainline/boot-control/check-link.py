#!/usr/bin/env python3
"""Host-only Android RTLD_NOW probe of the real QTI plugin under QEMU.

Does not call HIDL_FETCH_IBootControl, register a HAL, or invoke boot/GPT APIs.
The empty guest has no device nodes. This checks linkage, not boot success.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess as sp

HERE = Path(__file__).resolve().parent
QEMU = Path('/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--vendor', type=Path, required=True)
    ap.add_argument('--stock', type=Path, required=True)
    system = ap.add_mutually_exclusive_group(required=True)
    system.add_argument('--system-root', type=Path)
    system.add_argument('--system-image', type=Path, help='exact paired system-as-root ext4 image')
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--regression-controls', action='store_true',
                    help='requires dev7 base; reproduce Basename and libbase-only Tokenize failures')
    a = ap.parse_args(); a.out.mkdir(parents=True, exist_ok=False)
    hal = load('boot_link_needed', HERE.parent/'android/check-hal-needed.py')
    config = load('boot_link_config', HERE/'config.py')
    prepare = load('boot_link_prepare', HERE.parent/'credentials/prepare-vendor.py')
    read = lambda name: prepare.read(a.vendor, name)
    payload = config.payload(read, lambda name: prepare.read(a.stock, name))
    payload.update(config.interfaces(prepare.VNDK_APEX, a.out))

    class Overlay(hal.Image):
        def info(self, p):
            return ('file', None) if p.lstrip('/') in payload else super().info(p)
        def read(self, p):
            return payload[p.lstrip('/')] if p.lstrip('/') in payload else super().read(p)

    class SystemImage(hal.Image):
        def __init__(self, path, prefix): super().__init__(path); self.prefix = prefix
        def info(self, p): return super().info(self.prefix+p)
        def read(self, p): return super().read(self.prefix+p)
        def names(self, p): return super().names(self.prefix+p)

    fs = hal.Files(a.out); fs.mount('/vendor', Overlay(a.vendor))
    fs.mount('/system', SystemImage(a.system_image, '/system') if a.system_image else hal.Tree(a.system_root))
    for name in ('system_ext', 'product'):
        if a.system_image: fs.mount('/'+name, SystemImage(a.system_image, '/system/'+name))
        elif (a.system_root/name).is_dir(): fs.mount('/'+name, hal.Tree(a.system_root/name))
    for directory in ('/system/apex', '/system_ext/apex', '/product/apex'):
        for path in fs.walk(directory):
            if path.endswith(('.apex', '.capex')): fs.apex(fs.read(path), path, platform=True)
    try:
        llndk = fs.read('/system/etc/llndk.libraries.txt').decode().splitlines()
        audit = hal.Audit(fs, a.out, llndk)
        service = '/vendor/'+config.SERVICE
        plugin = '/vendor/lib64/hw/android.hardware.boot@1.0-impl-1.1-qti.so'
        targets = (service, plugin)
        for target in targets: audit.check(target, config.LD_PATH.split(':'))
        if a.regression_controls:
            for target in targets: audit.check(target, [])
        if audit.failures:
            (a.out/'needed-failures.json').write_text(json.dumps(audit.failures, indent=2)+'\n')
            raise ValueError('NEEDED closure failed; see needed-failures.json')
        root = a.out/'root'; root.mkdir()
        pins = {}
        for path, row in audit.cache.items():
            if not row: continue
            data = fs.read(path); dest = root/path.lstrip('/')
            dest.parent.mkdir(parents=True, exist_ok=True); dest.write_bytes(data); dest.chmod(0o755)
            pins[path] = hashlib.sha256(data).hexdigest()
        linker = fs.read('/apex/com.android.runtime/bin/linker64')
        dest = root/'system/bin/linker64'; dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(linker); dest.chmod(0o755)
        # Empty guest directories only. Never bind or mount host /dev or /proc.
        for name in ('dev', 'dev/__properties__', 'dev/socket', 'proc', 'linkerconfig'):
            (root/name).mkdir(parents=True, exist_ok=True)
        source = a.out/'probe.c'
        source.write_text('#include <dlfcn.h>\n#include <stdio.h>\n'
            'int main(void) { void *p=dlopen("'+plugin+'",RTLD_NOW|RTLD_LOCAL); '
            'if(!p){fprintf(stderr,"DLOPEN_FAIL %s\\n",dlerror());return 1;} '
            'if(!dlsym(p,"HIDL_FETCH_IBootControl")){fprintf(stderr,"FACTORY_MISSING\\n");return 2;} '
            'puts("BOOT_DLOPEN_PASS factory_symbol=1 factory_called=0");return 0;}\n')
        probe = root/'vendor/bin/boot-link-probe'
        sp.run([hal.READELF.with_name('aarch64-linux-android30-clang'), '-O2', source,
                '-ldl', '-o', probe], check=True)
        base_paths = '/vendor/lib64:/system/lib64:/apex/com.android.runtime/lib64/bionic'
        results = []

        def run(name, paths, expected=None):
            cmd = [str(QEMU), '-L', str(root), '-E', 'LD_LIBRARY_PATH='+paths, str(probe)]
            result = sp.run(cmd, capture_output=True, timeout=15)
            data = result.stdout + result.stderr
            (a.out/(name+'.log')).write_bytes(data)
            passed = result.returncode == 0 and b'BOOT_DLOPEN_PASS' in data
            if expected:
                assert result.returncode == 1 and expected in data, (name, result.returncode, data)
            else:
                assert passed, (name, result.returncode, data)
            results.append(dict(case=name, rc=result.returncode, expected_error=expected.decode() if expected else None,
                                dlopen_pass=passed, library_path=paths, argv=cmd))

        if a.regression_controls:
            run('dev7-Basename', base_paths, b'Basename')
            private_cutils = root/'vendor'/config.PRIVATE/'libcutils.so'
            saved = private_cutils.read_bytes(); private_cutils.unlink()
            try: run('libbase-only-Tokenize', '/vendor/'+config.PRIVATE+':'+base_paths, b'Tokenize')
            finally: private_cutils.write_bytes(saved)
        run('fixed-private-bundle', '/vendor/'+config.PRIVATE+':'+base_paths)
        result = dict(host_only=True, phone_access=False, factory_called=False, gpt_api_called=False,
            cases=results, payload_sha256={p:hashlib.sha256(b).hexdigest() for p,b in payload.items()},
            loaded_candidates_sha256=pins, interpreter_sha256=hashlib.sha256(linker).hexdigest(),
            limitations='QEMU RTLD_NOW relocation/factory-symbol check; generated Android namespace config, Binder registration, SELinux, properties, vold and GPT I/O are not emulated or qualified.')
        (a.out/'checks.json').write_text(json.dumps(result, indent=2)+'\n')
        print('PASS Android RTLD_NOW boot plugin; factory symbol present, never invoked; cases='+str(len(results)))
    finally:
        for source in fs.mounts.values():
            if isinstance(source, hal.Image) and source.path.parent == a.out: source.path.unlink()


if __name__ == '__main__': main()

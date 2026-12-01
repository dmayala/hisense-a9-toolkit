#!/usr/bin/env python3
"""Run exact HAL-byte and existing route tests on host QEMU, without devices."""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess as sp
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('period', HERE/'build-period.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
QEMU = Path('/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--stage', type=Path, required=True)
    ap.add_argument('--base-vendor', type=Path, required=True)
    ap.add_argument('--sysroot', type=Path, required=True,
                    help='existing host Android sysroot containing system/bin/linker64')
    a = ap.parse_args(); stage = a.stage.resolve(); test = stage/'tests'; test.mkdir()
    cc = m.NDK/'aarch64-linux-android30-clang'
    hal = stage/'overlay'/m.HAL
    (test/'original.bin').write_bytes(m.ORIGINAL)
    (test/'candidate.bin').write_bytes(hal.read_bytes()[m.FUNCTION_OFFSET:m.FUNCTION_OFFSET+len(m.ORIGINAL)])
    (test/'functions.S').write_text('.text\n.global original_latency\noriginal_latency:\n.incbin "'+
        str(test/'original.bin')+'"\n.global candidate_latency\ncandidate_latency:\n.incbin "'+
        str(test/'candidate.bin')+'"\n')
    m.run([cc, '-static', '-Wall', '-Wextra', '-Werror', '-I'+str(HERE),
           HERE/'test-period.c', test/'functions.S', '-o', test/'test-period'], test/'period-build.log')
    m.run([QEMU, test/'test-period'], test/'period.log')
    m.run([cc, '-Wall', '-Wextra', '-Werror', '-fPIC', '-shared', HERE/'test-tinyalsa.c',
           '-Wl,-soname,libtinyalsav2.so', '-o', test/'libtinyalsav2.so'], test/'fake-build.log')
    m.run([cc, '-Wall', '-Wextra', '-Werror', '-I'+str(stage), HERE/'test-route.c', '-L'+str(test),
           '-ltinyalsav2', '-ldl', '-Wl,--export-dynamic', '-o', test/'test-route'], test/'route-build.log')
    system = Path('/home/user/A9-build/mainline/adsp/d2-v8-20261017/system-image/system')
    donor = Path('/home/user/A9-build/mainline/android/dl/cf_arm64_x/apex/com.android.hardware.audio/root/lib64')
    libs = ':'.join(map(str, [test, donor, system/'lib64/bootstrap', system/'lib64']))
    (test/'base-shim.so').write_bytes(m.read(a.base_vendor, m.SHIM))
    for name,shim in [('baseline',test/'base-shim.so'), ('candidate',stage/'overlay'/m.SHIM)]:
        m.run([QEMU, '-L', a.sysroot, '-E', 'LD_LIBRARY_PATH='+libs, '-E',
               'LD_PRELOAD='+str(shim), test/'test-route'], test/f'route-{name}.log')
    m.run([cc, '-Wall', '-Wextra', '-Werror', '-Wno-unused-function', '-I'+str(HERE),
           HERE/'test-period-profile.c', '-L'+str(donor), '-lalsautilsv2',
           '-Wl,--allow-shlib-undefined', '-o', test/'test-profile'], test/'profile-build.log')
    real_libs = ':'.join(map(str, [donor, system/'lib64/bootstrap', system/'lib64']))
    for patched in (0,1):
        command = [QEMU, '-L', a.sysroot, '-E', 'LD_LIBRARY_PATH='+real_libs]
        if patched: command += ['-E', 'LD_PRELOAD='+str(stage/'overlay'/m.SHIM)]
        m.run(command+[test/'test-profile',str(patched)], test/f'profile-{patched}.log')
    (test/'daily-tinyalsa.so').write_bytes(m.read(a.base_vendor, 'lib64/a9-audio/libtinyalsav2.so'))
    m.run([QEMU, '-L', a.sysroot, '-E', 'LD_LIBRARY_PATH='+libs,
           test/'test-route', '--config', test/'daily-tinyalsa.so'], test/'tinyalsa.log')
    policy = ET.parse(stage/'overlay'/m.POLICY).getroot()
    ports = policy.find('mixPorts').findall('mixPort')
    primary = next(p for p in ports if p.get('name')=='primary output')
    assert set(primary.get('flags').split()) == {'AUDIO_OUTPUT_FLAG_PRIMARY','AUDIO_OUTPUT_FLAG_FAST'}
    assert len([p for p in ports if p.get('role')=='source' and p.get('name')!='sco output'])==1
    m.run([sys.executable,'-B',HERE/'test-policy-reader.py','--vendor-image',a.base_vendor,
           '--hal',stage/'overlay'/m.HAL,
           '--primary-policy',stage/'overlay'/m.POLICY,'--out',test/'policy-reader',
           '--sysroot',a.sysroot], test/'policy-reader.log')
    print((test/'period.log').read_text(), (test/'route-baseline.log').read_text(),
          (test/'route-candidate.log').read_text(),
          (test/'profile-0.log').read_text(), (test/'profile-1.log').read_text(),
          (test/'tinyalsa.log').read_text(), sep='\n')
    (test/'result.json').write_text(json.dumps(dict(exact_hal_bytes='PASS', pcm_geometry='PASS',
        policy='PASS', existing_route_groups=5, phone_access=False), indent=2)+'\n')


if __name__ == '__main__':
    main()

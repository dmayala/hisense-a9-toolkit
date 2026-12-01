#!/usr/bin/env python3
"""Build a separable, host-only 10 ms primary audio vendor overlay.

The HAL binary patch is bound to exact donor hashes and an unchanged function.
No firmware, private vendor data or proprietary executable is a source file.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
NDK = Path('/nix/store/f2n16g0sj97brhnfvj6wavpgv0qix94b-android-sdk-ndk-27.0.12077973/libexec/android-sdk/ndk/27.0.12077973/toolchains/llvm/prebuilt/linux-x86_64/bin')
HAL = 'bin/hw/android.hardware.audio.service-aidl.a9'
SHIM = 'lib64/a9-audio/liba9audioroute.so'
POLICY = 'etc/primary_audio_policy_configuration.xml'
DONORS = {'a49782cb890bb926d5a77c905444fad63e95740a209850bcde86290528c41d04',
          '2fb5385e20cf8a585c568225d8275e3a1189ef25d5c193c7346a8a6f0a17bf8f'}
FUNCTION_OFFSET = 0x958e0
ORIGINAL = bytes.fromhex('28204239a8010036288440b9e80000341f05007161000054288040b9a8006037a00a8052c0035fd6288040b9a8ff273640018052c0035fd6fd7bbfa9fd030091f078ff9700000000')


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def run(argv, log):
    with Path(log).open('w') as f:
        sp.run(list(map(str, argv)), check=True, stdout=f, stderr=sp.STDOUT)


def read(image, member):
    return sp.run(['debugfs', '-R', 'cat /' + member, str(image)],
                  check=True, capture_output=True).stdout


def patch_primary_service(path, work):
    path = Path(path); work = Path(work); work.mkdir(parents=True, exist_ok=True)
    data = bytearray(path.read_bytes())
    if sha(path) not in DONORS or data[FUNCTION_OFFSET:FUNCTION_OFFSET + len(ORIGINAL)] != ORIGINAL:
        raise ValueError('unsupported primary service; inspect the new donor before restacking')
    run([NDK/'aarch64-linux-android30-clang', '-c', HERE/'primary-fast-latency.S',
         '-o', work/'latency.o'], work/'latency-compile.log')
    run([NDK/'ld.lld', '-Ttext=0x958e0', '--entry=a9_primary_latency',
         '--defsym=a9_throw_bad_optional=0x73ce0', work/'latency.o', '-o', work/'latency.elf'],
        work/'latency-link.log')
    run([NDK/'llvm-objcopy', '-O', 'binary', '--only-section=.text', work/'latency.elf',
         work/'latency.bin'], work/'latency-extract.log')
    code = (work/'latency.bin').read_bytes()
    if len(code) > len(ORIGINAL) or len(code) % 4:
        raise ValueError('replacement function exceeds original bounds')
    code += bytes.fromhex('1f2003d5') * ((len(ORIGINAL) - len(code)) // 4)
    data[FUNCTION_OFFSET:FUNCTION_OFFSET + len(ORIGINAL)] = code
    before = sha(path); path.write_bytes(data)
    result = dict(original_sha256=before, sha256=sha(path), offset=hex(FUNCTION_OFFSET),
                  size=len(code), old_bytes=ORIGINAL.hex(), new_bytes=code.hex(),
                  source_sha256=sha(HERE/'primary-fast-latency.S'))
    (work/'hal-patch.json').write_text(json.dumps(result, indent=2)+'\n')
    return result


def assemble(base, expected, overlay, out, refresh_path):
    if out.exists() or sha(base) != expected:
        raise ValueError('new output and exact base SHA required')
    if shutil.disk_usage(out.parent).free < 15*1024**3 + base.stat().st_size + 512*1024**2:
        raise ValueError('candidate would leave less than 15 GiB free')
    spec = importlib.util.spec_from_file_location('refresh', refresh_path)
    refresh = importlib.util.module_from_spec(spec); spec.loader.exec_module(refresh)
    members = {str(p.relative_to(overlay)) for p in overlay.rglob('*') if p.is_file()}
    ledger = json.loads((overlay.parent/'overlay.json').read_text())
    prerequisites = json.loads((overlay.parent/'prerequisites.json').read_text())
    for member, digest in prerequisites.items():
        if hashlib.sha256(read(base, member)).hexdigest() != digest:
            raise ValueError('audio prerequisite changed in new base: '+member)
    if members != set(ledger):
        raise ValueError('overlay membership differs from ledger')
    for member, row in ledger.items():
        if sha(overlay/member) != row['sha256'] or not read(base, member):
            raise ValueError('overlay mismatch or missing inherited member')
        if hashlib.sha256(read(base, member)).hexdigest() != row['before_sha256']:
            raise ValueError('audio member changed in new base: '+member)
    command = [sys.executable, '-B', str(refresh_path), '--overlay-only', '--base-vendor',
               str(base), '--overlay', str(overlay), '--out', str(out)]
    run(command, out.parent/'vendor-build.log')
    image = out/'vendor.img'
    build = json.loads((out/'build-result.json').read_text())
    if set(build['changed']) != members or build['removed'] or build['base_sha256'] != expected:
        raise ValueError('unexpected image changes')
    before = set(refresh.vendor_files(base)); after = set(refresh.vendor_files(image))
    if before != after:
        raise ValueError('vendor file membership changed')
    for member in sorted(before):
        if member not in members and read(base, member) != read(image, member):
            raise ValueError('unrelated content changed: '+member)
        if refresh.metadata(base, member) != refresh.metadata(image, member):
            raise ValueError('inherited metadata changed: '+member)
    for member, row in ledger.items():
        if hashlib.sha256(read(image, member)).hexdigest() != row['sha256']:
            raise ValueError('payload readback mismatch')
    run(['e2fsck', '-fn', image], out.parent/'fsck.log')
    if sha(base) != expected:
        raise ValueError('base changed during build')
    result = dict(base=str(base), base_sha256=expected, vendor=str(image), sha256=sha(image),
                  bytes=image.stat().st_size, changed=sorted(members),
                  unchanged_regular_files=len(before)-len(members),
                  all_inherited_regular_file_metadata_unchanged=True,
                  fsck='PASS', phone_tested=False)
    (out.parent/'verification.json').write_text(json.dumps(result, indent=2)+'\n')
    (out.parent/'SHA256SUMS').write_text(result['sha256']+'  '+str(image)+'\n')
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--base-vendor', type=Path, required=True)
    ap.add_argument('--base-sha256', required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--assemble', action='store_true')
    ap.add_argument('--restack-overlay', type=Path)
    ap.add_argument('--repair-policy', action='store_true',
                    help='repair only the flag separator on the already patched r1 HAL')
    a = ap.parse_args(); os.umask(0o077)
    base = a.base_vendor.resolve(strict=True); out = a.out.resolve()
    if out.exists() or sha(base) != a.base_sha256:
        raise ValueError('new output and exact base SHA required')
    out.mkdir(parents=True)
    refresh_path = REPO/'scripts/mainline/android/refresh-integrated-vendor.py'
    if a.restack_overlay:
        result = assemble(base, a.base_sha256, a.restack_overlay.resolve(), out/'image', refresh_path)
        print(json.dumps(result, indent=2)); return
    overlay = out/'overlay'
    if a.repair_policy:
        prerequisites = {member: hashlib.sha256(read(base, member)).hexdigest()
                         for member in [HAL, SHIM, 'lib64/a9-audio/libalsautilsv2.so',
                                        'lib64/a9-audio/libtinyalsav2.so']}
        if prerequisites[HAL] != '35eaf467087e8c51354f5660fd042be0459785ca62197f3abe82e6f4a7068f8c':
            raise ValueError('policy-only repair requires the exact r1 patched HAL')
        original = read(base, POLICY)
        old = b'flags="AUDIO_OUTPUT_FLAG_PRIMARY|AUDIO_OUTPUT_FLAG_FAST"'
        if original.count(old) != 1:
            raise ValueError('unexpected primary flags; inspect before repairing')
        p = overlay/POLICY; p.parent.mkdir(parents=True)
        p.write_bytes(original.replace(old, old.replace(b'|', b' ')))
        (out/'overlay.json').write_text(json.dumps({POLICY:dict(sha256=sha(p),
            before_sha256=hashlib.sha256(original).hexdigest())}, indent=2)+'\n')
        (out/'overlay.sha256').write_text(sha(p)+'  '+POLICY+'\n')
        (out/'prerequisites.json').write_text(json.dumps(prerequisites, indent=2)+'\n')
        (out/'source.json').write_text(json.dumps(dict(commit=sp.check_output(
            ['git','-C',str(REPO),'rev-parse','HEAD'],text=True).strip(),
            files={str(Path(__file__).relative_to(REPO)):sha(__file__)}), indent=2)+'\n')
        print(json.dumps(assemble(base, a.base_sha256, overlay, out/'image', refresh_path)
                         if a.assemble else {'overlay':str(overlay)}, indent=2))
        return
    if hashlib.sha256(read(base, 'lib64/a9-audio/libalsautilsv2.so')).hexdigest() != 'a9c10174ddb6bbe06b8b837bfab932e96db93da28146fe7a4c3cba56df088aea':
        raise ValueError('libalsautils profile ABI changed; inspect before rebuilding')
    for member in (HAL, SHIM, POLICY):
        p = overlay/member; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(read(base, member))
    patch_primary_service(overlay/HAL, out/'hal-patch')
    # The daily XML is older than the routing table compiled into its shim.
    # Use the current source table; test-period.py replays both old and new
    # shims against it before accepting a candidate.
    if hashlib.sha256(read(base, SHIM)).hexdigest() != '3e434fec7c5e15709a5c7d8ea5754c1e5270c7d048ab47af2178696a00bec3fc':
        raise ValueError('routing shim changed; reconcile source/table before rebuilding')
    routes = ET.parse(HERE/'mixer_paths_a9.xml').getroot()
    lines = ['struct route_ctl { const char *name; const char *value; };']
    for route in routes:
        lines.append('static const struct route_ctl route_'+route.get('name').replace('-','_')+'[] = {')
        lines.extend('    {'+json.dumps(c.get('name'))+', '+json.dumps(c.get('value'))+'},' for c in route)
        lines.append('};')
    (out/'routes.h').write_text('\n'.join(lines)+'\n')
    run([NDK/'aarch64-linux-android30-clang', '-O2', '-g', '-Wall', '-Wextra', '-Werror',
         '-Wno-unused-function', '-fPIC', '-shared', '-Wl,-z,defs', '-Wl,-soname,liba9audioroute.so',
         '-I'+str(out), HERE/'a9-audio-route.c', HERE/'a9-audio-memfd.c', '-ldl', '-llog',
         '-o', overlay/SHIM], out/'shim-compile.log')
    policy = (overlay/POLICY).read_text()
    old = 'name="primary output" role="source" flags="AUDIO_OUTPUT_FLAG_PRIMARY"'
    if policy.count(old) != 1:
        raise ValueError('unexpected primary policy; reconcile explicitly')
    (overlay/POLICY).write_text(policy.replace(old, old[:-1]+' AUDIO_OUTPUT_FLAG_FAST"'))
    ledger = {member: dict(sha256=sha(overlay/member),
                          before_sha256=hashlib.sha256(read(base, member)).hexdigest())
              for member in (HAL, SHIM, POLICY)}
    (out/'overlay.json').write_text(json.dumps(ledger, indent=2)+'\n')
    (out/'prerequisites.json').write_text(json.dumps({
        member: hashlib.sha256(read(base, member)).hexdigest()
        for member in ['lib64/a9-audio/libalsautilsv2.so', 'lib64/a9-audio/libtinyalsav2.so']
    }, indent=2)+'\n')
    (out/'source.json').write_text(json.dumps({
        'commit': sp.check_output(['git', '-C', str(REPO), 'rev-parse', 'HEAD'], text=True).strip(),
        'files': {str(p.relative_to(REPO)):sha(p) for p in [Path(__file__),
            HERE/'primary-fast-latency.S', HERE/'a9-audio-route.c', HERE/'a9-audio-period.h',
            HERE/'a9-audio-memfd.c', HERE/'mixer_paths_a9.xml', HERE.parent/'a9-audio-quiet.h',
            HERE.parent/'a9-audio-ctl.c']}
    }, indent=2)+'\n')
    (out/'overlay.sha256').write_text(''.join(row['sha256']+'  '+p+'\n' for p,row in sorted(ledger.items())))
    print(json.dumps(assemble(base, a.base_sha256, overlay, out/'image', refresh_path)
                     if a.assemble else ledger, indent=2))


if __name__ == '__main__':
    main()

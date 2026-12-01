#!/usr/bin/env python3
"""Build/sign a9drmprobe offline using the acceptance javac/d8/aapt2 pattern.
Never installs, discovers USB devices, or accesses a phone or network.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
TOOLS = Path('/nix/store/iqyx3zkviyc1ik9snyhhw77aanc4b3zx-android-sdk-build-tools-36.0.0/libexec/android-sdk/build-tools/36.0.0')
JAVA = Path('/nix/store/fnshd55b29s6z88mfl3ilmdqfb7l3dqi-openjdk-21.0.7+6')
SDK = Path('/nix/store/ynv47k6r22z1x1062cyqvxyvxwmbv42h-android-sdk-platforms-36/libexec/android-sdk/platforms/android-36/android.jar')
SOURCES = ('Main.java', 'ProbeInstrumentation.java', 'DrmProbe.java', 'Fixtures.java', 'Policy.java')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('/home/user/A9-build/mainline/drm-probe-20261028'))
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, JAVA_HOME=str(JAVA), PATH=str(JAVA/'bin') + ':' + os.environ['PATH'])
    log = []

    def run(command):
        result = subprocess.run(list(map(str, command)), env=env, check=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        log.append(result.stdout)
        print(result.stdout, end='')
        return result.stdout

    with tempfile.TemporaryDirectory(prefix='compile-', dir=out) as temporary:
        work = Path(temporary)
        classes, dex, host = work/'classes', work/'dex', work/'host'
        classes.mkdir(); dex.mkdir(); host.mkdir()
        run([JAVA/'bin/javac', '--release', '8', '-Xlint:-options', '-d', host,
             HERE/'Fixtures.java', HERE/'Policy.java', HERE/'HostChecks.java'])
        run([JAVA/'bin/java', '-cp', host, 'org.a9.drmprobe.HostChecks'])
        run([JAVA/'bin/javac', '--release', '8', '-Xlint:all,-options', '-classpath', SDK,
             '-d', classes, *(HERE/name for name in SOURCES)])
        run([TOOLS/'d8', '--lib', SDK, '--min-api', '30', '--output', dex,
             *sorted(classes.rglob('*.class'))])
        unsigned = work/'unsigned.apk'
        run([TOOLS/'aapt2', 'link', '-I', SDK, '--manifest', HERE/'AndroidManifest.xml', '-o', unsigned])
        with zipfile.ZipFile(unsigned, 'a', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(dex/'classes.dex', 'classes.dex')
        run([TOOLS/'zipalign', '-f', '4', unsigned, work/'aligned.apk'])
        key = out/'test-only.p12'
        if not key.exists():
            # Throwaway key generated only here; never read the repo's release keys.
            run([JAVA/'bin/keytool', '-genkeypair', '-keystore', key, '-storepass', 'android',
                 '-keypass', 'android', '-storetype', 'PKCS12', '-alias', 'test', '-keyalg', 'RSA',
                 '-keysize', '2048', '-validity', '3650', '-dname', 'CN=A9 DRM Probe Debug Only'])
        key.chmod(0o600)
        apk = out/'a9drmprobe.apk'
        run([TOOLS/'apksigner', 'sign', '--ks', key, '--ks-pass', 'pass:android',
             '--key-pass', 'pass:android', '--out', apk, work/'aligned.apk'])
    run([TOOLS/'apksigner', 'verify', '--verbose', '--print-certs', apk])
    run([TOOLS/'zipalign', '-c', '4', apk])
    badging = run([TOOLS/'aapt2', 'dump', 'badging', apk])
    for expected in ["package: name='org.a9.drmprobe'", "minSdkVersion:'30'", "targetSdkVersion:'36'"]:
        if expected not in badging:
            raise RuntimeError('Unexpected APK manifest: ' + expected)
    tree = run([TOOLS/'aapt2', 'dump', 'xmltree', apk, '--file', 'AndroidManifest.xml'])
    if 'ProbeInstrumentation' not in tree or 'org.a9.drmprobe' not in tree:
        raise RuntimeError('Missing instrumentation declaration')
    names = (*SOURCES, 'AndroidManifest.xml', 'HostChecks.java', 'build.py', 'README.md')
    source_hashes = {name: sha(HERE/name) for name in names}
    commit = subprocess.check_output(['git', '-C', HERE, 'rev-parse', 'HEAD'], text=True).strip()
    changes = subprocess.check_output(['git', '-C', HERE, 'status', '--porcelain', '--', '.'], text=True)
    result = {'status': 'HOST VERIFIED; ANDROID DRM RUNTIME UNTESTED',
              'apk_sha256': sha(apk), 'apk_bytes': apk.stat().st_size,
              'source_commit': commit, 'source_dirty': bool(changes.strip()),
              'sources': source_hashes,
              'toolchain': {'java': str(JAVA), 'sdk': str(SDK), 'build_tools': str(TOOLS)}}
    (out/'build-result.json').write_text(json.dumps(result, indent=2) + '\n')
    (out/'SHA256SUMS').write_text(sha(apk) + '  ' + apk.name + '\n')
    (out/'a9drmprobe.apk.sha256').write_text(sha(apk) + '  ' + apk.name + '\n')
    (out/'host-checks.log').write_text(''.join(log))
    shutil.copyfile(HERE/'README.md', out/'README.md')
    print(apk)


if __name__ == '__main__':
    main()

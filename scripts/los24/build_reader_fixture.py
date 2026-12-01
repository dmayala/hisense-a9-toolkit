#!/usr/bin/env python3
"""Build the silent R26 focused key recorder locally; never contacts a device."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

from build_residual_probe import JAVA, SDK, D8, sha

HERE = Path(__file__).resolve().parent
SOURCES = ('AndroidManifest.xml', 'KeyCapture.java')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    os.umask(0o077)
    args.out.mkdir()  # Require a fresh bundle, including its throwaway signing key.
    env = dict(os.environ, JAVA_HOME=str(JAVA), PATH=str(JAVA/'bin') + ':' + os.environ['PATH'])
    with (args.out/'prepare.log').open('w') as log, tempfile.TemporaryDirectory(dir=args.out) as scratch:
        def run(argv):
            subprocess.run(list(map(str, argv)), env=env, stdout=log, stderr=log, check=True, timeout=90)
        tmp = Path(scratch)
        classes, dex = tmp/'classes', tmp/'dex'
        classes.mkdir(); dex.mkdir()
        run([JAVA/'bin/javac', '--release', '8', '-classpath', SDK, '-d', classes,
             HERE/'reader_fixture/KeyCapture.java'])
        run([D8, '--lib', SDK, '--min-api', '30', '--output', dex, *classes.rglob('*.class')])
        unsigned, aligned = tmp/'unsigned.apk', tmp/'aligned.apk'
        run([D8.parent/'aapt2', 'link', '-I', SDK, '--manifest', HERE/'reader_fixture/AndroidManifest.xml',
             '-o', unsigned])
        with zipfile.ZipFile(unsigned, 'a', zipfile.ZIP_DEFLATED) as apk:
            apk.write(dex/'classes.dex', 'classes.dex')
        run([D8.parent/'zipalign', '-f', '4', unsigned, aligned])
        # Only this no-permission debug fixture uses this temporary local key.
        key = tmp/'fixture.p12'
        run([JAVA/'bin/keytool', '-genkeypair', '-keystore', key, '-storepass', 'fixture-only',
             '-keypass', 'fixture-only', '-alias', 'fixture', '-keyalg', 'RSA', '-keysize', '2048',
             '-validity', '3650', '-dname', 'CN=A9 silent key fixture'])
        output = args.out/'reader-fixture.apk'
        run([D8.parent/'apksigner', 'sign', '--ks', key, '--ks-pass', 'pass:fixture-only',
             '--key-pass', 'pass:fixture-only', '--out', output, aligned])
        run([D8.parent/'apksigner', 'verify', output])
    manifest = dict(files={'reader-fixture.apk': sha(output)},
                    sources={name: sha(HERE/'reader_fixture'/name) for name in SOURCES})
    (args.out/'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(args.out)


if __name__ == '__main__':
    main()

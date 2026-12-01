#!/usr/bin/env python3
"""Host preparation for the silent decoder probe. No device discovery/access."""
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
SDK = Path('/nix/store/ynv47k6r22z1x1062cyqvxyvxwmbv42h-android-sdk-platforms-36/libexec/android-sdk/platforms/android-36/android.jar')
JAVA = Path('/nix/store/fnshd55b29s6z88mfl3ilmdqfb7l3dqi-openjdk-21.0.7+6')
D8 = Path('/nix/store/iqyx3zkviyc1ik9snyhhw77aanc4b3zx-android-sdk-build-tools-36.0.0/libexec/android-sdk/build-tools/36.0.0/d8')
FFMPEG = Path('/nix/store/fqpym60z9jyv2a7cal8411axw7jbknxh-ffmpeg-headless-9.0.2-bin/bin/ffmpeg')
KEY = '2b7e151628aed2a6abf7158809cf4f3c'
KID = '000102030405060708090a0b0c0d0e0f'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def encrypt_command(clip, output):
    # A17 MPEG4Source publishes sample crypto metadata in fragmentedRead().
    # Plain stbl/senc CENC MP4s decrypt in ffmpeg, but getSampleCryptoInfo()
    # returns false on Android's nonfragmented read path. Keep the AVC bytes.
    return [FFMPEG, '-nostdin', '-v', 'error', '-i', clip, '-map', '0:v:0', '-an', '-c:v', 'copy',
            '-encryption_scheme', 'cenc-aes-ctr', '-encryption_key', KEY, '-encryption_kid', KID,
            '-movflags', '+frag_keyframe+empty_moov+default_base_moof', output]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--clear-fixture', type=Path,
                    help='reuse a generated avc.mp4; prepare probe/CENC without creating an encoder')
    args = ap.parse_args()
    os.umask(0o077)
    need_free = 15 * 1024**3 + 16 * 1024**2
    if shutil.disk_usage(args.out.parent).free < need_free:
        ap.error('retain 15GiB floor plus 16MiB preparation budget')
    args.out.mkdir()  # Never reuse a prior bundle silently.
    env = dict(os.environ, JAVA_HOME=str(JAVA), PATH=str(JAVA / 'bin') + ':' + os.environ['PATH'])
    with (args.out / 'prepare.log').open('w') as log:
        def run(argv, **kwargs):
            return subprocess.run(list(map(str, argv)), check=True, env=env,
                                  stderr=log, timeout=90, **kwargs)
        with tempfile.TemporaryDirectory(dir=args.out) as tmp:
            tmp = Path(tmp)
            classes, dex = tmp / 'classes', tmp / 'dex'
            classes.mkdir(); dex.mkdir()
            run([JAVA / 'bin/javac', '--release', '8', '-g:source,lines', '-classpath', SDK, '-d', classes,
                 HERE / 'ResidualProbe.java'], stdout=log)
            run([D8, '--lib', SDK, '--min-api', '30', '--output', dex, *classes.rglob('*.class')], stdout=log)
            with zipfile.ZipFile(args.out / 'probe.jar', 'w', zipfile.ZIP_DEFLATED) as archive:
                archive.write(dex / 'classes.dex', 'classes.dex')
            clip = args.out / 'avc.mp4'
            if args.clear_fixture:
                shutil.copyfile(args.clear_fixture, clip)
            else:
                run([FFMPEG, '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x120:rate=6',
                     '-frames:v', '12', '-an', '-c:v', 'libx264', '-threads', '1', '-profile:v', 'baseline',
                     '-pix_fmt', 'yuv420p', '-g', '6', '-bf', '0', '-map_metadata', '-1',
                     '-fflags', '+bitexact', '-flags:v', '+bitexact', '-movflags', '+faststart', clip], stdout=log)
            # Host-only encoding of a generated silent fixture. The Android probe
            # cannot create an encoder. CENC sample IVs are parsed by MediaExtractor.
            run(encrypt_command(clip, args.out / 'encrypted.mp4'), stdout=log)
            raw = tmp / 'clear.yuv'
            run([FFMPEG, '-nostdin', '-v', 'error', '-i', clip, '-map', '0:v:0', '-an',
                 '-pix_fmt', 'yuv420p', '-f', 'rawvideo', raw], stdout=log)
            if raw.stat().st_size != 160 * 120 * 3 // 2 * 12:
                raise RuntimeError('unexpected host fixture frame count')
            # Independent host decrypt check before shipping encrypted bytes.
            decrypted = tmp / 'decrypted.yuv'
            run([FFMPEG, '-nostdin', '-v', 'error', '-decryption_key', KEY, '-i', args.out / 'encrypted.mp4',
                 '-map', '0:v:0', '-an', '-pix_fmt', 'yuv420p', '-f', 'rawvideo', decrypted], stdout=log)
            if sha(raw) != sha(decrypted):
                raise RuntimeError('host CENC clear hash mismatch')
            manifest = dict(frames=12, width=160, height=120, clear_yuv_sha256=sha(raw),
                            source_sha256=sha(HERE / 'ResidualProbe.java'),
                            files={name: sha(args.out / name) for name in ('probe.jar', 'avc.mp4', 'encrypted.mp4')})
            (args.out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(args.out)


if __name__ == '__main__':
    main()

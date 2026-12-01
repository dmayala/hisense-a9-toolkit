#!/usr/bin/env python3
"""Private B Android -> TWRP capture for persistent_plan.b_reference().

No mode transitions or persistent phone writes. Android stage pins local image
files and samples unlocked CE/DE; recovery stage measures all six partitions and
uses a9-readback's ext4 allowance to match the pinned local logical images.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess as sp
import sys
import tempfile

import persistent_plan as plan

REPO = Path(__file__).resolve().parents[2]
PRIVATE = Path('/home/user/A9/local')
LOGICAL = ('system_b', 'vendor_b', 'product_b', 'system_ext_b')
PROPS = ('ro.build.display.id', 'ro.build.version.security_patch', 'ro.build.version.sdk')
FILE_PATTERN = r'/data/(?:user|user_de)/0/[A-Za-z0-9._/-]+'
q = shlex.quote


class Refused(ValueError):
    """Messages here contain fixed diagnostics only, never transport output."""


def require(ok, why):
    if not ok:
        raise Refused(why)


def private_path(path):
    resolved = path.resolve()
    require(resolved.is_relative_to(PRIVATE.resolve()) and resolved != PRIVATE.resolve(),
                 'output must be under /home/user/A9/local/')
    require(not path.is_symlink(), 'output must not be a symlink')
    return resolved


def file_path(path):
    require(re.fullmatch(FILE_PATTERN, path) is not None and '..' not in Path(path).parts,
                 'selected file must be under app user0 CE/DE')
    return path


def save(path, data, complete=False):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, prefix='.b-reference-',
                                         delete=False) as f:
            temporary = Path(f.name)
            os.fchmod(f.fileno(), 0o600)
            json.dump(data, f, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        if complete:
            plan.b_reference(temporary)
        os.replace(temporary, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class Capture:
    def __init__(self):
        self.adb = os.environ['ADB']
        self.root = None

    def run(self, *argv, timeout=180):
        result = sp.run([str(x) for x in argv], stdin=sp.DEVNULL, stdout=sp.PIPE,
                        stderr=sp.PIPE, timeout=timeout)
        # Never echo transport output: it may contain identifiers or file paths.
        require(result.returncode == 0, 'read failed; no completed reference written')
        return result.stdout.decode().replace('\r', '').strip()

    def shell(self, cmd):
        return self.run(self.adb, 'shell', cmd)

    def rs(self, cmd):
        return self.shell(cmd if self.root else 'su -c '+q(cmd))

    def require_mode(self, mode):
        require(self.run(self.adb, 'get-state') == mode, 'wrong phone mode for capture stage')
        self.root = self.shell('id -u') == '0'
        require(self.rs('id -u') == '0', 'root read channel required')
        if mode == 'recovery':
            require(self.root and self.shell('getprop ro.twrp.version'), 'root TWRP required')

    def selected(self, paths, recovery=False):
        result = {}
        for path in paths:
            file_path(path)
            # TWRP does not bind /data/user/0 onto /data/data (measured 2026-11-01:
            # an empty directory there); read the same CE file at its real path.
            real = path
            if recovery and path.startswith('/data/user/0/'):
                real = '/data/data/'+path[len('/data/user/0/'):]
            self.rs('test -f '+q(real)+' && test ! -L '+q(real))
            result[path] = dict(sha256=self.rs('sha256sum < '+q(real)).split()[0],
                                owner=self.rs('stat -c %u:%g '+q(real)),
                                label=self.rs('ls -Zd '+q(real)).split()[0])
        return result

    def bootstrap(self):
        # Validate the existing B fresh-key path; never execute it here.
        require(self.shell('getprop external_storage.casefold.enabled') in ('', 'false') and
                     self.shell('getprop ro.crypto.state') == 'encrypted' and
                     self.shell('getprop ro.crypto.type') == 'file',
                     'B wrapped/no-casefold bootstrap properties differ')
        script = self.rs('cat /vendor/bin/a9ml-wrapped-start.sh')
        require('if [ -d /metadata/vold/metadata_encryption/key ]; then' in script and
                     'vdc cryptfs mountFstab /dev/block/by-name/userdata /data false ""' in script and
                     'vdc cryptfs encryptFstab /dev/block/by-name/userdata /data true f2fs false 0 "" ""' in script,
                     'existing mainline fresh-key bootstrap not found')
        fstab = self.rs('cat /vendor/etc/fstab.hlte556n')
        rows = [line.split() for line in fstab.splitlines() if line.strip() and not line.lstrip().startswith('#')]
        data = [r for r in rows if len(r) == 5 and r[1] == '/data']
        required = {'fileencryption=aes-256-xts:aes-256-cts:v2+inlinecrypt_optimized+wrappedkey_v0',
                    'metadata_encryption=aes-256-xts:wrappedkey_v0',
                    'keydirectory=/metadata/vold/metadata_encryption'}
        require(len(data) == 1 and data[0][0] in ('/dev/block/by-name/userdata',
                     '/dev/block/bootdevice/by-name/userdata') and data[0][2] == 'f2fs' and
                     required <= set(data[0][4].split(',')) and
                     not any('fscompress' in r[-1].split(',') for r in rows),
                     'mainline physical wrapped fstab differs')

    def android(self, args, images):
        self.require_mode('device')
        require(self.shell('getprop ro.boot.slot_suffix') == '_b' and
                     self.shell('getprop sys.boot_completed') == '1' and
                     self.rs('am get-started-user-state 0') == 'RUNNING_UNLOCKED',
                     'healthy unlocked Android B required')
        self.bootstrap()
        paths = args.file
        if not paths:
            # No marker creation. Prefer small preferences/files over mutable DBs.
            paths = []
            for base in ('/data/user/0', '/data/user_de/0'):
                candidates = self.rs('find '+base+' -maxdepth 4 -type f').splitlines()
                candidates = [p for p in candidates if re.fullmatch(FILE_PATTERN, p) and
                              '..' not in Path(p).parts and '/cache/' not in p and '/code_cache/' not in p]
                require(candidates, 'no CE/DE sample found; supply explicit --file paths')
                paths.append(min(candidates, key=lambda p: ('/shared_prefs/' not in p,
                                                           '/files/' not in p, p)))
        files = self.selected(paths)
        props = {p: self.shell('getprop '+p) for p in PROPS}
        require(all(props.values()), 'missing Android identity properties')
        uids = '\n'.join(sorted(self.rs('pm list packages -U').splitlines()))+'\n'
        require(uids.startswith('package:'), 'missing package/UID reference')
        data = dict(images={}, props=props, fresh_key_bootstrap='mainline-wrapped-no-casefold',
                    packages_uids_sha256=hashlib.sha256(uids.encode()).hexdigest(), files=files,
                    capture=dict(stage='android', android_at=datetime.now(timezone.utc).isoformat(),
                                 local_images=images))
        # Keep this stage explicitly incomplete. Recovery supplies actual image
        # records before the finished reference goes through the real validator.
        require(any(p.startswith('/data/user/0/') for p in files) and
                     any(p.startswith('/data/user_de/0/') for p in files), 'both CE and DE samples required')
        save(args.out, data)
        print('Private Android B reference saved. Next: coordinator backup/recovery route, then recovery capture.')

    def recovery(self, args):
        data = json.loads(args.out.read_text())
        self.require_mode('recovery')
        require(self.selected(data['files'], recovery=True) == data['files'],
                     'CE/DE sample changed or recovery did not decrypt B; recapture with the fresh backup')
        records = {}
        # a9-readback needs host chunk scratch only for ext4 differences. Keep
        # every host write under local/, and recovery scratch exclusively /tmp.
        with tempfile.TemporaryDirectory(prefix='.b-reference-readback-', dir=args.out.parent) as scratch:
            env = dict(os.environ, TMPDIR=scratch)
            for part in plan.B_PARTS:
                dev = '/dev/block/'+('mapper/' if part in LOGICAL else 'by-name/')+part
                size = int(self.rs('blockdev --getsize64 '+dev))
                digest = self.rs('sha256sum < '+dev).split()[0]
                require(size > 0 and re.fullmatch('[0-9a-f]{64}', digest), 'invalid partition measurement')
                records[part] = dict(size=size, sha256=digest)
                if part in LOGICAL:
                    matches = []
                    for image in data['capture']['local_images'][part]:
                        plan.record(Path(image['path']), image)
                        if image['size'] != size:
                            continue
                        result = sp.run([str(REPO/'scripts/a9-readback.sh'), '--recovery-read-only',
                                         part, image['path']], env=env, stdin=sp.DEVNULL,
                                        stdout=sp.PIPE, stderr=sp.PIPE, timeout=1800)
                        if result.returncode == 0:
                            matches.append(image)
                            break
                    require(matches, 'no local image matches partition size/content: '+part)
                    records[part]['readback_image'] = matches[0]
        data['images'] = records
        data['capture'].update(stage='complete', recovery_at=datetime.now(timezone.utc).isoformat())
        save(args.out, data, complete=True)
        print('Private B reference complete; persistent_plan.b_reference() PASS. TWRP retained.')


def arguments(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stage', choices=('android', 'recovery'), required=True)
    p.add_argument('--out', type=Path, required=True, help='private JSON under /home/user/A9/local/')
    p.add_argument('--image', action='append', default=[], metavar='PART=PATH',
                   help='Android: frozen candidate per logical B partition; repeat a part for alternative sizes')
    p.add_argument('--file', action='append', default=[], help='CE/DE file to sample (otherwise select existing files)')
    p.add_argument('--validate-only', action='store_true', help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    args.out = private_path(args.out)
    images = {}
    if args.stage == 'android':
        require(not args.out.exists(), 'output exists; use a fresh private path')
        for value in args.image:
            part, path = value.split('=', 1)
            require(part in LOGICAL, 'only the four fixed logical B image candidates are accepted')
            path = Path(path).resolve()
            require(path.is_file(), 'local logical image missing')
            rec = dict(path=str(path), size=path.stat().st_size)
            require(rec['size'] > 0, 'empty local logical image')
            rec['sha256'] = plan.sha(path)
            sidecar = Path(str(path)+'.sha256')
            require(not sidecar.exists() or sidecar.read_text().split()[0] == rec['sha256'],
                    'local logical image sidecar mismatch')
            images.setdefault(part, []).append(rec)
        require(set(images) == set(LOGICAL), 'four --image PART=PATH arguments required')
        for path in args.file:
            file_path(path)
        if args.file:
            require(any(p.startswith('/data/user/0/') for p in args.file) and
                         any(p.startswith('/data/user_de/0/') for p in args.file), 'both CE and DE samples required')
    else:
        require(not args.image and not args.file, 'recovery uses the saved Android selection')
        require(args.out.is_file() and args.out.stat().st_mode & 0o777 == 0o600,
                     'private Android reference mode 0600 required')
        data = json.loads(args.out.read_text())
        require(data.get('capture', {}).get('stage') == 'android',
                     'unconsumed Android stage required; never overwrite a completed capture')
        require(set(data['capture']['local_images']) == set(LOGICAL), 'local image tuple missing')
        for candidates in data['capture']['local_images'].values():
            for rec in candidates:
                plan.record(Path(rec['path']), rec)
    return args, images


def main():
    try:
        args, images = arguments(sys.argv[1:])
        if not args.validate_only:
            owner = int(os.environ.get('A9_USB_LOCK_OWNER', '0'))
            require(os.environ.get('A9_USB_LOCKED') == '1' and owner > 1,
                    'invoke the shell entry under the existing USB lock')
            os.kill(owner, 0)
            capture = Capture()
            if args.stage == 'android':
                capture.android(args, images)
            else:
                capture.recovery(args)
        return 0
    except Refused as exc:
        print('B-reference capture refused: '+str(exc)+'. No completed reference written.', file=sys.stderr)
        return 1
    except (ValueError, KeyError, IndexError, OSError, sp.SubprocessError):
        # Exception details and argv may contain private paths/identifiers.
        print('B-reference capture refused (inputs, mode, readback or CE/DE mismatch); no completed reference written.',
              file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())

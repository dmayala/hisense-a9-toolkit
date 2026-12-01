#!/usr/bin/env python3
"""Small strict capture fake; never dispatches to real device tools."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys

root = Path(os.environ['FAKE_B_REFERENCE'])
s = json.loads((root/'phone.json').read_text())
args = sys.argv[1:]
with (root/'calls.jsonl').open('a') as f:
    f.write(json.dumps(args)+'\n')


def done(out='', rc=0):
    if out:
        print(out)
    sys.exit(rc)


def block(dev):
    return Path(s['blocks'][dev.rsplit('/', 1)[-1]])


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


if args == ['start-server']:
    done()
if args == ['get-state']:
    done(s['mode'])
if args[0] == 'pull':
    assert args[1] == '/tmp/a9-readback.FAKE1234' and s['mode'] == 'recovery'
    shutil.copyfile(root/'remote-chunk', args[2])
    done()
assert args[0] == 'shell' and len(args) == 2
cmd = args[1]
if cmd.startswith('su -c '):
    assert not s['root'] and s['mode'] == 'device'
    cmd = shlex.split(cmd)[2]
    if cmd == 'id -u':
        done('0')
if cmd == 'id -u':
    done('0' if s['root'] else '2000')
if cmd.startswith('getprop '):
    done(s['props'].get(cmd[8:], ''))
if cmd == 'am get-started-user-state 0':
    done('RUNNING_UNLOCKED' if s.get('unlocked', True) else 'RUNNING_LOCKED')
if cmd == 'cat /vendor/bin/a9ml-wrapped-start.sh':
    done(s['bootstrap'])
if cmd == 'cat /vendor/etc/fstab.hlte556n':
    done(s['fstab'])
if cmd == 'pm list packages -U':
    done('package:fake.z uid:10017\npackage:fake.a uid:10010')
def fpath(path):
    # Model TWRP: /data/user/0 is an empty directory; CE files live at /data/data.
    if s['mode'] == 'recovery':
        if path.startswith('/data/user/0/'):
            return None
        if path.startswith('/data/data/'):
            return '/data/user/0/'+path[len('/data/data/'):]
    return path


if cmd.startswith('find '):
    base = cmd.split()[1]
    done('\n'.join(p for p in s['files'] if p.startswith(base+'/')))
if cmd.startswith('test -f '):
    path = fpath(shlex.split(cmd)[2])
    done(rc=0 if path in s['files'] else 1)
if cmd.startswith('stat -c %u:%g '):
    path = fpath(shlex.split(cmd)[3])
    done(s['files'][path]['owner'] if path in s['files'] else '', rc=0 if path in s['files'] else 1)
if cmd.startswith('ls -Zd '):
    path = fpath(shlex.split(cmd)[2])
    done(s['files'][path]['label']+' '+path if path in s['files'] else '', rc=0 if path in s['files'] else 1)
if cmd.startswith('blockdev --getsize64 '):
    done(str(block(cmd.split()[-1]).stat().st_size))
if cmd.startswith('sha256sum < '):
    raw = shlex.split(cmd)[2]
    path = fpath(raw)
    if path in s['files']:
        done(s['files'][path]['sha256']+'  -')
    if raw.startswith('/data/'):
        done(rc=1)
    done(digest(block(raw).read_bytes())+'  -')
m = re.fullmatch(r'head -c (\d+) (\S+) \| sha256sum', cmd)
if m:
    done(digest(block(m[2]).read_bytes()[:int(m[1])])+'  -')
if cmd == 'mktemp /tmp/a9-readback.XXXXXXXX':
    assert s['mode'] == 'recovery'
    done('/tmp/a9-readback.FAKE1234')
if cmd == 'rm -f /tmp/a9-readback.FAKE1234':
    (root/'remote-chunk').unlink(missing_ok=True)
    done()
m = re.fullmatch(r'dd if=(\S+) of=/tmp/a9-readback.FAKE1234 bs=1048576 skip=(\d+) count=1 2>/dev/null', cmd)
if m:
    raw = block(m[1]).read_bytes()
    start = int(m[2])*1048576
    (root/'remote-chunk').write_bytes(raw[start:start+1048576])
    done()
hashes = []
for command in cmd.split('; '):
    m = re.fullmatch(r'dd if=(\S+) bs=(\d+) skip=(\d+) count=1 2>/dev/null \| head -c (\d+) \| sha256sum', command)
    if not m:
        break
    start = int(m[2])*int(m[3])
    hashes.append(digest(block(m[1]).read_bytes()[start:start+int(m[4])])+'  -')
else:
    done('\n'.join(hashes))
done('unknown fake request', 90)

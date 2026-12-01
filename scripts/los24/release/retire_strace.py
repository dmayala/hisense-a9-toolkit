"""Remove the unused strace payload from the accepted daily Wi-Fi runtime.

The historical trial controller is deliberately not an input. Its tracing
semantics differ. All live admission, regulatory and lifetime guards remain.
"""
import hashlib
import json

PREFIX = 'etc/a9-wifi/session/tools/'
PINS = {'bin/a9ml-wifi-session.sh': 'd1f87e651d6aa406588e1fd360162aee0225585a6f7967431d0bc9a4d431155a',
        PREFIX+'coordinator-target.sh': '5c3cd602c442104f18d67f6c644feb1b5b7b80bbf0f23e9414c406c84f435377'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError('selected daily strace retirement input differs: '+old)
    return text.replace(old, new)


def delta(root, changed):
    for name, pin in PINS.items():
        data = (root/name).read_bytes()
        if sha(data) != pin or name in changed:
            raise ValueError('expected accepted r7 daily controller: '+name)
    name = 'bin/a9ml-wifi-session.sh'
    text = (root/name).read_text()
    for old, new in [('strace_sha= ', ''), ('for f in strace iw ', 'for f in iw '),
                     ('"$TOOLS/strace" ', ''), ('strace_sha=$(sums strace); ', ''),
                     ('[ -n "$strace_sha" ] && ', ''), ('prepare "$strace_sha" ', 'prepare ')]:
        text = replace(text, old, new)
    changed[name] = text.encode()
    name = PREFIX+'coordinator-target.sh'
    text = (root/name).read_text()
    lines = text.splitlines(keepends=True)
    drop = [line for line in lines if line.startswith('STRACE_SHA256=') or line.lstrip().startswith('strace)')]
    if len(drop) != 2:
        raise ValueError('daily strace constants/cases differ')
    for line in drop:
        text = replace(text, line, '')
    text = replace(text, '[ "$#" = 4 ] || die \'prepare STRACE_SHA256 IW_SHA256 AUDIT_AWK_SHA256\'',
                   '[ "$#" = 3 ] || die \'prepare IW_SHA256 AUDIT_AWK_SHA256\'')
    text = replace(text, 'tool strace "$2"; tool iw "$3"; tool audit-opens.awk "$4"',
                   'tool iw "$2"; tool audit-opens.awk "$3"')
    if 'strace' in text or 'STRACE' in text or '/vendor/bin/a9-wifi-lifetime' not in text:
        raise ValueError('unexpected daily tracing or missing lifetime owner')
    changed[name] = text.encode()
    name = PREFIX+'coordinator-tools.lock.json'
    lock = json.loads((root/name).read_bytes())
    if [row['name'] for row in lock['tools']] != ['strace', 'iw']:
        raise ValueError('selected daily tool lock differs')
    lock['tools'] = [row for row in lock['tools'] if row['name'] != 'strace']
    changed[name] = (json.dumps(lock, indent=2)+'\n').encode()
    sums = {}
    for line in (root/(PREFIX+'SHA256SUMS')).read_text().splitlines():
        digest, member = line.split()
        if member != 'strace':
            sums[member] = sha(changed.get(PREFIX+member, (root/(PREFIX+member)).read_bytes()))
    changed[PREFIX+'SHA256SUMS'] = ''.join(h+'  '+n+'\n' for n,h in sorted(sums.items())).encode()
    name = 'etc/a9-wifi/session/manifest.json'
    manifest = json.loads((root/name).read_bytes())
    manifest['files'].pop(PREFIX+'strace')
    for member in manifest['files']:
        if member in changed:
            manifest['files'][member] = sha(changed[member])
    changed[name] = (json.dumps(manifest, indent=2)+'\n').encode()
    return [PREFIX+'strace']

# SPDX-License-Identifier: Apache-2.0
"""Project-owner Apache grant for our integration, preserving upstream terms.

Only textual formats with supported comments get an inline SPDX declaration.
Binary/JSON/hash/protocol files receive the same SPDX entry in the installed
NOTICE and machine-readable project manifest, without corrupting their format.
"""
import hashlib
import json
from pathlib import Path
import re

from distribution_policy import decision

SPDX='SPDX-License-Identifier: Apache-2.0'


def sha(data):return hashlib.sha256(data).hexdigest()


def mark(name,data):
    if not data or data.startswith((b'\x7fELF',b'PK')):return data
    if SPDX.encode() in data:return data
    try:text=data.decode('utf-8')
    except UnicodeDecodeError:return data
    if text.startswith('#!'):
        first,rest=text.split('\n',1);return (first+'\n# '+SPDX+'\n'+rest).encode()
    suffix=Path(name).suffix
    if suffix=='.xml':
        comment='<!-- '+SPDX+' -->\n'
        if text.startswith('<?xml'):
            end=text.index('?>')+2
            text=text[:end]+'\n'+comment+text[end:].lstrip('\n')
        else:text=comment+text
    elif suffix=='.cil':text='; '+SPDX+'\n'+text
    elif suffix in ('.rc','.sh','.awk','.prop') or name=='build.prop':text='# '+SPDX+'\n'+text
    else:return data
    return text.encode()


def delta(root,changed,removed):
    root=Path(root);entries=[]
    for path in sorted(root.rglob('*')):
        if path.is_symlink() or not path.is_file():continue
        name=str(path.relative_to(root))
        if name in removed or decision('/vendor/'+name)[0]!='project-apache':continue
        original=changed.get(name,path.read_bytes());updated=mark(name,original)
        if updated!=original:changed[name]=updated
        entries.append({'path':'/vendor/'+name,'spdx_license_identifier':'Apache-2.0',
                        'sha256':sha(updated),'inline_spdx':SPDX.encode() in updated,
                        'notice_entry_required':True})
    # Recompute all digests affected by comment-only SPDX additions, including
    # the controller/tool manifest produced by retire_strace. No radio guard,
    # executable option, regulatory command or lifetime behavior is changed.
    prefix='etc/a9-wifi/session/tools/'
    sums=prefix+'SHA256SUMS'
    if (root/sums).is_file():
        original=changed.get(sums,(root/sums).read_bytes()).decode();values={}
        for line in original.splitlines():
            _,name=line.split()
            values[name]=sha(changed.get(prefix+name,(root/(prefix+name)).read_bytes()))
        changed[sums]=''.join(h+'  '+n+'\n' for n,h in sorted(values.items())).encode()
    manifest='etc/a9-wifi/session/manifest.json'
    if (root/manifest).is_file():
        value=json.loads(changed.get(manifest,(root/manifest).read_bytes()))
        for name in value['files']:
            if name in changed:value['files'][name]=sha(changed[name])
        changed[manifest]=(json.dumps(value,indent=2)+'\n').encode()
    for row in entries:
        name=row['path'].removeprefix('/vendor/')
        if name in changed:row['sha256']=sha(changed[name])
    return entries

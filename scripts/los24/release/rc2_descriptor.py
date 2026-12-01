#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""RC2 release descriptor (`release.json`) and Data identity, measured from the final images.

Host only. Reads system.img and vendor.img read-only with debugfs; nothing is mounted.

  describe --images DIR --release-id RC2 --sequence 2 --out release.json

Facts (all measured, none typed in): SDK and full SDK, security patch (system), vendor security patch,
the platform signer (sha256 of the DER certificate tagged seinfo=platform in plat_mac_permissions.xml), and `data_id`.

data_id (Data compatibility identity) is the sha256 of this canonical JSON (sorted keys, no whitespace):
  {"apex_pubkeys":[sorted unique sha256 of every apex_pubkey in /system/apex/*.apex|*.capex],
   "data_epoch":"los24-v1", "fbe_protocol":"a9-hw-wrapped-v1",
   "keymaster_patch":<vendor security patch>, "mac_signers":[sorted sha256 of each signer in
   plat_mac_permissions.xml], "platform_cert_sha256":<as above>, "schema":1}
It changes when the platform/shared-UID signers, an APEX signing key, the Keymaster patch level or the
wrapped-FBE protocol changes, i.e. exactly when existing Data could stop working. A fresh install does not
compare it (Data is formatted); the update policy refuses an update when it differs.
"""
import argparse
import hashlib
import io
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_policy as policy

PROTOCOL = 'a9-hw-wrapped-v1'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def debugfs_cat(image, path):
    r = subprocess.run(['debugfs', '-R', 'cat ' + path, str(image)], capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise ValueError('debugfs cannot read %s in %s' % (path, Path(image).name))
    return r.stdout


def debugfs_ls(image, path):
    r = subprocess.run(['debugfs', '-R', 'ls -p ' + path, str(image)], capture_output=True, text=True)
    return [f.split('/')[5] for f in r.stdout.splitlines() if f.count('/') >= 6 and f.split('/')[5] not in ('.', '..')]


def props(text):
    out = {}
    for line in text.splitlines():
        if '=' in line and not line.startswith('#'):
            k, v = line.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def mac_signers(xml_text):
    """sha256(DER) of every signer in plat_mac_permissions.xml, and the one tagged seinfo=platform."""
    root = ET.fromstring(xml_text)
    allsig, platform = set(), set()
    for signer in root.iter('signer'):
        h = sha(bytes.fromhex(signer.attrib['signature']))
        allsig.add(h)
        if any(e.tag == 'seinfo' and e.attrib.get('value') == 'platform' for e in signer):
            platform.add(h)
    if len(platform) != 1:
        raise ValueError('expected exactly one platform signer in plat_mac_permissions.xml')
    return sorted(allsig), platform.pop()


def apex_pubkeys(system, strict=True):
    keys, missing = set(), []
    for name in debugfs_ls(system, '/system/apex'):
        if not name.endswith(('.apex', '.capex')):
            continue
        data = debugfs_cat(system, '/system/apex/' + name)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if 'apex_pubkey' in z.namelist():
                keys.add(sha(z.read('apex_pubkey')))
            elif 'original_apex' in z.namelist():
                with zipfile.ZipFile(io.BytesIO(z.read('original_apex'))) as inner:
                    keys.add(sha(inner.read('apex_pubkey')))
            else:
                missing.append(name)
    if missing and strict:
        raise ValueError('APEX without apex_pubkey: ' + ', '.join(missing))
    return sorted(keys)


def measure(images):
    system, vendor = images / 'system.img', images / 'vendor.img'
    sp = props(debugfs_cat(system, '/system/build.prop').decode())
    vp = props(debugfs_cat(vendor, '/build.prop').decode())
    signers, cert = mac_signers(debugfs_cat(system, '/system/etc/selinux/plat_mac_permissions.xml').decode())
    facts = {
        'sdk': int(sp['ro.build.version.sdk']),
        'sdk_full': policy.full_sdk(sp['ro.build.version.sdk_full']),
        'security_patch': sp['ro.build.version.security_patch'],
        'vendor_security_patch': vp['ro.vendor.build.security_patch'],
        'platform_cert_sha256': cert,
    }
    ident = {'schema': 1, 'fbe_protocol': PROTOCOL, 'keymaster_patch': facts['vendor_security_patch'],
             'platform_cert_sha256': cert,
             'mac_signers': signers,
             'apex_pubkeys': apex_pubkeys(system)}
    return facts, ident


def data_id(ident, data_epoch):
    body = dict(ident, data_epoch=data_epoch)
    return sha(json.dumps(body, sort_keys=True, separators=(',', ':')).encode())


def describe(images, release_id, sequence, data_epoch='los24-v1', qualified=()):
    facts, ident = measure(images)
    value = {'schema': 1, 'device': 'HLTE556N', 'keys': 'test', 'gapps': 'none', **facts,
             'release_id': release_id, 'sequence': sequence, 'data_epoch': data_epoch,
             'data_id': data_id(ident, data_epoch), 'rollback_qualified_from': list(qualified), 'images': {}}
    for name in policy.BASE:
        p = images / name
        with p.open('rb') as f:
            value['images'][name] = {'sha256': hashlib.file_digest(f, 'sha256').hexdigest(), 'size': p.stat().st_size}
    return policy.validate(value), ident


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--images', type=Path, required=True, help='dir with boot.img dtbo.img system.img vendor.img')
    p.add_argument('--release-id', required=True)
    p.add_argument('--sequence', type=int, required=True)
    p.add_argument('--data-epoch', default='los24-v1')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--identity-out', type=Path, help='also write the data_id input (for review)')
    a = p.parse_args()
    value, ident = describe(a.images, a.release_id, a.sequence, a.data_epoch)
    with a.out.open('x') as f:
        f.write(json.dumps(value, indent=2, sort_keys=True) + '\n')
    if a.identity_out:
        a.identity_out.write_text(json.dumps(ident, indent=2, sort_keys=True) + '\n')
    print('release.json written; data_id', value['data_id'])


if __name__ == '__main__':
    main()

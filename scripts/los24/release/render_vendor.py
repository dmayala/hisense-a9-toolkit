#!/usr/bin/env python3
"""Render the RC1-B vendor delta onto an RC1-A runtime-identity tree.

Writes changed text and a removal list, never an image or device. The assembler
must retain original ownership/labels for replacements and remove each listed
member. RC1-A's seed removal/manifest regeneration is an independent input.
"""
import argparse
import hashlib
import json
from pathlib import Path

from recipe import hardware_init, vendor_properties
import parts_properties
import retire_strace
import debug_policy
import project_license


def usb_observer(text):
    start = text.index('# Begin bounded USB fallback\n')
    end = text.index('# End bounded USB fallback\n')+len('# End bounded USB fallback\n')
    text = text[:start]+'# Release: normal framework USB configuration only.\nusb_fb_done=1\n'+text[end:]
    poll = '''    if [ "$usb_fb_done" = 0 ]; then
        bound=$(cat "$G/UDC" 2>/dev/null)
        a9ml_usb_boot_fallback "$bound"
    fi
'''
    if text.count(poll) != 1:
        raise ValueError('selected USB fallback poll differs')
    return text.replace(poll, '')


def changes(root):
    root = Path(root)
    changed = {}
    for name, function in (
        ('build.prop', vendor_properties),
        ('etc/init/hw/init.hlte556n.rc', hardware_init),
        ('bin/a9ml-usb.sh', usb_observer),
    ):
        changed[name] = function((root/name).read_text()).encode()
    debug = 'etc/init/init.a9ml-debug.rc'
    text = (root/debug).read_text()
    block = 'on zygote-start && property:ro.a9ml.vendor=1\n    restart adbd\n'
    if text.count(block) != 1:
        raise ValueError('selected debug ADB restart differs')
    changed[debug] = text.replace(block, '').encode()
    contexts = 'etc/selinux/vendor_property_contexts'
    cil = 'etc/selinux/vendor_sepolicy.cil'
    context_text, cil_text = parts_properties.render((root/contexts).read_text(), (root/cil).read_text())
    changed[contexts] = context_text.encode()
    changed[cil] = cil_text.encode()
    removed = ['etc/adb_keys', 'etc/init/init.a9ml-early-adbd.rc', 'bin/a9ml-adbd']
    removed += [str(p.relative_to(root)) for p in sorted((root/'lib64/a9ml-adbd').rglob('*'))
                if p.is_file() or p.is_symlink()]
    removed += debug_policy.delta(root, changed)
    removed += retire_strace.delta(root, changed)
    project_license.delta(root, changed, set(removed))
    return changed, removed


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--vendor-tree', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    changed, removed = changes(a.vendor_tree)
    a.out.mkdir(parents=True, exist_ok=True)
    for name, data in changed.items():
        target = a.out/'files'/name
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.read_bytes() != data:
            ap.error('existing rendered output differs: '+name)
        target.write_bytes(data)
    result = dict(files={n: hashlib.sha256(d).hexdigest() for n,d in changed.items()},
                  remove_files=removed, remove_empty_directories=['lib64/a9ml-adbd'],
                  preserves_crypto_services=True, signing_identity_changed=False,
                  includes_runtime_identity_delta=False, final_policy_compiled=False)
    (a.out/'changes.json').write_text(json.dumps(result, indent=2)+'\n')
    print('Vendor release text delta prepared; merge RC1-A before image assembly.')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Pure host RC1-H preview on the retained accepted r7 tree. No native tools.

The final assembled-image gate inventories the finished SYSTEM too. This preview
does not claim a fresh image extraction, native policy check or final NOTICE GO.
"""
import argparse
import json
import os
from pathlib import Path
import tempfile

import artifacts as a
import debug_policy
import notice_policy
import plain_boot
import render_vendor


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--r7', type=Path, default=Path('/home/user/A9-build/los24-rc1/byakuya/assembly-fb2cb8c78ef9/attempts/attempt-heoctw8c'))
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    os.umask(0o077)
    source = args.r7/'final-tree'
    if a.sha(args.r7/'boot-rc1a.img') != '56c0bd8466dbc2ab93d70347c4e1d7b7120216b327a1aa26df990e4c9cc9783f':
        ap.error('accepted r7 boot differs')
    changed, removed = render_vendor.changes(source)
    boot, boot_report = plain_boot.transform((args.r7/'boot-rc1a.img').read_bytes())
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='rc1h-text-preview-') as temp:
        root = Path(temp)
        # Only init and executable text, never copied firmware/native objects.
        for path in sorted(source.rglob('*')):
            if path.is_symlink() or not path.is_file():
                continue
            name = str(path.relative_to(source))
            if name in removed:
                continue
            data = changed.get(name)
            if data is None and (path.suffix == '.rc' or path.stat().st_size < 512*1024):
                candidate = path.read_bytes()
                if path.suffix == '.rc' or candidate.startswith(b'#!'):
                    data = candidate
            if data is not None:
                target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
        inventory=debug_policy.inventory({'vendor':root}, boot)
        a.save(args.out/'debug-inventory.json',inventory)
    _, notices = notice_policy.vendor_delta(source, changed, set(removed), boot=boot)
    a.save(args.out/'notice-preview.json', notices)
    a.save(args.out/'preview.json', {'scope':'retained r7 snapshot + pure transforms, not final assembled user images',
        'debug_status':inventory['status'], 'services':len(inventory['services']),
        'actions':len(inventory['actions']), 'helper_loop_files':len(inventory['helper_loops_and_hooks']),
        'removed': {p:debug_policy.REMOVE.get(p,'prior secure ADB removal') for p in removed},
        'boot':boot_report, 'plain_boot_render_sha256':plain_boot.digest(boot),
        'notice_status':notices['status'], 'vendor_files':len(notices['files']),
        'boot_files':len(notices['boot_files']), 'unresolved_notice_paths':len(notices['unresolved']),
        'component_gaps':notices['component_gaps'], 'licence_texts':len(notice_policy.text_inputs()[1]),
        'native_operations':False,'hardware_tested':False})
    print(json.dumps({'debug':inventory['status'],'services':len(inventory['services']),
        'actions':len(inventory['actions']),'helper_loop_files':len(inventory['helper_loops_and_hooks']),
        'licence_texts':len(notice_policy.text_inputs()[1]),'notice':notices['status'],
        'unresolved_paths':len(notices['unresolved'])},indent=2))
    if inventory['errors']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()

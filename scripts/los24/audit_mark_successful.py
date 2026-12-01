#!/usr/bin/env python3
"""Offline compiled-policy checks for the R51 client and retained QTI HAL."""
import argparse
import hashlib
import json
from pathlib import Path

import setools


def audit(path):
    policy = setools.SELinuxPolicy(str(path))
    requirements = [
        ('init', 'a9ml_rootsh', 'process', 'transition'),
        ('a9ml_rootsh', 'shell_exec', 'file', 'entrypoint execute read open getattr map'),
        ('a9ml_rootsh', 'system_file', 'file', 'execute execute_no_trans read open getattr map'),
        ('a9ml_rootsh', 'toolbox_exec', 'file', 'execute execute_no_trans read open getattr map'),
        ('a9ml_rootsh', 'vendor_file', 'file', 'read open getattr'),
        ('a9ml_rootsh', 'boot_status_prop', 'file', 'read open getattr map'),
        ('a9ml_rootsh', 'exported_default_prop', 'file', 'read open getattr map'),
        ('a9ml_rootsh', 'hwbinder_device', 'chr_file', 'read write open ioctl map'),
        ('a9ml_rootsh', 'hal_bootctl_hwservice', 'hwservice_manager', 'find'),
        ('a9ml_rootsh', 'hwservicemanager', 'binder', 'call transfer'),
        ('hwservicemanager', 'a9ml_rootsh', 'binder', 'transfer'),
        ('a9ml_rootsh', 'hal_bootctl_default', 'binder', 'call transfer'),
        ('hal_bootctl_default', 'a9ml_rootsh', 'binder', 'transfer'),
        ('hal_bootctl_default', 'hal_bootctl_hwservice', 'hwservice_manager', 'add find'),
        ('hal_bootctl_default', 'a9_bootctrl_gpt_device', 'blk_file', 'open read write getattr ioctl lock'),
        ('hal_bootctl_default', 'block_device', 'dir', 'open read search getattr'),
        ('hal_bootctl_default', 'block_device', 'lnk_file', 'read getattr'),
        ('hal_bootctl_default', 'boot_block_device', 'blk_file', 'getattr'),
        ('hal_bootctl_default', 'misc_block_device', 'blk_file', 'open read write getattr ioctl'),
    ]
    rows = []
    for source, target, cls, perms in requirements:
        rules = list(setools.TERuleQuery(policy, ruletype=['allow'], source=source,
                                        target=target, tclass=[cls]).results())
        enabled = [r for r in rules if not getattr(r, 'conditional', None)]
        got = set().union(*(set(r.perms) for r in enabled))
        rows.append(dict(source=source, target=target, tclass=cls, required=perms.split(),
                         missing=sorted(set(perms.split())-got), rules=[str(r) for r in enabled]))
    permissive = sorted(str(t) for t in policy.types() if t.ispermissive)
    return dict(policy=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                rows=rows, missing_rows=sum(bool(r['missing']) for r in rows), permissive=permissive)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    result = {profile: audit(a.bundle/directory/'policy') for profile, directory in
              [('mount-only', 'system-policy-check'), ('initialize', 'initializer-policy-check')]}
    a.out.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps({k: dict(missing_rows=v['missing_rows'], permissive=v['permissive'],
                             sha256=v['sha256']) for k, v in result.items()}, indent=2))
    return int(any(r['missing_rows'] or set(r['permissive'])-{'su', 'backuptool'} for r in result.values()))


if __name__ == '__main__':
    raise SystemExit(main())

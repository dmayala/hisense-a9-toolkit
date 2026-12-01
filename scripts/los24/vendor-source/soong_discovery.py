# SPDX-License-Identifier: Apache-2.0
"""Source-only audit using the pinned Soong finder's pruning semantics."""
import os
from pathlib import Path

DEVICE_FILES = {
    'rc1m-batch2/platform-hals/Android.bp',
    'rc1m-batch2/platform-extra/Android.bp',
    'rc1m-batch2/project-resources/Android.bp',
    'rc1m-batch3/codec2-source/Android.bp',
    'rc1m-batch3/health-source/Android.bp',
    'rc1m-batch3/health-source/storage/Android.bp',
    *{'rc1m-batch3/legacy-source/'+p for p in (
        'Android.bp','libexif/Android.bp','libnl/Android.bp','libion/Android.bp',
        'wifi-iface/Android.bp')},
}
OVERLAY_FILES = {'1.0/Android.bp','1.1/Android.bp','utils/Android.bp'}
EVIDENCE = 'rc1m-batch3/legacy-source/evidence'


def inspect(root, groups, expected, pruned):
    """Reject extra/missing build files and unauthorized discovery markers.

    Soong ui/build/finder.go prunes siblings and descendants when it sees a
    .find-ignore or .out-dir file. Only our exact evidence marker is authorized.
    """
    root=Path(root);active=[];ignored=[];markers=[]
    for group in groups:
        start=root/group
        if not start.is_dir() or start.is_symlink():raise ValueError('regular source directory required: '+str(start))
        for base,dirs,files in os.walk(start,followlinks=False):
            directory=Path(base);relative=directory.relative_to(root).as_posix()
            if any((directory/name).is_symlink() for name in dirs+files):
                raise ValueError('source discovery symlink refused: '+relative)
            if '.out-dir' in files:raise ValueError('unauthorized .out-dir marker: '+relative)
            if '.find-ignore' in files:
                if relative not in pruned or (directory/'.find-ignore').read_bytes()!=b'':
                    raise ValueError('unauthorized .find-ignore marker: '+relative)
                markers.append(relative)
                ignored += [p.relative_to(root).as_posix() for p in directory.rglob('*')
                            if p.is_file() and p.suffix.lower() in ('.bp','.mk')]
                dirs[:]=[]
                continue
            active += [(directory/name).relative_to(root).as_posix() for name in files
                       if Path(name).suffix.lower() in ('.bp','.mk')]
    if set(markers)!=set(pruned):raise ValueError('required evidence discovery marker missing')
    if set(active)!=set(expected):
        raise ValueError('unexpected or missing staged build files: extra='+str(sorted(set(active)-set(expected)))+
                         ' missing='+str(sorted(set(expected)-set(active))))
    return {'active':sorted(active),'ignored':sorted(ignored),'pruned':sorted(markers)}


def audit(snapshot,overlay):
    device=inspect(snapshot,['rc1m-batch2','rc1m-batch3'],DEVICE_FILES,{EVIDENCE})
    external=inspect(overlay,['.'],OVERLAY_FILES,set())
    return {'status':'PASS','device':device,'configstore':external,
            'scope':'Source discovery only; actual Soong bootstrap remains a coordinator operation.'}

# SPDX-License-Identifier: Apache-2.0
"""Two source-built static RROs, using the existing vendor overlay inode policy."""
import copy

TARGETS = {'vendor/overlay/'+name+'.apk': name
           for name in ('A9SettingsNoFastPair', 'A9WhiteWallpaper')}
METADATA = {'kind': 'file', 'mode': '0644', 'uid': 0, 'gid': 0,
            'xattrs': {'security.selinux': 'dTpvYmplY3Rfcjp2ZW5kb3Jfb3ZlcmxheV9maWxlOnMwAA=='}}


def additions(reference, catalog):
    rows = {n: r for n, r in catalog['files'].items()
            if r.get('addition', {}).get('kind') == 'release-overlay'}
    if not rows:
        return {}
    if set(rows) != set(TARGETS):
        raise ValueError('release overlays require exactly the two approved destinations')
    template = reference['files'].get('overlay/A9Jack.apk', {})
    if {k: template.get(k) for k in METADATA} != METADATA:
        raise ValueError('release overlays require existing A9Jack vendor overlay metadata')
    if reference['files'].get('overlay', {}).get('kind') != 'directory':
        raise ValueError('existing vendor overlay directory required')
    result = {}
    for target, row in rows.items():
        if (set(row) != {'bucket', 'producer_kinds', 'module', 'addition', 'reason'}
                or row['bucket'] != 'project' or row['producer_kinds'] != ['project']
                or row['module'] != TARGETS[target]
                or row['addition'] != {'kind': 'release-overlay',
                                       'metadata_from': 'vendor/overlay/A9Jack.apk'}):
            raise ValueError('release overlay catalog policy differs: '+target)
        name = target.removeprefix('vendor/')
        if name in reference['files']:
            raise ValueError('release overlay addition must be absent from reference')
        result[name] = copy.deepcopy(METADATA)
    return result

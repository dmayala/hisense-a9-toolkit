# SPDX-License-Identifier: Apache-2.0
"""Finite ClearKey CAS migration from obsolete protobuf to platform runtimes.

Only two named files can be added. Reference inode metadata supplies permissions
and labels, never content; each payload still needs its native producer receipt.
"""
import copy
import runtime_inputs
import startup_dependencies
import release_overlays

VERSION = '6.33.5'
REASON = 'Current LOS ClearKey CAS was rebuilt against vendor protobuf 6.33.5; the obsolete 4.25.8 runtimes have no remaining consumer.'
RUNTIMES = {
    'vendor/lib64/libprotobuf-cpp-' + part + '-' + VERSION + '.so': {
        'module':'libprotobuf-cpp-' + part,
        'old':'vendor/lib64/libprotobuf-cpp-' + part + '-4.25.8.so',
        'old_sha256':digest,
    } for part,digest in (
        ('full','7fa030b8080521613437dba7fd26382b22f122a744ccdbebd70aaceaaa12887a'),
        ('lite','287ed6e035f0bd6882a57a2ce627bc63a35bf6a03394c46c6761d7e0a48cd3f1'))
}
METADATA = {'kind':'file', 'mode':'0644', 'uid':0, 'gid':0,
            'xattrs':{'security.selinux':'dTpvYmplY3Rfcjp2ZW5kb3JfZmlsZTpzMAA='}}


def additions(reference, catalog):
    kinds = {r['addition']['kind'] for r in catalog['files'].values() if 'addition' in r}
    if kinds - {'modern-cas-runtime','startup-dependency','runtime-dependency','release-overlay'}:
        raise ValueError('unknown runtime addition policy')
    startup = startup_dependencies.additions(reference,catalog)
    startup.update(runtime_inputs.additions(reference,catalog))
    startup.update(release_overlays.additions(reference,catalog))
    selected = {n:r for n,r in catalog['files'].items() if r.get('addition',{}).get('kind') == 'modern-cas-runtime'}
    if not selected:return startup
    if set(selected) != set(RUNTIMES):raise ValueError('only the two exact modern CAS runtime additions are allowed')
    rows = {}
    for target,policy in RUNTIMES.items():
        claim = selected[target];old = policy['old'];name = target.removeprefix('vendor/')
        expected = {'kind':'modern-cas-runtime', 'metadata_from':old, 'reference_sha256':policy['old_sha256']}
        if (set(claim) != {'bucket','producer_kinds','module','native_output_aliases','addition','reason'} or
                claim['addition'] != expected or claim.get('module') != policy['module'] or
                claim.get('native_output_aliases') != [target.replace('vendor/','VENDOR/',1)] or
                claim.get('bucket') != 'LOS' or claim.get('producer_kinds') != ['los']):
            raise ValueError('modern CAS runtime addition policy differs')
        prior = catalog['files'].get(old,{})
        if prior.get('bucket') != 'omit' or prior.get('omit') != REASON or prior.get('reference_sha256') != policy['old_sha256']:
            raise ValueError('obsolete CAS runtime must be explicitly omitted')
        template = reference['files'].get(old.removeprefix('vendor/'),{})
        if template.get('sha256') != policy['old_sha256'] or {k:template.get(k) for k in METADATA} != METADATA:
            raise ValueError('modern CAS runtime metadata template changed')
        if name in reference['files'] or reference['files'].get('lib64',{}).get('kind') != 'directory':
            raise ValueError('new CAS runtime requires its existing regular vendor lib64 directory')
        rows[name] = copy.deepcopy(METADATA)
    return dict(rows, **startup)

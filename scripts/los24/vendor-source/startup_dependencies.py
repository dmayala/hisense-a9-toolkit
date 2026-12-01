# SPDX-License-Identifier: Apache-2.0
"""Three finite startup DSOs: historical build log plus a current content seal.

The old supplement did not seal these dependency outputs individually. Its
successful build is corroboration, never a substitute for the new descriptor.
No build invocation, cache discovery, or retained-vendor payload is used here.
"""
import copy
from pathlib import Path
import re
import stat

import assemble
import inventory
import los_outputs


SPEC = {
    'vendor/lib64/android.hardware.graphics.allocator-V3-ndk.so': {
        'module': 'android.hardware.graphics.allocator-V3-ndk',
        'sha256': '0b9bc5c62abb3755891b3f22ef725fadf94cc7c34a61cd3487c587a7bd5c0f97',
        'metadata_from': 'vendor/lib64/android.hardware.boot-V1-ndk.so'},
    'vendor/lib64/android.hardware.bluetooth-V1-ndk.so': {
        'module': 'android.hardware.bluetooth-V1-ndk',
        'sha256': '286f1c35cb280ae1bc3539a273dc3cf25a27434eb2ba040abac9322d908855b0',
        'metadata_from': 'vendor/lib64/android.hardware.boot-V1-ndk.so'},
    'vendor/lib64/a9-video/libcodec2_hidl_plugin.so': {
        'module': 'libcodec2_hidl_plugin',
        'sha256': '7831771bb3f3edf0b5317a30b6c2311a3c3ec16a1b39c27c06fc41e237d42d80',
        'metadata_from': 'vendor/lib64/a9-video/libc2plugin_store.so'},
}
PRODUCERS = {
    'android.hardware.graphics.allocator-V3-ndk': (
        'hardware/interfaces/graphics/allocator/aidl', 'android_vendor_arm64_armv8-a_shared',
        'db072974a4ee70e26dac397ee4484681864af782c342deac8881bbf2e128e257'),
    'android.hardware.bluetooth-V1-ndk': (
        'hardware/interfaces/bluetooth/aidl', 'android_vendor_arm64_armv8-a_shared',
        'f68fa78164094548cd8d03eb7cb2cd920628aefb5af3e464d771ce8c142797d8'),
    'libcodec2_hidl_plugin': (
        'frameworks/av/media/codec2/hal/plugin', 'android_vendor_arm64_armv8-a_shared_cfi',
        '769ec31edd1c279a5f6fc31f97d988b87712fec1456f69d51075fc75f6c3fb6b'),
}
METADATA = {'kind': 'file', 'mode': '0644', 'uid': 0, 'gid': 0,
            'xattrs': {'security.selinux': 'dTpvYmplY3Rfcjp2ZW5kb3JfZmlsZTpzMAA='}}


def _selected(catalog):
    rows = {n: r for n, r in catalog['files'].items()
            if r.get('addition', {}).get('kind') == 'startup-dependency'}
    if rows and set(rows) != set(SPEC):
        raise ValueError('startup dependencies require exactly the three known destinations')
    for target, row in rows.items():
        spec = SPEC[target]
        if (set(row) != {'bucket', 'producer_kinds', 'module', 'native_output_aliases', 'addition', 'reason'}
                or row['bucket'] != 'LOS' or row['producer_kinds'] != ['los']
                or row['module'] != spec['module']
                or row['native_output_aliases'] != [target.replace('vendor/', 'VENDOR/', 1)]
                or row['addition'] != {'kind': 'startup-dependency', 'metadata_from': spec['metadata_from']}):
            raise ValueError('startup dependency catalog policy differs: '+target)
    return rows


def metadata_for(target):
    result=copy.deepcopy(METADATA)
    if target=='vendor/lib64/a9-video/libcodec2_hidl_plugin.so':
        result['xattrs']={'security.selinux':'dTpvYmplY3RfcjphOW1sX3ZpZGVvX2xpYl9maWxlOnMwAA=='}
    return result


def additions(reference, catalog):
    """Copy only ordinary inode metadata; content always needs a LOS producer."""
    result = {}
    for target in _selected(catalog):
        name = target.removeprefix('vendor/')
        template = reference['files'].get(SPEC[target]['metadata_from'].removeprefix('vendor/'), {})
        expected=metadata_for(target)
        if {k: template.get(k) for k in expected} != expected:
            raise ValueError('startup dependency requires its exact regular 0644 root library metadata')
        if name in reference['files'] or reference['files'].get(str(Path(name).parent), {}).get('kind') != 'directory':
            raise ValueError('startup dependency requires an absent file in an existing directory')
        result[name] = expected
    return result


def _hash(path, digest, records):
    path = Path(path)
    if (not path.is_absolute() or not re.fullmatch('[0-9a-f]{64}', str(digest))
            or not stat.S_ISREG(path.lstat().st_mode) or inventory.sha(path) != digest):
        raise ValueError('startup dependency file changed: '+str(path))
    records[str(path)] = digest
    return path


def _control(row, records):
    if not isinstance(row, dict) or set(row) != {'path', 'sha256'}:
        raise ValueError('startup dependency pinned path/SHA256 required')
    return _hash(row['path'], row['sha256'], records)


def resolve(profile, los, catalog):
    """Return qualified-input rows and all files needed for later revalidation."""
    selected = _selected(catalog)
    config = profile.get('startup_dependencies')
    if not config:
        return {}, {}
    if set(selected) != set(SPEC):
        raise ValueError('startup dependency descriptor requires its finite catalog selection')
    records = {}
    descriptor = _control(config, records)
    proof = assemble.load(descriptor)
    controls = {'native_build_completion', 'native_build_inputs', 'source_manifest', 'native_build_log'}
    if set(proof) - {'notice'} != {'schema', 'files'} | controls or proof['schema'] != 1 or set(proof['files']) != set(SPEC):
        raise ValueError('startup dependency descriptor must seal exactly three files')
    paths = {key: _control(proof[key], records) for key in controls}
    if 'notice' in proof:_control(proof['notice'], records)
    receipt = assemble.load(paths['native_build_completion'])
    plan = assemble.load(paths['native_build_inputs'])
    if (receipt.get('status') != 'PASS' or receipt.get('kind') != 'los-native-supplement'
            or receipt.get('shared_sources_restored') is not True or receipt.get('materialized') is not False):
        raise ValueError('startup dependencies require a successful restored native supplement')
    manifest_sha = proof['source_manifest']['sha256']
    if (manifest_sha != los['inputs']['source_manifest_sha256']
            or receipt.get('source_manifest_sha256') != manifest_sha
            or receipt.get('plan_sha256') != proof['native_build_inputs']['sha256']
            or receipt.get('targets') != plan.get('targets')
            or receipt.get('installed_rows') != plan.get('outputs')):
        raise ValueError('startup dependency original plan/source manifest differs')
    source_plan = _hash(plan['source_plan'], receipt['source_plan_sha256'], records)
    if receipt.get('r5_completion_sha256') != plan.get('r5_completion_sha256'):
        raise ValueError('startup dependency baseline completion differs')
    _hash(plan['r5_completion'], receipt['r5_completion_sha256'], records)
    log = paths['native_build_log'].read_text().splitlines()
    build = Path(profile['los']['build_out']).resolve()
    result = {}
    for target, spec in SPEC.items():
        row = proof['files'][target]
        if set(row) != {'module', 'path', 'sha256', 'metadata', 'log_lines'}:
            raise ValueError('startup dependency file trace differs')
        module = spec['module']
        project, variant, metadata_sha = PRODUCERS[module]
        parent = build/'soong/.intermediates'/project/module/variant
        payload = _hash(row['path'], row['sha256'], records)
        metadata = _control(row['metadata'], records)
        if (row['module'] != module or row['sha256'] != spec['sha256']
                or payload != parent/(module+'.so') or payload.resolve() != payload
                or metadata != parent/'meta_lic' or metadata.resolve() != metadata
                or row['metadata']['sha256'] != metadata_sha):
            raise ValueError('startup dependency exact native module/path/hash differs: '+target)
        license_data = los_outputs.metadata(metadata)
        if license_data.get('module_name') != [module]:
            raise ValueError('startup dependency native module metadata identity differs')
        lines = row['log_lines']
        if not isinstance(lines, list) or not lines:
            raise ValueError('startup dependency native log trace absent')
        seen = set()
        stages = set()
        for line in lines:
            if (not isinstance(line, dict) or set(line) != {'line', 'text'}
                    or type(line['line']) is not int or not 1 <= line['line'] <= len(log)
                    or line['line'] in seen or log[line['line']-1] != line['text']
                    or '//'+project+':'+module+' ' not in line['text']):
                raise ValueError('startup dependency native log line binding differs')
            seen.add(line['line'])
            match = re.search(r':'+re.escape(module)+r' (link|strip|copy) '+re.escape(module)+r'\.so$', line['text'])
            if match:
                stages.add(match[1])
        if stages != {'link', 'strip', 'copy'}:
            raise ValueError('startup dependency link/strip/copy log evidence incomplete')
        result[target] = {
            'kind': 'los', 'module': module, 'sha256': spec['sha256'],
            'producer_root': str(parent), 'source': payload.name,
            'producer_metadata': str(metadata), 'producer_metadata_sha256': metadata_sha,
            'native_build_receipt_sha256': proof['native_build_completion']['sha256'],
            'source_trace': {'mode': 'retrospective-log-plus-current-seal',
                             'descriptor_sha256': config['sha256'],
                             'source_manifest_sha256': manifest_sha,
                             'plan_sha256': proof['native_build_inputs']['sha256'],
                             'source_plan_sha256': records[str(source_plan)],
                             'native_build_log_sha256': proof['native_build_log']['sha256'],
                             'log_lines': copy.deepcopy(lines),
                             'prior_per_output_seal': False}}
    return result, records

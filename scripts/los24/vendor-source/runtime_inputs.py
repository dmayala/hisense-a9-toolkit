# SPDX-License-Identifier: Apache-2.0
"""Finite audio/camera native inputs, sealed now with original build evidence.

Historical logs corroborate native production; they are not original byte seals.
The two libxml2 destinations replace content and keep reference inode metadata.
"""
import copy
from pathlib import Path
import re

import assemble
import los_outputs
import startup_dependencies as startup


_AUDIO_TEMPLATE = 'vendor/lib64/a9-audio/android.hardware.audio.common-V4-ndk.so'
SPEC = {
    'vendor/lib64/a9-audio/'+module+'.so': {
        'module': module, 'sha256': digest, 'metadata_from': _AUDIO_TEMPLATE}
    for module, digest in (
        ('android.media.audio.common.types-V5-ndk', '86addd0de2287588ebe5ba1ac92df007ae20ca1d2e9c257bb0c6f7b35f314da3'),
        ('android.hardware.bluetooth.audio-V6-ndk', '0daad4e9dede2b141ee3cd067b7d8960ed40ec0096269adf58c21aba550feb8e'),
        ('android.hardware.audio.common-V5-ndk', 'e80f0675fbf8eee88ef5f27e9690cb3eb47bd4146f63bc79fbf9b087706b8f56'),
        ('android.hardware.audio.effect-V4-ndk', '059a2bb3cd871cea95b46cfab4dc729049f81fd5718e3adb2d96da6495778a5b'),
        ('android.hardware.audio.core.sounddose-V4-ndk', '224a56cf47660db52edf382553083ca314db57712ba11f927a3bdb560dc96724'),
        ('android.media.audio.eraser.types-V2-ndk', 'bbc82643d0487a26da22375020fe1cd84cae6344f09f5c21dc5251e6b0d2c81d'))
}
SPEC.update({
    'vendor/lib64/a9-camera/libui.so': {
        'module': 'libui', 'sha256': '0ea58978ae85ef47a68a5def3f6313688db1d2de1eebae4f447fc2d03a3ead98',
        'metadata_from': 'vendor/lib64/a9-camera/libgralloctypes.so'},
    **{target: {'module': 'libxml2', 'sha256': '2cd8632ca79e8c531d7379311eb1683650e54b8934c8d6efb7d00ba41511caff'}
       for target in ('vendor/lib64/a9-audio/libxml2.so', 'vendor/lib64/a9-wifi/hal/libxml2.so')},
})
SPEC.update({
    'vendor/lib64/a9-camera/'+module+'.so': {
        'module': module, 'sha256': digest,
        'metadata_from': 'vendor/lib64/a9-camera/libgralloctypes.so'}
    for module, digest in (
        ('android.hardware.graphics.allocator@3.0', '0c84b3649fe78ae8d3e203f76d5abe2fd9b311382b9991ab0ec27c26f65ad36c'),
        ('android.hardware.graphics.allocator@4.0', '6100b65354bfd71d90b29ae0c4ba9ae97937b001ddf71bb35c268d9fe8b9b764'),
        ('android.hardware.graphics.mapper@2.1', '316d7e3b654cf9e5af1c7e2d9d87f0257b41324af83e9a21492e3c0df68483ab'))
})
PRODUCERS = {
    'android.media.audio.common.types-V5-ndk': ('system/hardware/interfaces/media', 'android_vendor_arm64_armv8-a_shared', '3712f9b1f35120463fc029b51040802a77239c966f6d5b11806326c945f30ffc'),
    'android.hardware.bluetooth.audio-V6-ndk': ('hardware/interfaces/bluetooth/audio/aidl', 'android_vendor_arm64_armv8-a_shared', 'bf8dd0ae646e011a1125bd34765561c6b31bdd974debdd8f728b457e4b030ed3'),
    'android.hardware.audio.common-V5-ndk': ('hardware/interfaces/audio/aidl', 'android_vendor_arm64_armv8-a_shared', '7bdd3597af9faf311ffff72778a27f5d2d265fe51d94b405a615761a6cd1b5e1'),
    'android.hardware.audio.effect-V4-ndk': ('hardware/interfaces/audio/aidl', 'android_vendor_arm64_armv8-a_shared', '6ae7fe4047053d841278602b5a71fea62726c01ed953cc45690978d5e58a2ff4'),
    'android.hardware.audio.core.sounddose-V4-ndk': ('hardware/interfaces/audio/aidl', 'android_vendor_arm64_armv8-a_shared', 'b192039bbf92e9cdd565a518dd174fe9476c48739bf0dc19669b8e110dd18bad'),
    'android.media.audio.eraser.types-V2-ndk': ('system/hardware/interfaces/media', 'android_vendor_arm64_armv8-a_shared', 'aeb186cf6ea9ccc855af671d9ec02191c9fc1dd37c62d17de43510baf46f31ac'),
    'libxml2': ('external/libxml2', 'android_vendor_arm64_armv8-a_shared', 'd6005196296c0bf3a01f18a08f395ab7b60ede1b5ffc716e1a3a13131adbfefc'),
    'libui': ('frameworks/native/libs/ui', 'android_vendor_arm64_armv8-a_shared', '72e890c89fa1abe0fac5b30840ba84ab88b11978ad0b6535e1a82756887bcbc3'),
    'android.hardware.graphics.allocator@3.0': ('hardware/interfaces/graphics/allocator/3.0', 'android_vendor_arm64_armv8-a_shared', '84828ded2f19182e55600d8e3f7df254870f4bb868a8ff5bb07629a2ca1d8109'),
    'android.hardware.graphics.allocator@4.0': ('hardware/interfaces/graphics/allocator/4.0', 'android_vendor_arm64_armv8-a_shared', '0c0c84b068259f207019d7b94517e164d2c50d79ad9ad31e5f135b5b2fd48546'),
    'android.hardware.graphics.mapper@2.1': ('hardware/interfaces/graphics/mapper/2.1', 'android_vendor_arm64_armv8-a_shared', '1ddf5fb8757a0793a756bf685696add3fceab7794cacd0e296f4d663bb14865e'),
}


def _selected(catalog):
    rows = {n: r for n, r in catalog['files'].items()
            if r.get('addition', {}).get('kind') == 'runtime-dependency'}
    for target, row in rows.items():
        spec = SPEC.get(target, {})
        if ('metadata_from' not in spec
                or set(row) != {'bucket', 'producer_kinds', 'module', 'native_output_aliases', 'addition', 'reason'}
                or row['bucket'] != 'LOS' or row['producer_kinds'] != ['los']
                or row['module'] != spec['module']
                or row['native_output_aliases'] != [target.replace('vendor/', 'VENDOR/', 1)]
                or row['addition'] != {'kind': 'runtime-dependency', 'metadata_from': spec['metadata_from']}):
            raise ValueError('runtime dependency catalog policy differs: '+target)
    return rows


def metadata_for(target):
    result = copy.deepcopy(startup.METADATA)
    if target.startswith('vendor/lib64/a9-camera/'):
        result['xattrs'] = {'security.selinux': 'dTpvYmplY3RfcjphOW1sX2NhbWVyYV9saWJfZmlsZTpzMAA='}
    return result


def additions(reference, catalog):
    """Copy only the selected finite additions' ordinary reference metadata."""
    result = {}
    for target in _selected(catalog):
        name = target.removeprefix('vendor/')
        template = reference['files'].get(SPEC[target]['metadata_from'].removeprefix('vendor/'), {})
        expected = metadata_for(target)
        if {key: template.get(key) for key in expected} != expected:
            raise ValueError('runtime dependency requires regular 0644 root library metadata and exact label')
        if name in reference['files'] or reference['files'].get(str(Path(name).parent), {}).get('kind') != 'directory':
            raise ValueError('runtime dependency requires an absent file in an existing directory')
        result[name] = copy.deepcopy({key: template[key] for key in expected})
    return result


def resolve(profile, los, catalog):
    """Return selected raw producer rows and controls for later revalidation."""
    additions_selected = _selected(catalog)
    config = profile.get('runtime_inputs')
    if not config:
        return {}, {}
    selected = set(additions_selected)
    for target, spec in SPEC.items():
        if 'metadata_from' in spec or target not in catalog['files']:
            continue
        row = catalog['files'][target]
        if (row.get('bucket') != 'LOS' or row.get('producer_kinds') != ['los']
                or row.get('module') != spec['module'] or 'addition' in row):
            raise ValueError('runtime replacement catalog policy differs: '+target)
        selected.add(target)
    records = {}
    proof = assemble.load(startup._control(config, records))
    controls = {'native_build_completion', 'native_build_inputs', 'source_manifest', 'native_build_log'}
    if (set(proof) - {'notice'} != {'schema', 'files'} | controls
            or proof['schema'] != 1 or set(proof['files']) != set(SPEC)):
        raise ValueError('runtime input descriptor must seal exactly the twelve known destinations')
    paths = {key: startup._control(proof[key], records) for key in controls}
    if 'notice' in proof:
        startup._control(proof['notice'], records)
    receipt = assemble.load(paths['native_build_completion'])
    plan = assemble.load(paths['native_build_inputs'])
    if (receipt.get('status') != 'PASS' or receipt.get('kind') != 'los-native-supplement'
            or receipt.get('shared_sources_restored') is not True or receipt.get('materialized') is not False):
        raise ValueError('runtime inputs require a successful restored native supplement')
    manifest_sha = proof['source_manifest']['sha256']
    if (manifest_sha != los['inputs']['source_manifest_sha256']
            or receipt.get('source_manifest_sha256') != manifest_sha
            or receipt.get('plan_sha256') != proof['native_build_inputs']['sha256']
            or receipt.get('targets') != plan.get('targets')
            or receipt.get('installed_rows') != plan.get('outputs')):
        raise ValueError('runtime input original plan/source manifest differs')
    source_plan = startup._hash(plan['source_plan'], receipt['source_plan_sha256'], records)
    if receipt.get('r5_completion_sha256') != plan.get('r5_completion_sha256'):
        raise ValueError('runtime input baseline completion differs')
    startup._hash(plan['r5_completion'], receipt['r5_completion_sha256'], records)
    log = paths['native_build_log'].read_text().splitlines()
    build = Path(profile['los']['build_out']).resolve()
    result = {}
    for target, spec in SPEC.items():
        row = proof['files'][target]
        if set(row) != {'module', 'path', 'sha256', 'metadata', 'log_lines'}:
            raise ValueError('runtime input file trace differs')
        module = spec['module']
        project, variant, metadata_sha = PRODUCERS[module]
        parent = build/'soong/.intermediates'/project/module/variant
        payload = startup._hash(row['path'], row['sha256'], records)
        metadata = startup._control(row['metadata'], records)
        if (row['module'] != module or row['sha256'] != spec['sha256']
                or payload != parent/(module+'.so') or payload.resolve() != payload
                or metadata != parent/'meta_lic' or metadata.resolve() != metadata
                or row['metadata']['sha256'] != metadata_sha):
            raise ValueError('runtime input exact native module/path/hash differs: '+target)
        if los_outputs.metadata(metadata).get('module_name') != [module]:
            raise ValueError('runtime input metadata module identity differs')
        lines = row['log_lines']
        if not isinstance(lines, list) or not lines:
            raise ValueError('runtime input native log trace absent')
        seen, stages = set(), set()
        for line in lines:
            if (not isinstance(line, dict) or set(line) != {'line', 'text'}
                    or type(line['line']) is not int or not 1 <= line['line'] <= len(log)
                    or line['line'] in seen or log[line['line']-1] != line['text']
                    or '//'+project+':'+module+' ' not in line['text']):
                raise ValueError('runtime input native log line binding differs')
            seen.add(line['line'])
            match = re.search(r':'+re.escape(module)+r' (link|strip|copy) '+re.escape(module)+r'\.so$', line['text'])
            if match:
                stages.add(match[1])
        if stages != {'link', 'strip', 'copy'}:
            raise ValueError('runtime input normal-variant link/strip/copy log evidence incomplete')
        if target in selected:
            result[target] = {
                'kind': 'los', 'module': module, 'sha256': spec['sha256'],
                'producer_root': str(parent), 'source': payload.name,
                'producer_metadata': str(metadata), 'producer_metadata_sha256': metadata_sha,
                'native_build_receipt_sha256': proof['native_build_completion']['sha256'],
                'source_trace': {'mode': 'retrospective-log-plus-current-seal',
                                 'descriptor_sha256': config['sha256'], 'descriptor_target': target,
                                 'source_manifest_sha256': manifest_sha,
                                 'plan_sha256': proof['native_build_inputs']['sha256'],
                                 'source_plan_sha256': records[str(source_plan)],
                                 'native_build_log_sha256': proof['native_build_log']['sha256'],
                                 'metadata_sha256': metadata_sha, 'log_lines': copy.deepcopy(lines),
                                 'prior_per_output_seal': False}}
    return result, records

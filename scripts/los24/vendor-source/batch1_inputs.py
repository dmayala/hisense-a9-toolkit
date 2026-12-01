# SPDX-License-Identifier: Apache-2.0
"""Finite patched native audio/root-aconfig intake; never searches build caches.

Only the six named products are eligible. NOTICE is deliberately not an output.
An absent completion is pending; a present but invalid completion is an error.
"""
from pathlib import Path
import json
import re

import assemble
import inventory
import los_outputs


AUDIO = 'vendor/bin/hw/android.hardware.audio.service-aidl.a9'
TINYALSA = 'vendor/lib64/a9-audio/libtinyalsav2.so'
STORES = frozenset('vendor/etc/aconfig/'+name for name in
                   ('flag.info', 'flag.map', 'flag.val', 'package.map'))
TARGETS = frozenset({AUDIO, TINYALSA}) | STORES


def _load(path):
    try:
        value = json.loads(Path(path).read_text())
    except (OSError, ValueError) as error:
        raise ValueError('batch1 JSON absent or invalid: '+str(path)) from error
    if not isinstance(value, dict):
        raise ValueError('batch1 object required: '+str(path))
    return value


def _hash(path, expected):
    path = Path(path)
    if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected):
        raise ValueError('batch1 SHA256 identity required')
    if not path.is_file() or inventory.sha(path) != expected:
        raise ValueError('batch1 file changed: '+str(path))
    return path


def _local(root, value):
    path = Path(value)
    if not path.is_absolute():
        inventory.safe(value)
        path = root/path
    resolved = path.resolve()
    if not resolved.is_relative_to(root.resolve()) or path.is_symlink():
        raise ValueError('batch1 file escapes native result root')
    return resolved


def _file(root, row):
    if not isinstance(row, dict):
        raise ValueError('batch1 file trace required')
    path = _local(root, row['path'])
    _hash(path, row['sha256'])
    if type(row.get('bytes')) is not int or path.stat().st_size != row['bytes']:
        raise ValueError('batch1 native file size differs')
    return path


def resolve(profile, los, catalog):
    """Return qualified-input-compatible rows and immutable completion records.

    Schema and receipt validation are intentionally strict once a receipt exists.
    The coordinator may wire this optional adapter without a completed build.
    """
    config = profile.get('native_batch1')
    if not config:
        return {}, {}
    planfile = _hash(config['plan']['path'], config['plan']['sha256'])
    plan = _load(planfile)
    native = Path(config['receipt'])
    if not native.is_file():
        return {}, {}
    receipt = _load(native)
    bindingfile = Path(config['binding'])
    binding = _load(bindingfile)
    root = native.parent.resolve()
    if plan.get('schema') != 1 or plan.get('kind') != 'los-native-batch1-plan':
        raise ValueError('batch1 typed native plan required')
    if plan.get('output_root') and Path(plan['output_root']).resolve() != root:
        raise ValueError('batch1 native result root differs')
    if receipt.get('status') != 'PASS' or receipt.get('kind') != 'los-native-batch1':
        raise ValueError('batch1 successful typed native receipt required')
    if receipt.get('restored_shared_sources') is not True or receipt.get('materialized') is not False:
        raise ValueError('batch1 restored native-only completion required')
    plan_sha = config['plan']['sha256']
    native_sha = inventory.sha(native)
    if receipt.get('plan_sha256') != plan_sha or binding.get('plan_sha256') != plan_sha:
        raise ValueError('batch1 plan identity differs')
    if binding.get('schema') != 1 or binding.get('kind') != 'los-native-batch1-binding' or binding.get('receipt_sha256') != native_sha:
        raise ValueError('batch1 binding native receipt differs')
    if receipt.get('base_manifest_sha256') != los['inputs']['source_manifest_sha256']:
        raise ValueError('batch1 base manifest differs')
    for key in ('base_manifest_sha256', 'source_plan_sha256', 'patch_stack_sha256',
                'runner_sha256', 'template_sha256'):
        value = plan.get(key)
        if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value) or receipt.get(key) != value:
            raise ValueError('batch1 source/control identity differs: '+key)
    for key in ('controls', 'tools'):
        expected = plan.get(key)
        if not isinstance(expected, dict) or not expected or receipt.get(key) != expected:
            raise ValueError('batch1 source/tool trace differs: '+key)
        for name, digest in expected.items():
            _hash(name, digest)
    if not plan.get('patches') or receipt.get('patches') != plan['patches']:
        raise ValueError('batch1 applied patch trace differs')
    image = plan.get('container_image')
    if not isinstance(image, str) or not re.fullmatch('[0-9a-f]{64}', image) or receipt.get('container_image') != image:
        raise ValueError('batch1 native container identity differs')
    outputs = receipt.get('outputs')
    if not isinstance(outputs, dict) or set(outputs) != TARGETS or binding.get('files') != outputs:
        raise ValueError('batch1 exact six-output binding required')
    wanted = plan.get('outputs')
    if isinstance(wanted, list):
        names = [r['destination'] for r in wanted]
        planned_rows = {r['destination']: r for r in wanted}
    elif isinstance(wanted, dict):
        names = list(wanted)
        planned_rows = wanted
    else:
        raise ValueError('batch1 planned output map required')
    if len(names) != 6 or set(names) != TARGETS:
        raise ValueError('batch1 plan must name exactly six native destinations')
    if any(catalog['files'].get(n, {}).get('bucket') != 'LOS' for n in TARGETS):
        raise ValueError('batch1 destination must have LOS catalog bucket')
    notice = receipt.get('notice')
    if not isinstance(notice, dict) or notice.get('status') != 'REFUSED' or not notice.get('reason') or binding.get('notice') != notice:
        raise ValueError('batch1 final NOTICE refusal must remain explicit')
    files = receipt.get('files')
    if not isinstance(files, dict) or not files:
        raise ValueError('batch1 actual native file trace required')
    if set(files) != set(plan.get('native_targets', [])):
        raise ValueError('batch1 native target coverage differs')
    for row in files.values():
        _file(root, row)
    result = {}
    for target, row in outputs.items():
        source = _local(root, row['source'])
        _hash(source, row['sha256'])
        if type(row.get('bytes')) is not int or row['bytes'] != source.stat().st_size or not row.get('module'):
            raise ValueError('batch1 output identity incomplete')
        if row['module'] != planned_rows[target].get('module'):
            raise ValueError('batch1 producing module differs from plan')
        planned = planned_rows[target]
        if target != AUDIO:
            native_row = files.get(planned.get('native_output'))
            if not native_row or native_row['sha256'] != row['sha256'] or native_row['bytes'] != row['bytes']:
                raise ValueError('batch1 payload differs from selected native output')
        metadata = _local(root, row['producer_metadata'])
        _hash(metadata, row['producer_metadata_sha256'])
        trace = row.get('license_trace')
        if not isinstance(trace, dict) or trace.get('status') != 'SOURCE_LICENSES_ONLY_FINAL_NOTICE_PENDING':
            raise ValueError('batch1 license trace required')
        notices = trace.get('notices')
        selected = planned_rows[target].get('license_notices')
        if not isinstance(notices, list) or not notices or not isinstance(selected, list) or not selected:
            raise ValueError('batch1 selected nonempty source notices required')
        try:
            expected_notices = {plan['controls'][n] for n in selected}
        except (KeyError, TypeError) as error:
            raise ValueError('batch1 notice source must be pinned in controls') from error
        if {n.get('sha256') for n in notices} != expected_notices:
            raise ValueError('batch1 notice snapshot differs from selected source')
        for note in notices:
            if not _file(root, note).read_bytes().strip():
                raise ValueError('batch1 source NOTICE is empty')
        # Tinyalsa is a native module meta_lic. Extraction and store JSON records
        # are provenance, never evidence of a completed final NOTICE closure.
        if target == TINYALSA:
            native_meta = files.get(planned.get('metadata_target'))
            if not native_meta or native_meta['sha256'] != row['producer_metadata_sha256']:
                raise ValueError('batch1 tinyalsa metadata differs from native output')
            parsed = los_outputs.metadata(metadata)
            if not parsed.get('module_name'):
                raise ValueError('batch1 tinyalsa license metadata incomplete')
        else:
            provenance = _load(metadata)
            if target == AUDIO:
                apex = files.get(plan.get('apex_target'))
                if not apex or provenance.get('kind') != 'apex-extraction-provenance' or provenance.get('apex_sha256') != apex['sha256'] or provenance.get('member') != plan.get('apex_member') or provenance.get('service_sha256') != row['sha256'] or provenance.get('patches') != plan['patches'] or provenance.get('license_qualified') is not False:
                    raise ValueError('batch1 primary extraction trace differs')
            else:
                generated_plan = plan.get('generated_plan')
                expected_trace = {k: files[k] for k in plan.get('generated_trace_targets', []) if k in files}
                if not generated_plan or not expected_trace or provenance.get('kind') != 'native-vendor-aconfig-generation' or provenance.get('generated_plan_sha256') != plan['controls'].get(generated_plan) or provenance.get('files') != expected_trace or provenance.get('cache_source_inputs') != _load(generated_plan).get('cache_source_inputs') or provenance.get('license_qualified') is not False or provenance.get('final_cache_coverage_qualified') is not False:
                    raise ValueError('batch1 native vendor generator trace differs')
        result[target] = {'kind': 'los', 'producer_root': str(root),
                          'source': source.relative_to(root).as_posix(), 'sha256': row['sha256'],
                          'module': row['module'], 'producer_metadata': str(metadata),
                          'producer_metadata_sha256': row['producer_metadata_sha256'],
                          'license_trace': trace, 'plan_sha256': plan_sha,
                          'native_build_receipt_sha256': native_sha}
    return result, {str(p): inventory.sha(p) for p in (planfile, native, bindingfile)}

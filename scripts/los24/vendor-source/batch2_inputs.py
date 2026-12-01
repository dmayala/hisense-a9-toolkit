# SPDX-License-Identifier: Apache-2.0
"""Finite 13-row batch2 completion intake. No build/cache discovery or extraction.

A missing completion is pending; malformed present evidence is an error. Source
license snapshots do not grant final NOTICE acceptance.
"""
import json
import struct
from pathlib import Path
import re

import inventory
import los_outputs

HALS = frozenset('vendor/bin/hw/android.hardware.' + name + '-service.a9'
                 for name in ('gnss', 'radio', 'sensors', 'thermal', 'usb.gadget', 'vibrator'))
RESOURCES = frozenset(('vendor/etc/a9-aod/prefs.jar', 'vendor/overlay/A9Jack.apk',
                       'vendor/overlay/A9Wifi.apk'))
ICU = frozenset('vendor/lib64/a9-wrapped-stock/' + name + '.so'
                for name in ('libicui18n', 'libicuuc'))
LOS = ICU | {'vendor/bin/hw/android.hardware.boot-service.qti', 'vendor/bin/hw/hostapd'}
TARGETS = HALS | RESOURCES | LOS
RROS = frozenset(('vendor/overlay/A9Jack.apk', 'vendor/overlay/A9Wifi.apk'))
SOURCE_LICENSE_STATUS = 'SOURCE_LICENSES_ONLY_FINAL_NOTICE_PENDING'
IDENTITIES = ('base_manifest_sha256', 'source_plan_sha256', 'stage_digest',
              'runner_sha256', 'template_sha256', 'container_image')


def _load(path):
    try:
        value = json.loads(Path(path).read_text())
    except (OSError, ValueError) as error:
        raise ValueError('batch2 JSON absent or invalid: ' + str(path)) from error
    if not isinstance(value, dict):
        raise ValueError('batch2 JSON object required')
    return value


def _digest(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('batch2 SHA256 identity required')
    return value


def _hash(path, expected):
    path = Path(path)
    if not path.is_file() or inventory.sha(path) != _digest(expected):
        raise ValueError('batch2 pinned file changed: ' + str(path))
    return path


def _local(root, value):
    if not isinstance(value, str):
        raise ValueError('batch2 local path required')
    path = Path(value)
    if not path.is_absolute():
        inventory.safe(value)
        path = root / path
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError('batch2 file escapes native result root')
    return path.resolve()


def _file(root, row):
    if not isinstance(row, dict):
        raise ValueError('batch2 file trace required')
    path = _local(root, row['path'])
    _hash(path, row['sha256'])
    if type(row.get('bytes')) is not int or row['bytes'] != path.stat().st_size:
        raise ValueError('batch2 file size differs')
    return path


def _notices(root, plan, planned, row):
    trace = row.get('license_trace')
    if not isinstance(trace, dict) or trace.get('status') != SOURCE_LICENSE_STATUS:
        raise ValueError('batch2 source-only license trace required')
    selected, notes = planned.get('license_notices'), trace.get('notices')
    if not isinstance(selected, list) or not selected or not isinstance(notes, list) or not notes:
        raise ValueError('batch2 nonempty selected source notices required')
    try:
        expected = sorted(plan['controls'][n] for n in selected)
        actual = sorted(n['sha256'] for n in notes)
    except (KeyError, TypeError) as error:
        raise ValueError('batch2 notice source must be pinned in controls') from error
    if actual != expected:
        raise ValueError('batch2 notice snapshot differs from selected source')
    for note in notes:
        if not _file(root, note).read_bytes().strip():
            raise ValueError('batch2 source NOTICE is empty')
    return trace


def _icu(root, plan, planned, row, extraction, metadata):
    accepted = planned.get('accepted_target_files')
    if not isinstance(accepted, dict) or not Path(accepted['path']).is_absolute():
        raise ValueError('batch2 accepted ICU container identity required')
    container = _hash(accepted['path'], accepted['sha256'])
    if type(accepted.get('bytes')) is not int or container.stat().st_size != accepted['bytes']:
        raise ValueError('batch2 ICU container size differs')
    member = planned.get('icu_member')
    inventory.safe(member)
    soname = planned.get('required_soname')
    if soname != Path(planned['target']).name or member != 'lib64/' + soname:
        raise ValueError('batch2 ICU planned member/SONAME differs from target')
    if not isinstance(extraction, dict):
        raise ValueError('batch2 ICU extraction record required')
    expected = {'container_sha256': accepted['sha256'],
                'payload_sha256': _digest(extraction.get('payload_sha256')),
                'member': member, 'sha256': row['sha256'],
                'required_soname': soname, 'elf_machine': 183}
    if extraction != expected:
        raise ValueError('batch2 ICU extraction identity differs')
    provenance = _load(metadata)
    if provenance.get('kind') != 'icu-apex-extraction-provenance' or provenance.get('target') != planned['target'] or provenance.get('license_qualified') is not False or any(provenance.get(k) != v for k, v in expected.items()):
        raise ValueError('batch2 ICU metadata provenance differs')
    data = _local(root, row['source']).read_bytes()
    if len(data) < 64 or data[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H', data, 18)[0] != 183:
        raise ValueError('batch2 ICU ELF64 little-endian AArch64 required')


def _resolve(profile, los, catalog):
    config = profile.get('native_batch2')
    if not config:
        return {}, {}
    native = Path(config['receipt'])
    # No plan reads or cache fallback while native completion is absent.
    if not native.is_file():
        return {}, {}
    planfile = _hash(config['plan']['path'], config['plan']['sha256'])
    plan, receipt = _load(planfile), _load(native)
    bindingfile = Path(config['binding'])
    binding = _load(bindingfile)
    root, plan_sha, receipt_sha = native.parent.resolve(), inventory.sha(planfile), inventory.sha(native)
    if plan.get('schema') != 1 or plan.get('kind') != 'los-native-batch2-plan':
        raise ValueError('batch2 typed source plan required')
    if plan.get('output_root') and Path(plan['output_root']).resolve() != root:
        raise ValueError('batch2 native result root differs')
    if receipt.get('schema') != 1 or receipt.get('kind') != 'los-native-batch2' or receipt.get('status') != 'PASS':
        raise ValueError('batch2 successful typed completion required')
    if receipt.get('restored_shared_sources') is not True or receipt.get('materialized') is not False:
        raise ValueError('batch2 restored native-only completion required')
    if receipt.get('plan_sha256') != plan_sha or binding.get('plan_sha256') != plan_sha:
        raise ValueError('batch2 plan identity differs')
    if binding.get('schema') != 1 or binding.get('kind') != 'los-native-batch2-binding' or binding.get('receipt_sha256') != receipt_sha:
        raise ValueError('batch2 binding completion differs')
    if plan.get('base_manifest_sha256') != los['inputs']['source_manifest_sha256']:
        raise ValueError('batch2 base manifest differs')
    for key in IDENTITIES:
        if receipt.get(key) != _digest(plan.get(key)):
            raise ValueError('batch2 source/control identity differs: ' + key)
    for key in ('controls', 'tools'):
        pins = plan.get(key)
        if not isinstance(pins, dict) or not pins or receipt.get(key) != pins:
            raise ValueError('batch2 source/tool trace differs: ' + key)
        for name, digest in pins.items():
            if not Path(name).is_absolute():
                raise ValueError('batch2 absolute pinned source/tool path required')
            _hash(name, digest)
    wanted = plan.get('outputs')
    if not isinstance(wanted, list) or len(wanted) != 13 or any(not isinstance(r, dict) for r in wanted):
        raise ValueError('batch2 exact 13 planned rows required')
    planned = {r['target']: r for r in wanted}
    outputs = receipt.get('outputs')
    if set(planned) != TARGETS or not isinstance(outputs, dict) or set(outputs) != TARGETS or binding.get('files') != outputs:
        raise ValueError('batch2 exact 13-output binding required')
    for target in TARGETS:
        bucket = 'LOS' if target in LOS else 'project'
        if catalog['files'].get(target, {}).get('bucket') != bucket:
            raise ValueError('batch2 catalog bucket differs: ' + target)
        if planned[target].get('kind') != ('icu-apex' if target in ICU else 'native'):
            raise ValueError('batch2 planned producer kind differs')
    notice = receipt.get('notice')
    if not isinstance(notice, dict) or notice.get('status') != 'REFUSED' or not notice.get('reason') or binding.get('notice') != notice:
        raise ValueError('batch2 final NOTICE refusal must remain explicit')
    files = receipt.get('files')
    native_metadata, native_sources = {}, {}
    native_paths = []
    for target, planned_row in planned.items():
        if target in ICU:
            continue
        selected_source = outputs[target].get('native_source')
        if not isinstance(selected_source, str):
            raise ValueError('batch2 exact native payload selection required')
        inventory.safe(selected_source)
        fixed_source = planned_row.get('source')
        candidates = planned_row.get('source_candidates')
        if fixed_source is not None:
            if candidates is not None or selected_source != fixed_source:
                raise ValueError('batch2 native payload differs from planned source')
            inventory.safe(fixed_source)
        else:
            if target not in {'vendor/overlay/A9Jack.apk', 'vendor/overlay/A9Wifi.apk'} or not isinstance(candidates, list) or len(candidates) != 2 or len(set(candidates)) != 2 or selected_source not in candidates:
                raise ValueError('batch2 finite RRO payload selection required')
            for candidate in candidates:
                inventory.safe(candidate)
            name = Path(target).stem
            if not any(c.endswith('/vendor/overlay/' + name + '.apk') for c in candidates) or not any(c.endswith('/vendor/overlay/' + name + '/' + name + '.apk') for c in candidates):
                raise ValueError('batch2 RRO payload candidates differ')
        native_sources[target] = selected_source
        selected_meta = outputs[target].get('native_metadata', planned_row.get('metadata'))
        if not isinstance(selected_meta, str):
            raise ValueError('batch2 native metadata selection required')
        inventory.safe(selected_meta)
        hint = planned_row.get('metadata')
        if hint is not None:
            if selected_meta != hint:
                raise ValueError('batch2 metadata differs from exact planned native path')
        else:
            prefix = planned_row.get('metadata_prefix')
            if not isinstance(prefix, str):
                raise ValueError('batch2 fixed module metadata prefix required')
            inventory.safe(prefix.rstrip('/'))
            prefix = prefix.rstrip('/') + '/'
            suffix = selected_meta[len(prefix):] if selected_meta.startswith(prefix) else ''
            if not prefix.rstrip('/').endswith('/' + planned_row['module']) or len(suffix.split('/')) != 2 or not suffix.split('/')[0] or not suffix.endswith('/meta_lic'):
                raise ValueError('batch2 metadata outside planned module/variant scope')
            variant = suffix.split('/')[0]
            if variant != 'android_common' and (not variant.startswith('android_') or 'arm64' not in variant.split('_')):
                raise ValueError('batch2 device arm64/common metadata variant required')
        native_metadata[target] = selected_meta
        native_paths.extend((selected_source, selected_meta))
    if len(set(native_paths)) != 22 or not isinstance(files, dict) or set(files) != set(native_paths):
        raise ValueError('batch2 exact 11 native payload/metadata pairs required')
    selection = receipt.get('selection')
    modules = [r['module'] for t, r in planned.items() if t not in ICU]
    if len(set(modules)) != 11 or not isinstance(selection, dict) or not isinstance(selection.get('records'), dict) or set(selection['records']) != set(modules):
        raise ValueError('batch2 unique native graph selection required')
    _digest(selection.get('bridge_sha256'))
    for target, original in native_sources.items():
        module = planned[target]['module']
        if selection['records'][module] != {'module': module, 'source': original, 'metadata': native_metadata[target]}:
            raise ValueError('batch2 output differs from native graph selection')
    certificate = _digest(plan.get('public_certificate_sha256'))
    signing = receipt.get('signing')
    if not isinstance(signing, dict) or signing.get('status') != 'PASS':
        raise ValueError('batch2 successful RRO signing verification required')
    # The signer executes in the pinned native build context. Its recorded hash
    # must be well formed; readiness never compares an ambient host output.
    _digest(signing.get('tool_sha256'))
    verified = signing.get('outputs')
    if not isinstance(verified, dict) or set(verified) != RROS:
        raise ValueError('batch2 exact two-RRO signing trace required')
    for target in RROS:
        proof = verified[target]
        if not isinstance(proof, dict) or proof.get('status') != 'PASS' or proof.get('source') != native_sources[target] or proof.get('sha256') != outputs[target]['sha256'] or proof.get('certificate_sha256') != certificate or not isinstance(proof.get('verifier_stdout'), str):
            raise ValueError('batch2 RRO signing source/payload/certificate differs')
    for file in files.values():
        _file(root, file)
    extractions = receipt.get('icu_extraction')
    if not isinstance(extractions, dict) or set(extractions) != ICU:
        raise ValueError('batch2 exact ICU extraction trace required')
    result = {}
    for target, row in outputs.items():
        selected = planned[target]
        source = _local(root, row['source'])
        if not Path(row['source']).is_absolute():
            raise ValueError('batch2 absolute output source required')
        _hash(source, row['sha256'])
        if type(row.get('bytes')) is not int or row['bytes'] != source.stat().st_size:
            raise ValueError('batch2 output size differs')
        if not isinstance(row.get('module'), str) or not row['module'].strip() or row['module'] != selected.get('module'):
            raise ValueError('batch2 producing module differs')
        meta = _local(root, row['producer_metadata'])
        _hash(meta, row['producer_metadata_sha256'])
        trace = _notices(root, plan, selected, row)
        if target not in ICU:
            payload, metadata = files[native_sources[target]], files[native_metadata[target]]
            if row['sha256'] != payload['sha256'] or row['bytes'] != payload['bytes'] or row['producer_metadata_sha256'] != metadata['sha256']:
                raise ValueError('batch2 output differs from exact planned native artifacts')
            parsed = los_outputs.metadata(meta)
            if selected['module'] not in parsed.get('module_name', []):
                raise ValueError('batch2 native license metadata incomplete')
        else:
            _icu(root, plan, selected, row, extractions[target], meta)
        result[target] = {'kind': 'los' if target in LOS else 'project',
                          'producer_root': str(root), 'source': source.relative_to(root).as_posix(),
                          'sha256': row['sha256'], 'module': row['module'],
                          'producer_metadata': str(meta),
                          'producer_metadata_sha256': row['producer_metadata_sha256'],
                          'license_trace': trace, 'plan_sha256': plan_sha,
                          'native_build_receipt_sha256': receipt_sha}
    return result, {str(p): inventory.sha(p) for p in (planfile, native, bindingfile)}


def resolve(profile, los, catalog):
    """Return finite qualified rows/completion hashes; reject malformed completions."""
    try:
        return _resolve(profile, los, catalog)
    except (KeyError, TypeError, AttributeError, OSError) as error:
        raise ValueError('batch2 malformed completion evidence') from error

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Select the finite batch3 providers from the newly generated Soong bridge.

Aliases share one native producer. Catalog kinds are preserved; build_kind
selects regular ELF or storage APEX handling. No ambient artifact discovery.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath


def relative(value):
    p = PurePosixPath(value)
    if not value or p.is_absolute() or any(x in ('', '.', '..') for x in value.split('/')):
        raise ValueError('unsafe native graph path')
    return value


def build_kind(row):
    return row.get('build_kind', row['kind'])


def read_bridge(bridge):
    blocks, block = [], {}
    fields = {'LOCAL_MODULE', 'LOCAL_SOONG_LICENSE_METADATA',
              'LOCAL_SOONG_INSTALLED_MODULE', 'LOCAL_PREBUILT_MODULE_FILE',
              'LOCAL_SOONG_MODULE_TYPE', 'LOCAL_MODULE_CLASS',
              'LOCAL_SOONG_INSTALL_PAIRS'}
    digest = hashlib.sha256()
    # The complete generated bridge can approach one gigabyte. Stream it once;
    # retain only provider fields and hash the exact original bytes.
    with Path(bridge).open('rb') as stream:
        for raw in stream:
            digest.update(raw)
            line = raw.decode().rstrip('\r\n')
            if line.startswith('include $(CLEAR_VARS)'):
                if block:
                    blocks.append(block)
                block = {}
            elif ' := ' in line:
                key, value = line.split(' := ', 1)
                if key in fields:
                    if key in block:
                        raise ValueError('duplicate native bridge field: ' + key)
                    # Custom emitters (notably BPF) use extra spaces after :=.
                    # Make discards that leading assignment whitespace.
                    block[key] = value.strip()
    if block:
        blocks.append(block)
    return blocks, digest.hexdigest()


class ProviderError(ValueError):
    def __init__(self, module, declared, qualified):
        super().__init__('fresh unique native provider required: ' + module +
                         ' (declared=' + str(declared) + '; qualified=' + str(qualified) + ')')
        self.declared = declared
        self.qualified = qualified


def select_blocks(plan, blocks, bridge_sha256):
    records, aliases = {}, {}
    for row in plan['outputs']:
        kind = build_kind(row)
        if kind in ('libcamera-base','icu-apex'):
            continue
        if kind not in ('native', 'storage-apex', 'bpf'):
            raise ValueError('unsupported finite producer kind')
        if row.get('bridge_module_type') not in (None, 'prebuilt_etc'):
            raise ValueError('unsupported explicit native bridge module type')
        bridge_module=row.get('bridge_module',row['module'])
        allowed={row['module'],row['module']+'.vendor'}
        if kind=='bpf' and row['module']=='filterPowerSupplyEvents.o':
            allowed.add('filterPowerSupplyEvents.o_filterPowerSupplyEvents.o')
        if kind=='storage-apex' and row['module']=='com.google.cf.health.storage':
            allowed.add('com.google.cf.health.storage.apex')
        if bridge_module not in allowed:
            raise ValueError('unsupported explicit native bridge suffix')
        choices = []
        candidates = row.get('source_candidates') or [row['source']]
        for candidate in candidates:
            if not relative(candidate).startswith(plan['out_dir'] + '/'):
                raise ValueError('foreign native source candidate')
        prefix = relative(row['metadata_prefix'].rstrip('/')) + '/'
        if not prefix.startswith(plan['out_dir'] + '/soong/.intermediates/'):
            raise ValueError('foreign native metadata prefix')
        declared = [candidate for candidate in blocks if candidate.get('LOCAL_MODULE') == bridge_module]
        for candidate in declared:
            metadata = candidate.get('LOCAL_SOONG_LICENSE_METADATA', '')
            if kind=='storage-apex' and not metadata:
                prebuilt=candidate.get('LOCAL_PREBUILT_MODULE_FILE','')
                if not prebuilt.startswith(prefix):
                    continue
                tail=prebuilt[len(prefix):].split('/')
                if len(tail)!=2 or not tail[0].startswith('android_common') or tail[1]!=row['module']+'.apex':
                    continue
                installed=candidate.get('LOCAL_SOONG_INSTALLED_MODULE','').split()
                sources=[s for s in candidates if s in installed]
                if len(sources)==1:
                    choices.append({'module':row['module'],'build_kind':kind,'source':relative(sources[0]),
                                    'metadata':relative(str(PurePosixPath(prebuilt).parent/'meta_lic'))})
                continue
            if kind == 'bpf' and not metadata:
                installed = candidate.get('LOCAL_SOONG_INSTALLED_MODULE', '').split()
                producer = candidate.get('LOCAL_PREBUILT_MODULE_FILE', '')
                sources = [s for s in candidates if s in installed or s == producer]
                if len(sources) == 1:
                    choices.append({'module': row['module'], 'build_kind': kind,
                                    'source': relative(sources[0]), 'metadata': None})
                continue
            if not metadata.startswith(prefix):
                continue
            tail = metadata[len(prefix):].split('/')
            if len(tail) != 2 or tail[1] != 'meta_lic':
                continue
            variant = tail[0]
            if kind in ('storage-apex', 'bpf'):
                if not variant.startswith('android_common'):
                    continue
            elif row.get('bridge_module_type') == 'prebuilt_etc':
                # prefs.jar is generated by a Java module, then installed by a
                # vendor prebuilt_etc wrapper. Qualify that exact wrapper and
                # its actual native license variant; filename is not a type.
                if (row['module'] != 'a9_batch2_prefs' or row['target'] != 'vendor/etc/a9-aod/prefs.jar'
                        or candidate.get('LOCAL_SOONG_MODULE_TYPE') != 'prebuilt_etc'
                        or candidate.get('LOCAL_MODULE_CLASS') != 'ETC'
                        or not variant.startswith('android_vendor_arm64_')):
                    continue
                producer = prefix + variant + '/prefs.jar'
                if candidate.get('LOCAL_PREBUILT_MODULE_FILE') != producer:
                    continue
                pairs = candidate.get('LOCAL_SOONG_INSTALL_PAIRS', '').split()
                if len(pairs) != 1 or pairs[0] != producer + ':' + candidate.get('LOCAL_SOONG_INSTALLED_MODULE', ''):
                    continue
            elif row['target'].endswith(('.apk','.jar')):
                if variant!='android_common':
                    continue
            elif not (variant.startswith('android_') and 'arm64' in variant):
                continue
            installed = candidate.get('LOCAL_SOONG_INSTALLED_MODULE', '').split()
            sources = [s for s in candidates if s in installed]
            if len(sources) != 1:
                continue
            choices.append({'module': row['module'], 'build_kind': kind,
                            'source': relative(sources[0]), 'metadata': relative(metadata)})
        unique = {json.dumps(r, sort_keys=True): r for r in choices}
        if len(unique) != 1:
            raise ProviderError(row['module'], len(declared), len(unique))
        selected = next(iter(unique.values()))
        if row['module'] in records and records[row['module']] != selected:
            raise ValueError('aliases disagree on finite native producer: ' + row['module'])
        records[row['module']] = selected
        aliases[relative(row['target'])] = row['module']
    return {'records': records, 'aliases': aliases, 'bridge_sha256': bridge_sha256}


def select(plan, bridge):
    blocks, digest = read_bridge(bridge)
    return select_blocks(plan, blocks, digest)


def audit(plan, bridge):
    """Report every row before failing; external producers are explicit routes.

    This proves graph selection only. It neither builds targets nor accepts ICU
    extraction or libcamera artifacts, which retain their separate qualifiers.
    """
    blocks, digest = read_bridge(bridge)
    return audit_blocks(plan, blocks, digest)


def audit_blocks(plan, blocks, digest):
    rows = []
    for row in plan['outputs']:
        kind = build_kind(row)
        entry = {'target': row['target'], 'module': row.get('module'), 'build_kind': kind}
        if kind in ('libcamera-base', 'icu-apex'):
            entry.update(status='EXTERNAL_PRODUCER', route=kind)
        else:
            module = row.get('bridge_module', row['module'])
            entry['declared_providers'] = [b for b in blocks if b.get('LOCAL_MODULE') == module]
            try:
                selected = select_blocks(dict(plan, outputs=[row]), blocks, digest)
                entry.update(status='PASS', qualified_providers=1, record=selected['records'][row['module']])
            except ValueError as error:
                entry.update(status='FAIL', error=str(error))
                if isinstance(error, ProviderError):entry['qualified_providers'] = error.qualified
        rows.append(entry)
    errors = []
    selection = None
    if not any(row['status'] == 'FAIL' for row in rows):
        try:
            selection = select_blocks(plan, blocks, digest)
            targets(plan, selection)
        except ValueError as error:errors.append(str(error))
    return {'status': 'FAIL' if errors or any(r['status'] == 'FAIL' for r in rows) else 'PASS',
            'scope': 'Graph selection only; external producer qualification, compilation, ABI and NOTICE remain required.',
            'bridge_sha256': digest, 'rows': rows, 'errors': errors,
            'selection': selection}


def notice_source(row,record):
    if build_kind(row)!='storage-apex':
        raise ValueError('storage APEX producer required for native NOTICE target')
    metadata=relative(record['metadata'])
    prefix=relative(row['metadata_prefix'].rstrip('/'))+'/'
    tail=metadata[len(prefix):].split('/') if metadata.startswith(prefix) else []
    if len(tail)!=2 or not tail[0].startswith('android_common') or tail[1]!='meta_lic':
        raise ValueError('storage NOTICE outside actual producer variant')
    result=str(PurePosixPath(metadata).parent/'NOTICE.html.gz')
    if row.get('notice_source_from_metadata') is not True and row.get('notice_source')!=result:
        raise ValueError('storage NOTICE must derive from selected source producer metadata')
    return result


def targets(plan, selection):
    bridge_modules={}
    for row in plan['outputs']:
        if build_kind(row) in ('icu-apex','libcamera-base'):
            continue
        value=row.get('bridge_module',row['module'])
        if row['module'] in bridge_modules and bridge_modules[row['module']]!=value:
            raise ValueError('aliases disagree on bridge module')
        bridge_modules[row['module']]=value
    result = [bridge_modules[r['module']] for r in selection['records'].values()]
    result += [r['metadata'] for r in selection['records'].values() if r['metadata']]
    result += plan.get('extra_targets', [])
    if any(r['target'].endswith('.apk') for r in plan['outputs']):
        result.insert(0,'apksigner')
    result += [notice_source(r,selection['records'][r['module']]) for r in plan['outputs'] if build_kind(r) == 'storage-apex']
    module_count=len(selection['records'])+(1 if result and result[0]=='apksigner' else 0)
    for value in result[module_count:]:
        if not relative(value).startswith(plan['out_dir'] + '/'):
            raise ValueError('foreign native metadata/BPF/APEX notice target')
    return list(dict.fromkeys(result))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan', required=True, type=Path)
    p.add_argument('--bridge', required=True, type=Path)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--targets', type=Path)
    p.add_argument('--audit', action='store_true', help='audit every row without compiling or reading payloads')
    p.add_argument('--audit-out', type=Path, help='retain the complete row audit before selecting targets')
    args = p.parse_args()
    plan = json.loads(args.plan.read_text())
    if args.audit or args.audit_out:
        result = audit(plan, args.bridge)
        (args.out if args.audit else args.audit_out).write_text(json.dumps(result, indent=2) + '\n')
        if result['status'] != 'PASS':raise SystemExit(1)
        if args.audit:return
        result = result['selection']
    else:
        result = select(plan, args.bridge)
    if args.targets is None:p.error('--targets is required for selection')
    args.out.write_text(json.dumps(result, indent=2) + '\n')
    args.targets.write_text('\n'.join(targets(plan, result)) + '\n')


if __name__ == '__main__':
    main()

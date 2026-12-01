#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build explicit final-NOTICE source policy without reading any payload bytes.

configure(profile,catalog,out_directory) reads public source text/Git and accepted
source/license receipt metadata only. It does not touch native outputs, images or
owner inputs. Unknown source grants return Pending with exact target paths.
With out_directory=None it returns a reviewable policy_data/hash without writes.
A physical config for notice_claims.build requires an explicit fresh directory.
"""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import final_notice

HERE=Path(__file__).resolve().parent
CORPUS=HERE/'final-notice-source'
Pending=final_notice.Pending
sha=final_notice.digest
canonical=final_notice.canonical
BASE='vendor/lib64/a9-camera/libcamera-base.so'
AUDIO='vendor/bin/hw/android.hardware.audio.service-aidl.a9'
ICU={f'vendor/lib64/a9-wrapped-stock/{n}.so' for n in ('libicuuc','libicui18n')}
BPF='vendor/etc/bpf/filterPowerSupplyEvents.o'


def regular(path,expected=None):
    path=Path(path)
    if path.is_symlink() or not path.is_file():raise ValueError('regular source text absent:'+str(path))
    data=path.read_bytes()
    if expected is not None and sha(data)!=expected:raise ValueError('source text/control hash drift:'+str(path))
    return data


def load(path):return json.loads(regular(path))


def descriptors(corpus=CORPUS):
    index=load(corpus/'corpus.json');result={}
    for key,row in index['texts'].items():
        relative=final_notice.path(row['relative']);path=Path(corpus)/relative
        if not path.resolve().is_relative_to(Path(corpus).resolve()):raise ValueError('source text escapes corpus')
        regular(path,row['sha256'])
        result[key]=dict(path=str(path),logical_path=row['logical_path'],sha256=row['sha256'],
                         package=row['package'],provenance=row['provenance'])
    return index,result


def accepted_foss(profile,index,texts):
    """Read receipt/license metadata, never any receipt payload/source archive."""
    bindingfile=Path(profile['foss_bundle']);binding=load(bindingfile);rows={}
    for value in binding.values():
        receipt_path=Path(value['receipt']);raw=regular(receipt_path,value['receipt_sha256']);receipt=json.loads(raw)
        if receipt.get('kind')!='foss' or receipt.get('status')!='PASS':raise ValueError('accepted FOSS source receipt required')
        lock=final_notice.sha(receipt['provenance']['source_lock_sha256'])
        for target,row in receipt['files'].items():
            notices=[]
            for note in row.get('notice_files',[]):
                text_id='foss:'+note['name']
                if text_id not in texts or texts[text_id]['sha256']!=note['sha256']:
                    raise Pending([target+': accepted FOSS notice absent from pinned public corpus:'+note['name']])
                # The receipt's source-text copy is checked in addition to the
                # published corpus; no filename search or cached binary is read.
                relative=final_notice.path(note['path']);root=Path(value['root']).resolve()
                source=root/relative
                if not source.resolve().is_relative_to(root):raise ValueError('FOSS notice escapes source root')
                regular(source,note['sha256']);notices.append(text_id)
            if not notices:raise Pending([target+': accepted FOSS full source notices absent'])
            if target in rows:raise ValueError('duplicate accepted FOSS source row')
            rows[target]=dict(notices=notices,component=row.get('component'),
              source_evidence=dict(source_receipt_sha256=sha(raw),source_lock_sha256=lock,
                                   source_binding_sha256=sha(regular(bindingfile))))
    return rows


def plan(profile,catalog,index,texts,template,foss):
    """Pure policy selection; text/provenance inputs already verified by loader."""
    rows=final_notice.required(catalog);files={};missing=[]
    source_controls=sha(canonical(template));corpus_pin=sha(canonical(index))
    copy_config=profile.get('qualified_inputs',{}).get('copies')
    copy_map={}
    if copy_config:
        copy_map=json.loads(regular(copy_config['path'],copy_config['sha256']))['files']
        expected={name for name,row in rows.items() if row.get('source_copy')}
        if set(copy_map)!=expected:raise Pending([name+': source-copy policy/catalog selection differs' for name in sorted(set(copy_map)^expected)])
    for target,row in sorted(rows.items()):
        bucket=row.get('bucket')
        if bucket in ('owner','generated-empty'):continue
        if target in copy_map:
            source=copy_map[target];selected=[]
            if row.get('source_copy',{}).get('sha256')!=source['sha256']:
                missing.append(target+': source-copy payload source pin differs')
            for note in source['notices']:
                key='copy:'+note['project']+':'+note['revision']+':'+note['relative']
                if key not in texts or texts[key]['sha256']!=note['sha256']:
                    missing.append(target+': exact source-copy notice not in public corpus:'+key)
                else:selected.append(key)
            if not selected:missing.append(target+': source-copy license text absent')
            files[target]=dict(mode='source',notices=selected,role='exact-source-copy',
                  source_evidence=dict(source_copy_map_sha256=copy_config['sha256'],source_sha256=source['sha256'],
                                       source_revision=source['revision']))
        elif target in template['files']:
            files[target]=copy.deepcopy(template['files'][target])
        elif bucket=='RC1-G':
            files[target]=dict(mode='source',notices=index['kernel_texts'],role='corresponding-kernel-source',
                  source_evidence=dict(kernel_source_lock_sha256=profile['_kernel_source_lock_sha256'],
                                       kernel_expected_commit=profile['kernel']['expected_source_commit'],
                                       full_source_license_corpus_sha256=corpus_pin),
                  qualification='Full corresponding-source license corpus; actual kernel receipt/modinfo identity remains required by producer intake.')
        elif target in foss:
            files[target]=dict(mode='source',notices=foss[target]['notices'],source_evidence=foss[target]['source_evidence'],role='accepted-foss-source')
        elif target==BASE:
            selected=sorted({n for r in foss.values() if r.get('component')=='libcamera' for n in r['notices']})
            if not selected:missing.append(target+': matching accepted libcamera source notices absent')
            files[target]=dict(mode='source',notices=selected,role='accepted-libcamera-base-source',
                 source_evidence=dict(public_source_policy_sha256=source_controls,corpus_sha256=corpus_pin),
                 source_metadata_kind='qualified-libcamera-base-component',qualified_metadata_batch='native_batch3')
        elif bucket=='public-linux-firmware':
            selected=[]
            for name,expected in profile['firmware']['notice_files'].items():
                key=index['firmware'].get(name)
                if not key or key not in texts or texts[key]['sha256']!=expected:
                    missing.append(target+': firmware notice source pin absent:'+name);continue
                if 'WHENCE.' not in name or ('ath10k' in target and name.endswith('WHENCE.ath10k')) or ('a630_sqe' in target and name.endswith('WHENCE.adreno')):
                    selected.append(key)
            files[target]=dict(mode='source',notices=selected,role='public-firmware-source',
                 source_evidence=dict(public_archive_sha256=profile['firmware']['archive_sha256'],source_policy_sha256=source_controls))
        elif bucket=='generated' and row.get('generated',{}).get('kind')=='properties' and target in index.get('project_grant_paths',[]):
            files[target]=dict(mode='source',notices=['Apache-2.0','project-grant'],role='generated-project-properties',
                 source_evidence=dict(h3_policy_sha256=index['pins']['distribution-policy.json']['sha256'],
                                      property_source_sha256=row['generated']['source_sha256']))
        elif target in {f'vendor/etc/aconfig/{n}' for n in ('flag.info','flag.map','flag.val','package.map')}:
            files[target]=dict(mode='source',notices=['Apache-2.0'],role='generated-native-flag-data',
                 source_evidence=dict(source_policy_sha256=source_controls),source_metadata_kind='native-vendor-aconfig-generation',
                 qualified_metadata_batch='native_batch1')
        elif target==BPF:
            files[target]=dict(mode='source',notices=['Apache-2.0',index['bpf_notice']],role='native-bpf-source',
                 source_evidence=dict(source_policy_sha256=source_controls,corpus_sha256=corpus_pin),
                 source_metadata_kind='native-bpf-producer',qualified_metadata_batch='native_batch3')
        elif target==AUDIO or target in ICU:
            files[target]=dict(mode='container',notices=[],role='extracted-native-apex-member',
                              qualified_container_batch='native_batch1' if target==AUDIO else 'native_batch3')
        elif target.startswith('vendor/apex/') and target.endswith('.apex'):
            files[target]=dict(mode='container',notices=[],role='complete-native-apex')
        elif bucket=='LOS':
            files[target]=dict(mode='native',notices=[],role='completed-native-static-license-closure')
        else:missing.append(target+': unknown exact source grant/disposition ('+str(bucket)+')')
    for target,row in files.items():
        for text_id in row.get('notices',[])+row.get('runtime_notices',[]):
            if text_id not in texts:missing.append(target+': source text absent:'+text_id)
        if row.get('mode')=='source' and not row.get('notices'):missing.append(target+': empty source-license claim')
    if missing:raise Pending(missing)
    return dict(schema=1,qualification='Explicit source grants and public source/license texts only; actual producer/native metadata/owner/ABI closure remains required.',
                source_policy_sha256=source_controls,source_corpus_sha256=corpus_pin,files=files)


def configure(profile,catalog,out_directory=None):
    """Return final_notice config. No actual producer payload/native bytes read.

    Usage: config=configure(profile,catalog, '/private/prepared/notice-policy');
    profile['final_notice']=dict(config,binding='/future/notice/binding.json').
    Then root runs qualified input preparation and notice_claims.build. This
    static policy uses native_batch3 for the combined graph, never failed batch2.
    """
    index,texts=descriptors();template=load(CORPUS/'source-policy.json')
    prepared=copy.deepcopy(profile)
    prepared['_kernel_source_lock_sha256']=sha(regular(profile['kernel']['source_lock']))
    # Helper source declarations stay attached to the exact source bytes used
    # to publish this policy, including the two explicit H3 no-SPDX grants.
    source_root=Path(profile.get('toolkit',HERE.parents[2]))
    for target,row in template['files'].items():
        if row.get('role')!='native-helper':continue
        for source in row['source_evidence']['sources']:
            revision=row['source_evidence']['source_commit']
            data=subprocess.check_output(['git','-C',str(source_root),'cat-file','blob',revision+':'+source['path']])
            if sha(data)!=source['sha256']:raise Pending([target+': helper source/grant hash differs:'+source['path']])
    foss=accepted_foss(profile,index,texts)
    policy=plan(prepared,catalog,index,texts,template,foss)
    used={key for row in policy['files'].values() for key in row.get('notices',[])+row.get('runtime_notices',[])}
    config=dict(texts={key:texts[key] for key in sorted(used)},graph_receipts=['native_batch3'],
                recipe=dict(path=str(HERE/'notice_claims.py'),sha256=sha(regular(HERE/'notice_claims.py'))))
    raw=canonical(policy)
    if out_directory is None:return dict(config,policy_data=policy,policy_sha256=sha(raw))
    out=Path(out_directory)
    if out.exists():
        if out.is_symlink() or not out.is_dir() or regular(out/'policy.json')!=raw:
            raise ValueError('source policy output must be fresh or identical')
    else:out.mkdir(parents=True)
    (out/'policy.json').write_bytes(raw)
    config['policy_file']=dict(path=str((out/'policy.json').resolve()),sha256=sha(raw))
    (out/'config.json').write_bytes(canonical(config))
    return config

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Coordinator-only final NOTICE claims from exact producers and explicit policy.

collect() is pure: no source scan, license inference, payload read or fallback
license. build() validates actual producer receipts, then loads only explicit
hash-pinned graph/text/container inputs supplied by profile.final_notice.
"""
import gzip
import hashlib
import json
import io
from pathlib import Path
import zipfile
import assemble
import final_notice

Pending = final_notice.Pending
NOTICE = final_notice.NOTICE
sha = final_notice.digest
canonical = final_notice.canonical


def regular(path, expected):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('explicit regular input absent: '+str(path))
    data = path.read_bytes()
    if sha(data) != final_notice.sha(expected):
        raise ValueError('pinned input hash changed: '+str(path))
    return data


def load_json(descriptor):
    return json.loads(regular(descriptor['path'],descriptor['sha256']))


def load_text(descriptor):
    data = regular(descriptor['path'],descriptor['sha256'])
    decoded=final_notice.source_notice_text(data)
    return dict(path=descriptor.get('logical_path',Path(descriptor['path']).name),
                sha256=decoded['sha256'],package=descriptor['package'],text=decoded['text'],
                provenance=dict(descriptor['provenance'],source_bytes_sha256=decoded['source_bytes_sha256'],encoding=decoded['encoding']))


def graph_context(descriptors):
    """Load a graph forest and verify every captured metadata/text snapshot."""
    nodes, texts = {}, {}
    for descriptor in descriptors:
        graph = load_json(descriptor); base=Path(descriptor['path']).parent
        if graph.get('status')!='PASS' or graph.get('missing'):
            raise Pending(['incomplete native license graph:'+str(descriptor['path'])])
        for name,node in graph['nodes'].items():
            final_notice.path(name)
            regular(assemble.contained(base,node['snapshot']),node['sha256'])
            if any(c in ('proprietary','not_allowed') for c in node['fields'].get('license_conditions',[])):
                raise ValueError('native license condition forbids distribution: '+name)
            row=dict(node,provenance=dict(graph_sha256=descriptor['sha256'],
                                          snapshot_sha256=node['sha256'],original=name),notices=[])
            if name in nodes and (nodes[name]['sha256']!=row['sha256'] or
                                  nodes[name]['fields']!=row['fields'] or
                                  nodes[name]['static_deps']!=row['static_deps']):
                raise ValueError('conflicting graph metadata identity: '+name)
            if name not in nodes:nodes[name]=row
        for license in graph['licenses'].values():
            data=regular(assemble.contained(base,license['snapshot']),license['sha256'])
            if license.get('bytes')!=len(data):raise ValueError('license snapshot size changed')
            key=sha(canonical(dict(path=license['path'],sha256=license['sha256'],package=license.get('attribution') or license['path'])))
            decoded=final_notice.source_notice_text(data)
            notice=dict(path=license['path'],sha256=decoded['sha256'],
                        package=license.get('attribution') or license['path'],text=decoded['text'],
                        provenance=dict(license['provenance'],graph_sha256=descriptor['sha256'],source_bytes_sha256=decoded['source_bytes_sha256'],encoding=decoded['encoding']))
            if key in texts and texts[key]['text']!=notice['text']:raise ValueError('conflicting graph source text')
            texts[key]=notice
            for name in license['nodes']:
                if name not in graph['nodes']:raise ValueError('license points outside its graph')
                if key not in nodes[name]['notices']:nodes[name]['notices'].append(key)
    for name,node in nodes.items():
        if not isinstance(node.get('static_deps'),list):raise ValueError('explicit static graph edges required')
        for dep in node['static_deps']:
            if dep not in nodes:raise Pending(['metadata:'+dep])
    return nodes,texts


def container_text(descriptor, record):
    """Complete embedded NOTICE, tied to actual container and producer trace."""
    raw=regular(descriptor['path'],descriptor['sha256'])
    expected=descriptor['container_sha256']
    if sha(raw)!=expected:raise ValueError('native NOTICE container hash mismatch')
    native=record.get('native_build_receipt_sha256') or record.get('provenance',{}).get('native_build_receipt_sha256')
    if not native or descriptor['native_build_receipt_sha256']!=native:
        raise ValueError('container lacks matching actual native build receipt')
    if record['sha256']!=expected:
        metadata=record.get('_metadata_json')
        if not isinstance(metadata,dict) or descriptor.get('producer_metadata_sha256')!=record.get('producer_metadata_sha256'):
            raise ValueError('extracted output lacks exact JSON metadata trace')
        values=set()
        def visit(value):
            if isinstance(value,dict):
                for item in value.values():visit(item)
            elif isinstance(value,list):
                for item in value:visit(item)
            elif isinstance(value,str):values.add(value)
        visit(metadata)
        if expected not in values or record['sha256'] not in values:
            raise ValueError('native extraction JSON does not bind container/output')
    member=descriptor['member']
    if member!='assets/NOTICE.html.gz':raise ValueError('complete APEX embedded NOTICE member required')
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names=archive.namelist()
        if len(names)!=len(set(names)):raise ValueError('duplicate native container members')
        packed=archive.read(member)
    if sha(packed)!=descriptor['packed_sha256']:raise ValueError('embedded NOTICE gzip changed')
    data=gzip.decompress(packed)
    if not data.strip() or sha(data)!=descriptor['text_sha256']:raise ValueError('embedded full NOTICE changed')
    decoded=final_notice.source_notice_text(data)
    return dict(path=descriptor.get('logical_path','native-container/'+expected+'/'+member),
                sha256=decoded['sha256'],package=descriptor['package'],text=decoded['text'],
                provenance=dict(native_build_receipt_sha256=native,container_sha256=expected,source_bytes_sha256=decoded['source_bytes_sha256'],encoding=decoded['encoding'],
                                producer_metadata_sha256=record.get('producer_metadata_sha256'),
                                packed_sha256=sha(packed),member=member))


def collect(catalog, rawrecords, context):
    """Pure exact-target claims; context supplies loaded, already verified inputs.

    context={policy:{files:{target:{mode,notices:[text-id],...}}},texts:{id:notice},
      nodes:{original:verified graph node},graph_texts:{id:notice},
      generated:{target:singular generated producer},containers:{target:notice}}.
    Source mode is always an explicit per-target source policy. It cannot hide
    textproto native metadata; JSON generated-data exceptions must identify the
    exact producer metadata kind/hash. No source-license filename guessing.
    """
    rows=final_notice.required(catalog);payloads={};claims={};missing=[]
    nodes=context.get('nodes',{});graphtexts=context.get('graph_texts',{})
    policies=context.get('policy',{}).get('files',{});texts=context.get('texts',{})
    for target,row in sorted(rows.items()):
        try:
            candidates=rawrecords.get(target,[])
            if row.get('generated') or row.get('bucket')=='generated-empty':
                candidates=[context.get('generated',{}).get(target)]
            else:
                allowed=row.get('producer_kinds')
                if allowed:candidates=[r for r in candidates if r['kind'] in allowed]
            if len(candidates)!=1 or not isinstance(candidates[0],dict):
                raise ValueError('exactly one selected producer required')
            record=candidates[0];actual=final_notice.sha(record['sha256'])
            receipt=final_notice.sha(record['receipt_sha256'])
            provenance=record.get('provenance',{})
            payload=dict(sha256=actual,kind=record['kind'],receipt_sha256=receipt,native_metadata=[])
            if record.get('_receipt_path'):
                payload['input_receipt']=dict(path=record['_receipt_path'],sha256=receipt)
                payload['source_path']=record['_source_path']
            elif record['kind'] not in ('empty','properties'):
                raise ValueError('physical receipt/source identity absent')
            if record.get('bytes') is not None:payload['bytes']=record['bytes']
            claim=dict(sha256=actual,disposition='texts',notices=[],metadata=[])
            if row.get('bucket')=='owner':
                if record['kind']!='owner':raise ValueError('owner catalog requires owner producer')
                lock=final_notice.sha(provenance['source_lock_sha256'])
                if not provenance.get('owner_extraction_receipt_sha256'):raise ValueError('owner extraction receipt absent')
                final_notice.sha(provenance['owner_extraction_receipt_sha256'])
                payload['source_lock_sha256']=lock
                claim.update(disposition='owner-input',owner_receipt=dict(kind='owner',status='PASS',
                  receipt_sha256=receipt,source_lock_sha256=lock,sha256=actual,
                  owner_extraction_receipt_sha256=provenance['owner_extraction_receipt_sha256']))
            elif row.get('bucket')=='generated-empty':
                if record['kind']!='empty' or actual!=sha(b''):raise ValueError('actual empty generation required')
                claim['disposition']='generated-no-text'
            else:
                policy=policies.get(target,{})
                mode=policy.get('mode','native' if record.get('producer_metadata_sha256') else None)
                selected=[]
                for text_id in policy.get('notices',[]):
                    if text_id not in texts:raise ValueError('source notice absent:'+text_id)
                    selected.append(texts[text_id])
                if policy.get('runtime')=='static-native':
                    runtime=policy.get('runtime_notices')
                    if not isinstance(runtime,list) or not runtime:raise ValueError('static compiler/runtime notices absent')
                    for text_id in runtime:
                        if text_id not in texts:raise ValueError('compiler/runtime source notice absent:'+text_id)
                        selected.append(texts[text_id])
                if mode=='native':
                    metadata_sha=final_notice.sha(record['producer_metadata_sha256']);module=record['module']
                    roots=[name for name,node in nodes.items() if node['sha256']==metadata_sha and
                           node['fields'].get('module_name')==[module]]
                    if not roots:raise ValueError('native metadata root absent: '+module+':'+metadata_sha)
                    # Same byte-identical module metadata may have several capture paths.
                    # Pick a deterministic logical root; closure identities remain pinned.
                    root=sorted(roots)[0];queue=[root];seen=set()
                    payload['native_metadata']=[dict(path=root,sha256=metadata_sha)]
                    while queue:
                        name=queue.pop()
                        if name in seen:continue
                        if name not in nodes:raise ValueError('static metadata dependency absent:'+name)
                        seen.add(name);node=nodes[name];refs=[]
                        for text_id in node['notices']:
                            if text_id not in graphtexts:raise ValueError('graph fulltext absent:'+text_id)
                            notice=graphtexts[text_id];selected.append(notice);refs.append(notice['sha256'])
                        if not refs:raise ValueError('native metadata source text uncovered:'+name)
                        dependencies=[]
                        for dep in node['static_deps']:
                            if dep not in nodes:raise ValueError('static metadata dependency absent:'+dep)
                            dependencies.append(dict(path=dep,sha256=nodes[dep]['sha256']));queue.append(dep)
                        claim['metadata'].append(dict(path=name,sha256=node['sha256'],provenance=node['provenance'],
                                                      static_deps=dependencies,notices=sorted(set(refs))))
                elif mode=='container':
                    if target not in context.get('containers',{}):raise ValueError('qualified complete native container NOTICE absent')
                    selected.append(context['containers'][target])
                elif mode=='source':
                    if record.get('producer_metadata_sha256'):
                        metadata=record.get('_metadata_json',{})
                        if metadata.get('kind') not in ('native-vendor-aconfig-generation','native-bpf-producer','qualified-libcamera-base-component') or policy.get('source_metadata_kind')!=metadata.get('kind') or policy.get('producer_metadata_sha256')!=record['producer_metadata_sha256']:
                            raise ValueError('source policy cannot replace native metadata closure')
                    if not policy.get('source_evidence') or not final_notice.pinned(policy['source_evidence']):
                        raise ValueError('explicit pinned source grant/evidence required')
                else:raise ValueError('explicit source/native/container license disposition absent')
                unique={}
                for notice in selected:
                    key=(notice['path'],notice['sha256'],notice['package'])
                    if key in unique and unique[key]!=notice:raise ValueError('conflicting source notice identity')
                    unique[key]=notice
                claim['notices']=[unique[k] for k in sorted(unique)]
                if not claim['notices']:raise ValueError('full pinned source notices absent')
                claim['source_policy']=policy
            payloads[target]=payload;claims[target]=claim
        except (KeyError,TypeError,ValueError) as exc:
            missing.append(target+': '+str(exc))
    if missing:raise Pending(missing)
    return payloads,claims


def records(bindings,resolved):
    """Keep raw per-file provenance after assemble's physical receipt checks."""
    checked=assemble.bundle_records(bindings);enriched={}
    for bundle,binding in bindings.items():
        data=json.loads(regular(binding['receipt'],binding['receipt_sha256']))
        for target,row in data['files'].items():
            matches=[r for r in checked.get(target,[]) if r['bundle']==bundle]
            if len(matches)!=1:raise ValueError('ambiguous validated producer record')
            record=dict(row,**matches[0]);record['provenance']=data['provenance'];record['_receipt_path']=str(Path(binding['receipt']).resolve())
            record['_source_path']=str(assemble.contained(Path(binding['root']),row['source']))
            record['bytes']=Path(record['_source_path']).stat().st_size
            # Resolved fields were validated by their own source/native adapters;
            # preserve them only when the selected actual payload hash matches.
            extra=resolved.get(target,{})
            if extra and extra.get('sha256')==record['sha256']:
                for key in ('producer_metadata','producer_metadata_sha256','license_trace','apex_notice','notices','native_build_receipt_sha256'):
                    if key in extra:record.setdefault(key,extra[key])
            if record.get('producer_metadata'):
                metadata_path=Path(record['producer_metadata'])
                if not metadata_path.is_absolute():metadata_path=assemble.contained(Path(binding['root']),record['producer_metadata'])
                record['producer_metadata']=str(metadata_path)
                raw=regular(metadata_path,record['producer_metadata_sha256'])
                try:record['_metadata_json']=json.loads(raw)
                except (json.JSONDecodeError,UnicodeDecodeError):pass
            enriched.setdefault(target,[]).append(record)
    return enriched


def completed_graphs(profile, names):
    result=[]
    for name in names:
        config=profile[name];plan=load_json(config['plan'])
        receipt_path=Path(config['receipt'])
        if receipt_path.is_symlink() or not receipt_path.is_file():raise Pending(['native completion:'+str(receipt_path)])
        data=json.loads(receipt_path.read_bytes())
        expected_kind={'native_batch2':'los-native-batch2','native_batch3':'los-native-batch3'}.get(name)
        if not expected_kind or data.get('kind')!=expected_kind or data.get('status')!='PASS' or data.get('restored_shared_sources') is not True:
            raise Pending(['completed restored native graph:'+name])
        for key in ('base_manifest_sha256','source_plan_sha256'):final_notice.sha(data.get(key));final_notice.sha(plan.get(key))
        if data.get('plan_sha256')!=config['plan']['sha256'] or any(data.get(k)!=plan.get(k) for k in ('base_manifest_sha256','source_plan_sha256')):
            raise ValueError('native graph completion/source plan identity differs')
        ref=data['notice_graph'];graphpath=Path(ref['path'])
        if ref.get('status')!='PASS' or ref.get('missing') or graphpath.is_symlink() or not graphpath.resolve().is_relative_to(receipt_path.parent.resolve()):
            raise Pending(['same-root complete native graph:'+name])
        result.append(dict(path=str(graphpath),sha256=ref['sha256']))
    return result


def qualified_native(profile, target, record, batch):
    """Finite JSON/container adapter after the normal producer intake passed.

    The policy names a batch, not an ambient file. Bind the selected payload and
    metadata to that exact completed native output before deriving extra claims.
    """
    scopes={
      'native_batch1': {'vendor/bin/hw/android.hardware.audio.service-aidl.a9',
          *{'vendor/etc/aconfig/'+n for n in ('flag.info','flag.map','flag.val','package.map')}},
      'native_batch3': {'vendor/etc/bpf/filterPowerSupplyEvents.o',
          'vendor/lib64/a9-camera/libcamera-base.so',
          'vendor/lib64/a9-wrapped-stock/libicui18n.so',
          'vendor/lib64/a9-wrapped-stock/libicuuc.so'}}
    if batch not in scopes or target not in scopes[batch]:
        raise ValueError('finite native NOTICE adapter scope differs')
    config=profile[batch];plan=load_json(config['plan'])
    path=Path(config['receipt']);built=json.loads(path.read_bytes())
    native=sha(path.read_bytes())
    if built.get('kind')!={'native_batch1':'los-native-batch1','native_batch3':'los-native-batch3'}[batch] or built.get('status')!='PASS' or built.get('restored_shared_sources') is not True or built.get('plan_sha256')!=config['plan']['sha256']:
        raise ValueError('completed native source/plan required for NOTICE adapter')
    row=built['outputs'][target]
    if row['sha256']!=record['sha256'] or row['producer_metadata_sha256']!=record['producer_metadata_sha256'] or native!=record['provenance']['native_build_receipt_sha256']:
        raise ValueError('NOTICE adapter differs from qualified native output')
    if Path(row['source']).resolve()!=Path(record['_source_path']).resolve() or Path(row['producer_metadata']).resolve()!=Path(record['producer_metadata']).resolve():
        raise ValueError('NOTICE adapter output/metadata path changed')
    regular(row['producer_metadata'],row['producer_metadata_sha256'])
    return plan,built,path.parent,native


def derived_container(profile,target,record,batch):
    plan,built,root,native=qualified_native(profile,target,record,batch)
    metadata=record['_metadata_json']
    if batch=='native_batch1':
        if metadata.get('kind')!='apex-extraction-provenance':raise ValueError('audio APEX extraction trace required')
        apexsha=metadata['apex_sha256']
        choices=[r for n,r in built['files'].items() if n.endswith('/com.android.hardware.audio.apex') and r['sha256']==apexsha]
        if len(choices)!=1:raise ValueError('exact native audio APEX producer required')
        path=Path(choices[0]['path'])
    else:
        if metadata.get('kind')!='icu-apex-extraction-provenance':raise ValueError('ICU APEX extraction trace required')
        trace=built['icu_extraction'][target]
        if trace['sha256']!=record['sha256'] or trace['container_sha256']!=plan['accepted_target_files']['sha256']:
            raise ValueError('ICU completed target-files trace changed')
        apexsha=metadata['apex_sha256'];path=root/'icu-extraction/com.android.i18n.apex'
    if not path.resolve().is_relative_to(root.resolve()):raise ValueError('native APEX outside completed output')
    data=regular(path,apexsha)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if len(archive.namelist())!=len(set(archive.namelist())):raise ValueError('duplicate native APEX members')
        packed=archive.read('assets/NOTICE.html.gz')
    text=gzip.decompress(packed)
    return dict(path=str(path),sha256=apexsha,container_sha256=apexsha,
      native_build_receipt_sha256=native,producer_metadata_sha256=record['producer_metadata_sha256'],
      member='assets/NOTICE.html.gz',packed_sha256=sha(packed),text_sha256=sha(text),package=record.get('module') or target)


def verify_bindings(profile,catalog,bindings):
    """Reject a previously rendered NOTICE if the selected tuple changed."""
    if profile.get('final_notice',{}).get('mode')=='aosp-vendor-plus-appendix':return validate(profile,catalog)
    binding=validate(profile,catalog);selected=next(iter(binding.values()))
    native=load_json(dict(path=selected['receipt'],sha256=selected['receipt_sha256']))
    rendered=assemble.contained(Path(selected['root']),native['final_notice']['render_receipt'])
    render=load_json(dict(path=rendered,sha256=native['final_notice']['render_receipt_sha256']))
    coverage=json.loads(regular(rendered.parent/'coverage.json',render['coverage_sha256']))
    checked=assemble.bundle_records(bindings)
    for target,row in coverage['targets'].items():
        if row['payload']['kind'] in ('empty','properties'):continue
        choices=[r for r in checked.get(target,[]) if r['kind'] in catalog['files'][target]['producer_kinds']]
        if len(choices)!=1 or choices[0]['sha256']!=row['payload']['sha256']:
            raise ValueError('NOTICE covered tuple payload changed: '+target)
    return binding


def build(profile,catalog,bindings,resolved,graphs,out):
    """Coordinator invocation only. Return actual repo NOTICE producer binding."""
    config=profile['final_notice']
    if config.get('mode')=='aosp-vendor-plus-appendix':
        import aosp_notice
        return aosp_notice.build(profile,catalog,bindings,resolved,graphs,out)
    policy=load_json(config['policy_file'])
    raw=records(bindings,resolved)
    descriptors=graphs if graphs is not None else config.get('graphs',[])+completed_graphs(profile,config.get('graph_receipts',[]))
    descriptors=[completed_graphs(profile,[d['native_batch']])[0] if 'native_batch' in d else d for d in descriptors]
    nodes,graphtexts=graph_context(descriptors)
    # Expand only explicitly named finite adapters from completed native rows.
    # The source policy hash remains the profile anchor; no effective-profile file.
    policy=json.loads(json.dumps(policy))
    for target,row in policy.get('files',{}).items():
        batch=row.get('qualified_metadata_batch')
        if batch:
            choices=raw.get(target,[])
            if len(choices)!=1:raise Pending([target+': exact native JSON producer absent'])
            qualified_native(profile,target,choices[0],batch)
            row['producer_metadata_sha256']=choices[0]['producer_metadata_sha256']
        if row.get('qualified_container_batch'):
            choices=raw.get(target,[])
            if len(choices)!=1:raise Pending([target+': exact native extracted-container producer absent'])
            row['container_notice']=derived_container(profile,target,choices[0],row['qualified_container_batch'])
    context=dict(policy=policy,texts={key:load_text(value) for key,value in config['texts'].items()},
                 nodes=nodes,graph_texts=graphtexts,generated={},containers={})
    for target,row in final_notice.required(catalog).items():
        if row.get('generated') or row.get('bucket')=='generated-empty':
            producer=row.get('generated',{'kind':'empty'})
            data=assemble.generated(dict(producer=producer))
            context['generated'][target]=dict(kind=producer['kind'],sha256=sha(data),bytes=len(data),
               receipt_sha256=config['policy_file']['sha256'],provenance=dict(source_lock_sha256=config['policy_file']['sha256']))
    failures=[];container_inputs={}
    for target,row in policy.get('files',{}).items():
        if row.get('mode')=='container':
            try:
                candidates=raw.get(target,[])
                if len(candidates)!=1:raise ValueError('exact native container producer required')
                record=candidates[0];descriptor=row.get('container_notice')
                if descriptor is None:
                    if not target.startswith('vendor/apex/') or not target.endswith('.apex'):
                        raise ValueError('implicit container disposition only for exact bound APEX payload')
                    container_bytes=regular(record['_source_path'],record['sha256'])
                    with zipfile.ZipFile(io.BytesIO(container_bytes)) as archive:
                        names=archive.namelist()
                        if len(names)!=len(set(names)):raise ValueError('duplicate native APEX members')
                        packed=archive.read('assets/NOTICE.html.gz')
                    text=gzip.decompress(packed)
                    descriptor=dict(path=record['_source_path'],sha256=record['sha256'],container_sha256=record['sha256'],
                      native_build_receipt_sha256=record['provenance']['native_build_receipt_sha256'],
                      member='assets/NOTICE.html.gz',packed_sha256=sha(packed),text_sha256=sha(text),
                      package=record.get('module') or target)
                context['containers'][target]=container_text(descriptor,record)
                container_inputs[target]=descriptor
            except (KeyError,ValueError,OSError,zipfile.BadZipFile) as exc:failures.append(target+': '+str(exc))
    if failures:raise Pending(failures)
    payloads,claims=collect(catalog,raw,context)
    recipe=config['recipe'];regular(recipe['path'],recipe['sha256'])
    out=Path(out)
    if out.exists() or out.is_symlink():raise ValueError('fresh final NOTICE bundle directory required')
    receipt=final_notice.render(catalog,payloads,claims,out/'rendered')
    path=out/'repo-receipt.json'
    native=dict(schema=1,kind='repo',status='PASS',files={NOTICE:dict(source='rendered/NOTICE.xml.gz',
                  sha256=receipt['notice']['sha256'],module='complete final vendor NOTICE')},
                provenance=dict(source_lock_sha256=receipt['coverage_sha256'],recipe_sha256=recipe['sha256']),
                final_notice=dict(render_receipt='rendered/receipt.json',render_receipt_sha256=sha((out/'rendered/receipt.json').read_bytes()),
                                  policy_sha256=config['policy_file']['sha256'],graphs=descriptors,
                                  texts=config['texts'],container_inputs=container_inputs,
                                  code_sha256={str(Path(__file__).resolve()):sha(Path(__file__).read_bytes()),
                                    str(Path(final_notice.__file__).resolve()):sha(Path(final_notice.__file__).read_bytes())}))
    path.write_bytes(canonical(native))
    binding={'final-notice':dict(root=str(out.resolve()),receipt=str(path.resolve()),receipt_sha256=sha(path.read_bytes()))}
    (out/'binding.json').write_bytes(canonical(binding))
    return binding


def validate(profile,catalog):
    """Read-only revalidation for input_resolution; absence is clean Pending."""
    config=profile.get('final_notice',{})
    if config.get('mode')=='aosp-vendor-plus-appendix':
        import aosp_notice
        return aosp_notice.validate(profile,catalog)
    descriptor=config.get('binding')
    if not descriptor:raise Pending([NOTICE+': final NOTICE binding absent'])
    try:
        if isinstance(descriptor,str):descriptor={'path':descriptor}
        if 'sha256' in descriptor:binding=load_json(descriptor)
        else:
            binding_path=Path(descriptor['path'])
            if binding_path.is_symlink() or not binding_path.is_file():raise Pending([NOTICE+': final NOTICE binding absent'])
            binding=json.loads(binding_path.read_bytes())
        checked=assemble.bundle_records(binding)
        if set(checked)!={NOTICE} or len(checked[NOTICE])!=1:raise ValueError('exact single NOTICE repo binding required')
        selected=next(iter(binding.values()));base=Path(selected['root']);native=load_json(dict(path=selected['receipt'],sha256=selected['receipt_sha256']))
        trace=native['final_notice'];rendered=assemble.contained(base,trace['render_receipt'])
        receipt=load_json(dict(path=rendered,sha256=trace['render_receipt_sha256']))
        if receipt.get('kind')!='final-vendor-notice' or receipt.get('status')!='PASS':raise ValueError('complete final NOTICE render receipt required')
        ledger=regular(rendered.parent/'coverage.json',receipt['coverage_sha256'])
        coverage=json.loads(ledger);expected=set(final_notice.required(catalog))
        if set(coverage['targets'])!=expected or receipt['targets']!=sorted(expected) or receipt['required_count']!=len(expected):
            raise ValueError('final NOTICE coverage differs from selected catalog')
        if coverage['catalog_sha256']!=sha(canonical(catalog)):raise ValueError('NOTICE catalog changed')
        for target,row in coverage['targets'].items():
            payload=row['payload']
            if payload['kind'] not in ('empty','properties'):
                load_json(payload['input_receipt'])
                source=regular(payload['source_path'],payload['sha256'])
                if payload.get('bytes')!=len(source):raise ValueError('covered producer payload size changed:'+target)
            else:
                declaration=final_notice.required(catalog)[target].get('generated',{'kind':'empty'})
                data=assemble.generated(dict(producer=declaration))
                if payload['sha256']!=sha(data) or payload.get('bytes')!=len(data):
                    raise ValueError('generated payload identity differs:'+target)
        packed=regular(rendered.parent/'NOTICE.xml.gz',receipt['notice']['sha256'])
        if coverage['notice_sha256']!=sha(packed) or native['files'][NOTICE]['sha256']!=sha(packed):raise ValueError('final NOTICE hash chain differs')
        if native['provenance']['source_lock_sha256']!=sha(ledger):raise ValueError('NOTICE coverage source lock differs')
        if trace['policy_sha256']!=config['policy_file']['sha256']:raise ValueError('NOTICE source policy changed')
        regular(config['policy_file']['path'],trace['policy_sha256']);regular(config['recipe']['path'],native['provenance']['recipe_sha256'])
        if trace['texts']!=config['texts']:raise ValueError('NOTICE source text declarations changed')
        for descriptor in trace['texts'].values():load_text(descriptor)
        for descriptor in trace['container_inputs'].values():regular(descriptor['path'],descriptor['sha256'])
        graph_context(trace['graphs'])
        for filename,expected_hash in trace['code_sha256'].items():regular(filename,expected_hash)
        return binding
    except (OSError,KeyError,TypeError,ValueError) as exc:
        if isinstance(exc,Pending):raise
        raise Pending([NOTICE+': '+str(exc)]) from exc

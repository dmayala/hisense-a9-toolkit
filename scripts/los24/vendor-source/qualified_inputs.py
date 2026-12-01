# SPDX-License-Identifier: Apache-2.0
"""Finite, receipt-bound LOS baseline/supplement and pinned Git source copies.

This path never discovers new candidates in a mutable build cache. Existing
manifest working-file qualification remains unchanged. Source copies read only
regular blobs at the manifest revision, not a restored checkout's working file.
"""
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import zipfile
import assemble
import batch1_inputs
import batch2_inputs
import batch3_inputs
import inventory
import los_outputs
from manifest_inputs import ManifestInputs


def pinned(row):
    path=Path(row['path'])
    if inventory.sha(path)!=row['sha256']:raise ValueError('qualified input control changed: '+str(path))
    return assemble.load(path)


def blob(root,revision,relative,digest):
    inventory.safe(relative)
    if not re.fullmatch('[0-9a-f]{40}',revision):raise ValueError('pinned Git source revision required')
    root=Path(root).resolve()
    def git(*args):return subprocess.check_output(['git','--no-optional-locks','-C',str(root),*args])
    if Path(git('rev-parse','--show-toplevel').decode().strip()).resolve()!=root:
        raise ValueError('source project is not its own Git repository')
    entries=[x for x in git('ls-tree','-z',revision,'--',relative).split(b'\0') if x]
    if len(entries)!=1:raise ValueError('one pinned regular source blob required')
    entry,name=entries[0].split(b'\t',1);mode,kind,oid=entry.split()
    if name.decode()!=relative or mode not in (b'100644',b'100755') or kind!=b'blob':
        raise ValueError('source copy is not a pinned regular blob')
    data=git('cat-file','blob',oid.decode())
    if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('pinned source blob hash differs')
    return data,oid.decode()


def apex_notice(path):
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist()
        if len(names)!=len(set(names)) or not {'apex_payload.img','apex_manifest.pb','assets/NOTICE.html.gz'}<=set(names):
            raise ValueError('qualified APEX requires unique package members and embedded NOTICE')
        packed=archive.read('assets/NOTICE.html.gz');notice=gzip.decompress(packed)
        if not notice.strip():raise ValueError('empty APEX NOTICE')
        return {'member':'assets/NOTICE.html.gz','sha256':hashlib.sha256(packed).hexdigest(),
            'text_sha256':hashlib.sha256(notice).hexdigest(),'text_bytes':len(notice)}


def supplement(config,los,replaced=()):
    plan=pinned(config['plan']);receipt=pinned(config['receipt']);root=Path(config['root']).resolve()
    if receipt.get('status')!='PASS' or receipt.get('kind')!='los-native-supplement' or receipt.get('shared_sources_restored') is not True:
        raise ValueError('successful restored native supplement required')
    if receipt.get('plan_sha256')!=config['plan']['sha256'] or receipt.get('targets')!=plan['targets'] or receipt.get('installed_rows')!=plan['outputs']:
        raise ValueError('native supplement differs from exact planned targets/rows')
    if set(receipt.get('files',{}))!=set(plan['targets']):raise ValueError('native supplement file coverage differs')
    if receipt.get('source_manifest_sha256')!=los['inputs']['source_manifest_sha256'] or receipt.get('r5_completion_sha256')!=inventory.sha(Path(plan['r5_completion'])):
        raise ValueError('native supplement source/completion differs')
    if receipt.get('source_plan_sha256')!=inventory.sha(Path(plan['source_plan'])):
        raise ValueError('native supplement source plan changed')
    required={r[key] for r in plan['outputs'] if r['target'] not in replaced
        for key in ('source','metadata') if r.get(key)}
    files={}
    for relative,row in receipt['files'].items():
        if relative not in required:continue
        source=assemble.contained(root,relative)
        if Path(row['path']).absolute()!=root/relative or not source.is_file() or source.stat().st_size!=row['bytes'] or inventory.sha(source)!=row['sha256']:
            raise ValueError('native supplement payload/metadata changed: '+relative)
        files[relative]=source
    result={}
    for row in plan['outputs']:
        target=row['target']
        if target in replaced:continue
        if target in result:raise ValueError('duplicate supplement target')
        source=files[row['source']];metadata=row.get('metadata')
        proof={'native_build_receipt_sha256':config['receipt']['sha256'],'plan_sha256':config['plan']['sha256']}
        if metadata:
            data=los_outputs.metadata(files[metadata]) # existing proprietary/not_allowed refusal
            if not data.get('module_name'):
                raise ValueError('native supplement license metadata incomplete')
            proof.update(producer_metadata=str(files[metadata]),producer_metadata_sha256=inventory.sha(files[metadata]))
        elif target.startswith('vendor/apex/'):
            proof['apex_notice']=apex_notice(source)
        else:raise ValueError('native supplement has no license evidence')
        result[target]={'kind':'los','producer_root':str(root),'source':row['source'],'sha256':inventory.sha(source),'module':row['module'],**proof}
    return result


def source_copies(config,profile,manifest,catalog):
    mapping=pinned(config);result={}
    expected={n for n,row in catalog['files'].items() if row.get('source_copy')}
    if set(mapping['files'])!=expected:raise ValueError('source copy selection differs from explicit catalog')
    for target,row in mapping['files'].items():
        claim=catalog['files'][target]
        if (row['sha256']!=claim['source_copy']['sha256'] or
                (row['sha256']!=claim['reference_sha256'] and not claim.get('source_change'))):
            raise ValueError('source copy is not the exact approved content')
        if row['origin']=='toolkit':
            if row['revision']!=profile['materializer_source_commit']:raise ValueError('toolkit copy revision differs')
            root=Path(profile['toolkit'])
        elif row['origin']=='manifest':
            if row['project'] not in manifest.projects:raise ValueError('source copy outside manifest projects')
            root,revision=manifest.projects[row['project']]
            if row['revision']!=revision:raise ValueError('source copy revision differs from pinned manifest')
        else:raise ValueError('unknown source copy origin')
        data,oid=blob(root,row['revision'],row['relative'],row['sha256'])
        licenses=[]
        for notice in row['notices']:
            project=notice['project']
            if project not in manifest.projects:raise ValueError('copy notice outside pinned manifest')
            nr,rev=manifest.projects[project]
            if notice['revision']!=rev:raise ValueError('copy notice revision differs')
            content,noid=blob(nr,rev,notice['relative'],notice['sha256'])
            licenses.append(dict(notice,git_blob=noid,data=content))
        if not licenses:raise ValueError('source copy notice evidence absent')
        result[target]={'kind':'repo','data':data,'sha256':row['sha256'],'module':'pinned source copy '+row['relative'],
            'origin':{k:v for k,v in row.items() if k!='notices'},'git_blob':oid,'notices':licenses}
    return result


def project_addition(config,profile,catalog):
    """Optional completion, exact finite source plan; never a partial full bundle."""
    if not config:return {},{}
    plan=pinned(config['plan']);wanted=set(plan['targets'])
    expected_commit=config.get('source_commit',profile['materializer_source_commit'])
    expected_root=Path(config.get('source_root',profile['toolkit'])).resolve()
    if plan['source_commit']!=expected_commit or Path(plan['source_root']).resolve()!=expected_root:
        raise ValueError('project addition source commit/root differs')
    if not wanted or not wanted<={n for n,r in catalog['files'].items() if r['bucket']=='project'}:
        raise ValueError('project addition target selection differs')
    if not Path(config['binding']).is_file():return {},{}
    binding=assemble.load(config['binding'])
    if set(binding)!={'project'}:raise ValueError('project addition requires its native binding')
    producer=binding['project'];native=Path(config['native_receipt']);receipt=Path(producer['receipt'])
    if Path(producer['root']).resolve()!=native.parent/'payloads' or receipt.resolve()!=native.parent/'receipt.json':
        raise ValueError('project addition output roots differ')
    proof=assemble.load(receipt);built=assemble.load(native)
    if proof.get('provenance',{}).get('source_lock_sha256')!=config['plan']['sha256'] or proof['provenance'].get('recipe_sha256')!=plan['recipe_sha256']:
        raise ValueError('project addition source/recipe evidence differs')
    if built.get('status')!='PASS' or built.get('kind')!='project-standalone-native-build' or built.get('source_commit')!=plan['source_commit']:
        raise ValueError('successful project native receipt required')
    if built.get('source_lock_sha256')!=config['plan']['sha256'] or built.get('recipe_sha256')!=plan['recipe_sha256']:
        raise ValueError('project native source/recipe trace differs')
    if built.get('source_files')!=plan['source_files'] or built.get('tools')!=plan['tools'] or built.get('files')!=proof.get('files'):
        raise ValueError('project addition input/output trace differs')
    if built.get('target_executed') is not False or built.get('shared_sources_modified') is not False:
        raise ValueError('project addition scope differs')
    if proof['provenance'].get('native_build_receipt_sha256')!=inventory.sha(native):
        raise ValueError('project native receipt changed')
    records=assemble.bundle_records(binding)
    if set(records)!=wanted:raise ValueError('project addition must cover exactly its pinned plan')
    result={}
    for target,choices in records.items():
        if len(choices)!=1 or choices[0]['kind']!='project':raise ValueError('ambiguous project addition')
        row=choices[0]
        result[target]={'kind':'project','producer_root':producer['root'],'source':row['source'],'sha256':row['sha256'],
            'module':row['module'],'native_build_receipt_sha256':inventory.sha(native)}
    return result,{str(p):inventory.sha(p) for p in (Path(config['binding']),receipt,native)}


def verify_records(index):
    for path,digest in index.get('completion_records',{}).items():
        if inventory.sha(Path(path))!=digest:raise ValueError('qualified producer completion changed')


def resolve(profile,los,catalog):
    config=profile['qualified_inputs'];baseline=pinned(config['baseline']);build=Path(profile['los']['build_out']).resolve()
    manifest=ManifestInputs(profile['los']['source'],profile['los']['source_manifest'],los['inputs']['source_manifest_sha256'])
    if baseline['profile_sha256']!=config['baseline_profile_sha256']:raise ValueError('qualified baseline profile changed')
    import runtime_inputs, wifi_inputs, camera_inputs, gralloc_inputs
    runtime,runtime_records=runtime_inputs.resolve(profile,los,catalog)
    wifi,wifi_records=wifi_inputs.resolve(profile,los,catalog)
    camera,camera_records=camera_inputs.resolve(profile,los,catalog)
    gralloc,gralloc_records=gralloc_inputs.resolve(profile,los,catalog)
    replacements={wifi_inputs.TARGET} if catalog['files'].get(wifi_inputs.TARGET,{}).get('module')==wifi_inputs.MODULE else set()
    replacements|={camera_inputs.TARGET} if catalog['files'].get(camera_inputs.TARGET,{}).get('module')==camera_inputs.MODULE else set()
    replacements|={gralloc_inputs.TARGET} if catalog['files'].get(gralloc_inputs.TARGET,{}).get('module')==gralloc_inputs.MODULE else set()
    replacements|={n for n,r in catalog['files'].items() if r.get('source_copy') or (r['bucket']=='repo' and r.get('source_sha256'))}|set(runtime)
    prior_targets=set(baseline['resolved'])|{r['target'] for r in pinned(config['supplement']['plan'])['outputs']}
    superseded=replacements&prior_targets
    result={}
    for target,row in baseline['resolved'].items():
        if target in replacements:continue
        root=Path(row['producer_root']).resolve();source=assemble.contained(root,row['source'])
        if not source.is_relative_to(build):
            origin=manifest.describe(source)
            if origin!=row.get('manifest_input'):raise ValueError('baseline manifest input differs')
        if inventory.sha(source)!=row['sha256']:raise ValueError('baseline native output changed: '+target)
        metadata=Path(row['producer_metadata'])
        if not metadata.resolve().is_relative_to(build) or inventory.sha(metadata)!=row['producer_metadata_sha256']:
            raise ValueError('baseline license metadata changed')
        los_outputs.metadata(metadata)
        result[target]=dict(row,native_build_receipt_sha256=inventory.sha(Path(profile['los']['completion'])))
    extra=supplement(config['supplement'],los,replacements)
    if set(extra)&set(result):raise ValueError('supplement overlaps qualified baseline')
    result.update(extra)
    projects,records=project_addition(config.get('project_addition'),profile,catalog) if any(r['bucket']=='project' for r in catalog['files'].values()) else ({},{})
    if set(projects)&set(result):raise ValueError('project addition overlaps existing producer')
    result.update(projects)
    override=config.get('project_replacements')
    if override:
        targets=set(pinned(override['plan'])['targets'])
        if not targets<=set(projects):raise ValueError('project replacement must replace existing standalone helpers only')
        revised,completed=project_addition(override,profile,catalog)
        for name in targets:result.pop(name)
        result.update(revised);records.update(completed)
    overlays,completed=project_addition(config['release_overlays'],profile,catalog) if config.get('release_overlays') else ({},{})
    if set(overlays)&set(result):raise ValueError('release overlays overlap an existing qualified producer')
    result.update(overlays);records.update(completed)
    batch,completed=batch1_inputs.resolve(profile,los,catalog)
    if set(batch)&set(result):raise ValueError('batch1 overlaps existing qualified producer')
    result.update(batch);records.update(completed)
    second,completed=batch2_inputs.resolve(profile,los,catalog)
    if set(second)&set(result):raise ValueError('batch2 overlaps existing qualified producer')
    result.update(second);records.update(completed)
    third,completed=batch3_inputs.resolve(profile,los,catalog)
    if set(third)&set(result):raise ValueError('batch3 overlaps existing qualified producer')
    result.update(third);records.update(completed)
    import startup_dependencies
    startup,completed=startup_dependencies.resolve(profile,los,catalog)
    if set(startup)&set(result):raise ValueError('startup dependency overlaps existing qualified producer')
    result.update(startup);records.update(completed)
    if set(runtime)&set(result):raise ValueError('runtime dependency overlaps qualified producer')
    result.update(runtime);records.update(runtime_records)
    if set(wifi)&set(result):raise ValueError('Wi-Fi replacement overlaps prior producer')
    result.update(wifi);records.update(wifi_records)
    if set(camera)&set(result):raise ValueError('camera replacement overlaps prior producer')
    result.update(camera);records.update(camera_records)
    if set(gralloc)&set(result):raise ValueError('gralloc replacement overlaps prior producer')
    result.update(gralloc);records.update(gralloc_records)
    copies=source_copies(config['copies'],profile,manifest,catalog)
    if set(copies)&set(result):raise ValueError('source copy overlaps native producer')
    # An explicit published source replacement supersedes an older native row.
    # Its content remains checked by repo_bundle and the complete assembly plan.
    for name in superseded-set(runtime)-set(wifi)-set(camera)-set(gralloc):result.pop(name,None)
    wanted={n for n,r in catalog['files'].items() if r['bucket'] in ('LOS','project','RC1-J-addition')}
    if not (set(result)|set(copies))<=wanted:raise ValueError('qualified input outside native selection')
    missing=[{'path':n,'bucket':catalog['files'][n]['bucket'],'reason':'explicit qualified producer/source/policy still required'} for n in sorted(wanted-set(result)-set(copies))]
    manifest.verify()
    return result,copies,missing,{'baseline':len(baseline['resolved'].keys()-replacements),'supplement':len(extra),'source_copies':len(copies),'project_addition':len(projects),'release_overlays':len(overlays),'native_batch1':len(batch),'native_batch2':len(second),'native_batch3':len(third),'startup_dependencies':len(startup),'runtime_inputs':len(runtime),'superseded_by_published_source':sorted(superseded),'implicit_cache_candidates':0,'completion_records':records},manifest


def stage_copies(copies,out):
    root=out/'source-copies';root.mkdir();files={};notices={}
    for target,row in copies.items():
        path=root/target;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(row['data'])
        files[target]={'source':target,'sha256':row['sha256'],'module':row['module'],'origin':row['origin'],'git_blob':row['git_blob']}
        for note in row['notices']:
            key=note['sha256'];dest=root/'NOTICE'/key;dest.parent.mkdir(exist_ok=True)
            if not dest.exists():dest.write_bytes(note['data'])
            notices[key]={k:v for k,v in note.items() if k!='data'}
    return root,files,notices

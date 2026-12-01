#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: completion-gated REAL vendor source materialization.

No live LOS output inspection, build restart, shared lock/source edit, device
access, mount, network download or retained binary fallback. Missing inputs
return 75 without consuming --out. An absent optional FOSS argument is an
explicit refusal, never permission to omit FOSS files.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import time
import zipfile
sys.dont_write_bytecode=True
import assemble
import inventory
import los_outputs
from manifest_inputs import ManifestInputs
import host_tools
import qualified_inputs
import notice_claims
import prepared_abi
import modern_cas
import owner_package
import private_runpaths
import battery_module

HERE=Path(__file__).resolve().parent


class Pending(Exception):
    def __init__(self,items):self.items=items


def completion(path,label,missing):
    # Only the controller's completion file is touched here, never its tree.
    if not Path(path).is_file():missing.append(label+': completion record absent');return None
    try:
        value=assemble.load(path)
        if not isinstance(value,dict):raise ValueError(label+': completion must be an object')
        return value
    except (json.JSONDecodeError,OSError):missing.append(label+': completion record incomplete');return None


def gates(profile,foss_bundle,project_bundle=None):
    missing=[]
    los=completion(profile['los']['completion'],'LOS r4',missing)
    kernel=completion(profile['kernel']['completion'],'RC1-G release kernel',missing)
    firmware=completion(profile['firmware']['completion'],'public linux-firmware',missing)
    foss=completion(foss_bundle,'RC1-J native bundle',missing) if foss_bundle else None
    if not foss_bundle:missing.append('RC1-J: --foss-bundle absent; native libnl/FOSS outputs required (source/NOTICE collections are not outputs)')
    project=completion(project_bundle,'project native bundle',missing) if project_bundle else None
    if los is not None:
        if los.get('inputs')!=profile['los']['expected_inputs']:raise ValueError('LOS completion is not the pinned r4 user build')
        if los.get('build_output_directory')!=profile['los']['build_out']:raise ValueError('LOS completion names a different output directory')
        if not {'system','target_files','otatools','sepolicy_analyze'}<=set(los.get('artifacts',{})):
            raise ValueError('LOS completion has no complete native artifact set')
    if kernel is not None and kernel.get('source_commit')!=profile['kernel']['expected_source_commit']:
        raise ValueError('kernel completion source identity changed')
    if kernel is not None and not {'build_result','build_result_sha256'}<=set(kernel):
        raise ValueError('RC1-G requires its successful top-level completion record')
    if profile['kernel'].get('release_policy')!='compiled-default-zero-paired-tuple':
        raise ValueError('materialization requires the RC1-G compiled-zero/paired tuple policy')
    if kernel is not None and kernel.get('release_policy')!=profile['kernel']['release_policy']:
        raise ValueError('kernel completion does not attest the compiled-zero release policy')
    if firmware is not None:
        if firmware.get('status')!='PASS' or firmware.get('tag')!='20250917' or not firmware.get('fresh_upstream_download'):
            raise ValueError('verified fresh public firmware completion required')
    if missing:raise Pending(missing)
    return {'los':los,'kernel':kernel,'firmware':firmware,'foss':foss,'project':project,
        'record_sha256':{str(path):inventory.sha(Path(path)) for path in (
            profile['los']['completion'],profile['kernel']['completion'],profile['firmware']['completion'],
            foss_bundle,*([project_bundle] if project_bundle else []))}}


def frozen_sources(profile):
    if profile['source_component_sha256']!=assemble.source_identity():raise ValueError('frozen materializer source changed')
    for path,digest in profile['source_files'].items():
        if inventory.sha(Path(path))!=digest:raise ValueError('frozen source/control recipe changed: '+path)


def frozen_records(ready):
    for path,digest in ready['record_sha256'].items():
        if inventory.sha(Path(path))!=digest:raise ValueError('producer completion changed during materialization')


def run(command,log,env=None):
    with Path(log).open('wb') as stream:
        subprocess.run(list(map(str,command)),stdout=stream,stderr=subprocess.STDOUT,env=env,check=True)


def external_binding(path,kind,wanted):
    data=assemble.load(path)
    if kind not in data or not isinstance(data[kind],dict):raise ValueError(kind+' requires a native binding.json, not a source/NOTICE or relink fixture result')
    binding={kind:data[kind]}
    if not Path(data[kind]['receipt']).is_file():raise Pending([kind+' native producer receipt absent'])
    records=assemble.bundle_records(binding)
    actual={name for name,rows in records.items() if any(row['kind']==kind for row in rows)}
    if actual!=set(wanted):raise ValueError(kind+' native bundle must cover its exact declared installed paths')
    return binding


def receipt(out,name,kind,root,files,lock,build_receipt,extra=None):
    path=out/(name+'-receipt.json')
    data={'schema':1,'kind':kind,'status':'PASS','files':files,
        'provenance':{'source_lock_sha256':lock,'recipe_sha256':inventory.sha(Path(__file__)),
                      'native_build_receipt_sha256':build_receipt}}
    if build_receipt is None:data['provenance'].pop('native_build_receipt_sha256')
    if extra:data.update(extra)
    inventory.save(path,data)
    return {name:{'root':str(root),'receipt':str(path),'receipt_sha256':inventory.sha(path)}}


def extract_partitions(archive,work):
    """Extract only the completed native platform partitions; no zip traversal."""
    result={};prefixes={'SYSTEM':'system','SYSTEM_EXT':'system_ext','PRODUCT':'product','ODM':'odm'}
    with zipfile.ZipFile(archive) as source:
        entries=[]
        for info in source.infolist():
            parts=PurePosixPath(info.filename).parts
            if not parts or parts[0] not in prefixes:continue
            if info.filename.startswith('/') or '..' in parts or '\\' in info.filename or '\0' in info.filename:
                raise ValueError('unsafe completed target-files member')
            relative=Path(*parts[1:]);target=work/prefixes[parts[0]]/relative
            entries.append((target,info));result[prefixes[parts[0]]]=work/prefixes[parts[0]]
        if shutil.disk_usage(work).free<15*1024**3+sum(info.file_size for _,info in entries):
            raise ValueError('retain 15 GiB above completed platform extraction budget')
        seen=set()
        for target,info in sorted(entries,key=lambda item:(len(item[0].parts),str(item[0]))):
            if target in seen:raise ValueError('duplicate completed target-files member')
            seen.add(target)
            if any(parent.is_symlink() for parent in target.parents if parent.is_relative_to(work)):
                raise ValueError('target-files symlink ancestor')
            target.parent.mkdir(parents=True,exist_ok=True)
            mode=(info.external_attr>>16)&0o170000
            if info.is_dir():target.mkdir(exist_ok=True)
            elif mode==0o120000:target.symlink_to(source.read(info).decode())
            else:
                if mode not in (0,0o100000):raise ValueError('unsupported native target-files inode')
                with source.open(info) as src,target.open('xb') as dst:shutil.copyfileobj(src,dst,1024**2)
    if 'system' not in result:raise ValueError('completed native target-files lacks SYSTEM')
    return result


def native_tools(profile,build):
    result={name:Path(row['path']) for name,row in profile['tools'].items()}
    for name,row in profile['tools'].items():
        if not result[name].is_file():raise Pending(['pinned host tool absent: '+name])
        if inventory.sha(result[name])!=row['sha256']:raise ValueError('pinned host tool changed: '+name)
    library=Path(profile['libselinux']['path'])
    if not library.is_file() or inventory.sha(library)!=profile['libselinux']['sha256']:
        raise Pending(['pinned host libselinux unavailable'])
    result['libselinux']=library
    return result


def owner_dependencies(profile,tools):
    missing=[name for name in ('lun0/super.bin','lun4/keymaster_a.bin','lun4/modem_a.bin')
        if not (Path(profile['owner']['backup'])/name).is_file()]
    if missing:raise Pending(['golden owner backup missing '+name for name in missing])
    if profile['owner'].get('package_inputs'):owner_package.verify(profile['owner']['package_inputs'])
    stock=profile['owner'].get('stock_firmware')
    if stock and (not Path(stock['path']).is_file() or inventory.sha(Path(stock['path']))!=stock['sha256']):
        raise ValueError('explicit owner stock firmware image missing or changed')
    result=subprocess.run([str(tools['owner_python']),'-I','-c','import unicorn, elftools, numpy'],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if result.returncode:raise Pending(['pinned owner Python lacks unicorn/pyelftools/numpy'])


def qualified_changes(reference,bindings,catalog=None):
    """Concrete per-file before/after objects, bound to actual producer receipts."""
    result={}
    additions=modern_cas.additions(reference,catalog) if catalog is not None else {}
    for target,records in assemble.bundle_records(bindings).items():
        if len(records)!=1:raise ValueError('duplicate qualified producer target: '+target)
        record=records[0];name=target.removeprefix('vendor/')
        if name not in reference['files'] and name not in additions:raise ValueError('producer target absent from approved reference')
        before=assemble.logical({name:reference['files'][name]})[name] if name in reference['files'] else None
        source=assemble.contained(bindings[record['bundle']]['root'],record['source'])
        after=dict(before or additions[name],sha256=record['sha256'],size=source.stat().st_size)
        if before!=after:
            result[name]={'before':before,'after':after,
                'reason':'Qualified '+record['kind']+' producer '+str(record.get('module') or target)+
                    '; exact source/output receipt SHA256 '+record['receipt_sha256']+'; native offline requalification required'}
    return result


def input_resolution(profile,los,catalog,project_path=None):
    selected_catalog=dict(catalog,files={name:row for name,row in catalog['files'].items()
        if not project_path or row['bucket']!='project'})
    if profile.get('qualified_inputs'):
        resolved,copies,missing,index,manifest=qualified_inputs.resolve(profile,los,selected_catalog)
        return resolved,copies,{},missing,index,manifest
    source=Path(profile['los']['source']);build=Path(profile['los']['build_out'])
    manifest=ManifestInputs(source,profile['los']['source_manifest'],los['inputs']['source_manifest_sha256'])
    resolved,missing,index=los_outputs.resolve(source,build,selected_catalog,profile.get('module_overrides'),manifest=manifest)
    packaged=los_outputs.packaged(Path(los['artifacts']['target_files']['path']),selected_catalog,[r['path'] for r in missing])
    missing=[r for r in missing if r['path'] not in packaged]
    return resolved,{},packaged,missing,index,manifest


def check(profile,ready,foss_path,project_path=None):
    if profile['kernel'].get('battery_module'):
        spec=profile['kernel']['battery_module']
        package=Path(assemble.load(ready['kernel']['build_result'])['runs'][0]['attempt'])/'package'
        battery_module.verify(assemble.load(battery_module.pinned(spec)),package)
    catalog=assemble.load(HERE/'producer-catalog.json')
    external_binding(foss_path,'foss',{n for n,r in catalog['files'].items() if r['bucket']=='RC1-J'})
    if project_path:external_binding(project_path,'project',{n for n,r in catalog['files'].items() if r['bucket']=='project'})
    resolved,copies,packaged,missing,index,manifest=input_resolution(profile,ready['los'],catalog,project_path)
    native_tools(profile,Path(profile['los']['build_out']))
    tools=host_tools.plan(ready['los']['artifacts']['otatools'],profile.get('host_runtime_files',{}))
    if profile.get('final_notice'):
        try:notice_claims.validate(profile,catalog)
        except notice_claims.Pending as waiting:
            missing.append({'path':notice_claims.NOTICE,'bucket':'notice','reason':'; '.join(waiting.missing)})
        if not missing and profile.get('qualification_policy')!='hardware':
            try:prepared_abi.validate(profile,catalog)
            except prepared_abi.Pending as waiting:
                missing.append({'path':'prepared-consumer-abi','bucket':'qualification','reason':'; '.join(waiting.missing)})
    frozen_sources(profile);frozen_records(ready);manifest.verify()
    return {'status':'PENDING' if missing else 'PASS','native_outputs':len(resolved),
        'source_copies':len(copies),'packaged_outputs':len(packaged),'missing':missing,
        'input_resolution':index,'host_tools_files':len(tools['files']),'output_consumed':False,
        'scope':'Read-only input/receipt/hash/license/source-blob readiness; no extraction, native build, container, owner step or image assembly.'}


def materialize(profile,ready,foss_path,project_path,out,inputs_only=False):
    # This is the first point allowed to inspect the now-completed LOS tree.
    los=ready['los'];build=Path(los['build_output_directory']);source=Path(profile['los']['source'])
    for name,row in los['artifacts'].items():
        if inventory.sha(Path(row['path']))!=row['sha256']:raise ValueError('completed native artifact changed: '+name)
    kernel=ready['kernel'];kernel_result=Path(kernel['build_result'])
    if inventory.sha(kernel_result)!=kernel['build_result_sha256']:raise ValueError('completed RC1-G receipt changed')
    if profile['kernel'].get('battery_module'):
        package=Path(assemble.load(kernel_result)['runs'][0]['attempt'])/'package'
        battery_module.verify(assemble.load(battery_module.pinned(profile['kernel']['battery_module'])),package)
    catalog=assemble.load(HERE/'producer-catalog.json')
    foss_targets={name for name,row in catalog['files'].items() if row['bucket']=='RC1-J'}
    bindings=external_binding(foss_path,'foss',foss_targets)
    project_targets={name for name,row in catalog['files'].items() if row['bucket']=='project'}
    if project_path:bindings.update(external_binding(project_path,'project',project_targets))
    resolved,copies,packaged,missing,index,manifest_inputs=input_resolution(profile,los,catalog,project_path)
    if missing:raise Pending(['native output '+row['path']+': '+row['reason'] for row in missing])
    tools=native_tools(profile,build)
    tool_plan=host_tools.plan(los['artifacts']['otatools'],profile.get('host_runtime_files',{}))
    owner_dependencies(profile,tools)
    archive=Path(profile['firmware']['base'])/'linux-firmware-20250917.tar.xz'
    if inventory.sha(archive)!=profile['firmware']['archive_sha256']:
        raise ValueError('pinned public firmware upstream archive changed')
    if inventory.sha(Path(profile['reference_inventory']))!=profile['reference_inventory_sha256']:
        raise ValueError('accepted r2 reference inventory changed')
    frozen_records(ready);manifest_inputs.verify()
    # No output directory is consumed by a missing control/native input.
    out=assemble.fresh(out,host=True)
    tools.update(host_tools.stage(tool_plan,out/'tools'))
    resolved=private_runpaths.stage(resolved,out,profile['tools']['patchelf'])
    inventory.save(out/'accepted-inputs.private.json',{'profile':profile,'completion_records':ready,'soong_index':index})
    lock=inventory.sha(Path(profile['los']['source_manifest']))
    if copies:
        copyroot,copyfiles,notices=qualified_inputs.stage_copies(copies,out)
        bindings.update(receipt(out,'qualified-source-copies','repo',copyroot,copyfiles,lock,None,
            {'source_notices':notices,'qualification':'Exact pinned source/prebuilt copies; no native compilation claimed.'}))
    if packaged:
        packaged_root=assemble.fresh(out/'native-packaged')
        with zipfile.ZipFile(los['artifacts']['target_files']['path']) as archive:
            for name,row in packaged.items():
                target=packaged_root/name;target.parent.mkdir(parents=True,exist_ok=True)
                with archive.open(row['member']) as src,target.open('xb') as dst:shutil.copyfileobj(src,dst,1024**2)
                if inventory.sha(target)!=row['sha256']:raise ValueError('native packaged producer changed')
        for kind in ('los','project'):
            files={name:{'source':name,'module':row['module'],'sha256':row['sha256'],'member':row['member']}
                for name,row in packaged.items() if row['kind']==kind}
            if files:bindings.update(receipt(out,kind+'-packaged',kind,packaged_root,files,lock,
                los['artifacts']['target_files']['sha256']))
    for kind in ('los','project','foss'):
        roots=sorted({row['producer_root'] for row in resolved.values() if row['kind']==kind})
        for number,root in enumerate(roots):
            files={name:{k:v for k,v in row.items() if k not in ('kind','producer_root')}
                for name,row in resolved.items() if row['kind']==kind and row['producer_root']==root}
            proofs={row.get('native_build_receipt_sha256',inventory.sha(Path(profile['los']['completion'])))
                for row in resolved.values() if row['kind']==kind and row['producer_root']==root}
            if len(proofs)!=1:raise ValueError('native input root has conflicting producer receipts')
            bindings.update(receipt(out,kind+'-inputs-'+str(number),kind,Path(root),files,lock,next(iter(proofs))))
    # Public firmware is consumed from its completed fresh-download tree only.
    fwroot=Path(profile['firmware']['root']);fwfiles={}
    for row in ready['firmware']['files']:
        path=assemble.contained(fwroot,row['path'])
        if inventory.sha(path)!=row['sha256']:raise ValueError('public firmware output changed')
        fwfiles[row['path']]={'source':row['path'],'sha256':row['sha256']}
    if set(fwfiles)!={name for name,row in catalog['files'].items() if row['bucket']=='public-linux-firmware'}:
        raise ValueError('public firmware must cover exactly the three declared paths')
    for relative,digest in profile['firmware']['notice_files'].items():
        if inventory.sha(assemble.contained(Path(profile['firmware']['base']),relative))!=digest:raise ValueError('public firmware full notice changed')
    bindings.update(receipt(out,'firmware','firmware',fwroot,fwfiles,ready['firmware']['pin_sha256'],
        inventory.sha(Path(profile['firmware']['completion'])),{'notice_files_verified':profile['firmware']['notice_files']}))
    reference=Path(profile['reference_inventory'])
    kernel_command=[sys.executable,'-B',HERE/'kernel_bundle.py','--build-result',kernel_result,
        '--source-lock',profile['kernel']['source_lock'],'--modinfo',tools['modinfo'],
        '--reference-inventory',reference,'--out',out/'kernel']
    if profile['kernel'].get('battery_module'):
        kernel_command.extend(['--battery-module',battery_module.pinned(profile['kernel']['battery_module'])])
    run(kernel_command,out/'kernel.private.log')
    bindings.update(assemble.load(out/'kernel/binding.json'))
    owner_tools={name:str(tools[name]) for name in ('lpunpack','debugfs','mcopy','patchelf')}
    inventory.save(out/'owner-tools.json',owner_tools)
    environment={key:value for key,value in os.environ.items() if key not in ('PYTHONPATH','PYTHONHOME')}
    environment.update(CC=str(tools['cc']),PYTHONNOUSERSITE='1')
    owner_command=[tools['owner_python'],'-B',HERE/'golden_owner.py','--backup',profile['owner']['backup'],
        '--device',profile['owner']['device'],'--toolkit',profile['toolkit'],
        '--tools',out/'owner-tools.json','--out',out/'owner']
    if profile['owner'].get('stock_firmware'):
        stock=profile['owner']['stock_firmware']
        owner_command.extend(['--stock-firmware-image',stock['path'],'--stock-firmware-sha256',stock['sha256']])
    if profile['owner'].get('package_inputs'):
        package=profile['owner']['package_inputs']
        owner_command.extend(['--package-inputs',package['path'],'--package-inputs-sha256',package['sha256']])
    run(owner_command,out/'owner.private.log',environment)
    bindings.update(assemble.load(out/'owner/binding.json'))
    run([sys.executable,'-B',HERE/'repo_bundle.py','--out',out/'repo'],out/'repo.private.log')
    bindings.update(assemble.load(out/'repo/repo-binding.json'))
    if profile.get('final_notice'):
        # All producer paths are now physical and receipt-checked. This phase
        # never populates ext4; owner acquisition remains host-only.
        abi=(prepared_abi.report if profile.get('qualification_policy')=='hardware' else prepared_abi.qualify)(profile,catalog,bindings,out/'consumer-abi',los)
        if inputs_only or profile.get('qualification_policy')=='hardware':
            bindings.update(notice_claims.build(profile,catalog,bindings,resolved,None,out/'notice'))
        else:
            bindings.update(notice_claims.validate(profile,catalog))
            notice_claims.verify_bindings(profile,catalog,bindings)
        assemble.bundle_records(bindings)
        frozen_sources(profile);frozen_records(ready);manifest_inputs.verify()
        qualified_inputs.verify_records(index)
        prepared={'schema':1,'kind':'complete-vendor-prepared-inputs','status':'PASS',
            'bindings':bindings,'selected_regular_files':sum(1 for r in catalog['files'].values() if r['bucket']!='omit'),
            'consumer_abi':abi,'notice_binding':profile['final_notice']['binding'],
            'input_resolution':index,'image_assembled':False,'hardware_tested':False,
            'profile_sha256':hashlib.sha256(json.dumps(profile,sort_keys=True).encode()).hexdigest()}
        inventory.save(out/'prepared-inputs.json',prepared)
        if inputs_only:return prepared
    elif inputs_only:raise ValueError('prepare-inputs requires the complete final NOTICE/ABI profile')
    return assemble_inputs(profile,ready,bindings,out,tools,tool_plan,index,manifest_inputs)


def assemble_inputs(profile,ready,bindings,out,tools,tool_plan,index,manifest_inputs):
    los=ready['los'];catalog=assemble.load(HERE/'producer-catalog.json')
    reference=Path(profile['reference_inventory']);kernel_result=Path(ready['kernel']['build_result'])
    ref=assemble.load(reference);differences=qualified_changes(ref,bindings,catalog)
    draft=assemble.fresh(out/'draft');assemble.plan(ref,catalog,bindings,draft,{})
    for name,row in assemble.known_differences(assemble.load(draft/'diff.json'),catalog).items():differences[name]=row
    final=assemble.fresh(out/'plan');manifest=assemble.plan(ref,catalog,bindings,final,differences)
    if manifest['status']!='PASS':raise ValueError('full source producer plan/difference closure failed; inspect plan/diff.json')
    target=assemble.fresh(out/'image');assemble.build(manifest,target,tools['debugfs'],tools['mke2fs'],tools['e2fsck'])
    local=Path(assemble.load(target/'assembly.json')['local_workspace'])
    platform=local/'platform';platform.mkdir();partitions=extract_partitions(Path(los['artifacts']['target_files']['path']),platform)
    system=partitions['system']
    if (system/'system/etc/selinux/plat_file_contexts').is_file():system=system/'system'
    vendor=Path(assemble.load(target/'assembly.json')['source_tree'])
    contexts=local/'combined-file_contexts';texts=[]
    for root in [system,vendor,*[p for name,p in partitions.items() if name!='system']]:
        texts.extend(p.read_text() for p in sorted((root/'etc/selinux').glob('*file_contexts')) if p.is_file())
    if not texts:raise ValueError('native/source file_contexts absent')
    contexts.write_text('\n'.join(texts)+'\n')
    first=assemble.load(kernel_result)['runs'][0];attempt=Path(first['attempt'])
    release=attempt/'obj/include/config/kernel.release';config=attempt/'package/kernel.config'
    if not release.is_file() or not config.is_file():raise ValueError('completed kernel release/config inputs absent')
    if inventory.sha(config)!=first['artifacts']['kernel.config']:raise ValueError('attested kernel config changed')
    command=[str(profile['tools']['owner_python']['path']),'-B',HERE/'validate.py','--manifest',final/'manifest.json','--assembly',target,
        '--system-root',system,'--file-contexts',contexts,'--libselinux',tools['libselinux'],
        '--host-init-verifier',tools['host_init_verifier'],'--checkvintf',tools['checkvintf'],
        '--readelf',tools['readelf'],'--toolkit',profile['toolkit'],'--kernel-release',release,
        '--kernel-config',config,'--out',out/'validation','--property','ro.product.first_api_level=30']
    if profile.get('qualification_policy')=='hardware':command.append('--report-only')
    if 'host_loader' in tools:command.extend(['--host-loader',tools['host_loader'],
        '--host-library-dir',tools['host_library_dir']])
    for name,path in partitions.items():
        if name!='system':command.extend(['--partition',name+'='+str(path)])
    environment=dict(os.environ,PATH=os.pathsep.join(dict.fromkeys(
        [str(tools['debugfs'].parent),str(tools['checkvintf'].parent),os.environ.get('PATH','')])) )
    host_tools.verify(tool_plan,out/'tools')
    if profile.get('qualification_policy')=='hardware':
        with (out/'validation.private.log').open('wb') as stream:
            diagnostic=subprocess.run(list(map(str,command)),stdout=stream,stderr=subprocess.STDOUT,env=environment)
        if not (out/'validation/validation.json').is_file():
            (out/'validation').mkdir(exist_ok=True);inventory.save(out/'validation/validation.json',{'status':'REPORT_ONLY','exit_status':diagnostic.returncode})
    else:run(command,out/'validation.private.log',environment)
    if profile.get('qualification_policy')!='hardware' and assemble.load(out/'validation/validation.json')['status']!='PASS':raise ValueError('offline validation did not pass')
    frozen_sources(profile);frozen_records(ready);manifest_inputs.verify();assemble.bundle_records(bindings)
    host_tools.verify(tool_plan,out/'tools')
    if profile.get('qualified_inputs'):
        qualified_inputs.verify_records(index)
        qualified_inputs.resolve(profile,los,catalog)
    shutil.copyfile(target/'vendor.img',out/'vendor-src.img')
    if inventory.sha(out/'vendor-src.img')!=assemble.load(target/'assembly.json')['image_sha256']:
        raise ValueError('published image copy changed')
    shutil.copyfile(contexts,out/'file_contexts');inventory.save(out/'full-diff.json',manifest['comparison'])
    inventory.save(out/'result.json',{'status':'PASS','vendor_src_sha256':inventory.sha(out/'vendor-src.img'),
        'unexplained_rows':0,'documented_file_differences':len(manifest['comparison']['documented']),
        'physical_differences':'fresh zero-backed ext4; UUID/allocation/inode IDs/journal and epoch-normalized times are intentional; no reference blocks copied',
        'offline_checks':'non-blocking reports; coordinator hardware qualification required' if profile.get('qualification_policy')=='hardware' else 'file_contexts/init/VINTF/static NEEDED PASS',
        'validation_sha256':inventory.sha(out/'validation/validation.json'),
        'full_diff_sha256':inventory.sha(out/'full-diff.json'),'file_contexts_sha256':inventory.sha(out/'file_contexts'),
        'host_tools_receipt_sha256':inventory.sha(out/'tools/receipt.json'),
        'full_RC1_tuple_proved':False,'hardware_tested':False})


def from_prepared(profile,ready,prepared_path,out):
    state=check(profile,ready,profile.get('foss_bundle'),profile.get('project_bundle'))
    if state['missing']:raise Pending([r['path']+': '+r['reason'] for r in state['missing']])
    prepared=assemble.load(prepared_path)
    if prepared.get('status')!='PASS' or prepared.get('kind')!='complete-vendor-prepared-inputs':raise ValueError('completed prepared inputs required')
    if prepared.get('profile_sha256')!=hashlib.sha256(json.dumps(profile,sort_keys=True).encode()).hexdigest():raise ValueError('prepared input profile changed')
    bindings=prepared['bindings'];assemble.bundle_records(bindings)
    notice_claims.verify_bindings(profile,assemble.load(HERE/'producer-catalog.json'),bindings)
    frozen_sources(profile);frozen_records(ready);qualified_inputs.verify_records(prepared['input_resolution'])
    index=prepared['input_resolution']
    manifest=ManifestInputs(profile['los']['source'],profile['los']['source_manifest'],ready['los']['inputs']['source_manifest_sha256']);manifest.verify()
    tools=native_tools(profile,Path(profile['los']['build_out']));tool_plan=host_tools.plan(ready['los']['artifacts']['otatools'],profile.get('host_runtime_files',{}))
    out=assemble.fresh(out,host=True);tools.update(host_tools.stage(tool_plan,out/'tools'))
    return assemble_inputs(profile,ready,bindings,out,tools,tool_plan,index,manifest)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--profile',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--foss-bundle',type=Path,help='optional argument, but full materialization refuses until this native binding exists')
    p.add_argument('--project-bundle',type=Path,help='explicit native A9 helper bundle if the completed LOS build lacks those modules')
    p.add_argument('--prepare-inputs',action='store_true',help='COORDINATOR ONLY: acquire complete inputs and render AOSP NOTICE/ABI reports; no image assembly')
    p.add_argument('--prepared-inputs',type=Path,help='assemble image from exact completed prepared-inputs.json; no repeated acquisition')
    p.add_argument('--check',action='store_true',help='read-only readiness; never consumes out or starts producer/image work')
    p.add_argument('--wait-seconds',type=int,default=0,help='bounded control-record polling only; default clean refusal75')
    args=p.parse_args();os.umask(0o077)
    if sum(bool(x) for x in (args.check,args.prepare_inputs,args.prepared_inputs))>1:p.error('choose check, prepare-inputs or prepared-inputs')
    if not 0<=args.wait_seconds<=86400:p.error('wait-seconds must be 0..86400')
    profile=assemble.load(args.profile)
    frozen_sources(profile)
    args.foss_bundle=args.foss_bundle or profile.get('foss_bundle')
    args.project_bundle=args.project_bundle or profile.get('project_bundle')
    deadline=time.monotonic()+args.wait_seconds
    while True:
        try:ready=gates(profile,args.foss_bundle,args.project_bundle);break
        except Pending as waiting:
            print(json.dumps({'status':'WAITING','missing':waiting.items,'output_consumed':False}),flush=True)
            if time.monotonic()>=deadline:return 75
            time.sleep(min(30,max(0,deadline-time.monotonic())))
    if args.check:
        result=check(profile,ready,args.foss_bundle,args.project_bundle)
        print(json.dumps(result,indent=2));return 75 if result['missing'] else 0
    try:
        if args.prepared_inputs:from_prepared(profile,ready,args.prepared_inputs,args.out.resolve())
        else:materialize(profile,ready,args.foss_bundle,args.project_bundle,args.out.resolve(),inputs_only=args.prepare_inputs)
    except Pending as waiting:
        print(json.dumps({'status':'REFUSED','missing':waiting.items,'output_consumed':args.out.exists()}));return 75
    print('Prepared vendor inputs PASS; NOTICE and ABI reports retained; no image assembled.' if args.prepare_inputs else 'REAL vendor source materialization PASS; final tuple/device qualification remains separate.')
    return 0


if __name__=='__main__':
    try:sys.exit(main())
    except (ValueError,KeyError,OSError,subprocess.CalledProcessError) as error:
        print(json.dumps({'status':'REFUSED','error':str(error),'success_record_written':False}),file=sys.stderr)
        sys.exit(2)

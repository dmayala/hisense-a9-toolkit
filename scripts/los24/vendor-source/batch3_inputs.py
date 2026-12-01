# SPDX-License-Identifier: Apache-2.0
"""Finite 34-row combined batch3 intake. Missing completion stays pending; no builds.

This admits native producer evidence only. Final prepared-input ABI/layout and
per-destination NOTICE qualification remain separate and must not be inferred.
"""
import gzip
import hashlib
import io
import json
from pathlib import Path
import struct
import zipfile

import batch2_inputs as common
import inventory
import los_outputs
import modern_cas

BASE = 'vendor/lib64/a9-camera/libcamera-base.so'
BPF = 'vendor/etc/bpf/filterPowerSupplyEvents.o'
STORAGE = 'vendor/apex/com.google.cf.health.storage.apex'
HEALTH = 'vendor/bin/hw/android.hardware.health-service.cuttlefish'
CODEC = {'vendor/bin/hw/android.hardware.media.c2@1.2-service-v4l2-64': 'a9_rc1m_c2_hidl_service',
         'vendor/lib64/a9-video/libc2plugin_store.so': 'a9_rc1m_c2_plugin_store',
         'vendor/lib64/a9-video/libv4l2_codec2.so': 'a9_rc1m_v4l2_codec2'}
ION = frozenset('vendor/lib64/' + p + 'libion.so' for p in ('', 'a9-video/', 'a9-wrapped-stock/'))
NL = frozenset('vendor/lib64/a9-wifi/' + p + '/libnl.so' for p in ('hal', 'supplicant'))
LEGACY = {
 'vendor/lib64/a9-camera/android.hardware.common-V1-ndk_platform.so': 'a9_legacy_common_v1_ndk_platform',
 'vendor/lib64/a9-camera/android.hardware.graphics.common-V1-ndk_platform.so': 'a9_legacy_graphics_common_v1_ndk_platform',
 'vendor/lib64/a9-camera/libexif.so': 'a9_legacy_libexif',
 'vendor/lib64/a9-video/android.hardware.configstore-utils.so': 'android.hardware.configstore-utils',
 'vendor/lib64/a9-video/android.hardware.configstore@1.0.so': 'android.hardware.configstore@1.0',
 'vendor/lib64/a9-video/android.hardware.configstore@1.1.so': 'android.hardware.configstore@1.1',
 'vendor/lib64/a9-wifi/hal/libwifi-system-iface.so': 'a9_legacy_libwifi-system-iface',
 **{t:'a9_legacy_libion' for t in ION}, **{t:'a9_legacy_libnl' for t in NL}}
B2_MODULES = {**{'vendor/bin/hw/android.hardware.'+name+'-service.a9':'a9_rc1m_'+name.replace('.','_')+'_service' for name in ('gnss','radio','sensors','thermal','usb.gadget','vibrator')},
 'vendor/bin/hw/android.hardware.boot-service.qti':'android.hardware.boot-service.qti',
 'vendor/bin/hw/hostapd':'rc1m_hostapd',
 'vendor/etc/a9-aod/prefs.jar':'a9_batch2_prefs','vendor/overlay/A9Jack.apk':'A9Jack','vendor/overlay/A9Wifi.apk':'A9Wifi',
 **{t:Path(t).stem for t in common.ICU}}
CURRENT = {target:row['module'] for target,row in modern_cas.RUNTIMES.items()}
MODULES = {**CODEC, **LEGACY, **CURRENT, **B2_MODULES, HEALTH:'rc1m_health_real', BPF:'filterPowerSupplyEvents.o', STORAGE:'com.google.cf.health.storage'}
TARGETS = frozenset(MODULES) | {BASE}
IDENTITIES = common.IDENTITIES + ('batch2_runner_sha256',)
SOURCE_LICENSE_STATUS = common.SOURCE_LICENSE_STATUS
BASE_NATIVE_SHA = 'cd51edff7cbb09cf9444e51a34c2d5dbeba10c80eb1b41396eef8ed1a3290028'
BASE_SIBLING_SHA = '44133b241dfaa1af8be00e73bebaa2bdf11537b36e9720a5cb4a59445276d26d'
BASE_REVISION = '191e202178f02430b5942397c70d215cdd2056fa'
HEALTH_SOURCE_SHA = '9b74e2eb2ce1bc83e199c0304e2e6d0db48f83bbb5bd660c4f52a4ad714b8e79'
HEALTH_MAP_SHA = 'f9c526452d686ef00e26cda560f2e4cf5cbd23049a732628226fc01428e32843'


def _elf(data, machine, relocatable=False):
    if len(data) < 64 or data[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H',data,18)[0] != machine:
        raise ValueError('batch3 wrong ELF architecture')
    if not relocatable and struct.unpack_from('<H',data,16)[0] not in (2,3):
        raise ValueError('batch3 regular native artifact must be executable/shared ELF')
    if relocatable and struct.unpack_from('<H',data,16)[0] != 1:
        raise ValueError('batch3 BPF must be ELF relocatable')


def _bpf(data):
    _elf(data,247,True)
    offset = struct.unpack_from('<Q',data,40)[0]
    size,count,index = struct.unpack_from('<HHH',data,58)
    if size != 64 or not count or index >= count or offset+count*size > len(data):
        raise ValueError('batch3 BPF section table invalid')
    sections = [struct.unpack_from('<IIQQQQIIQQ',data,offset+i*size) for i in range(count)]
    strings = sections[index]
    names = data[strings[4]:strings[4]+strings[5]]
    found = {}
    for s in sections:
        end = names.find(b'\0',s[0])
        if end < 0 or s[0] >= len(names):
            raise ValueError('batch3 invalid BPF section name')
        name = names[s[0]:end].decode('ascii')
        if s[4]+s[5] > len(data) or name in found:
            raise ValueError('batch3 duplicate/outside BPF section')
        found[name] = data[s[4]:s[4]+s[5]]
    wanted = {'skfilter/power_supply','progs','license','critical','bpfloader_min_ver', 'bpfloader_max_ver','size_of_bpf_map_def','size_of_bpf_prog_def','btf_min_bpfloader_ver','btf_user_min_bpfloader_ver'}
    if not wanted <= found.keys() or any(not found[n] for n in wanted) or found['license'] != b'Apache 2.0\0' or found['critical'] != b'healthd\0':
        raise ValueError('batch3 Android BPF metadata missing')


def _storage(path, notice):
    expected = notice.read_bytes()
    if not expected or len(expected)>32*1024**2:
        raise ValueError('batch3 bounded full APEX notice required')
    with zipfile.ZipFile(path) as z:
        entries = [x for x in z.infolist() if x.filename == 'assets/NOTICE.html.gz']
        if len(entries)!=1 or entries[0].file_size != len(expected) or z.read(entries[0]) != expected:
            raise ValueError('batch3 storage embedded full NOTICE differs')
    with gzip.GzipFile(fileobj=io.BytesIO(expected)) as stream:
        html = stream.read(64*1024**2+1)
    if not html.strip() or len(html)>64*1024**2 or b'<html' not in html.lower():
        raise ValueError('batch3 storage NOTICE must contain full HTML')


def _native_path(plan, planned, row):
    selected = row['native_source']
    inventory.safe(selected)
    candidates = planned.get('source_candidates')
    fixed = planned.get('source')
    if fixed is not None:
        if candidates is not None or selected != fixed:
            raise ValueError('batch3 exact native payload changed')
    elif not isinstance(candidates,list) or not 1<=len(candidates)<=4 or len(candidates)!=len(set(candidates)) or selected not in candidates:
        raise ValueError('batch3 finite native candidates required')
    for source in candidates or [fixed]:
        inventory.safe(source)
        if not source.startswith(plan['out_dir']+'/'):
            raise ValueError('batch3 source outside selected native output')
    meta = row['native_metadata']
    if planned['build_kind']=='bpf':
        if meta is not None:
            raise ValueError('batch3 BPF requires explicit source producer trace')
        return selected,None
    inventory.safe(meta)
    prefix = planned['metadata_prefix'].rstrip('/')+'/'
    inventory.safe(prefix.rstrip('/'))
    tail = meta[len(prefix):].split('/') if meta.startswith(prefix) else []
    producer_names={planned['module']}
    if planned['build_kind']=='storage-apex':
        producer_names.add('com.google.cf.health.storage')
    if not prefix.startswith(plan['out_dir']+'/soong/.intermediates/') or not any(prefix.rstrip('/').endswith('/'+name) for name in producer_names) or len(tail)!=2 or tail[1]!='meta_lic':
        raise ValueError('batch3 metadata outside unique producer scope')
    variant = tail[0]
    kind = planned['build_kind']
    if kind=='storage-apex':
        valid = variant.startswith('android_common')
    elif planned.get('bridge_module_type')=='prebuilt_etc':
        # prefs.jar is installed by the vendor prebuilt_etc wrapper, whose
        # native variant was already qualified by the actual graph selector.
        # The .jar suffix does not make this a Java compilation module.
        valid = (planned['module']=='a9_batch2_prefs'
                 and planned['target']=='vendor/etc/a9-aod/prefs.jar'
                 and variant.startswith('android_vendor_arm64_'))
    elif planned['target'] in common.RESOURCES:
        valid = variant=='android_common'
    elif kind=='bpf':
        valid = variant=='android_vendor_common'
    else:
        valid = variant.startswith('android_') and 'arm64' in variant.split('_')
    if not valid:
        raise ValueError('batch3 native variant differs: '+planned['target']+' has '+variant)
    return selected,meta


def _resolve(profile, los, catalog):
    config = profile.get('native_batch3')
    if not config or not config.get('receipt') or not Path(config['receipt']).is_file():
        return {},{}
    planfile = common._hash(config['plan']['path'],config['plan']['sha256'])
    native,bindingfile = Path(config['receipt']),Path(config['binding'])
    for path,key in ((native,'receipt_sha256'),(bindingfile,'binding_sha256')):
        if config.get(key) is not None:
            common._hash(path,config[key])
    plan,receipt,binding = common._load(planfile),common._load(native),common._load(bindingfile)
    root = native.parent.resolve()
    plan_sha,receipt_sha = inventory.sha(planfile),inventory.sha(native)
    if plan.get('schema')!=1 or plan.get('kind')!='los-native-batch3-plan' or receipt.get('schema')!=1 or receipt.get('kind')!='los-native-batch3' or receipt.get('status')!='PASS':
        raise ValueError('batch3 typed successful native completion required')
    if receipt.get('restored_shared_sources') is not True or receipt.get('materialized') is not False:
        raise ValueError('batch3 restored native-only evidence required')
    if plan.get('output_root',plan.get('out')) and Path(plan.get('output_root',plan.get('out'))).resolve()!=root:
        raise ValueError('batch3 native result root differs')
    if receipt.get('plan_sha256')!=plan_sha or binding.get('schema')!=1 or binding.get('kind')!='los-native-batch3-binding' or binding.get('plan_sha256')!=plan_sha or binding.get('receipt_sha256')!=receipt_sha:
        raise ValueError('batch3 exact plan/receipt binding required')
    if plan.get('base_manifest_sha256')!=los['inputs']['source_manifest_sha256']:
        raise ValueError('batch3 base manifest differs')
    for key in IDENTITIES:
        if receipt.get(key)!=common._digest(plan.get(key)):
            raise ValueError('batch3 source/control identity differs: '+key)
    for key in ('controls','tools'):
        pins=plan.get(key)
        if not isinstance(pins,dict) or not pins or receipt.get(key)!=pins:
            raise ValueError('batch3 source/tool trace differs')
        for path,digest in pins.items():
            if not Path(path).is_absolute():
                raise ValueError('batch3 absolute control pin required')
            common._hash(path,digest)
    wanted=plan.get('outputs')
    if not isinstance(wanted,list) or len(wanted)!=34:
        raise ValueError('batch3 exact 34 source plans required')
    planned={r['target']:r for r in wanted}
    outputs=receipt.get('outputs')
    if set(planned)!=TARGETS or not isinstance(outputs,dict) or set(outputs)!=TARGETS or binding.get('files')!=outputs:
        raise ValueError('batch3 exact 34 output scope required')
    notice=receipt.get('notice')
    if not isinstance(notice,dict) or notice.get('status')!=('PENDING_AOSP_APPENDIX' if plan.get('qualification_policy')=='hardware' else 'REFUSED') or not notice.get('reason') or binding.get('notice')!=notice:
        raise ValueError('batch3 final NOTICE remains separately pending')
    qualifications=receipt.get('qualifications')
    hardware=plan.get('qualification_policy')=='hardware'
    if hardware and qualifications!={'consumer_abi':'hardware-qualification'}:raise ValueError('hardware qualification policy differs')
    if not hardware and qualifications!={'consumer_abi':'pending-final-prepared-inputs'} and receipt.get('abi',{}).get('status')!='PASS':
        raise ValueError('batch3 consumer ABI must be proved or explicitly pending final preparation')
    records=receipt.get('selection',{}).get('records')
    common._digest(receipt.get('selection',{}).get('bridge_sha256'))
    aliases=receipt.get('selection',{}).get('aliases')
    native_plan={t:r for t,r in planned.items() if t!=BASE and t not in common.ICU}
    modules={r['module'] for r in native_plan.values()}
    if len(modules)!=28 or not isinstance(records,dict) or set(records)!=modules or aliases!={t:r['module'] for t,r in native_plan.items()}:
        raise ValueError('batch3 finite unique native graph/aliases required')
    checks=receipt.get('artifact_checks')
    if not isinstance(checks,dict) or set(checks)!=TARGETS or any(not isinstance(checks[t],dict) or checks[t].get('status')!='PASS' or checks[t].get('payload_sha256')!=outputs[t]['sha256'] for t in TARGETS):
        raise ValueError('batch3 actual artifact inspection proof required')
    if hardware:
        trace=receipt['aosp_vendor_notice'];common._hash(common._local(root,trace['path']),trace['sha256'])
    else:_source_forest(root,receipt)
    if qualifications=={'consumer_abi':'pending-final-prepared-inputs'}:
        abi=receipt.get('abi',{})
        if plan.get('abi',{}).get('mode')!='final-prepared-inputs' or abi.get('status')!='PENDING_FINAL_PREPARED_INPUTS' or abi.get('native_layout_probe',{}).get('status')!='SOURCE_COMPILED_LAYOUT_AND_ENUM_DATA_PASS' or not abi.get('layout_artifacts'):
            raise ValueError('batch3 explicit deferred ABI needs actual native layout capture')
        for logical,trace in abi['layout_artifacts'].items():
            inventory.safe(logical)
            common._file(root,trace)
    files=receipt.get('files')
    if not isinstance(files,dict):
        raise ValueError('batch3 exact native file traces required')
    native_paths=set();result={}
    for target,p in planned.items():
        row=outputs[target]
        expected_kind='foss' if target==BASE else 'project' if target in common.HALS|common.RESOURCES else 'los'
        cat=catalog['files'].get(target,{})
        if p.get('kind')!=expected_kind or row.get('kind')!=expected_kind or cat.get('bucket')!=('RC1-J-addition' if target==BASE else 'project' if expected_kind=='project' else 'LOS') or expected_kind not in cat.get('producer_kinds',[]):
            raise ValueError('batch3 producer/catalog kind differs')
        if target==BASE:
            result[target]=_base(root,plan,p,row,receipt,receipt_sha)
            continue
        kind='icu-apex' if target in common.ICU else 'bpf' if target==BPF else 'storage-apex' if target==STORAGE else 'native'
        if p.get('build_kind')!=kind or p.get('module') not in ({'filterPowerSupplyEvents.o','filterPowerSupplyEvents.o_filterPowerSupplyEvents.o'} if target==BPF else {'com.google.cf.health.storage','com.google.cf.health.storage.apex'} if target==STORAGE else {MODULES[target]}) or row.get('module')!=p['module']:
            raise ValueError('batch3 exact module/build contract differs')
        if target in common.ICU:
            output=common._local(root,row['source'])
            if not Path(row['source']).is_absolute():
                raise ValueError('batch3 explicit retained ICU source required')
            common._hash(output,row['sha256'])
            if output.stat().st_size!=row['bytes']:
                raise ValueError('batch3 ICU size differs')
            metadata=common._local(root,row['producer_metadata'])
            common._hash(metadata,row['producer_metadata_sha256'])
            trace=common._notices(root,plan,p,row)
            common._icu(root,plan,p,row,receipt['icu_extraction'][target],metadata)
            result[target]={'kind':'los','producer_root':str(root),'source':output.relative_to(root).as_posix(),'sha256':row['sha256'],'module':row['module'],'producer_metadata':str(metadata),'producer_metadata_sha256':row['producer_metadata_sha256'],'license_trace':trace,'plan_sha256':plan_sha,'native_build_receipt_sha256':receipt_sha}
            continue
        source,meta=_native_path(plan,p,row)
        record={'module':p['module'],'build_kind':kind,'source':source,'metadata':meta}
        if records[p['module']]!=record:
            raise ValueError('batch3 payload/metadata differs from graph')
        native_paths.add(source)
        payload=common._file(root,files[source])
        if meta is None:
            metadata=common._local(root,row['producer_metadata'])
            common._hash(metadata,row['producer_metadata_sha256'])
        else:
            native_paths.add(meta)
            metadata=common._file(root,files[meta])
        output=common._local(root,row['source'])
        if not Path(row['source']).is_absolute() or common._hash(output,row['sha256']).stat().st_size!=row['bytes'] or row['sha256']!=files[source]['sha256'] or row['bytes']!=files[source]['bytes']:
            raise ValueError('batch3 native payload identity differs')
        if common._local(root,row['producer_metadata'])!=metadata or (meta is not None and row['producer_metadata_sha256']!=files[meta]['sha256']):
            raise ValueError('batch3 producer metadata differs')
        trace=common._notices(root,plan,p,row)
        if target!=BPF:
            parsed=los_outputs.metadata(metadata)
            if p['module'] not in parsed.get('module_name',[]) or (not hardware and not parsed.get('license_conditions')):
                raise ValueError('batch3 genuine source license metadata required')
        if target==BPF:
            _bpf(output.read_bytes())
            proof=common._load(metadata)
            if proof.get('kind')!='native-bpf-producer' or proof.get('module')!=p['module'] or proof.get('source')!=source or proof.get('sha256')!=row['sha256'] or proof.get('selection_bridge_sha256')!=receipt['selection']['bridge_sha256'] or proof.get('source_plan_sha256')!=plan['source_plan_sha256'] or proof.get('stage_digest')!=plan['stage_digest'] or proof.get('source_controls')!=plan['controls']:
                raise ValueError('batch3 Android BPF source producer proof differs')
        elif target==STORAGE:
            notice_source=(str(Path(meta).parent/'NOTICE.html.gz') if p.get('notice_source_from_metadata') is True else p['notice_source']);inventory.safe(notice_source)
            native_paths.add(notice_source)
            _storage(output,common._file(root,files[notice_source]))
        elif target in common.RESOURCES:
            with zipfile.ZipFile(output) as archive:
                if not archive.namelist() or len(archive.namelist())!=len(set(archive.namelist())):
                    raise ValueError('batch3 native Java/APK container invalid')
        else:
            _elf(output.read_bytes(),183)
        result[target]={'kind':expected_kind,'producer_root':str(root),'source':output.relative_to(root).as_posix(),'sha256':row['sha256'],'module':row['module'],'producer_metadata':str(metadata),'producer_metadata_sha256':row['producer_metadata_sha256'],'license_trace':trace,'plan_sha256':plan_sha,'native_build_receipt_sha256':receipt_sha}
    if not isinstance(receipt.get('icu_extraction'),dict) or set(receipt['icu_extraction'])!=common.ICU:
        raise ValueError('batch3 exact two completed-r5 ICU extraction proofs required')
    _signing(plan,receipt,outputs)
    if set(files)!=native_paths:
        raise ValueError('batch3 only exact unique producer files permitted')
    for group in (ION,NL):
        if len({(outputs[t]['native_source'],outputs[t]['native_metadata'],outputs[t]['sha256']) for t in group})!=1:
            raise ValueError('batch3 finite aliases must share actual producer bytes')
    _health(plan)
    return result,{str(p):inventory.sha(p) for p in (planfile,native,bindingfile)}


def resolve(profile,los,catalog):
    try:
        return _resolve(profile,los,catalog)
    except (KeyError,TypeError,AttributeError,OSError,struct.error,zipfile.BadZipFile,UnicodeError,StopIteration) as error:
        raise ValueError('batch3 malformed completion evidence') from error


def _control(plan,suffix):
    matches=[Path(path) for path in plan['controls'] if path.endswith('/'+suffix)]
    if len(matches)!=1:
        raise ValueError('batch3 unique public source control required: '+suffix)
    return common._hash(matches[0],plan['controls'][str(matches[0])])


def _health(plan):
    source=_control(plan,'health-source/health-aidl.cpp')
    mapping=common._load(_control(plan,'health-source/source-stage-map.json'))
    proof=common._load(_control(plan,'health-source/source-proofs.json'))
    if inventory.sha(source)!=HEALTH_SOURCE_SHA or mapping.get('health_source_sha256')!=HEALTH_SOURCE_SHA or inventory.sha(_control(plan,'health-source/source-stage-map.json'))!=HEALTH_MAP_SHA:
        raise ValueError('batch3 health real-telemetry source hash differs')
    sites=proof.get('health',{}).get('site_mapping',[])
    expected={'UpdateHealthInfo','getChargeCounterUah','getCurrentNowMicroamps','getCurrentAverageMicroamps','getCapacity','getChargeStatus','getBatteryHealthData'}
    if len(sites)!=7 or {s['name'] for s in sites}!=expected or any(s.get('source_action')!='remove fake override, inherit base Health' for s in sites) or proof['health'].get('unchanged_main') is not True or proof['health'].get('unchanged_health_config_loop_watchdog_defaults') is not True:
        raise ValueError('batch3 exact seven-method real health source proof required')
    staged=plan.get('stage_files',{})
    matches=[digest for path,digest in staged.items() if path.endswith('/health-source/health-aidl.cpp')]
    if matches != [inventory.sha(source)]:
        raise ValueError('batch3 actual staged health source identity differs')


def _base(root,plan,planned,row,receipt,receipt_sha):
    if planned.get('build_kind')!='libcamera-base' or planned.get('module')!='libcamera-base' or row.get('module')!='libcamera-base':
        raise ValueError('batch3 exact libcamera-base module required')
    producerfile=_control(plan,'libcamera-base-source/producer-plan.json')
    producer=common._load(producerfile)
    source=common._local(root,row['source'])
    if not Path(row['source']).is_absolute():
        raise ValueError('batch3 explicit retained base source required')
    common._hash(source,row['sha256'])
    if source.stat().st_size!=row['bytes'] or row['sha256']!=BASE_NATIVE_SHA or producer.get('selected_native_sha256')!=BASE_NATIVE_SHA or producer['source']['revision']!=BASE_REVISION or producer['accepted_sibling']['sha256']!=BASE_SIBLING_SHA:
        raise ValueError('batch3 exact accepted native base output required')
    _elf(source.read_bytes(),183)
    metadata=common._local(root,row['producer_metadata'])
    common._hash(metadata,row['producer_metadata_sha256'])
    proof=common._load(metadata)
    if proof.get('status')!='EXACT_NATIVE_COMPONENT_SELECTED_NOT_NEW_BINDING' or proof.get('target')!=BASE or proof.get('sha256')!=row['sha256'] or proof.get('source_component')!='libcamera' or proof.get('native_rebuilt') is not False or proof.get('qualified_binding_created') is not False or proof.get('accepted_component_plan_sha256')!=inventory.sha(producerfile) or proof.get('accepted_sibling_sha256')!=producer['accepted_sibling']['sha256'] or proof.get('source_revision')!=producer['source']['revision']:
        raise ValueError('batch3 accepted libcamera source/native pair proof differs')
    if row.get('native_source')!=producer['native_build_target'] or row.get('native_metadata') is not None or row.get('source_component')!='libcamera':
        raise ValueError('batch3 base finite producer selection differs')
    for group in ('native_evidence','source_archives','notice_files'):
        expected=producer['producer_evidence' if group=='native_evidence' else group]
        if proof.get(group)!=expected:
            raise ValueError('batch3 libcamera accepted component closure differs')
    binding_root=Path(plan['stage_inputs']['libcamera_base']['binding_root']).resolve()
    accepted=common._load(binding_root/'receipt.json')
    sibling=accepted['files'][producer['accepted_sibling']['target']]
    if accepted.get('status')!='PASS' or accepted.get('kind')!='foss' or sibling.get('component')!='libcamera' or sibling.get('sha256')!=producer['accepted_sibling']['sha256']:
        raise ValueError('batch3 accepted FOSS sibling source receipt differs')
    for group in ('source_archives','producer_evidence','native_recipes','notice_files'):
        if _normalized_origins(sibling.get(group,[]))!=producer[group]:
            raise ValueError('batch3 base accepted public source/native recipe closure differs')
        for member in producer[group]:
            path=common._local(binding_root,member['path'])
            common._hash(path,member['sha256'])
    trace=row.get('license_trace')
    if not isinstance(trace,dict) or trace.get('status')!=SOURCE_LICENSE_STATUS or trace.get('notice_files')!=producer['notice_files']:
        raise ValueError('batch3 base full accepted source notice closure required')
    return {'kind':'foss','producer_root':str(root),'source':source.relative_to(root).as_posix(),'sha256':row['sha256'],'module':'libcamera-base','producer_metadata':str(metadata),'producer_metadata_sha256':row['producer_metadata_sha256'],'license_trace':trace,'plan_sha256':receipt['plan_sha256'],'native_build_receipt_sha256':receipt_sha}


def _source_forest(root,receipt):
    ref=receipt.get('notice_graph',{})
    if ref.get('status')!='PASS' or ref.get('missing'):
        raise ValueError('batch3 static source-license forest incomplete')
    path=common._local(root,ref['path'])
    common._hash(path,ref['sha256'])
    graph=common._load(path)
    if graph.get('status')!='PASS' or graph.get('missing') or not graph.get('nodes') or ref.get('nodes')!=len(graph['nodes']):
        raise ValueError('batch3 source-license forest proof differs')
    for group in ('nodes','licenses'):
        records=graph.get(group)
        if not isinstance(records,dict) or not records:
            raise ValueError('batch3 source-license snapshots required')
        for row in records.values():
            snap=common._local(path.parent,row['snapshot'])
            common._hash(snap,row['sha256'])
            if not snap.read_bytes().strip():
                raise ValueError('batch3 empty static source-license snapshot')
            if group=='nodes':
                fields=los_outputs.metadata(snap)
                if not fields.get('module_name') or not fields.get('license_conditions'):
                    raise ValueError('batch3 static source license metadata invalid')
            elif row.get('bytes')!=snap.stat().st_size or not row.get('provenance'):
                raise ValueError('batch3 full source license provenance missing')


def _signing(plan,receipt,outputs):
    certificate=common._digest(plan.get('public_certificate_sha256'))
    signing=receipt.get('signing',{})
    if signing.get('status')!='PASS':
        raise ValueError('batch3 fresh RRO signing verification required')
    common._digest(signing.get('tool_sha256'))
    verified=signing.get('outputs')
    if not isinstance(verified,dict) or set(verified)!=common.RROS:
        raise ValueError('batch3 exact two signed RRO proofs required')
    for target,proof in verified.items():
        if not isinstance(proof,dict) or proof.get('status')!='PASS' or proof.get('source')!=outputs[target]['native_source'] or proof.get('sha256')!=outputs[target]['sha256'] or proof.get('certificate_sha256')!=certificate or not isinstance(proof.get('verifier_stdout'),str):
            raise ValueError('batch3 signed RRO source/copy/certificate differs')


def _normalized_origins(rows):
    result=[]
    for row in rows:
        value=dict(row)
        if 'original_path' in value:
            digest=hashlib.sha256(value.pop('original_path').encode()).hexdigest()
            if value.get('original_path_sha256',digest)!=digest:
                raise ValueError('batch3 original producer source path hash conflicts')
            value['original_path_sha256']=digest
        result.append(value)
    return result

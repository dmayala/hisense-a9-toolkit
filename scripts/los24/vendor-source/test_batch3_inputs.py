# SPDX-License-Identifier: Apache-2.0
"""Five source-only fixture groups; synthetic bytes, no compiled/native artifact."""
import copy
import gzip
import hashlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock
import zipfile

import batch3_inputs as batch
import inventory


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2)+'\n')


def file(path):
    return {'path':str(path),'sha256':inventory.sha(path),'bytes':path.stat().st_size}


def elf(machine=183,bpf=False):
    data=bytearray(64);data[:6]=b'\x7fELF\x02\x01'
    struct.pack_into('<HH',data,16,1 if bpf else 3,machine)
    if not bpf:return bytes(data)
    values={'':'','skfilter/power_supply':b'fixture','progs':b'fixture','license':b'Apache 2.0\0','critical':b'healthd\0',**{n:b'1234' for n in ('bpfloader_min_ver','bpfloader_max_ver','size_of_bpf_map_def','size_of_bpf_prog_def','btf_min_bpfloader_ver','btf_user_min_bpfloader_ver')}}
    names=b'\0'.join(n.encode() for n in [*values,'.shstrtab'])+b'\0'
    values['.shstrtab']=names
    headers=[]
    for name,value in values.items():
        offset=len(data);value=value.encode() if isinstance(value,str) else value;data.extend(value)
        headers.append((names.index(name.encode()+b'\0'),1,0,0,offset,len(value),0,0,1,0))
    offset=len(data)
    for header in headers:data.extend(struct.pack('<IIQQQQIIQQ',*header))
    struct.pack_into('<Q',data,40,offset);struct.pack_into('<HHH',data,58,64,len(headers),len(headers)-1)
    return bytes(data)


class Batch3Inputs(unittest.TestCase):
    def test_prefs_vendor_install_wrapper_is_not_a_java_compile_variant(self):
        prefix='out/soong/.intermediates/device/example/a9_batch2_prefs/'
        planned={'module':'a9_batch2_prefs','target':'vendor/etc/a9-aod/prefs.jar',
                 'build_kind':'native','bridge_module_type':'prebuilt_etc',
                 'source':'out/vendor/etc/a9-aod/prefs.jar','metadata_prefix':prefix}
        row={'native_source':planned['source'],'native_metadata':prefix+'android_vendor_arm64_armv8-a/meta_lic'}
        self.assertEqual(batch._native_path({'out_dir':'out'},planned,row),(row['native_source'],row['native_metadata']))
        for variant in ['android_common','android_vendor_arm_armv7-a','android_arm64_armv8-a']:
            with self.assertRaisesRegex(ValueError,'variant differs'):
                batch._native_path({'out_dir':'out'},planned,dict(row,native_metadata=prefix+variant+'/meta_lic'))
        with self.assertRaisesRegex(ValueError,'variant differs'):
            batch._native_path({'out_dir':'out'},dict(planned,bridge_module_type=None),row)

    def fixture(self,root):
        control=root/'control';control.write_text('source license fixture')
        tool=root/'tool';tool.write_text('inert tool')
        note=root/'note';note.write_bytes(control.read_bytes())
        base_payload=root/'base';base_payload.write_bytes(elf())
        patcher=mock.patch.object(batch,'BASE_NATIVE_SHA',inventory.sha(base_payload));patcher.start();self.addCleanup(patcher.stop)
        accepted=root/'accepted';accepted.mkdir()
        upstream=accepted/'source';upstream.write_text('public source fixture')
        native=accepted/'native';native.write_text('native metadata fixture')
        notice=accepted/'notice';notice.write_text('full source notice fixture')
        archive=[dict(file(upstream),path='source',component='libcamera')]
        evidence=[dict(file(native),path='native')]
        notices=[dict(file(notice),path='notice',name='source-notice')]
        producer={'selected_native_sha256':inventory.sha(base_payload),'target':batch.BASE,'source':{'revision':batch.BASE_REVISION},'accepted_sibling':{'target':'vendor/lib64/a9-camera/libcamera.so','sha256':batch.BASE_SIBLING_SHA},'native_build_target':'src/libcamera/base/libcamera-base.so','source_archives':archive,'producer_evidence':evidence,'native_recipes':evidence,'notice_files':notices}
        producerfile=root/'libcamera-base-source/producer-plan.json';save(producerfile,producer)
        health=root/'health-source';health.mkdir()
        src=health/'health-aidl.cpp';mapping=health/'source-stage-map.json';proof=health/'source-proofs.json'
        for path in [src,mapping,proof]:path.write_bytes((Path(__file__).parent/'health-source'/path.name).read_bytes())
        controls={str(p):inventory.sha(p) for p in [control,producerfile,src,mapping,proof]}
        identities={key:str(i)*64 for i,key in enumerate(batch.IDENTITIES,1)}
        plan=dict(schema=1,kind='los-native-batch3-plan',out_dir='out',output_root=str(root),controls=controls,tools={str(tool):inventory.sha(tool)},stage_files={'vendor/a9/health-source/health-aidl.cpp':inventory.sha(src)},stage_inputs={'libcamera_base':{'binding_root':str(accepted)}},abi={'mode':'final-prepared-inputs'},outputs=[],**identities)
        save(accepted/'receipt.json',{'kind':'foss','status':'PASS','files':{producer['accepted_sibling']['target']:{'component':'libcamera','sha256':batch.BASE_SIBLING_SHA,'source_archives':archive,'producer_evidence':evidence,'native_recipes':evidence,'notice_files':notices}}})
        container=root/'completed-r5-target-files';container.write_text('completed native r5 target-files fixture')
        extraction={}
        plan['public_certificate_sha256']='c'*64
        outputs={};files={};records={};aliases={};checks={};by_module={}
        for i,target in enumerate(sorted(batch.TARGETS)):
            if target==batch.BASE:
                meta=root/'base-meta';save(meta,dict(status='EXACT_NATIVE_COMPONENT_SELECTED_NOT_NEW_BINDING',target=target,sha256=inventory.sha(base_payload),source_component='libcamera',native_rebuilt=False,qualified_binding_created=False,accepted_component_plan_sha256=inventory.sha(producerfile),accepted_sibling_sha256=batch.BASE_SIBLING_SHA,source_revision=batch.BASE_REVISION,native_evidence=evidence,source_archives=archive,notice_files=notices))
                p=dict(target=target,module='libcamera-base',kind='foss',build_kind='libcamera-base')
                row=dict(source=str(base_payload),sha256=inventory.sha(base_payload),bytes=base_payload.stat().st_size,module='libcamera-base',kind='foss',native_source=producer['native_build_target'],native_metadata=None,source_component='libcamera',producer_metadata=str(meta),producer_metadata_sha256=inventory.sha(meta),license_trace={'status':batch.SOURCE_LICENSE_STATUS,'notice_files':notices})
            elif target in batch.common.ICU:
                payload=root/('icu'+str(i));payload.write_bytes(elf());meta=root/('icu-meta'+str(i))
                module=batch.MODULES[target]
                p=dict(target=target,module=module,kind='los',build_kind='icu-apex',accepted_target_files=file(container),icu_member='lib64/'+Path(target).name,required_soname=Path(target).name,license_notices=[str(control)])
                trace={'container_sha256':inventory.sha(container),'payload_sha256':'b'*64,'member':p['icu_member'],'sha256':inventory.sha(payload),'required_soname':p['required_soname'],'elf_machine':183}
                extraction[target]=trace
                save(meta,dict(trace,kind='icu-apex-extraction-provenance',target=target,license_qualified=False))
                row=dict(source=str(payload),sha256=inventory.sha(payload),bytes=payload.stat().st_size,module=module,kind='los',producer_metadata=str(meta),producer_metadata_sha256=inventory.sha(meta),license_trace={'status':batch.SOURCE_LICENSE_STATUS,'notices':[file(note)]})
            else:
                module=batch.MODULES[target];kind='bpf' if target==batch.BPF else 'storage-apex' if target==batch.STORAGE else 'native'
                prefix='out/soong/.intermediates/source/'+module+'/'
                variant='android_vendor_common' if kind=='bpf' else 'android_common' if kind=='storage-apex' or target in batch.common.RESOURCES else 'android_vendor_arm64_armv8-a'
                source='out/vendor/'+module;metadata=None if kind=='bpf' else prefix+variant+'/meta_lic'
                p=dict(target=target,module=module,kind='project' if target in batch.common.HALS|batch.common.RESOURCES else 'los',build_kind=kind,source=source,metadata_prefix=prefix,license_notices=[str(control)])
                if module not in by_module:
                    payload=root/('payload'+str(i));meta=root/('meta'+str(i));payload.write_bytes(elf(247,True) if kind=='bpf' else elf())
                    if target in batch.common.RESOURCES:
                        with zipfile.ZipFile(payload,'w') as z:z.writestr('fixture.txt','native Java container source fixture')
                    if kind=='bpf':save(meta,dict(kind='native-bpf-producer',module=module,source=source,sha256=inventory.sha(payload),selection_bridge_sha256='a'*64,source_plan_sha256=plan['source_plan_sha256'],stage_digest=plan['stage_digest'],source_controls=controls))
                    else:meta.write_text('module_name: "'+module+'"\nlicense_conditions: "notice"\n')
                    if kind=='storage-apex':
                        notice_source='out/apex/NOTICE.html.gz';apex_notice=root/'apex-notice';apex_notice.write_bytes(gzip.compress(b'<html>Full source notice fixture</html>'))
                        with zipfile.ZipFile(payload,'w') as z:z.writestr('assets/NOTICE.html.gz',apex_notice.read_bytes())
                        files[notice_source]=file(apex_notice)
                    by_module[module]=(payload,meta)
                payload,meta=by_module[module]
                if kind=='storage-apex':p['notice_source']='out/apex/NOTICE.html.gz'
                row=dict(source=str(payload),sha256=inventory.sha(payload),bytes=payload.stat().st_size,module=module,kind=p['kind'],native_source=source,native_metadata=metadata,producer_metadata=str(meta),producer_metadata_sha256=inventory.sha(meta),license_trace={'status':batch.SOURCE_LICENSE_STATUS,'notices':[file(note)]})
                files[source]=file(payload)
                if metadata is not None:files[metadata]=file(meta)
                records[module]=dict(module=module,build_kind=kind,source=source,metadata=metadata);aliases[target]=module
            plan['outputs'].append(p);outputs[target]=row;checks[target]={'status':'PASS','payload_sha256':row['sha256']}
        planfile=root/'plan.json';save(planfile,plan)
        forest=root/'notice-graph';forest.mkdir();fm=forest/'meta';fm.write_text('module_name: "source-fixture"\nlicense_conditions: "notice"\n');fn=forest/'notice';fn.write_bytes(note.read_bytes());fg=forest/'graph.json'
        save(fg,{'status':'PASS','missing':[],'nodes':{'source':{'snapshot':'meta','sha256':inventory.sha(fm)}},'licenses':{'source':{'snapshot':'notice','sha256':inventory.sha(fn),'bytes':fn.stat().st_size,'provenance':{'kind':'public-source-fixture'}}}})
        layout=root/'layout';layout.write_text('native layout evidence fixture; not compiled')
        receipt=dict(schema=1,kind='los-native-batch3',status='PASS',restored_shared_sources=True,materialized=False,plan_sha256=inventory.sha(planfile),outputs=outputs,files=files,selection={'bridge_sha256':'a'*64,'records':records,'aliases':aliases},artifact_checks=checks,icu_extraction=extraction,signing={'status':'PASS','tool_sha256':'d'*64,'outputs':{t:{'status':'PASS','source':outputs[t]['native_source'],'sha256':outputs[t]['sha256'],'certificate_sha256':plan['public_certificate_sha256'],'verifier_stdout':'source-only fixture signer verification'} for t in batch.common.RROS}},qualifications={'consumer_abi':'pending-final-prepared-inputs'},abi={'status':'PENDING_FINAL_PREPARED_INPUTS','native_layout_probe':{'status':'SOURCE_COMPILED_LAYOUT_AND_ENUM_DATA_PASS'},'layout_artifacts':{'layout/probe.o':file(layout)}},notice_graph={'status':'PASS','missing':[],'nodes':1,'path':str(fg),'sha256':inventory.sha(fg)},notice={'status':'REFUSED','reason':'final per-destination NOTICE pending'},controls=controls,tools=plan['tools'],**identities)
        profile={'native_batch3':{'plan':{'path':str(planfile),'sha256':inventory.sha(planfile)},'receipt':str(root/'native-build.json'),'binding':str(root/'binding.json')}}
        self.rewrite(profile,receipt)
        catalog={'files':{t:{'bucket':'RC1-J-addition' if t==batch.BASE else 'project' if t in batch.common.HALS|batch.common.RESOURCES else 'LOS','producer_kinds':['foss' if t==batch.BASE else 'project' if t in batch.common.HALS|batch.common.RESOURCES else 'los']} for t in batch.TARGETS}}
        return profile,{'inputs':{'source_manifest_sha256':plan['base_manifest_sha256']}},catalog,receipt

    def rewrite(self,p,r):
        c=p['native_batch3'];save(Path(c['receipt']),r);save(Path(c['binding']),{'schema':1,'kind':'los-native-batch3-binding','receipt_sha256':inventory.sha(Path(c['receipt'])),'plan_sha256':r['plan_sha256'],'files':r['outputs'],'notice':r['notice']})

    def test_pending_exact_thirty_four_and_old_thirteen_refuse(self):
        with tempfile.TemporaryDirectory() as d:
            p,l,c,r=self.fixture(Path(d));rows,records=batch.resolve(p,l,c)
            self.assertEqual(set(rows),batch.TARGETS);self.assertEqual(len(records),3)
            self.assertEqual(sum(x['kind']=='los' for x in rows.values()),24)
            self.assertEqual(sum(x['kind']=='project' for x in rows.values()),9)
            original=copy.deepcopy(r)
            r['outputs']={t:row for t,row in r['outputs'].items() if t in batch.common.TARGETS};self.rewrite(p,r)
            with self.assertRaises(ValueError):batch.resolve(p,l,c)
            self.rewrite(p,original)
            self.assertNotIn('vendor/etc/NOTICE.xml.gz',rows)
            Path(p['native_batch3']['receipt']).unlink();Path(p['native_batch3']['plan']['path']).unlink()
            self.assertEqual(batch.resolve(p,l,c),({},{}));self.assertEqual(batch.resolve({},l,c),({},{}))

    def test_identity_and_restoration_refuse(self):
        for key,value in [('status','REFUSED_QUALIFICATION'),('restored_shared_sources',False),('materialized',True),('source_plan_sha256','f'*64)]:
            with self.subTest(key=key),tempfile.TemporaryDirectory() as d:
                p,l,c,r=self.fixture(Path(d));r[key]=value;self.rewrite(p,r)
                with self.assertRaises(ValueError):batch.resolve(p,l,c)

    def test_scope_alias_graph_license_refuse(self):
        for case in ['scope','alias','module','graph','metadata','notice']:
            with self.subTest(case=case),tempfile.TemporaryDirectory() as d:
                p,l,c,r=self.fixture(Path(d));target=next(iter(batch.ION));row=r['outputs'][target]
                if case=='scope':del r['outputs'][batch.BASE]
                elif case=='alias':row['sha256']='f'*64
                elif case=='module':row['module']='renamed-aidl'
                elif case=='graph':r['selection']['records'][row['module']]['source']='out/foreign'
                elif case=='metadata':Path(row['producer_metadata']).write_text('proprietary')
                else:r['notice']['status']='PASS'
                self.rewrite(p,r)
                with self.assertRaises(ValueError):batch.resolve(p,l,c)

    def test_bpf_and_storage_actual_bytes_refuse(self):
        for target in [batch.BPF,batch.STORAGE,next(iter(batch.common.ICU)),next(iter(batch.common.RROS))]:
            with self.subTest(target=target),tempfile.TemporaryDirectory() as d:
                p,l,c,r=self.fixture(Path(d));row=r['outputs'][target]
                if target in batch.common.ICU:r['icu_extraction'][target]['member']='lib64/wrong.so'
                elif target in batch.common.RROS:r['signing']['outputs'][target]['certificate_sha256']='f'*64
                else:
                    payload=Path(row['source']);payload.write_bytes(elf())
                    row.update(sha256=inventory.sha(payload),bytes=payload.stat().st_size);r['files'][row['native_source']]=file(payload);r['artifact_checks'][target]['payload_sha256']=row['sha256']
                self.rewrite(p,r)
                with self.assertRaises(ValueError):batch.resolve(p,l,c)

    def test_base_public_component_and_health_source_refuse(self):
        for target in [batch.BASE,batch.HEALTH]:
            with self.subTest(target=target),tempfile.TemporaryDirectory() as d:
                p,l,c,r=self.fixture(Path(d))
                if target==batch.BASE:Path(d,'accepted/source').write_text('unexplained cache source')
                else:Path(d,'health-source/health-aidl.cpp').write_text('fake battery values')
                with self.assertRaises(ValueError):batch.resolve(p,l,c)

if __name__=='__main__':unittest.main(verbosity=2)

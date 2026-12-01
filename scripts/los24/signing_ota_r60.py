#!/usr/bin/env python3
"""Offline R60 development OTA and unselected private release-key preparation.

Run in the existing LOS24 Ubuntu container. All outputs stay below /share/build.
Each phase owns /share/build/los24/.build-lock while mutating outputs.
No phone tool is called. This script does not authorize installation.
"""
import argparse
import base64
import collections
import copy
import concurrent.futures
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import struct
import subprocess as sp
import zipfile

ROOT = Path('/share/build/los24')
OUT = Path('/share/build/los24-r60')
BIN = OUT/'otatools/bin'
SEC = ROOT/'build/make/target/product/security'
UNSIGNED = OUT/'a9-r60-dev-input-target_files.zip'
SIGNED = OUT/'a9-r60-dev-signed-target_files.zip'
OTA = OUT/'a9-r60-dev-full-ota.zip'
BOOT = Path('/home/user/A9-build/los24/kenpachi-r57/boot-los24-a-magisk-env-31.1.img')
VENDOR = Path('/home/user/A9-build/los24/toshiro-r54/r54-img35-time-final/vendor-los24-a-persistent.img')
# Those host inputs are staged by the host runner; the container mounts only /share/build.
INPUTS = {
 'boot': ('b55ebcb30315d193cded50b95117ed0f330374c55979d58665ad439787e30d62',15396864),
 'vendor': ('577cbcad32e058c21b9e256002d427ba82958dea7d17491dd9900b25e42e1595',847532032),
 'dtbo': ('cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0',391),
}


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def record(name, data):
    (OUT/name).write_text(json.dumps(data, indent=2)+'\n')


def run(args, log):
    print('RUN', ' '.join(map(str,args)), flush=True)
    with (OUT/log).open('w') as stream:
        sp.run(list(map(str,args)), cwd=ROOT, stdout=stream, stderr=sp.STDOUT, check=True)


def kv(text):
    return dict(line.split('=',1) for line in text.splitlines() if '=' in line)


def serialize(values):
    return ''.join(k+'='+v+'\n' for k,v in sorted(values.items()))


def stage_inputs():
    """Host-only: copy exact retained tuple to the container-visible build share."""
    sources = {'boot': BOOT, 'vendor': VENDOR,
               'dtbo': VENDOR.parent/'dtbo.img'}
    dest = OUT/'inputs'
    dest.mkdir(exist_ok=False)
    for name, path in sources.items():
        expected, size = INPUTS[name]
        assert path.stat().st_size == size and sha(path) == expected, name
        shutil.copyfile(path, dest/(name+'.img'))
        assert sha(dest/(name+'.img')) == expected
    tools_zip=ROOT/'out/soong/.intermediates/build/make/tools/otatools_package/otatools-package/linux_glibc_x86_64/gen/otatools.zip'
    tools_dir=OUT/'otatools'
    assert not tools_dir.exists()
    tools_dir.mkdir()
    with zipfile.ZipFile(tools_zip) as archive:
        for info in archive.infolist():
            target=tools_dir/info.filename
            assert target.resolve().is_relative_to(tools_dir.resolve())
            archive.extract(info,tools_dir)
            if not info.is_dir():
                target.chmod((info.external_attr>>16)&0o777)
    record('otatools.json',dict(source=str(tools_zip),sha256=sha(tools_zip),entries=len(archive.namelist())))


def prepare():
    assert not UNSIGNED.exists()
    candidates = list((ROOT/'out/target/product/generic_arm64/obj/PACKAGING/target_files_intermediates').glob('*.zip'))
    assert len(candidates) == 1, candidates
    original = candidates[0]
    for name, (expected, size) in INPUTS.items():
        path=OUT/'inputs'/(name+'.img')
        assert path.stat().st_size == size and sha(path) == expected
    # Keep vendor opaque for signing; only expose its real VINTF/properties to
    # the OTA tool. Never rebuild R54's hand-integrated persistent vendor.
    config=OUT/'vendor-config'
    (config/'etc').mkdir(parents=True,exist_ok=False)
    sp.run([str(BIN/'debugfs_static'),'-R','rdump /etc/vintf '+str(config/'etc'),str(OUT/'inputs/vendor.img')],check=True)
    with (config/'build.prop').open('wb') as stream:
        sp.run([str(BIN/'debugfs_static'),'-R','cat /build.prop',str(OUT/'inputs/vendor.img')],stdout=stream,check=True)
    assert 'ro.product.vendor.device=' in (config/'build.prop').read_text()
    with zipfile.ZipFile(original) as src:
        misc=kv(src.read('META/misc_info.txt').decode())
        original_misc=dict(misc)
        # Full direct A/B payload, deliberately no VAB/snapshot metadata.
        dynamic={'use_dynamic_partitions':'true','dynamic_partition_list':'system vendor',
                 'super_partition_groups':'qti_dynamic_partitions',
                 'super_qti_dynamic_partitions_group_size':str(4*1024**3),
                 'super_qti_dynamic_partitions_partition_list':'system vendor',
                 'super_partition_size':str(10*1024**3),
                 'super_metadata_device':'super','super_block_devices':'super',
                 'super_super_device_size':str(10*1024**3),'virtual_ab':'false'}
        # Remove Cuttlefish/GSI LP group and snapshot settings. The system image
        # keeps its existing AVB footer/test signing. Physical vbmeta is excluded.
        for key in list(misc):
            if key.startswith(('super_','virtual_ab','dynamic_partition')):
                del misc[key]
        misc.update(dynamic)
        misc.update(ab_update='true',no_boot='true',no_recovery='true',
                    building_vendor_image='false',has_dtbo='false',has_pvmfw='false',
                    build_super_partition='false',build_super_empty_partition='false',
                    build_type='userdebug')
        misc['avb_building_vbmeta_image']='false'
        misc.pop('avb_boot_key_path',None)
        replacements={'META/misc_info.txt':serialize(misc).encode(),
                      'META/dynamic_partitions_info.txt':serialize(dynamic).encode(),
                      'META/ab_partitions.txt':b'boot\ndtbo\nsystem\nvendor\n',
                      'META/pack_radioimages.txt':b'boot.img\ndtbo.img\nvendor.img\n',
                      'ODM/build.prop':b'# No ODM image in this integrated mainline tuple.\n'}
        excluded=('VENDOR/','RADIO/','META/postinstall_config.txt')
        with zipfile.ZipFile(UNSIGNED,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=1,allowZip64=True) as dst:
            for info in src.infolist():
                if info.filename in replacements or info.filename.startswith(excluded):
                    continue
                with src.open(info) as reader, dst.open(copy.copy(info),'w',force_zip64=True) as writer:
                    shutil.copyfileobj(reader,writer,1024*1024)
            for name,data in replacements.items():
                dst.writestr(name,data)
            for path in config.rglob('*'):
                if path.is_file(): dst.write(path,'VENDOR/'+str(path.relative_to(config)))
            for name in INPUTS:
                path=OUT/'inputs'/(name+'.img')
                if name == 'dtbo':
                    # delta_generator operates in 4096-byte blocks. DTBO's
                    # meaningful 391 bytes stay equal; pad its unused tail.
                    dst.writestr('RADIO/dtbo.img',path.read_bytes()+bytes(4096-path.stat().st_size))
                else:
                    dst.write(path,'RADIO/'+path.name)
        # ZipFile.open(mode='w') mutates its ZipInfo.header_offset. Always
        # give the destination a copy, keeping the source index valid.
        apex_info=src.read('META/apexkeys.txt').decode()
        (OUT/'original-apexkeys.txt').write_text(apex_info)
        (OUT/'original-apkcerts.txt').write_bytes(src.read('META/apkcerts.txt'))
    record('target-files-assembly.json',dict(original=str(original),original_sha256=sha(original),
        output=str(UNSIGNED),sha256=sha(UNSIGNED),bytes=UNSIGNED.stat().st_size,
        original_misc=original_misc,replacements={k:v.decode() for k,v in replacements.items()},
        inputs=INPUTS,dtbo_padding_bytes=4096-391,virtual_ab=False,
        installation_qualified=False,phone_access=False))


def finish_prepare():
    """Finish the completed first ZIP after its source-index bookkeeping error.

    All member copies completed before that error; reopen both ZIPs, verify
    metadata and retained images, then record provenance without recompressing.
    """
    original=ROOT/'out/target/product/generic_arm64/obj/PACKAGING/target_files_intermediates/lineage_a9_gsi-target_files.zip'
    assert UNSIGNED.exists() and not (OUT/'target-files-assembly.json').exists()
    with zipfile.ZipFile(original) as source, zipfile.ZipFile(UNSIGNED) as target:
        original_misc=kv(source.read('META/misc_info.txt').decode())
        for name in ('apexkeys','apkcerts'):
            data=source.read('META/'+name+'.txt')
            assert data==target.read('META/'+name+'.txt')
            (OUT/('original-'+name+'.txt')).write_bytes(data)
        assert target.read('META/ab_partitions.txt')==b'boot\ndtbo\nsystem\nvendor\n'
        for name in INPUTS:
            with target.open('RADIO/'+name+'.img') as stream:
                actual=hashlib.file_digest(stream,'sha256').hexdigest()
            expected=INPUTS[name][0] if name!='dtbo' else hashlib.sha256((OUT/'inputs/dtbo.img').read_bytes()+bytes(4096-391)).hexdigest()
            assert actual==expected,name
        replacements={name:target.read(name).decode() for name in ['META/misc_info.txt','META/dynamic_partitions_info.txt',
                         'META/ab_partitions.txt','META/pack_radioimages.txt','META/postinstall_config.txt']}
    record('target-files-assembly.json',dict(original=str(original),original_sha256=sha(original),
        output=str(UNSIGNED),sha256=sha(UNSIGNED),bytes=UNSIGNED.stat().st_size,
        original_misc=original_misc,replacements=replacements,inputs=INPUTS,dtbo_padding_bytes=4096-391,
        virtual_ab=False,installation_qualified=False,phone_access=False,
        first_prepare_error='After complete destination ZIP close: source ZipInfo header offsets mutated by destination. Reopened source and validated destination metadata/RADIO bytes; no build rerun.'))


def sign():
    assert not SIGNED.exists()
    args=[BIN/'sign_target_files_apks','--tag_changes=+test-keys','--allow_gsi_debug_sepolicy','-o']
    # Keep all APEX identities/bytes, including Google. Re-sign build APKs with
    # their current keys. Package-presigned APKs remain publisher-signed.
    for name in re.findall(r'name="([^"]+)"',(OUT/'original-apexkeys.txt').read_text()):
        args += ['--extra_apks',name+'=']
    args += [UNSIGNED,SIGNED]
    run(args,'sign-development.log')
    record('development-signing.json',dict(command=list(map(str,args)),sha256=sha(SIGNED),
           bytes=SIGNED.stat().st_size,release_key_selected=False))


def ota(log='ota-development.log'):
    assert not OTA.exists()
    args=[BIN/'ota_from_target_files','-v','-k',SEC/'testkey','--max_threads=4','--compressor_types=bz2','--skip_postinstall',
          '--output_metadata_path',OUT/'ota-metadata.txt',SIGNED,OTA]
    run(args,log)
    record('ota-build.json',dict(command=list(map(str,args)),sha256=sha(OTA),bytes=OTA.stat().st_size,
                                installation_qualified=False))


def ota_postinstall_retry():
    ota('ota-development-no-postinstall.log')


def ota_vintf_retry():
    # The GSI target-files omitted ODM entirely. libvintf's host directory
    # mapper needs a directory even for an absent ODM partition. Supply only
    # a comment build.prop; no ODM image, declaration or payload is added.
    assert not OTA.exists()
    changes=[]
    for path in (UNSIGNED,SIGNED):
        before=sha(path)
        with zipfile.ZipFile(path,'a') as archive:
            assert not any(n.startswith('ODM/') for n in archive.namelist())
            archive.writestr('ODM/build.prop',b'# No ODM image in this integrated mainline tuple.\n')
        changes.append(dict(path=str(path),before_sha256=before,sha256=sha(path),bytes=path.stat().st_size))
    record('odm-host-mapping-fix.json',dict(reason='First OTA tool invocation could not map absent /odm',
        changes=changes,partition_images_changed=False,apk_apex_bytes_changed=False))
    signing=json.loads((OUT/'development-signing.json').read_text())
    signing.update(sha256=sha(SIGNED),bytes=SIGNED.stat().st_size,metadata_only_fix='odm-host-mapping-fix.json')
    record('development-signing.json',signing)
    assembly=json.loads((OUT/'target-files-assembly.json').read_text())
    assembly.update(sha256=sha(UNSIGNED),bytes=UNSIGNED.stat().st_size,metadata_only_fix='odm-host-mapping-fix.json')
    record('target-files-assembly.json',assembly)
    ota('ota-development-vintf-retry.log')


def keys():
    folder=OUT/'private-release-keys'
    assert not folder.exists()
    os.umask(0o077)
    folder.mkdir(mode=0o700)
    records=[]
    def create(stem, payload=False):
        path=folder/stem
        path.parent.mkdir(parents=True,exist_ok=True)
        pem=Path(str(path)+'.pem')
        with (OUT/'release-key-generation.log').open('a') as log:
            sp.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:4096',
                    '-out',str(pem)],stdout=log,stderr=log,check=True)
            if payload:
                sp.run([str(BIN/'avbtool'),'extract_public_key','--key',str(pem),
                        '--output',str(path)+'.avbpubkey'],stdout=log,stderr=log,check=True)
                public=Path(str(path)+'.avbpubkey')
                records.append({'role':stem,'public_key_sha256':sha(public)})
                return
            cert=Path(str(path)+'.x509.pem')
            sp.run(['openssl','req','-new','-x509','-key',str(pem),'-out',str(cert),
                '-days','10950','-sha256','-subj','/CN=Android candidate release - NOT SELECTED/O=Android Community'],
                stdout=log,stderr=log,check=True)
            sp.run(['openssl','pkcs8','-topk8','-inform','PEM','-outform','DER','-in',str(pem),
                    '-out',str(path)+'.pk8','-nocrypt'],stdout=log,stderr=log,check=True)
            records.append({'role':stem,'certificate_sha256':hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()})
    jobs=[(stem,False) for stem in ['releasekey','platform','shared','media','networkstack','bluetooth','sdk_sandbox','nfc']]
    apex_names=re.findall(r'name="([^"]+)"',(OUT/'original-apexkeys.txt').read_text())
    # Separate container and payload keys per APEX; CTS shim is PRESIGNED by
    # build metadata and must stay so. Google containers stay publisher-signed.
    apex_commands=[]
    for name in apex_names:
        if name.startswith('com.google.') or name == 'com.android.apex.cts.shim.apex':
            continue
        stem=name.removesuffix('.apex')
        jobs += [('apex/'+stem+'-container',False),('apex/'+stem+'-payload',True)]
        apex_commands += ['--extra_apks',name+'='+str(folder/('apex/'+stem+'-container')),
                          '--extra_apex_payload_key',name+'='+str(folder/('apex/'+stem+'-payload.pem'))]
    jobs += [('avb/system',True)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures=[pool.submit(create,stem,payload) for stem,payload in jobs]
        for future in futures:future.result()
    records.sort(key=lambda item:item['role'])
    # This is a candidate command, not an executed production signing choice.
    command=[str(BIN/'sign_target_files_apks'),'-o','--allow_gsi_debug_sepolicy','--default_key_mappings',str(folder),
        '--avb_system_key',str(folder/'avb/system.pem'),'--avb_system_algorithm','SHA256_RSA4096']
    command += apex_commands+[str(UNSIGNED),str(OUT/'UNSELECTED-private-release-target_files.zip')]
    record('private-release-key-manifest.json',dict(directory=str(folder),selected_for_public_release=False,
        keys=records,signing_command=command,
        limitations=['Candidate command not run; requires final security/product configuration and vendor MAC-key audit.',
                     'Current data migration unresolved; a9-compat refuses a simple platform-key replacement.',
                     'A-only Magisk boot is a development artifact, not a device-agnostic production boot.']))
    import shlex
    (OUT/'UNSELECTED-private-release-signing-command.sh').write_text('#!/bin/bash\nset -euo pipefail\ncd /share/build/los24\n'+shlex.join(command)+'\n')
    print('Generated unselected private key set; no key bytes printed or committed',flush=True)


def wire(data):
    """Read the standard protobuf wire types used by update_metadata.proto."""
    fields=collections.defaultdict(list)
    pos=0
    def varint():
        nonlocal pos
        value=shift=0
        while pos<len(data) and shift<70:
            byte=data[pos];pos+=1
            value|=(byte&127)<<shift
            if byte<128:return value
            shift+=7
        raise ValueError('invalid payload protobuf varint')
    while pos<len(data):
        tag=varint();field,kind=tag>>3,tag&7
        if field==0:raise ValueError('zero payload protobuf field')
        if kind==0:value=varint()
        elif kind==2:
            length=varint();value=data[pos:pos+length];pos+=length
            if len(value)!=length:raise ValueError('truncated payload protobuf')
        elif kind in (1,5):
            length=8 if kind==1 else 4
            value=data[pos:pos+length];pos+=length
            if len(value)!=length:raise ValueError('truncated fixed field')
        else:raise ValueError('unsupported payload protobuf wire type')
        fields[field].append(value)
    return fields


def validate(resume=False):
    folder=OUT/'validation'
    if not resume:folder.mkdir(exist_ok=False)
    with zipfile.ZipFile(OTA) as package:
        props=kv(package.read('payload_properties.txt').decode())
        metadata=kv(package.read('META-INF/com/android/metadata').decode())
        if not resume:
            with package.open('payload.bin') as reader,(folder/'payload.bin').open('wb') as writer:
                shutil.copyfileobj(reader,writer,1024*1024)
    assert metadata.get('ota-type')=='AB'
    assert metadata.get('pre-device')=='HLTE556N', 'recovery/device identity mismatch'
    assert metadata.get('ota-wipe')!='yes', 'no userdata wipe authorized'
    payload=folder/'payload.bin'
    with payload.open('rb') as stream:
        magic,major,manifest_size,signature_size=struct.unpack('>4sQQI',stream.read(24))
        assert magic==b'CrAU' and major==2
        manifest=wire(stream.read(manifest_size))
    assert int(props['FILE_SIZE'])==payload.stat().st_size
    assert props['FILE_HASH']==base64.b64encode(bytes.fromhex(sha(payload))).decode()
    assert int(props['METADATA_SIZE'])==24+manifest_size
    with payload.open('rb') as stream:
        assert props['METADATA_HASH']==base64.b64encode(hashlib.sha256(stream.read(24+manifest_size)).digest()).decode()
    assert not manifest.get(16,[0])[0], 'must be full, not partial'
    assert manifest.get(12,[0])[0]==0, 'full payload minor version must be zero'
    dynamic=wire(manifest[15][0])
    assert not dynamic.get(2,[0])[0] and not dynamic.get(3,[0])[0], 'snapshots/VABC forbidden in this candidate'
    groups=[]
    for raw in dynamic[1]:
        group=wire(raw)
        groups.append(dict(name=group[1][0].decode(),size=group[2][0],partitions=[v.decode() for v in group[3]]))
    assert groups==[dict(name='qti_dynamic_partitions',size=4*1024**3,partitions=['system','vendor'])]
    partitions=[]
    expected_images={}
    with zipfile.ZipFile(SIGNED) as target:
        for raw in manifest[13]:
            part=wire(raw);name=part[1][0].decode()
            assert name in ['boot','dtbo','system','vendor']
            assert not part.get(6),'full payload must not depend on old partition bytes'
            assert not part.get(2,[0])[0],'no postinstall program in this test'
            info=wire(part[7][0]);size=info[1][0];expected_hash=info[2][0].hex()
            op_types=collections.Counter(wire(op)[1][0] for op in part[8])
            # TeamWin android-12.1's DeltaPerformer supports raw,
            # bzip2, XZ replace and zero operations. Never admit newer ZSTD or
            # source-dependent delta operation types here.
            assert set(op_types)<={0,1,6,8},'operation unsupported by retained TWRP'
            path=folder/('expected-'+name+'.img')
            if not resume:
                with target.open('IMAGES/'+name+'.img') as reader,path.open('wb') as writer:
                    shutil.copyfileobj(reader,writer,1024*1024)
            assert path.stat().st_size==size and sha(path)==expected_hash
            expected_images[name]=path
            partitions.append(dict(name=name,bytes=size,sha256=expected_hash,operations=dict(op_types)))
        # Every signed APK/APEX must retain its existing signer. Verify a
        # representative of every built APK signing identity cryptographically;
        # Google/other preserved containers additionally keep exact source bytes.
        from inventory_signing import certificates
        original={p['path']:p for p in json.loads((OUT/'img36-signing-inventory.json').read_text())['packages']}
        representatives={}
        preserved=0;checked=0
        for entry in target.infolist():
            if not entry.filename.startswith('SYSTEM/') or not entry.filename.endswith(('.apk','.apex','.capex')):
                continue
            name='system/'+entry.filename.removeprefix('SYSTEM/')
            old=original[name]
            path=folder/'packages'/entry.filename
            path.parent.mkdir(parents=True,exist_ok=True)
            if not resume:
                with target.open(entry) as reader,path.open('wb') as writer:
                    shutil.copyfileobj(reader,writer,1024*1024)
            assert certificates(path)==old['signer_certificate_sha256'],name
            checked+=1
            if path.suffix in ('.apex','.capex') or not old['matching_source_certificates']:
                # Compare source entry too, proving preserved Google/APEX bytes.
                with zipfile.ZipFile(UNSIGNED) as source,source.open(entry.filename) as stream:
                    assert hashlib.file_digest(stream,'sha256').hexdigest()==sha(path),name
                preserved+=1
            elif old['known_aosp_keys']:
                representatives.setdefault(old['known_aosp_keys'][0],path)
        assert checked==233,checked
        for key,path in representatives.items():
            if not resume:
                run([BIN/'apksigner','verify','--verbose','--print-certs','--min-sdk-version','37',path],
                    'verify-apk-'+key+'.log')
            else:assert 'Verifies' in (OUT/('verify-apk-'+key+'.log')).read_text()
    assert sorted(expected_images)==['boot','dtbo','system','vendor']
    assert sum(p['bytes'] for p in partitions if p['name'] in ('system','vendor'))<=4*1024**3
    for name in ('boot','vendor'):
        assert sha(expected_images[name])==INPUTS[name][0],name+' must keep its retained bytes'
    assert expected_images['dtbo'].read_bytes()==(OUT/'inputs/dtbo.img').read_bytes()+bytes(4096-391)
    if not resume:
        run([BIN/'check_ota_package_signature',SEC/'testkey.x509.pem',OTA],'verify-ota-signatures.log')
    else:
        assert sha(OTA)==json.loads((OUT/'ota-build.json').read_text())['sha256']
        signatures=(OUT/'verify-ota-signatures.log').read_text()
        assert 'Whole package signature VERIFIED' in signatures and 'Payload signatures VERIFIED' in signatures
    # Invoke the applying binary directly and compare complete output images.
    # brillo_update_payload verify masks the binary's failure with `|| true`.
    names=[p['name'] for p in partitions]
    paths=[folder/('reconstructed-'+name+'.img') for name in names]
    if not resume:
        for path,part in zip(paths,partitions):
            with path.open('wb') as stream:stream.truncate(part['bytes'])
        run([BIN/'delta_generator','--in_file='+str(payload),'--partition_names='+':'.join(names),
            '--new_partitions='+':'.join(map(str,paths))],'verify-payload-reconstruction.log')
    else:assert 'Completed applying full payload.' in (OUT/'verify-payload-reconstruction.log').read_text()
    for path,part in zip(paths,partitions):assert sha(path)==part['sha256'],part['name']
    # avbtool resolves a hashtree descriptor through its partition name,
    # requiring a sibling named system.img even for this standalone image.
    alias=folder/'system.img'
    if not alias.exists():alias.symlink_to(expected_images['system'].name)
    run([BIN/'avbtool','info_image','--image',expected_images['system']],'system-avb-info.log')
    run([BIN/'avbtool','verify_image','--image',expected_images['system'],
         '--key',ROOT/'external/avb/test/data/testkey_rsa2048.pem'],'system-avb-verify.log')
    other_avb={}
    for name in ('boot','vendor','dtbo'):
        with (OUT/(name+'-avb-info.log')).open('w') as log:
            status=sp.run([str(BIN/'avbtool'),'info_image','--image',str(expected_images[name])],
                          stdout=log,stderr=sp.STDOUT).returncode
        other_avb[name]={'info_image_exit':status,
                         'recognized_avb_metadata':status==0}
    run([BIN/'e2fsck','-fn',expected_images['system']],'system-e2fsck.log')
    result=dict(ota=str(OTA),sha256=sha(OTA),bytes=OTA.stat().st_size,
        payload_properties=props,ota_metadata=metadata,major_version=major,minor_version=0,
        metadata_signature_bytes=signature_size,full_payload=True,snapshots=False,vabc=False,
        groups=groups,partitions=partitions,source_dependencies=False,payload_reconstruction='PASS',
        whole_zip_and_payload_signatures='PASS',system_avb='PASS',system_e2fsck='PASS',
        package_signer_identities_retained=checked,preserved_publisher_or_apex_containers=preserved,
        cryptographically_verified_apk_key_roles=sorted(representatives),
        retained_partition_avb_inventory=other_avb,
        phone_test_run=False,installation_qualified=False,
        required_install_context='Recovery booted from B; real BootControl current slot 1; target A only. Never run from Android A.',
        no_data_wipe=True)
    if resume:result['resumed_after']='avbtool verified footer then needed sibling system.img; reused passing signature/application evidence and rechecked image hashes'
    record('offline-validation.json',result)
    print(json.dumps(result),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase',choices=['stage-inputs','prepare','prepare-finish','sign','ota','ota-vintf-retry','ota-postinstall-retry','keys','validate','validate-finish'])
    phase=parser.parse_args().phase
    OUT.mkdir(exist_ok=True)
    os.environ['PATH']=str(BIN)+os.pathsep+os.environ['PATH']
    os.environ['TMPDIR']=str(OUT/'tmp')
    (OUT/'tmp').mkdir(exist_ok=True)
    with (ROOT/'.build-lock').open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        owner='byakuya-r60-'+phase
        previous=lock.read().strip()
        if previous != 'free':
            raise SystemExit('WAIT: build lock held by '+previous)
        lock.seek(0);lock.truncate();lock.write(owner+'\n');lock.flush()
        try:
            {'stage-inputs':stage_inputs,'prepare':prepare,'prepare-finish':finish_prepare,'sign':sign,'ota':ota,
             'ota-vintf-retry':ota_vintf_retry,'ota-postinstall-retry':ota_postinstall_retry,'keys':keys,
             'validate':validate,'validate-finish':lambda:validate(resume=True)}[phase]()
        finally:
            lock.seek(0)
            assert lock.read().strip()==owner,'lock owner changed'
            lock.seek(0);lock.truncate();lock.write('free\n');lock.flush()
            print('LOCK_RELEASED',owner,datetime.datetime.now(datetime.timezone.utc).isoformat(),flush=True)


if __name__=='__main__':
    main()

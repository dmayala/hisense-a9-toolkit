#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Host-only RC1-D2 owner materialization from fresh owner inputs.

Uses the existing runner's vendor_a/modem/Keymaster extraction pattern and the
published extractor/generators/recorded ELF/privacy transforms. An explicitly supplied, hash-pinned original stock firmware image can supply
the exact Venus split set. No old extraction cache, R7 image, persist/EFS/
userdata or device backend is consulted.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
sys.dont_write_bytecode=True
import assemble
import inventory
import owner_package

HERE=Path(__file__).resolve().parent


def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);result=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result);return result


def stock_venus(descriptor,tools,directory,video):
    """Read only locked Venus FAT members from an explicit owner stock image.

    Some golden modem partitions have different signed metadata (.b01/.mdt).
    They cannot reproduce the shipped locked image. Never substitute those
    bytes, change the lock, or discover an old extraction cache as a fallback.
    """
    image=Path(descriptor['path'])
    if not image.is_file() or inventory.sha(image)!=descriptor['sha256']:
        raise ValueError('explicit owner stock firmware image changed')
    lock=assemble.load(video/'stock-firmware.lock.json');directory.mkdir()
    with (directory/'mcopy.private.log').open('wb') as stream:
        for name in lock:
            inventory.safe(name)
            subprocess.run([str(tools['mcopy']),'-o','-i',str(image),'::image/'+name,str(directory/name)],
                           check=True,stdout=stream,stderr=subprocess.STDOUT)
    for name,expected in lock.items():
        if not (directory/name).is_file() or inventory.sha(directory/name)!=expected:
            raise ValueError('owner stock Venus split differs from unchanged firmware lock: '+name)
    if inventory.sha(image)!=descriptor['sha256']:
        raise ValueError('owner stock firmware image changed during extraction')
    return {'image_sha256':descriptor['sha256'],'members':{'image/'+n:v for n,v in lock.items()},
            'purpose':'Exact original signed Venus metadata and segments; unchanged locked bytes'}


def materialize(backup,device,toolkit,out,tools,stock_firmware=None,package_inputs=None):
    catalog=assemble.load(HERE/'producer-catalog.json')
    selected={name:row for name,row in catalog['files'].items() if row['bucket']=='owner'}
    workspace=assemble.local_workspace({'files':{n:{'size':r['reference_bytes']} for n,r in selected.items()}},out)
    sources=workspace/'sources';sources.mkdir();lp=sources/'golden-lp';lp.mkdir()
    def run(command):
        with (workspace/'owner-native.private.log').open('ab') as log:
            subprocess.run(list(map(str,command)),stdout=log,stderr=subprocess.STDOUT,check=True)
    # Exact partition selection, as in accepted RC1-D r2b. Inputs are read-only.
    run([tools['lpunpack'],'-p','vendor_a',backup/'lun0/super.bin',lp])
    vendor=lp/'vendor_a.img'
    if not vendor.is_file():raise ValueError('golden vendor LP output absent')
    root=sources/'golden';root.mkdir();(root/'vendor').mkdir()
    extractor=module('m_owner_extractor',device/'extract-files.py')
    # Read only finite candidate paths for this selection and its generators,
    # instead of copying unrelated vendor APKs and libraries into local scratch.
    names=set(selected)
    names.update({'vendor/bin/hw/vendor.qti.hardware.display.composer-service',
                  'vendor/lib64/camera/com.qti.tuned.s5k3l6_bnd32b_shine.bin'})
    members=set()
    for name in names:
        aliases=[name,*selected.get(name,{}).get('source_aliases',[])]
        for alias in aliases:
            for candidate in extractor.source_candidates(alias):
                member=candidate.removeprefix('vendor/')
                if member.startswith(('lib64/','lib/','bin/','etc/','firmware/','dsp/','radio/')):
                    inventory.safe(member);members.add(member)
    commands=sources/'vendor-members.txt'
    with commands.open('w') as stream:
        for member in sorted(members):
            target=assemble.contained(root/'vendor',member);target.parent.mkdir(parents=True,exist_ok=True)
            stream.write('dump /'+member+' '+str(target)+'\n')
    run([tools['debugfs'],'-f',commands,vendor])
    shutil.copyfile(backup/'lun4/keymaster_a.bin',root/'keymaster_a.bin')
    modem=sources/'modem';modem.mkdir()
    run([tools['mcopy'],'-s','-o','-i',backup/'lun4/modem_a.bin','::/*',modem])
    roots=[root,modem,*[modem/n for n in ('image','IMAGE') if (modem/n).is_dir()]]
    firmware_inputs={}
    if stock_firmware:
        exact_venus=sources/'owner-stock-venus'
        firmware_inputs['stock_venus']=stock_venus(stock_firmware,tools,exact_venus,toolkit/'scripts/mainline/video')
        roots.append(exact_venus)
    if package_inputs:
        extra,proof=owner_package.extract(package_inputs,tools,sources/'owner-original-package')
        roots.extend(extra);firmware_inputs['original_package']=proof
    runtime=module('m_owner_runtime',toolkit/'scripts/mainline/boot-control/runtime.py')
    privacy=module('m_owner_fp',toolkit/'scripts/mainline/credentials/fingerprint-privacy.py')
    runtime.PATCHELF=Path(tools['patchelf'])
    def candidates(name):
        for source in roots:
            for relative in dict.fromkeys(extractor.source_candidates(name)):
                try:path=assemble.contained(source,relative)
                except ValueError:continue
                if path.is_file():yield path
    # Preserve the original digest selection, while rejecting source symlinks
    # that escape the explicitly extracted owner roots.
    def get_input(name,destination,selected_roots):
        expected=extractor.h3_owner_inputs().get(name,{}).get('reference_sha256')
        for source in selected_roots:
            for relative in dict.fromkeys(extractor.source_candidates(name)):
                try:path=assemble.contained(source,relative)
                except ValueError:continue
                if path.is_file() and (not expected or inventory.sha(path)==expected):
                    destination.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,destination);return path
        return None
    extractor.get_input=get_input
    installed=workspace/'installed';installed.mkdir();generation=workspace/'generation';generation.mkdir()
    raw_proofs={}
    for name,row in selected.items():
        for alias in dict.fromkeys([name,*row['source_aliases']]):
            for source in candidates(alias):
                if inventory.sha(source)==row['reference_sha256']:
                    target=installed/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
                    raw_proofs[name]={'method':'raw owner bytes','source':source.relative_to(sources).as_posix(),'source_sha256':row['reference_sha256']};break
            if name in raw_proofs:break
    extractor.generate(set(selected)&extractor.GENERATED,installed,roots,toolkit/'scripts/mainline',None,generation)
    inv={row['path']:row for row in assemble.load(device/'proprietary/rc1-vendor-inventory.json')['files']}
    replay=workspace/'replay';replay.mkdir();files={};missing=[]
    for name,row in selected.items():
        target=installed/name;expected=row['reference_sha256'];proof=None
        if target.is_file() and inventory.sha(target)==expected:proof=raw_proofs.get(name,{'method':'published owner generator'})
        for alias in dict.fromkeys([name,*row['source_aliases']]):
            if proof:break
            recorded=inv.get(alias,{}).get('installed_reconstruction',{}).get('proof') or {}
            for source in candidates(alias):
                raw=source.read_bytes();value=raw;method='raw owner bytes'
                if hashlib.sha256(raw).hexdigest()!=expected:
                    if recorded.get('method')=='existing ELF packaging replay':
                        if inventory.sha(source)!=recorded['source_sha256']:continue
                        value=runtime.runpath(raw,recorded['runpath'],replay,recorded.get('add_needed',[]));method='recorded ELF packaging replay'
                    elif recorded.get('method')=='existing fingerprint privacy replay':
                        if inventory.sha(source)!=recorded['source_sha256']:continue
                        function=recorded['recipe'].split(':')[-1]
                        if function not in ('config','patch_hal'):raise ValueError('unrecognized owner privacy transform')
                        value=getattr(privacy,function)(raw);method='recorded fingerprint privacy replay'
                    else:continue
                if hashlib.sha256(value).hexdigest()==expected:
                    target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(value)
                    proof={'method':method,'source':source.relative_to(sources).as_posix(),'source_sha256':inventory.sha(source)};break
        if proof:
            files[name]={'source':name,'sha256':expected,'reconstruction':proof}
        else:missing.append(name)
    inventory.save(out/'missing.json',missing)
    if missing:raise ValueError('owner reconstruction incomplete; no cache fallback: '+str(len(missing))+' paths')
    if len(files)!=661:raise ValueError('expected 657 selected owner outputs plus four aliases')
    extraction={'status':'PASS','installed':len(files),'files':files,
        'backup_inputs':{n:inventory.sha(backup/n) for n in ('lun0/super.bin','lun4/modem_a.bin','lun4/keymaster_a.bin')},
        'golden_vendor_sha256':inventory.sha(vendor),
        'owner_firmware_inputs':firmware_inputs,
        'source_recipes':{str(p.relative_to(toolkit)):inventory.sha(p) for p in (
            toolkit/'scripts/mainline/boot-control/runtime.py',toolkit/'scripts/mainline/credentials/fingerprint-privacy.py')},
        'device_extractor_sha256':inventory.sha(device/'extract-files.py')}
    inventory.save(out/'extraction.json',extraction)
    receipt={'schema':1,'kind':'owner','status':'PASS','files':files,
        'provenance':{'source_lock_sha256':inventory.sha(device/'proprietary/rc1-vendor-inventory.json'),
            'recipe_sha256':inventory.sha(Path(__file__)),'owner_extraction_receipt_sha256':inventory.sha(out/'extraction.json')},
        'scope':'fresh selected owner reconstruction only; no private image donor or runtime acquisition'}
    inventory.save(out/'receipt.json',receipt)
    inventory.save(out/'binding.json',{'owner':{'root':str(installed),'receipt':str(out/'receipt.json'),'receipt_sha256':inventory.sha(out/'receipt.json')}})
    # Keep qualified installed outputs and receipts; raw staging is reproducible
    # from the immutable owner images whose hashes were just recorded.
    for temporary in (sources,generation,replay):
        shutil.rmtree(temporary)
    inventory.save(out/'intermediate-cleanup.json',{'status':'PASS','retained':str(installed),'input_images_recorded':True,'removed_only_owned_temporary_sources':True})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('backup','device','toolkit','out','tools'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--stock-firmware-image',type=Path,help='explicit owner original FAT firmware image; only locked Venus members are read')
    p.add_argument('--stock-firmware-sha256',help='pinned SHA256 of that original owner firmware image')
    p.add_argument('--package-inputs',type=Path,help='finite hash-pinned original owner stock firmware/system image member plan')
    p.add_argument('--package-inputs-sha256')
    args=p.parse_args()
    if bool(args.stock_firmware_image)!=bool(args.stock_firmware_sha256):p.error('stock firmware image and SHA256 required together')
    if bool(args.package_inputs)!=bool(args.package_inputs_sha256):p.error('package input manifest and SHA256 required together')
    package={'path':str(args.package_inputs),'sha256':args.package_inputs_sha256} if args.package_inputs else None
    stock={'path':str(args.stock_firmware_image),'sha256':args.stock_firmware_sha256} if args.stock_firmware_image else None
    out=assemble.fresh(args.out)
    materialize(args.backup,args.device,args.toolkit,out,assemble.load(args.tools),stock,package)
    print('Owner materialization PASS: 661 exact installed paths; golden backup + explicitly pinned original firmware; no previous extraction cache.')


if __name__=='__main__':main()

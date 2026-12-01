#!/usr/bin/env python3
"""Extend an owner-produced RC1 vendor manifest with the RC2 source overlay.

Never consumes a donor vendor image. All original typed producers remain bound;
CDSP comes from the owner's modem FAT image and modules from their kernel build.
The completed manifest is consumed by vendor-source/assemble.py build.
"""
import argparse, copy, gzip, hashlib, json, re, subprocess as sp, sys
import xml.etree.ElementTree as ET
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'vendor-source'))
import assemble, inventory

REMOVE={
 'etc/init/init.a9ml-debug.rc':'remove duplicate development logd fallback; platform logd retained',
 'etc/init/init.a9ml-vold-diagnostic.rc':'remove redundant root vold override; platform vold retained',
 'bin/a9-ufs-ring':'remove UFS diagnostic recorder',
 'etc/init/a9-ufs-ring.rc':'remove UFS diagnostic service',
 'etc/init/init.a9-r140-deadline.rc':'remove USB-dependent development deadline service',
 'etc/init/init.a9-rpmb-diag.rc':'remove RPMB diagnostic service',
 'bin/a9-rpmb-diag':'remove RPMB diagnostic collector',
}

# R146/R147 DIG-aware radio userspace: coordinator-target.sh requires tqftpserv fds 20-24
# and a9-wifi-sandbox admission. The RC1 base catalog still carries the pre-DIG builds.
# Sources: scripts/mainline/wifi/patches/tqftpserv.patch + sandbox.c (build-userspace.py).
# The two binaries are kit files (--wifi-bin-dir, same names), pinned by hash.
WIFI_PINS={
 'bin/tqftpserv':'3a1dfcb81d2c1a8523ec532b827055b9beb8f3b580b042ac60bbdcbe320ac17b',
 'bin/a9-wifi-sandbox':'6c1bd0e7160d915ea16d9a3d14193ee1f402efa5954b46a0fcd48c366705c3b3',
}
MANIFEST_ASSETS=[('rmtfs','bin/rmtfs'),('tqftpserv','bin/tqftpserv'),('diag-router','bin/diag-router'),
    ('wlanmdsp','firmware/qcom/sm6115/hisense/hlte556n/wlanmdsp.mbn'),
    ('mbn-hw-dig','firmware/modem_pr/mcfg/configs/mcfg_hw/mbn_hw.dig'),
    ('mbn-sw-dig','firmware/modem_pr/mcfg/configs/mcfg_sw/mbn_sw.dig')]

def save(p,v): p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')

def prepare(base,kernel,modem,out,wifi_dir):
    WIFI_BIN={k:(Path(wifi_dir)/k.split('/')[1],d) for k,d in WIFI_PINS.items()}
    WIFI_BIN_BY_PATH={k:v[0] for k,v in WIFI_BIN.items()}
    manifest=json.loads(base.read_text()); assert manifest['status']=='PASS'
    # This also verifies every pinned baseline producer receipt and payload.
    assemble.bundle_records(manifest['bindings'])
    rows=manifest['files']; changes={}; out.mkdir(parents=True,exist_ok=False)
    files=out/'files'; files.mkdir(); record={}
    def add(name,data,kind='repo',template=None):
        dest=files/name; dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
        row=copy.deepcopy(rows.get(name) or rows[template]);row.pop('hardlink_to',None)
        row.update(kind='file',sha256=inventory.sha(dest),size=len(data))
        if name.endswith('.sh'): row['mode']='0755'
        record['vendor/'+name]={'source':name,'sha256':row['sha256'],'kind':kind}
        row['producer']={'kind':kind,'pending':name};rows[name]=row
        changes[name]='RC2 source startup/firmware integration' if kind=='repo' else 'R171 release kernel module'
    config=Path(manifest['bindings']['integration']['root'])/'vendor-properties.json'
    assert inventory.sha(config)==rows['build.prop']['producer']['source_sha256']
    properties=json.loads(config.read_text())['properties']
    data=('# SPDX-License-Identifier: Apache-2.0\n'+''.join(k+'='+v+'\n' for k,v in properties)).encode()
    assert hashlib.sha256(data).hexdigest()==rows['build.prop']['sha256']
    add('build.prop',data)
    for name,reason in REMOVE.items():
        if name in rows: del rows[name]
        changes[name]=reason
    for src in sorted((HERE/'integration').rglob('*')):
        if src.is_file():
            name=src.relative_to(HERE/'integration').as_posix()
            template='bin/a9ml-wrapped-start.sh' if name.startswith('bin/') else 'etc/init/init.a9-sensors.rc'
            add(name,src.read_bytes(),template=template)
    module_names=[n for n in rows if n.startswith('lib/modules/') and n.endswith('.ko')]
    assert len(module_names)==103
    for name in module_names:
        src=kernel/Path(name).name
        if not src.is_file(): raise ValueError('missing source-built kernel module: '+name)
        add(name,src.read_bytes(),'kernel')
    digest=(kernel.parent/'Image.gz')
    assert inventory.sha(digest)=='3626294f7432771c5881293b6a248f15cdc4d1b6a864e09e05a2ed45716be392'
    for name in ['lib/modules/kernel-image.sha256','etc/thermal-a9.kernel-image.sha256']:
        add(name,(inventory.sha(digest)+'\n').encode())
    # Extract only the ten CDSP members, without mounting or copying EFS/NV.
    cdsp=out/'cdsp';cdsp.mkdir()
    expected=json.loads((HERE/'cdsp-inputs.json').read_text())
    for name,digest in expected.items():
        dest=cdsp/name
        with (out/'cdsp-extract.log').open('ab') as log:
            sp.run(['mcopy','-i',str(modem),'::/image/'+name,str(dest)],check=True,stdout=log,stderr=sp.STDOUT)
        if inventory.sha(dest)!=digest: raise ValueError('owner CDSP firmware differs: '+name)
        add('firmware/qcom/sm6115/hisense/hlte556n/'+name,dest.read_bytes(),'owner',
            template='firmware/qcom/sm6115/hisense/hlte556n/adsp.mdt')
        changes['firmware/qcom/sm6115/hisense/hlte556n/'+name]='fresh extraction from owner modem FAT image'
    add('firmware/a9cdsp.SHA256SUMS',''.join(d+'  qcom/sm6115/hisense/hlte556n/'+n+'\n' for n,d in sorted(expected.items())).encode(),template='firmware/a9adsp.SHA256SUMS')
    # Retain RC1 owner modem package and source-built binaries. Refresh the
    # coordinator hash while keeping its other qualified tool hashes intact.
    for name,(src,digest) in WIFI_BIN.items():
        if inventory.sha(src)!=digest: raise ValueError('DIG-aware radio userspace differs from pin: '+name)
        add(name,src.read_bytes())
    # Generate the vendor half of the sandbox asset manifest ("name size sha256", one per line)
    # from the staged binaries/firmware. a9-owner-inputs.sh prepends the owner modemst/fsg/fsc seed
    # lines at runtime; a9-wifi-sandbox then needs exactly these six (all other names are rejected
    # as unknown). The DIG files come from the owner's modem image, so nothing here is a constant.
    n='etc/a9-wifi/assets.sha256'
    sandbox=(HERE.parents[2]/'scripts/mainline/wifi/sandbox.c').read_text()
    lines=[]
    for asset,path in MANIFEST_ASSETS:
        assert '{"%s","/vendor/%s"'%(asset,path) in sandbox, 'sandbox.c asset table differs: '+asset
        row=rows[path]; assert row['kind']=='file' and row['size']>0
        digest,size=row['sha256'],row['size']
        if path in WIFI_BIN_BY_PATH: data=WIFI_BIN_BY_PATH[path].read_bytes();digest,size=hashlib.sha256(data).hexdigest(),len(data)
        lines.append('%s %d %s\n'%(asset,size,digest))
    add(n,''.join(lines).encode())
    n='etc/a9-wifi/session/tools/SHA256SUMS';p=manifest['bindings'][rows[n]['producer']['bundle']]
    original=(Path(p['root'])/rows[n]['producer']['source']).read_text()
    digest=rows['etc/a9-wifi/session/tools/coordinator-target.sh']['sha256']
    text,count=re.subn(r'^[0-9a-f]{64}(  coordinator-target\.sh)$',digest+r'\1',original,flags=re.M)
    assert count==1;add(n,text.encode())
    n='etc/a9-wifi/session/manifest.json';p=rows[n]['producer'];b=manifest['bindings'][p['bundle']]
    session=json.loads((Path(b['root'])/p['source']).read_text())
    for name in session['files']:
        if name in rows: session['files'][name]=rows[name].get('sha256',session['files'][name])
    add(n,(json.dumps(session,indent=2)+'\n').encode())
    # Preserve all inherited notice text, and bind the changed/new source files
    # and owner-only CDSP inputs in an installed RC2 supplement.
    n='etc/NOTICE.xml.gz';p=rows[n]['producer'];b=manifest['bindings'][p['bundle']]
    notice=(Path(b['root'])/p['source']).read_bytes();xml=ET.fromstring(gzip.decompress(notice))
    supplement=dict(schema=1,source_files={str(p.relative_to(HERE)):inventory.sha(p) for p in (HERE/'integration').rglob('*') if p.is_file()},
        source_license='Apache-2.0; a9-owner-inputs.sh also retains its MIT attribution',
        kernel_license='GPL-2.0-only; matching R171 kernel source required alongside public boot/modules',
        owner_only_cdsp=expected,redistribute_stock_blobs=False)
    content=json.dumps(supplement,indent=2,sort_keys=True)+'\n';cid=hashlib.md5(content.encode()).hexdigest()
    ET.SubElement(xml,'file-name',{'contentId':cid,'lib':'A9 RC2 source and owner-input provenance'}).text='/vendor/etc/NOTICE.rc2-source.json'
    ET.SubElement(xml,'file-content',{'contentId':cid}).text=content
    for license_name,relative in [('Apache-2.0','integration/LICENSE-APACHE-2.0'),('MIT','integration/LICENSE-MIT'),('GPL-2.0','kernel/COPYING')]:
        text=(HERE.parent/'release/notices/texts'/relative).read_text();key=hashlib.md5(text.encode()).hexdigest()
        if not any(e.attrib.get('contentId')==key for e in xml.findall('file-content')):
            ET.SubElement(xml,'file-content',{'contentId':key}).text=text
        names=[n for n in record if n.endswith('.ko')] if license_name=='GPL-2.0' else [n for n in record if n.endswith(('.sh','.rc'))]
        if license_name=='MIT': names=['vendor/bin/a9-owner-inputs.sh']
        for name in names: ET.SubElement(xml,'file-name',{'contentId':key,'lib':'A9 RC2 '+license_name}).text='/'+name
    add(n,gzip.compress(ET.tostring(xml,encoding='utf-8',xml_declaration=True),mtime=0))
    add('etc/NOTICE.rc2-source.json',content.encode(),template='etc/NOTICE.xml.gz')
    extraction=dict(status='PASS',input_sha256=inventory.sha(modem),files=expected,missing=[])
    save(out/'cdsp-extraction.json',extraction)
    for kind in ('repo','kernel','owner'):
        selected={n:{k:v for k,v in row.items() if k!='kind'} for n,row in record.items() if row['kind']==kind}
        provenance=dict(recipe_sha256=inventory.sha(Path(__file__)),source_lock_sha256=inventory.sha(base))
        if kind=='kernel': provenance['native_build_receipt_sha256']=inventory.sha(kernel.parent/'build-result.json')
        if kind=='owner': provenance['owner_extraction_receipt_sha256']=inventory.sha(out/'cdsp-extraction.json')
        receipt=out/(kind+'-receipt.json');save(receipt,dict(schema=1,kind=kind,status='PASS',files=selected,
            provenance=provenance))
        binding='rc2-'+kind
        manifest['bindings'][binding]=dict(root=str(files),receipt=str(receipt),receipt_sha256=inventory.sha(receipt))
        for name in selected:
            producer=dict(selected[name],kind=kind,bundle=binding,receipt_sha256=inventory.sha(receipt),module=None)
            rows[name.removeprefix('vendor/')]['producer']=producer
    # All additions have existing parent directories in the RC1 topology.
    for name in rows:
        parent=str(Path(name).parent)
        if name: assert ('' if parent=='.' else parent) in rows,name
    save(out/'manifest.json',manifest)
    save(out/'owner-audit.json',dict(status='PASS',base_owner_outputs=661,new_cdsp_outputs=len(expected),missing=0,
        base_owner_receipt=manifest['bindings']['owner'],owner_modem_sha256=inventory.sha(modem),
        redistribution='owner-local vendor only; no stock firmware in public source overlay'))
    save(out/'changes.json',changes)
    print('RC2 owner manifest prepared:',len(rows),'inodes; 103 modules; owner missing=0')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('base-plan','kernel-modules','owner-modem','wifi-bin-dir','out'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();prepare(a.base_plan,a.kernel_modules,a.owner_modem,a.out,a.wifi_bin_dir)

# SPDX-License-Identifier: Apache-2.0
"""AOSP vendor NOTICE plus pinned project/kernel/firmware/FOSS appendix.

AOSP owns native license resolution. This module does not require notices on
build-only metadata nodes or infer licenses from their dependency graph.
"""
import gzip
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import assemble
import inventory

MODE='aosp-vendor-plus-appendix'
NOTICE='vendor/etc/NOTICE.xml.gz'


def sha(data):return hashlib.sha256(data).hexdigest()
def canonical(value):return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode()
def checked(path,digest=None):
    path=Path(path)
    if path.is_symlink() or not path.is_file():raise ValueError('NOTICE input missing: '+str(path))
    data=path.read_bytes()
    if digest and sha(data)!=digest:raise ValueError('NOTICE source hash changed: '+str(path))
    return data


def display(text):
    # XML 1.0 cannot encode pagination controls. Render those bytes visibly;
    # retain the complete original AOSP gzip and appendix source hashes.
    return ''.join(c if ord(c)>=32 or c in '\t\n\r' else '\\u%04x'%ord(c) for c in text)


def compose(aosp,texts):
    root=ET.fromstring(display(gzip.decompress(aosp).decode()))
    if root.tag!='licenses':raise ValueError('AOSP NOTICE licenses document required')
    existing={e.get('contentId') for e in root.findall('file-content')}
    appendix=[]
    import final_notice
    for key,row in sorted(texts.items()):
        data=checked(row['path'],row['sha256']);decoded=final_notice.source_notice_text(data)
        decoded['text']=display(decoded['text'])
        identifier=sha(decoded['text'].encode())
        ET.SubElement(root,'file-name',{'contentId':identifier,'lib':row['package']}).text='/vendor/NOTICE-appendix/'+key
        if identifier not in existing:
            ET.SubElement(root,'file-content',{'contentId':identifier}).text=decoded['text'];existing.add(identifier)
        appendix.append({'id':key,'source':row,'source_sha256':sha(data)})
    xml=ET.tostring(root,encoding='utf-8',xml_declaration=True)
    return gzip.compress(xml,mtime=0),appendix


def native_source(profile):
    cfg=profile['native_batch3'];plan=json.loads(checked(cfg['plan']['path'],cfg['plan']['sha256']))
    receipt_path=Path(cfg['receipt']);receipt=json.loads(checked(receipt_path))
    if receipt.get('status')!='PASS' or receipt.get('restored_shared_sources') is not True or receipt.get('plan_sha256')!=cfg['plan']['sha256']:
        raise ValueError('completed restored native source receipt required for AOSP NOTICE')
    trace=receipt['aosp_vendor_notice'];path=assemble.contained(receipt_path.parent,trace['path'])
    packed=checked(path,trace['sha256'])
    supplemental=[]
    notices=[]
    for descriptor in ('startup_dependencies','runtime_inputs'):
        if not profile.get(descriptor):continue
        cfg=profile[descriptor];proof=json.loads(checked(cfg['path'],cfg['sha256']))
        notices.append((proof['notice'],cfg['sha256']))
    for descriptor in ('wifi_native','camera_native','gralloc_native'):
        native=profile.get(descriptor,{})
        if native.get('receipt') and Path(native['receipt']).is_file():
            proof=json.loads(checked(native['receipt'],native.get('receipt_sha256')))
            notices.append((proof['files']['notice'],inventory.sha(Path(native['receipt']))))
    for note,descriptor_sha in notices:
        extra=checked(note['path'],note['sha256'])
        root=ET.fromstring(display(gzip.decompress(packed).decode()))
        other=ET.fromstring(display(gzip.decompress(extra).decode()))
        if root.tag!='licenses' or other.tag!='licenses':raise ValueError('AOSP licenses documents required')
        existing={e.get('contentId'):e.text for e in root.findall('file-content')}
        for entry in other:
            if entry.tag=='file-content' and entry.get('contentId') in existing:
                if existing[entry.get('contentId')]!=entry.text:raise ValueError('AOSP content ID collision')
                continue
            root.append(entry)
        packed=gzip.compress(ET.tostring(root,encoding='utf-8',xml_declaration=True),mtime=0)
        supplemental.append(dict(note,descriptor_sha256=descriptor_sha))
    return packed,dict(trace,native_receipt=str(receipt_path),native_receipt_sha256=inventory.sha(receipt_path),supplemental_aosp_notices=supplemental)


def build(profile,catalog,bindings,resolved,graphs,out):
    cfg=profile['final_notice'];aosp,trace=native_source(profile)
    packed,appendix=compose(aosp,cfg['texts']);out=Path(out);out.mkdir(parents=True,exist_ok=False)
    (out/'NOTICE.xml.gz').write_bytes(packed)
    trace.update(mode=MODE,appendix=appendix,catalog_sha256=sha(canonical(catalog)),
                 native_license_resolution='AOSP gen_notice_xml / notice_xml_vendor; nonshipping build metadata excluded by AOSP partition selection',
                 unlicensed_files_policy='Any AOSP warning about shipped files is informational; see aosp-notice/report.json',
                 xml_control_rendering='Original gzip retained; XML-forbidden pagination bytes rendered as visible Unicode escapes',
                 hardware_qualification='Coordinator checks vendor services on device for CANNOT LINK / dlopen failed / linker errors')
    (out/'notice-report.json').write_bytes(canonical(trace))
    receipt={'schema':1,'kind':'repo','status':'PASS','files':{NOTICE:{'source':'NOTICE.xml.gz','sha256':sha(packed),'module':'AOSP vendor NOTICE with source appendix'}},
             'provenance':{'source_lock_sha256':sha(canonical(trace)),'recipe_sha256':inventory.sha(Path(__file__))},
             'aosp_notice':trace}
    (out/'receipt.json').write_bytes(canonical(receipt))
    binding={'final-notice':{'root':str(out.resolve()),'receipt':str((out/'receipt.json').resolve()),'receipt_sha256':inventory.sha(out/'receipt.json')}}
    (out/'binding.json').write_bytes(canonical(binding));return binding


def validate(profile,catalog):
    from notice_claims import Pending
    cfg=profile['final_notice'];path=Path(cfg['binding'])
    if not path.is_file():raise Pending([NOTICE+': AOSP vendor NOTICE binding absent'])
    binding=json.loads(checked(path));records=assemble.bundle_records(binding)
    if set(records)!={NOTICE}:raise ValueError('single vendor NOTICE output required')
    selected=next(iter(binding.values()));receipt=json.loads(checked(selected['receipt'],selected['receipt_sha256']))
    original,trace=native_source(profile)
    packed,appendix=compose(original,cfg['texts'])
    source=assemble.contained(selected['root'],receipt['files'][NOTICE]['source'])
    if checked(source)!=packed or receipt['aosp_notice']['appendix']!=appendix or receipt['aosp_notice']['catalog_sha256']!=sha(canonical(catalog)):
        raise ValueError('AOSP NOTICE source/appendix changed')
    if receipt['aosp_notice'].get('supplemental_aosp_notices',[])!=trace['supplemental_aosp_notices']:raise ValueError('AOSP supplemental source changed')
    if receipt['aosp_notice']['native_receipt_sha256']!=trace['native_receipt_sha256']:raise ValueError('AOSP NOTICE native receipt changed')
    return binding

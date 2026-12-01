# SPDX-License-Identifier: GPL-2.0-only
"""R7 source-level alias preflight and mandatory native functional coverage.

The preflight predicts aliases only under a full unchanged-source digest plus
exactly pinned corrective files. Each new native module is still checked.
"""
import hashlib
import json
import mmap
from pathlib import Path
import re
import struct
from common import sha
from data_policy import camss_resources, touchscreen_image
from r9_policy import baseline_manifest, ledger as r9_ledger

HERE=Path(__file__).resolve().parent
FIELDS=('alias','depends','softdep','parm','parmtype','firmware')


def manifest_digest(manifest,excluded):
    values={k:v for k,v in manifest.items() if k not in excluded}
    return len(values),hashlib.sha256(json.dumps(values,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def of_aliases(source,table):
    match=re.search(r'\b'+re.escape(table)+r'\s*\[\s*\]\s*=\s*\{(.*?)\};',source,re.S)
    if not match:raise ValueError('OF table absent: '+table)
    body=match.group(1)
    if re.search(r'\.(?:name|type)\s*=',body):raise ValueError('named/typed OF entries require explicit alias generation')
    compatible=re.findall(r'\.compatible\s*=\s*"([^"\n]+)"',body)
    if not compatible or len(compatible)!=len(set(compatible)):raise ValueError('empty/duplicate OF match table')
    return sorted(alias for value in compatible for alias in ('of:N*T*C'+value,'of:N*T*C'+value+'C*'))


def bindings(source):
    result=[]
    for bus,table in re.findall(r'MODULE_DEVICE_TABLE\(\s*(\w+)\s*,\s*(\w+)\s*\)',source):
        match=re.search(r'\b'+re.escape(table)+r'\s*\[\s*\]\s*=\s*\{(.*?)\};',source,re.S)
        if not match:raise ValueError('unparsed module binding table: '+table)
        result.append((bus,re.sub(r'\s+','',match.group(1))))
    result.extend(('explicit',value) for value in re.findall(r'MODULE_ALIAS\(\s*"([^"\n]+)"\s*\)',source))
    return sorted(result)


def check_source(source,manifest):
    source=Path(source);ledger=json.loads((HERE/'r7-source-parity.json').read_text())
    baseline=json.loads((HERE/'r5-alias-baseline.json').read_text())
    reference=json.loads((HERE/'r7-loader-metadata.json').read_text())
    normalized=baseline_manifest(source,manifest,bindings)
    count,digest=manifest_digest(normalized,ledger['files'])
    if (count,digest)!=(baseline['unchanged_source_files'],baseline['unchanged_source_manifest_sha256']):
        raise ValueError('source outside the explicit R7 corrections differs from the measured alias baseline')
    predicted={name:list(values) for name,values in baseline['aliases'].items()}
    for rel,row in ledger['files'].items():
        expected=r9_ledger()['files'].get(rel,row)['after_sha256']
        if sha(source/rel)!=expected:raise ValueError('R7/r9 source correction changed: '+rel)
        actual=bindings((source/rel).read_text())
        if actual!=[tuple(x) for x in row['bindings_after']]:raise ValueError('module binding contract changed: '+rel)
        if rel!='drivers/media/platform/qcom/venus/core.c' and row['bindings_before']!=row['bindings_after']:
            raise ValueError('unmodeled module binding change: '+rel)
    predicted['venus-core.ko']=of_aliases((source/'drivers/media/platform/qcom/venus/core.c').read_text(),'venus_dt_match')
    differences=alias_differences(reference,predicted)
    if differences:raise ValueError('source-level per-module R7 alias mismatch: '+json.dumps(differences,sort_keys=True))
    return {'status':'PASS','module_count':len(reference),'alias_differences':differences,
        'unchanged_source_files':count,'unchanged_source_manifest_sha256':digest,
        'scope':'source-level alias prediction before both clean builds; actual ELF alias/depends/softdep/parameters remain mandatory'}


def alias_differences(reference,actual):
    differences={}
    for name in reference.keys()|actual.keys():
        old=set(reference.get(name,{}).get('alias',[]));new=set(actual.get(name,[]))
        if name not in reference or name not in actual or old!=new:
            differences[name]={'missing':sorted(old-new),'added':sorted(new-old)}
    return differences


def sections(data):
    if data[:6]!=b'\x7fELF\x02\x01':raise ValueError('ELF64 little-endian input required')
    off=struct.unpack_from('<Q',data,40)[0];size,count,strings=struct.unpack_from('<HHH',data,58)
    if size!=64 or not count or off+size*count>len(data):raise ValueError('invalid ELF section table')
    rows=[struct.unpack_from('<IIQQQQIIQQ',data,off+i*size) for i in range(count)]
    return rows,strings


def module_info(path):
    data=Path(path).read_bytes();rows,index=sections(data);table=rows[index];names=data[table[4]:table[4]+table[5]];result={}
    for row in rows:
        if names[row[0]:].split(b'\0',1)[0]!=b'.modinfo':continue
        for item in data[row[4]:row[4]+row[5]].split(b'\0'):
            if b'=' in item:
                key,value=item.split(b'=',1);result.setdefault(key.decode(),[]).append(value.decode())
    if 'name' not in result:raise ValueError('module has no native .modinfo name')
    return result


def field_values(row,field):
    values=row.get(field,[])
    if field=='depends':values=[v.strip() for value in values for v in value.split(',') if v.strip()]
    return sorted(set(v.strip() for v in values if v.strip()))


def loader_differences(reference,actual):
    differences={}
    for name in reference.keys()|actual.keys():
        if name not in reference or name not in actual:
            differences[name]={'module_set':'missing' if name not in actual else 'extra'};continue
        changed={field:{'R7':field_values(reference[name],field),'new':field_values(actual[name],field)}
            for field in FIELDS if field_values(reference[name],field)!=field_values(actual[name],field)}
        if changed:differences[name]=changed
    return differences


def check_modules(paths):
    reference=json.loads((HERE/'r7-loader-metadata.json').read_text())
    actual={name:module_info(path) for name,path in paths.items()}
    differences=loader_differences(reference,actual)
    if differences:raise ValueError('R7 module loader/parameter metadata changed: '+json.dumps(differences,sort_keys=True))
    return {'status':'PASS','module_count':len(actual),'fields':list(FIELDS),'differences':{},'metadata':actual,
        'camss_resources':camss_resources(paths['qcom-camss.ko'])}


COMPATIBLE=re.compile(rb'(?<=\x00)[a-z][a-z0-9_+.\-]{2,},[a-zA-Z0-9_+.\-]{3,}(?=\x00)')
DRIVER=re.compile(r'(?:_driver|_drv|_of_match|_of_match_table|_dt_match|_match_table|_platform_match|_platform_driver|_init)$')


def driver_symbols(path):
    result=set()
    with Path(path).open('rb') as stream,mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as data:
        rows,index=sections(data)
        for row in rows:
            if row[1]!=2:continue
            strings=rows[row[6]];names=data[strings[4]:strings[4]+strings[5]]
            for at in range(row[4],row[4]+row[5],row[9]):
                name=struct.unpack_from('<I',data,at)[0];end=names.find(b'\0',name)
                label=names[name:end].decode()
                if DRIVER.search(label) and not label.startswith(('__','kallsyms')):result.add(label)
    return result


def video_power_image(vmlinux,image):
    """Check the actual built-in VCODEC0 flag in both ELF and raw Image.

    This field offset is bound to the pinned ARM64 headers/config and the
    measured R7 object layout, not a portable struct-layout assumption.
    """
    policy=json.loads((HERE/'r7-image-coverage.json').read_text())['video_power']
    found={}
    with Path(vmlinux).open('rb') as stream,mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as data:
        if struct.unpack_from('<H',data,18)[0]!=183:raise ValueError('native ARM64 video power proof required')
        rows,index=sections(data)
        for row in rows:
            if row[1]!=2:continue
            strings=rows[row[6]];names=data[strings[4]:strings[4]+strings[5]]
            for at in range(row[4],row[4]+row[5],row[9]):
                name,info,other,section,value,size=struct.unpack_from('<IBBHQQ',data,at)
                label=names[name:names.find(b'\0',name)].decode()
                if label not in (policy['symbol'],'_text'):continue
                if label in found:raise ValueError('ambiguous native video power symbol')
                found[label]=(info,section,value,size)
        if set(found)!={policy['symbol'],'_text'}:raise ValueError('native video power symbol absent')
        info,section,value,size=found[policy['symbol']]
        if info&15!=1 or size!=policy['struct_size'] or not 0<section<len(rows):
            raise ValueError('native VCODEC0 struct layout differs from pinned release')
        target=rows[section];field=policy['flags_offset'];width=policy['flags_width']
        if target[1]!=1 or not target[2]&2 or not target[3]<=value<=target[3]+target[5]-size:
            raise ValueError('VCODEC0 flags must exist in allocated native data')
        encoded=data[target[4]+value-target[3]+field:target[4]+value-target[3]+field+width]
        offset=value-found['_text'][2]+field
    raw=Path(image).read_bytes()
    if not 0<=offset<=len(raw)-width or raw[offset:offset+width]!=encoded:
        raise ValueError('native VCODEC0 flags differ between vmlinux and Image')
    flags=int.from_bytes(encoded,'little')
    if flags!=policy['expected_flags']:
        raise ValueError('VCODEC0 HW_CTRL_TRIGGER missing or changed: '+hex(flags))
    return {'status':'PASS','symbol':policy['symbol'],'struct_size':size,'flags_offset':field,
        'flags':flags,'Image_offset':offset,'Image_sha256':sha(image),
        'mechanism':policy['mechanism']}


def check_image(image,vmlinux,objects):
    reference=json.loads((HERE/'r7-image-coverage.json').read_text())
    compatible=set(x.decode() for x in COMPATIBLE.findall(Path(image).read_bytes()))
    drivers=driver_symbols(vmlinux);members=set(Path(objects).read_text().split())
    missing={'compatible_strings':sorted(set(reference['compatible_strings'])-compatible),
        'driver_match_init_symbols':sorted(set(reference['driver_match_init_symbols'])-drivers),
        'native_objects':sorted(set(reference['native_objects'])-members)}
    if any(missing.values()):raise ValueError('R7 Image driver coverage lost: '+json.dumps(missing,sort_keys=True))
    return {'status':'PASS','missing':missing,'compatible_count':len(compatible),'driver_match_init_symbol_count':len(drivers),
        'native_object_count':len(members),'added_native_objects':sorted(members-set(reference['native_objects'])),
        'video_power':video_power_image(vmlinux,image),'touchscreen':touchscreen_image(vmlinux,image),
        'scope':'static native object, linked driver/match/init symbol and compatible-string coverage; not runtime qualification'}

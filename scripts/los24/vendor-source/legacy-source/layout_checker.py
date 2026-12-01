#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Source/header and compile-only proof for frozen AIDL C++ layouts/enum data.

No compiler, target execution, moving-output discovery or public ABI guessing.
The coordinator supplies source-pinned header bytes and two AArch64 objects built
from probe_source() with old and new include roots and identical toolchain,
sysroot, and ABI-affecting flags. Every frozen V1 enum constant is included as
uint64 bits after casting through its exact underlying type; later-V2-only enum
values are excluded. Input receipt trust remains with its caller.
"""
import hashlib
import json
import re
import struct

MAGIC = 0x41394c41594f5554

# Exact published upstream V1 correction; arbitrary enum exemptions are refused.
ALLOWED_VENDOR_MASK_CORRECTION = {'type': '::aidl::android::hardware::graphics::common::BufferUsage', 'constant': 'VENDOR_MASK', 'old_bits': 18446744073441116160, 'new_bits': 4026531840, 'classification': 'documented-upstream-frozen-api-correction', 'upstream': {'project': 'https://github.com/LineageOS/android_hardware_interfaces', 'commit': '1d762b4e8661aae603077d17bdfa958c84c91e8c', 'old_revision': '711a1acb2f71aa55fb10cd72935e73d915e788f2', 'new_revision': '1d762b4e8661aae603077d17bdfa958c84c91e8c', 'path': 'graphics/common/aidl/aidl_api/android.hardware.graphics.common/1/android/hardware/graphics/common/BufferUsage.aidl', 'old_source_sha256': '5e0bbaa063a188a1cc3ba530ed07f67f57119f14bbaf995e7af5cae0f37fdb77', 'new_source_sha256': '1d8ac07eabb98bbadb609e75af783d1e83cade2a19d8472e70c0060829888d83'}, 'scope': 'One exact compile-time enum value and inline helpers; all parcelable layouts/backing widths/wire field structure and all other enum values must remain identical.'}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'))+'\n').encode()

def normalize(value):
    return re.sub(r'\s+', '', value)

def declarations(data, item):
    """Recognize only generated AIDL enum or non-derived parcelable data types."""
    text = data.decode('utf-8')
    text = re.sub(r'//[^\n]*|/\*.*?\*/', '', text, flags=re.S)
    name = item['name'].split('::')[-1]
    if item['kind'] == 'enum':
        match = re.search(r'\benum\s+class\s+'+name+r'\s*:\s*(\w+)\s*\{', text)
        if not match or match[1] != item['underlying']:
            raise ValueError('enum underlying representation differs: '+name)
        return []
    match = re.search(r'\bclass\s+'+name+r'\s*\{\s*public\s*:', text)
    if not match:
        raise ValueError('non-derived public parcelable class required: '+name)
    # Generated parcelable fields precede readFromParcel; reject changed shape,
    # inheritance, virtual data behavior or private/extra fields, rather than
    # filtering unrecognized declaration lines into a false positive.
    tail = text[match.end():]
    end = tail.find('binder_status_t readFromParcel(')
    if end < 0 or re.search(r'\bvirtual\b', tail):
        raise ValueError('unexpected parcelable virtual/method declaration: '+name)
    prefix = tail[:end].strip()
    fields = []
    for declaration in prefix.split(';'):
        declaration = declaration.strip()
        if not declaration:
            continue
        if declaration.startswith(('typedef ', 'using ', 'static ')):
            continue
        declaration = declaration.split('=',1)[0].strip()
        field = re.fullmatch(r'([\w:<>,\s]+)\s+(\w+)', declaration)
        if not field:
            raise ValueError('unknown parcelable declaration: '+name)
        fields.append(dict(name=field[2], type=normalize(field[1])))
    expected = [dict(name=f['name'], type=normalize(f['type'])) for f in item['fields']]
    if fields != expected:
        raise ValueError('frozen parcelable fields/type/order differ: '+name)
    return fields

def check_headers(contract, reference, candidate):
    """Both maps keyed by FQ C++ type: {data:bytes,sha256,provenance:{...}}.

    The old public header SHA is fixed by the contract, not chosen by caller.
    Candidate provenance must bind generated headers to a native build receipt.
    """
    names = {i['name'] for i in contract['types']}
    if set(reference) != names or set(candidate) != names:
        raise ValueError('exact frozen header type set required')
    evidence = []
    for item in contract['types']:
        row = {'type':item['name']}
        for kind, inputs in [('reference',reference),('candidate',candidate)]:
            value = inputs[item['name']]; data = value['data']
            if not isinstance(data, bytes) or value['sha256'] != sha(data):
                raise ValueError('header byte identity mismatch')
            if kind == 'reference' and value['sha256'] != item['reference']['sha256']:
                raise ValueError('old public header differs from frozen contract')
            provenance = value.get('provenance',{})
            required = 'revision' if kind == 'reference' else 'native_build_receipt_sha256'
            if not re.fullmatch('[a-f0-9]{40}' if kind == 'reference' else '[a-f0-9]{64}', provenance.get(required,'')):
                raise ValueError('source/build provenance required for '+kind+' header')
            if kind == 'reference' and provenance['revision'] != item['reference']['revision']:
                raise ValueError('public reference revision differs')
            declarations(data,item)
            row[kind] = dict(sha256=sha(data),provenance=provenance)
        evidence.append(row)
    return dict(status='FROZEN_HEADER_FIELDS_PASS',contract_sha256=sha(canonical(contract)),headers=evidence)

def probe_source(contract):
    """Compile this same source twice, substituting only old/new include roots."""
    lines = ['#include <cstddef>', '#include <cstdint>', '#include <type_traits>']
    lines += ['#include <'+i['include']+'>' for i in contract['types']]
    values = [str(MAGIC)+'ULL','2',str(len(contract['types']))]
    for index,item in enumerate(contract['types']):
        name=item['name'];fields=item.get('fields',[])
        lines.append('static_assert(!std::is_polymorphic<'+name+'>::value, "unexpected virtual state");')
        for field in fields:
            lines.append('static_assert(std::is_same<decltype('+name+'::'+field['name']+'), '+field['type']+'>::value, "field type differs");')
        if item['kind']=='enum':
            lines.append('static_assert(std::is_same<std::underlying_type<'+name+'>::type, '+item['underlying']+'>::value, "enum backing differs");')
        values += [str(index),'sizeof('+name+')','alignof('+name+')',str(len(fields)),str(len(item.get('enum_values',[])))]
        for field in fields:
            values += ['__builtin_offsetof('+name+','+field['name']+')','sizeof(decltype('+name+'::'+field['name']+'))']
        for constant in item.get('enum_values',[]):
            values += ['static_cast<uint64_t>(static_cast<'+item['underlying']+'>('+name+'::'+constant['name']+'))']
    lines += ['extern "C" {', '__attribute__((used, section(".a9_layout"))) extern const uint64_t a9_layout[] = {', ',\n'.join(values), '};', '}','']
    return '\n'.join(lines).encode()

def object_table(data,contract):
    if len(data)<64 or data[:6]!=b'\x7fELF\x02\x01' or struct.unpack_from('<HH',data,16)!=(1,183):
        raise ValueError('AArch64 little-endian ELF64 relocatable probe required')
    offset=struct.unpack_from('<Q',data,40)[0]
    size,count,strings=struct.unpack_from('<HHH',data,58)
    if size!=64 or not 0<count<4096 or strings>=count or offset+size*count>len(data):
        raise ValueError('invalid object section table')
    sections=[struct.unpack_from('<IIQQQQIIQQ',data,offset+i*size) for i in range(count)]
    st=sections[strings]
    if st[4]+st[5]>len(data):raise ValueError('section string table outside object')
    names=data[st[4]:st[4]+st[5]]
    matches=[]
    for s in sections:
        end=names.find(b'\0',s[0])
        if end<0:raise ValueError('invalid section name')
        if names[s[0]:end]==b'.a9_layout':matches.append(s)
    if len(matches)!=1:raise ValueError('one layout table section required')
    section=matches[0];start,length=section[4:6]
    if section[1]!=1 or not length or length%8 or start+length>len(data):
        raise ValueError('invalid layout probe bytes')
    # No relocation can substitute symbolic/unknown values into the constants.
    target_index=sections.index(section)
    if any(s[1] in (4,9) and s[7]==target_index and s[5] for s in sections):
        raise ValueError('relocated layout table refuses')
    values=struct.unpack('<'+'Q'*(length//8),data[start:start+length])
    if values[:3]!=(MAGIC,2,len(contract['types'])):
        raise ValueError('wrong layout contract table header')
    cursor=3
    for index,item in enumerate(contract['types']):
        fields=item.get('fields',[])
        if cursor+5+2*len(fields)+len(item.get('enum_values',[]))>len(values):raise ValueError('truncated layout table')
        idx,total,alignment,nfields,nconstants=values[cursor:cursor+5];cursor+=5
        if idx!=index or nfields!=len(fields) or nconstants!=len(item.get('enum_values',[])) or not total or not alignment or alignment&(alignment-1):
            raise ValueError('invalid layout type record')
        if item['kind']=='enum' and total!={'int32_t':4,'int64_t':8}[item['underlying']]:
            raise ValueError('enum ABI size differs')
        for _ in fields:
            position,width=values[cursor:cursor+2];cursor+=2
            if not width or position+width>total:raise ValueError('invalid field layout bounds')
        cursor+=nconstants
    if cursor!=len(values):raise ValueError('extra layout table values')
    return values

def header_set_sha256(header_proof, side):
    if side not in ('reference','candidate'):
        raise ValueError('unknown header proof side')
    return sha(canonical([dict(type=r['type'], **r[side]) for r in header_proof['headers']]))

def compare(contract,header_proof,old_object,new_object,old_receipt,new_receipt):
    expected=sha(canonical(contract))
    if header_proof.get('status')!='FROZEN_HEADER_FIELDS_PASS' or header_proof.get('contract_sha256')!=expected:
        raise ValueError('checked frozen header proof required')
    records = header_proof.get('headers', [])
    if {r.get('type') for r in records} != {i['name'] for i in contract['types']} or len(records) != len(contract['types']):
        raise ValueError('complete checked header records required')
    for side, receipt in [('reference',old_receipt),('candidate',new_receipt)]:
        if receipt.get('checkedheader_set_sha256') != header_set_sha256(header_proof,side):
            raise ValueError('probe compile receipt does not bind checked headers')
    source_sha=sha(probe_source(contract))
    for field in ['toolchain_sha256','sysroot_sha256','abi_flags_sha256']:
        if not re.fullmatch('[a-f0-9]{64}',old_receipt.get(field,'')) or old_receipt[field]!=new_receipt.get(field):
            raise ValueError('probe compilation context differs: '+field)
    for data,receipt in [(old_object,old_receipt),(new_object,new_receipt)]:
        if receipt.get('status')!='PASS' or receipt.get('probe_source_sha256')!=source_sha or receipt.get('object_sha256')!=sha(data):
            raise ValueError('actual compile-only probe receipt required')
    old=object_table(old_object,contract);new=object_table(new_object,contract)
    documented=contract.get('expected_enum_deltas',[])
    if documented and documented!=[ALLOWED_VENDOR_MASK_CORRECTION]:
        raise ValueError('unapproved enum source delta')
    positions={};cursor=3
    for item in contract['types']:
        cursor+=5+2*len(item.get('fields',[]))
        for constant in item.get('enum_values',[]):
            positions[(item['name'],constant['name'])]=cursor;cursor+=1
    allowed=set()
    for delta in documented:
        key=(delta['type'],delta['constant'])
        if key not in positions:raise ValueError('documented enum correction not in V1 contract')
        index=positions[key]
        if old[index]!=delta['old_bits'] or new[index]!=delta['new_bits']:
            raise ValueError('compiled enum correction differs from exact upstream old/new values')
        allowed.add(index)
    if any(a!=b and i not in allowed for i,(a,b) in enumerate(zip(old,new))) or len(old)!=len(new):
        raise ValueError('compiled C++ layout differs')
    return dict(status='SOURCE_COMPILED_LAYOUT_AND_ENUM_DATA_PASS',contract_sha256=expected,
                header_proof_sha256=sha(canonical(header_proof)),probe_source_sha256=source_sha,
                old_object_sha256=sha(old_object),new_object_sha256=sha(new_object),
                compile_context={f:old_receipt[f] for f in ['toolchain_sha256','sysroot_sha256','abi_flags_sha256']},
                reference_layout_table_sha256=sha(struct.pack('<'+'Q'*len(old),*old)),
                candidate_layout_table_sha256=sha(struct.pack('<'+'Q'*len(new),*new)),
                qualification='Source layout and enum-data contract passed with only the explicitly recorded upstream correction; no historical binary identity or hardware qualification.',
                enum_data_count=sum(len(i.get('enum_values',[])) for i in contract['types']),
                observed_enum_deltas=documented,
                native_symbols_verified=False,runtime_qualified=False)

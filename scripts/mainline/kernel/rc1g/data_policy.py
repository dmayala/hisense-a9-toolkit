# SPDX-License-Identifier: GPL-2.0-only
"""Native data checks for the source gaps exposed by the R7/r6 data audit."""
from pathlib import Path
import json
import struct
from common import sha
HERE=Path(__file__).resolve().parent


def layout(path):
    data=Path(path).read_bytes()
    if data[:6]!=b'\x7fELF\x02\x01' or struct.unpack_from('<H',data,18)[0]!=183:
        raise ValueError('ARM64 little-endian ELF required for native data proof')
    off=struct.unpack_from('<Q',data,40)[0];size,count,names=struct.unpack_from('<HHH',data,58)
    if size!=64 or not count or off+size*count>len(data):raise ValueError('invalid native data section table')
    rows=[struct.unpack_from('<IIQQQQIIQQ',data,off+i*size) for i in range(count)]
    return data,rows


def symbols(data,rows):
    for row in rows:
        if row[1]!=2:continue
        strings=rows[row[6]];names=data[strings[4]:strings[4]+strings[5]];origin=''
        if row[9]!=24:raise ValueError('unexpected ELF64 symbol size')
        for at in range(row[4],row[4]+row[5],24):
            name,info,other,section,value,size=struct.unpack_from('<IBBHQQ',data,at)
            label=names[name:names.find(b'\0',name)].decode()
            if info&15==4:origin=label
            yield label,info&15,section,value,size,origin


def camss_resources(path):
    data,rows=layout(path)
    if struct.unpack_from('<H',data,16)[0]!=1:raise ValueError('native relocatable CAMSS module required')
    policy=json.loads((HERE/'r7-data-policy.json').read_text())['camss']
    selected={}
    for name,kind,section,value,size,origin in symbols(data,rows):
        if name not in policy:continue
        if name in selected or kind!=1 or size!=policy[name]['size']:raise ValueError('CAMSS resource layout changed: '+name)
        selected[name]=(section,value)
    if set(selected)!=set(policy):raise ValueError('native CAMSS resource symbols missing')
    observed={}
    for name,(section,value) in selected.items():
        observed[name]={}
        for offset in policy[name]['offsets']:
            relocations=[]
            for row in rows:
                if row[1]!=4 or row[7]!=section:continue
                for at in range(row[4],row[4]+row[5],row[9]):
                    address,info,addend=struct.unpack_from('<QQq',data,at)
                    if address!=value+offset:continue
                    if info&0xffffffff!=257:raise ValueError('CAMSS resource must use ABS64 relocation')
                    table=rows[row[6]];target=table[4]+(info>>32)*table[9]
                    ni,kind,other,sec,base,size=struct.unpack_from('<IBBHQQ',data,target)
                    if not 0<sec<len(rows) or rows[sec][1]!=1:raise ValueError('CAMSS resource target has no source bytes')
                    target_row=rows[sec];relative=base+addend-target_row[3]
                    if not 0<=relative<target_row[5]:raise ValueError('CAMSS resource target escapes native section')
                    start=target_row[4]+relative;end=data.find(b'\0',start,min(start+128,target_row[4]+target_row[5]))
                    if end<0:raise ValueError('unterminated CAMSS resource name')
                    relocations.append(data[start:end].decode())
            if relocations!=['csid1']:raise ValueError('CAMSS CSID1 resource changed: '+name+'+'+str(offset)+' '+repr(relocations))
            observed[name][str(offset)]=relocations[0]
    return {'status':'PASS','module_sha256':sha(path),'resource_names':observed}


def touchscreen_image(vmlinux,image):
    data,rows=layout(vmlinux)
    policy=json.loads((HERE/'r7-data-policy.json').read_text())['touchscreen'];clear=[];text=[]
    for name,kind,section,value,size,origin in symbols(data,rows):
        if name=='_text':text.append(value)
        if origin=='atmel_mxt_ts.c' and name.startswith('clear.') and kind==1 and size==8:
            if not 0<section<len(rows) or rows[section][1]!=1:raise ValueError('touch clear table is not native initialized data')
            row=rows[section];offset=row[4]+value-row[3]
            clear.append((value,data[offset:offset+size]))
    expected=bytes.fromhex(policy['clear_hex'])
    if len(clear)!=1 or clear[0][1]!=expected or len(text)!=1:raise ValueError('native Atmel HSYNC clear table absent or changed')
    raw=Path(image).read_bytes();offset=clear[0][0]-text[0]
    if offset<0 or raw[offset:offset+8]!=expected:raise ValueError('Atmel HSYNC table differs between vmlinux and Image')
    if any(marker.encode() not in raw for marker in policy['markers']):raise ValueError('Atmel HSYNC/read-error recovery missing from Image')
    return {'status':'PASS','Image_sha256':sha(image),'clear_hex':expected.hex(),'Image_offset':offset,
        'scope':'native clear table and recovery markers; source hashes bind the two call paths; not hardware qualification'}

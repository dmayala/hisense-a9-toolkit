# SPDX-License-Identifier: Apache-2.0
"""Parse complete lpdump text; JSON lpdump omits other-slot partitions."""
import json
import re


def parse(text):
    def section(start,end=None):
        if text.count(start)!=1:raise ValueError('unsupported/missing LP section')
        value=text.split(start,1)[1]
        return value.split(end,1)[0] if end else value
    if 'Metadata slot count: 2' not in text:raise ValueError('expected two metadata slots')
    header=section('Header flags:','\n').strip()
    if header not in ('none','virtual_ab_device'):raise ValueError('unsupported LP header flags')
    parts={}
    for block in section('Partition table:','Super partition layout:').split('------------------------'):
        if not block.strip():continue
        m=re.search(r'^  Name: (\S+)\n  Group: (\S+)\n  Attributes: ([^\n]+)\n  Extents:(?:\n(.*))?$',block.strip('\n'),re.S)
        if not m:raise ValueError('unsupported LP partition record')
        name,group,attrs,body=m.groups()
        if name in parts or not re.fullmatch(r'(?:system|vendor|product|system_ext)_[ab]',name) or attrs not in ('readonly','none'):
            raise ValueError('unknown/COW/duplicate LP partition')
        extents=[];logical=0
        for line in (body or '').splitlines():
            if not line.strip():continue
            e=re.fullmatch(r'\s+(\d+) \.\. (\d+) linear super (\d+)',line)
            if not e or int(e[1])!=logical or int(e[2])<logical:raise ValueError('unsupported LP extent')
            sectors=int(e[2])-int(e[1])+1;extents.append([int(e[3])*512,sectors*512]);logical+=sectors
        parts[name]={'group':group,'attributes':attrs,'extents':extents,'bytes':logical*512}
    block=section('Block device table:','Group table:')
    entries=re.findall(r'  Partition name: (\S+)\n  First sector: (\d+)\n  Size: (\d+) bytes\n  Flags: (\S+)',block)
    if len(entries)!=1 or entries[0][0]!='super' or entries[0][3]!='none':raise ValueError('unsupported super geometry')
    _,first,size,_=entries[0];first=int(first)*512;size=int(size)
    groups={name:int(maximum) for name,maximum,flags in re.findall(r'  Name: (\S+)\n  Maximum size: (\d+) bytes\n  Flags: (\S+)',section('Group table:')) if flags=='none'}
    if not groups or any(p['group'] not in groups for p in parts.values()):raise ValueError('unsupported LP groups')
    occupied=sorted((start,start+length) for p in parts.values() for start,length in p['extents'])
    cursor=first
    for begin,end in occupied:
        if begin<cursor or end>size:raise ValueError('overlap/out-of-bounds LP extent')
        cursor=end
    if not parts or first>=size:raise ValueError('empty/invalid LP metadata')
    return {'partitions':parts,'groups':groups,'first_byte':first,'super_bytes':size}


def budget(layout,block_json):
    blocks=block_json.get('block_devices',block_json.get('blockDevices',[]))
    if len(blocks)!=1:raise ValueError('missing block alignment')
    block=blocks[0]
    def field(snake,camel,default=None):return int(block.get(snake,block.get(camel,default)))
    alignment=field('alignment','alignment',1048576) or 1048576
    offset=field('alignment_offset','alignmentOffset',0)
    size=field('size','size')
    if size!=layout['super_bytes'] or alignment%512 or alignment>16*1024*1024 or offset!=0:
        raise ValueError('unsupported alignment/geometry')
    parts=layout['partitions'];reclaimed={'system_a','vendor_a','product_a','system_ext_a'}
    if not {'system_a','vendor_a','system_b','vendor_b'}<=set(parts):raise ValueError('required A/B partitions absent')
    group=parts['system_a']['group']
    if parts['vendor_a']['group']!=group:raise ValueError('SYSTEM/vendor must share the target group')
    occupied=sorted((start,start+length) for name,p in parts.items() if name not in reclaimed for start,length in p['extents'])
    gaps=[];cursor=layout['first_byte']
    for begin,end in [*occupied,(size,size)]:
        aligned=((cursor+offset+alignment-1)//alignment)*alignment-offset
        usable=max(0,(begin-aligned)//512*512)
        if usable:gaps.append(usable)
        cursor=end
    # Two partitions can split a gap: reserve one more alignment boundary.
    physical=max(0,sum(gaps)-(alignment-512))
    maximum=layout['groups'][group]
    group_used=sum(p['bytes'] for name,p in parts.items() if p['group']==group and name not in reclaimed)
    group_available=maximum-group_used if maximum else physical
    available=min(physical,group_available,4*1024**3)//4096*4096
    if available<=0:raise ValueError('no allocatable slot-A budget')
    return {'AVAILABLE_SUPER_BYTES':available,'target_slot':'a',
        'physical_conservative_bytes':physical,'target_group_available_bytes':group_available,
        'preserved_partitions':sorted(set(parts)-reclaimed),'alignment':alignment,
        'method':'metadata excluded; preserved extents + group limits + alignment reserved; exact liblp plan still mandatory'}

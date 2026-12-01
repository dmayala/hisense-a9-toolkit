# SPDX-License-Identifier: GPL-2.0-only
"""C/assembly path normalization and explicit native GNU build-id checks."""
from pathlib import Path
import struct

PATH_MAP_RULES={'attempt':'.','source':'/usr/src/linux','object':'/usr/src/linux-build'}


def compiler_path_flags(attempt,source,obj):
    # GCC uses the last matching map. Put the enclosing attempt first, then
    # its more specific source/O= roots. Assembly must receive these too:
    # assembler DWARF comp_dir otherwise retains run-1/run-2 paths.
    roots=((attempt,PATH_MAP_RULES['attempt']),(source,PATH_MAP_RULES['source']),
        (obj,PATH_MAP_RULES['object']))
    return ' '.join(option+'='+str(root)+'='+target for root,target in roots
        for option in ('-ffile-prefix-map','-fdebug-prefix-map'))


def elf_build_id(path):
    data=Path(path).read_bytes()
    if data[:6]!=b'\x7fELF\x02\x01':raise ValueError('ELF64 little-endian vmlinux required for build-id')
    offset=struct.unpack_from('<Q',data,40)[0];size,count=struct.unpack_from('<HH',data,58)
    if size!=64 or not count or offset+size*count>len(data):raise ValueError('invalid native section table')
    found=set()
    for i in range(count):
        section=struct.unpack_from('<IIQQQQIIQQ',data,offset+i*size)
        if section[1]!=7:continue  # SHT_NOTE, including the linked .notes section
        pos=section[4];end=pos+section[5]
        if end>len(data):raise ValueError('truncated native ELF note section')
        while pos<end:
            if end-pos<12:raise ValueError('truncated native ELF note header')
            namesz,descsz,kind=struct.unpack_from('<III',data,pos);pos+=12
            name=data[pos:pos+namesz];pos+=(namesz+3)&~3
            description=data[pos:pos+descsz];pos+=(descsz+3)&~3
            if pos>end:raise ValueError('truncated native ELF note body')
            if name==b'GNU\0' and kind==3:
                if descsz!=20:raise ValueError('pinned GNU SHA1 build-id note required')
                found.add(description.hex())
    if len(found)!=1:raise ValueError('one unambiguous native GNU build-id required')
    return next(iter(found))


def image_build_id(vmlinux,image):
    expected=elf_build_id(vmlinux);raw=Path(image).read_bytes()
    prefix=struct.pack('<III',4,20,3)+b'GNU\0';notes=[];pos=0
    while (pos:=raw.find(prefix,pos))!=-1:
        start=pos+len(prefix);value=raw[start:start+20]
        if len(value)!=20:raise ValueError('truncated Image GNU build-id copy')
        notes.append({'descriptor_offset':start,'gnu_build_id':value.hex()});pos=start+20
    # Image also contains embedded ELF notes (for example the vDSO), whose IDs
    # need not equal vmlinux's ID. Require the kernel note, then compare ALL
    # observed notes between runs; never discard an embedded note difference.
    if not any(note['gnu_build_id']==expected for note in notes):
        raise ValueError('built Image contains no matching native vmlinux GNU build-id')
    return {'gnu_build_id':expected,'Image_notes':notes,'status':'PASS'}

"""Pinned ELF changes for boot HAL secure startup and optional client lookup.

No target execution, system-image mutation, factory calls or GPT I/O. The
client copy retains its machine code and changes only two imported APIs.
"""
import hashlib
import shutil
from pathlib import Path
import struct
import subprocess as sp

PATCHELF=Path(shutil.which('patchelf') or 'patchelf')  # callers may override (golden_owner sets it from its tool list)
CLIENT_SHA='03a5b14c2b5b0c0f0f6f85e5e058f90adce208cddd649b18bde83d1bc544ace8'
GET='_ZN7android8hardware4boot4V1_012IBootControl10getServiceERKNSt3__112basic_stringIcNS4_11char_traitsIcEENS4_9allocatorIcEEEEb'
TRY=GET.replace('10getService','13tryGetService')


def sha(data):return hashlib.sha256(data).hexdigest()


class Elf:
    def __init__(self,data):
        self.data=bytearray(data)
        if self.data[:6]!=b'\x7fELF\x02\x01':raise ValueError('little-endian ELF64 required')
        phoff=struct.unpack_from('<Q',data,32)[0];phsize,phnum=struct.unpack_from('<HH',data,54)
        self.ph=[struct.unpack_from('<IIQQQQQQ',data,phoff+i*phsize) for i in range(phnum)]
        shoff=struct.unpack_from('<Q',data,40)[0];shsize,shnum=struct.unpack_from('<HH',data,58)
        self.sh=[struct.unpack_from('<IIQQQQIIQQ',data,shoff+i*shsize) for i in range(shnum)]
        dynamic=[p for p in self.ph if p[0]==2];assert len(dynamic)==1
        self.dynoff=dynamic[0][2];self.entries=[]
        for pos in range(self.dynoff,self.dynoff+dynamic[0][5],16):
            tag,value=struct.unpack_from('<QQ',data,pos)
            if tag==0:break
            self.entries.append((pos,tag,value))
        self.tags={tag:value for _,tag,value in self.entries}
        self.strtab=self.offset(self.tags[5]);self.symtab=self.offset(self.tags[6])
        tables=[s for s in self.sh if s[1]==11];assert len(tables)==1 and tables[0][4]==self.symtab
        self.count=tables[0][5]//tables[0][9]

    def offset(self,address):
        for p in self.ph:
            if p[0]==1 and p[3]<=address<p[3]+p[5]:return p[2]+address-p[3]
        raise ValueError('unmapped ELF address')

    def string(self,index):
        start=self.strtab+index;return bytes(self.data[start:self.data.index(0,start)]).decode()

    def symbol(self,name):
        found=[]
        for i in range(self.count):
            pos=self.symtab+24*i;idx,info,other,section,value,size=struct.unpack_from('<IBBHQQ',self.data,pos)
            if self.string(idx)==name:found.append((pos,idx,section))
        assert len(found)==1 and found[0][2]==0,(name,found)
        return found[0]

    def needed(self):return [self.string(v) for _,tag,v in self.entries if tag==1]


def optional_client(data,work):
    if sha(data)!=CLIENT_SHA:raise ValueError('requires the exact paired SYSTEM boot-control client')
    original=Elf(data);assert 29 not in original.tags and 15 not in original.tags
    path=Path(work)/'boot-client-edit.so';path.write_bytes(data)
    # Let patchelf relocate the complete dynamic string table safely. Consume
    # its temporary RUNPATH string as the longer undefined-symbol name, then
    # remove that RUNPATH dynamic entry. No code address or relocation changes.
    sp.run([PATCHELF,'--set-rpath',TRY,path],check=True)
    elf=Elf(path.read_bytes());pos,_,_=elf.symbol(GET);index=elf.tags[29]
    assert elf.string(index)==TRY;struct.pack_into('<I',elf.data,pos,index)
    old='AServiceManager_waitForService';new='AServiceManager_checkService'
    symbol_pos,index,_=elf.symbol(old);start=elf.strtab+index
    # checkService is exported at LIBBINDER_NDK, while waitForService was
    # imported at LIBBINDER_NDK31. Reuse this object's existing base-version
    # requirement (AIBinder_decStrong); keep the version-need table intact.
    base_pos,_,_=elf.symbol('AIBinder_decStrong')
    versions=elf.offset(elf.tags[0x6ffffff0]);symbol_version=versions+2*((symbol_pos-elf.symtab)//24);base_version=versions+2*((base_pos-elf.symtab)//24)
    old_version=struct.unpack_from('<H',elf.data,symbol_version)[0];new_version=struct.unpack_from('<H',elf.data,base_version)[0]
    struct.pack_into('<H',elf.data,symbol_version,new_version)
    elf.data[start:start+len(old)+1]=new.encode()+b'\0'*(len(old)+1-len(new))
    entries=[(t,v) for _,t,v in elf.entries if t!=29]
    for i,(tag,value) in enumerate(entries+[(0,0)]):struct.pack_into('<QQ',elf.data,elf.dynoff+16*i,tag,value)
    result=bytes(elf.data);after=Elf(result)
    assert after.needed()==original.needed() and 29 not in after.tags
    after.symbol(TRY);after.symbol(new)
    # All executable PT_LOAD bytes are preserved, including WaitForService's
    # normal unavailable/available handling. Only dynamic import names change.
    for oldseg in original.ph:
        if oldseg[0]==1 and oldseg[1]&1:
            newseg=next(p for p in after.ph if p[0]==1 and p[3]==oldseg[3] and p[1]&1)
            assert data[oldseg[2]:oldseg[2]+oldseg[5]]==result[newseg[2]:newseg[2]+oldseg[5]]
    path.unlink()
    return result,dict(input_sha256=sha(data),output_sha256=sha(result),machine_code_unchanged=True,
        imports={GET:TRY,old:new},import_version={new:dict(before_index=old_version,after_index=new_version,required='LIBBINDER_NDK')},needed_unchanged=True)


def runpath(data,path,work,add_needed=()):
    temp=Path(work)/'runpath-edit.elf';temp.write_bytes(data)
    cmd=[PATCHELF,'--set-rpath',path]
    for name in add_needed:cmd+=['--add-needed',name]
    sp.run([*cmd,temp],check=True)
    result=temp.read_bytes();temp.unlink();return result

CLIENT='lib64/a9-boot-client/libboot_control_client.so'
BIND_RC='etc/init/init.a9-boot-client.rc'
POLICY=b'(allow init system_lib_file (file (mounton)))\n'


def payload(read_vendor,read_system,work):
    """Pinned dev9 -> secure startup and nonblocking optional boot client."""
    import json
    here=Path(__file__).resolve().parent
    pins={}
    for name,digest in json.loads((here/'assets.json').read_text()).items():
        if name.startswith('lib64/') and '/hw/' not in name:name='lib64/a9-boot/'+Path(name).name
        if name.startswith(('bin/','lib64/')):pins[name]=digest
    interfaces=json.loads((here/'interfaces.json').read_text())
    for group in ('members','private_members'):
        for name,digest in interfaces[group].items():pins['lib64/a9-boot/'+Path(name).name]=digest
    result={};changes={}
    for name,digest in pins.items():
        data=read_vendor(name)
        if sha(data)!=digest:raise ValueError('unexpected boot ELF input '+name)
        path='$ORIGIN/../../lib64/a9-boot' if name.startswith('bin/') else '$ORIGIN/../a9-boot' if '/hw/' in name else '$ORIGIN'
        extra=('libcutils.so','libbase.so') if name.startswith('bin/') else ()
        fixed=runpath(data,path,work,extra);result[name]=fixed
        changes[name]=dict(before=digest,after=sha(fixed),runpath=path,add_needed=list(extra))
    # The exact startup gate also catches the already shipped early-adbd
    # override: init->adbd is secure and drops its private environment path.
    # Keep USB behavior and libraries; repair only its executable search path.
    name='bin/a9ml-adbd';data=read_vendor(name)
    if sha(data)!='a1d34007c364a9cb8a5255c8e19aea084557988b6f135440540173aed3b7e60b':raise ValueError('unexpected early adbd input')
    result[name]=runpath(data,'$ORIGIN/../lib64/a9ml-adbd',work)
    changes[name]=dict(before=sha(data),after=sha(result[name]),runpath='$ORIGIN/../lib64/a9ml-adbd',reason='existing early override also executes AT_SECURE=1')
    for name,digest in json.loads((here/'early-adbd.json').read_text()).items():
        data=read_vendor(name)
        if sha(data)!=digest:raise ValueError('unexpected early-adbd private input '+name)
        result[name]=runpath(data,'$ORIGIN',work)
        changes[name]=dict(before=digest,after=sha(result[name]),runpath='$ORIGIN')
    rc='etc/init/android.hardware.boot@1.1-service.rc';data=read_vendor(rc)
    line=b'    setenv LD_LIBRARY_PATH /vendor/lib64/a9-boot:/vendor/lib64\n'
    if data.count(line)!=1:raise ValueError('expected dev9 boot service RC')
    result[rc]=data.replace(line,b'')
    result[CLIENT],client_receipt=optional_client(read_system('system/lib64/libboot_control_client.so'),work)
    result[BIND_RC]=(b'# Optional boot-control lookup: preserve SYSTEM image bytes on disk.\n'
        b'on early-init\n'
        b'    mount none /vendor/'+CLIENT.encode()+b' /system/lib64/libboot_control_client.so bind ro\n')
    fc='etc/selinux/vendor_file_contexts'
    result[fc]=read_vendor(fc).rstrip(b'\n')+b'\n/vendor/lib64/a9-boot-client/libboot_control_client\\.so u:object_r:system_lib_file:s0\n'
    return result,dict(elf_changes=changes,optional_client=client_receipt,bind_source=CLIENT,bind_target='system/lib64/libboot_control_client.so',source_label='u:object_r:system_lib_file:s0')

# SPDX-License-Identifier: Apache-2.0
"""Reject unaccounted ZIP/TAR bytes before recursive public-content inspection."""
import struct
import zipfile


def zip_layout(path, archive):
    size=path.stat().st_size
    regions=[]
    with path.open('rb') as f:
        f.seek(max(0,size-65557)); tail=f.read()
        offset=tail.rfind(b'PK\x05\x06')
        if offset<0 or offset+22>len(tail): raise ValueError('ZIP directory missing')
        end=max(0,size-65557)+offset
        fields=struct.unpack_from('<4s4H2IH',tail,offset)
        if end+22+fields[-1]!=size: raise ValueError('unaccounted ZIP trailing bytes')
        if fields[-1]:regions.append((end+22,fields[-1]))
        if fields[1] or fields[2]: raise ValueError('multi-disk ZIP unsupported')
        cd_size,cd_offset=fields[5:7]
        if cd_size==0xffffffff or cd_offset==0xffffffff or fields[4]==0xffff:
            # ZIP64 end record + locator must account for the entire region.
            if end<20: raise ValueError('invalid ZIP64 locator')
            f.seek(end-20); locator=f.read(20)
            if locator[:4]!=b'PK\x06\x07': raise ValueError('ZIP64 locator missing')
            _,disk,record,disks=struct.unpack('<4sIQI',locator)
            if disk or disks!=1: raise ValueError('multi-disk ZIP64')
            f.seek(record); data=f.read(56)
            if data[:4]!=b'PK\x06\x06' or len(data)!=56: raise ValueError('ZIP64 record missing')
            length=struct.unpack_from('<Q',data,4)[0]
            if record+12+length!=end-20: raise ValueError('unaccounted ZIP64 tail')
            cd_size,cd_offset=struct.unpack_from('<QQ',data,40)
            directory_end=record
        else: directory_end=end
        if cd_offset+cd_size!=directory_end or archive.start_dir!=cd_offset:
            raise ValueError('unaccounted ZIP directory region')
        infos=sorted(archive.infolist(),key=lambda i:i.header_offset)
        if not any(not i.is_dir() for i in infos): raise ValueError('required decoded ZIP inventory empty')
        if len({i.filename for i in infos})!=len(infos): raise ValueError('duplicate ZIP member')
        pos=0
        for info in infos:
            if info.header_offset!=pos: raise ValueError('unaccounted ZIP leading/member bytes')
            f.seek(pos); header=f.read(30)
            if header[:4]!=b'PK\x03\x04' or len(header)!=30: raise ValueError('ZIP local header missing')
            flags,method=struct.unpack_from('<HH',header,6)
            if flags&1 or method!=info.compress_type: raise ValueError('encrypted/inconsistent public ZIP')
            names,extra=struct.unpack_from('<HH',header,26)
            local_name=f.read(names).decode('utf-8' if flags&0x800 else 'cp437')
            if local_name!=info.filename: raise ValueError('ZIP local/directory filename mismatch')
            if extra:regions.append((pos+30+names,extra))
            pos+=30+names+extra+info.compress_size
            if flags&8:
                f.seek(pos); signature=f.read(4)
                signed=signature==b'PK\x07\x08'
                if not signed: f.seek(pos)
                wide=info.file_size>0xffffffff or info.compress_size>0xffffffff or header[18:26]==b'\xff'*8
                fmt='<IQQ' if wide else '<III'; data=f.read(struct.calcsize(fmt))
                if struct.unpack(fmt,data)!=(info.CRC,info.compress_size,info.file_size):
                    raise ValueError('ZIP data descriptor mismatch')
                pos+=(4 if signed else 0)+len(data)
        if pos!=cd_offset:
            # APK signing block is the sole supported pre-directory extension.
            if cd_offset-pos<32: raise ValueError('unaccounted ZIP member tail')
            f.seek(cd_offset-24); footer=f.read(24)
            length=struct.unpack_from('<Q',footer)[0]
            if footer[8:]!=b'APK Sig Block 42' or length+8!=cd_offset-pos:
                raise ValueError('unaccounted ZIP signing region')
            f.seek(pos)
            if struct.unpack('<Q',f.read(8))[0]!=length: raise ValueError('APK signing block size mismatch')
            cursor=pos+8
            while cursor<cd_offset-24:
                f.seek(cursor); pair=struct.unpack('<Q',f.read(8))[0]
                if pair<4 or cursor+8+pair>cd_offset-24: raise ValueError('invalid APK signing pair')
                regions.append((cursor+12,pair-4))
                cursor+=8+pair
            if cursor!=cd_offset-24: raise ValueError('unaccounted APK signing bytes')
        # Validate and expose all central-directory metadata too, rather than
        # trusting only the member count reported by zipfile.
        cursor=cd_offset
        for info in archive.infolist():
            f.seek(cursor); header=f.read(46)
            if header[:4]!=b'PK\x01\x02' or len(header)!=46: raise ValueError('ZIP central record missing')
            name,extra,comment=struct.unpack_from('<HHH',header,28)
            if extra:regions.append((cursor+46+name,extra))
            if comment:regions.append((cursor+46+name+extra,comment))
            cursor+=46+name+extra+comment
        if cursor!=cd_offset+cd_size: raise ValueError('unaccounted ZIP central-directory bytes')
        return {'layout':'ZIP/APK','members':len(infos),'fully_accounted':True,'metadata_regions':regions}


def tar_layout(path, archive):
    # tarfile deliberately ignores arbitrary data after the end-of-archive.
    # Require the complete remainder (including padding) to be zero.
    end=0;count=0
    for info in archive:
        end=max(end,info.offset_data+((info.size+511)//512)*512)
        count+=bool(info.isfile() or info.issym() or info.islnk())
    if not count: raise ValueError('required decoded TAR inventory empty')
    with path.open('rb') as stream:
        stream.seek(end)
        rest=stream.read()
    if len(rest)<1024 or any(rest): raise ValueError('unaccounted TAR trailing bytes')

from pathlib import Path
import struct,gzip,json,hashlib,subprocess as sp,os,shutil

FIELDS=(8,16,24,1632,1648);NAMES=('kernel','ramdisk','second','recovery_dtbo','dtb')
def sha(d):return hashlib.sha256(d).hexdigest()
def write(p,o):p.write_text(json.dumps(o,indent=2)+'\n')
def parts(raw):
 out=[];pos=4096
 for field in FIELDS:
  n=struct.unpack_from('<I',raw,field)[0];out.append(raw[pos:pos+n]);pos+=(n+4095)//4096*4096
 assert pos<=len(raw) and not any(raw[pos:]),'non-zero data after last image section';return out  # magiskboot repack pads to the original size
def records(data):
 i=0;out=[]
 while True:
  assert data[i:i+6]==b'070701';f=[int(data[i+6+8*k:i+14+8*k],16) for k in range(13)];n=data[i+110:i+110+f[11]-1].decode();j=(i+110+f[11]+3)&~3;d=data[j:j+f[6]];i=(j+f[6]+3)&~3
  if n=='TRAILER!!!':return out,(n,f,d)
  out.append((n,f,d))
def cpio(items):
 out=bytearray()
 for n,f,d in items:
  f=f.copy();f[6]=len(d);f[11]=len(n)+1;out+=b'070701'+b''.join(f'{v:08x}'.encode() for v in f)+n.encode()+b'\0';out+=bytes(-len(out)%4);out+=d;out+=bytes(-len(out)%4)
 out+=bytes(-len(out)%512);return bytes(out)
def pack(raw,ps,tokens):
 h=bytearray(raw[:4096]);line=b' '.join(tokens);assert len(line)<=511;h[64:576]=line+bytes(512-len(line));assert not any(h[608:1632]);body=bytearray();ident=hashlib.sha1()
 for field,p in zip(FIELDS,ps):
  struct.pack_into('<I',h,field,len(p))
  if field==1632:struct.pack_into('<Q',h,1636,4096+len(body) if p else 0)
  ident.update(p);ident.update(struct.pack('<I',len(p)));body+=p+bytes(-len(p)%4096)
 h[576:608]=ident.digest()+bytes(12);return bytes(h+body)

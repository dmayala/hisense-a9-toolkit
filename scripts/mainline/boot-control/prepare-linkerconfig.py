#!/usr/bin/env python3
"""Replay the exact shipped linkerconfig generator from image/APEX metadata.

Image build properties stand in for the Android property area. A captured phone
configuration can additionally be compared; this does not acquire phone data.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess as sp
import xml.etree.ElementTree as ET

HERE=Path(__file__).resolve().parent
QEMU='/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'

def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m


def run(system,vendor,out):
 out.mkdir(parents=True,exist_ok=False)
 gate=load('cfg_gate',HERE.parent/'android/check-vendor-symbols.py');hal=gate.hal
 fs=hal.Files(out);fs.mount('/system',gate.Subimage(system,'/system'));fs.mount('/vendor',hal.Image(vendor))
 for n in ('system_ext','product'):fs.mount('/'+n,gate.Subimage(system,'/system/'+n))
 root=out/'root';root.mkdir();origins={};props={}
 def put(path,data):
  p=root/path.lstrip('/');p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
 try:
  apexes=[]
  for d in ('/system/apex','/system_ext/apex','/product/apex','/vendor/apex'):
   for p in fs.walk(d):
    if p.endswith(('.apex','.capex')):apexes.append((fs.apex(fs.read(p),p,platform=not p.startswith('/vendor/')),p))
  for path in ('/system/etc/prop.default','/system/build.prop','/system_ext/etc/build.prop','/product/etc/build.prop','/vendor/default.prop','/vendor/build.prop'):
   data=fs.read(path)
   if data:
    put(path,data)
    for line in data.decode().splitlines():
     if '=' in line and not line.startswith('#'):
      k,v=line.split('=',1);props[k.strip()]=v.strip()
  props['ro.arch']=props['ro.bionic.arch']
  for d in ('system_ext','product','vendor','system'):(root/d).mkdir(exist_ok=True)
  for path in ('/system/etc/llndk.libraries.txt','/system/etc/sanitizer.libraries.txt','/system_ext/etc/linker.config.pb','/system/etc/linker.config.pb','/vendor/etc/linker.config.pb','/product/etc/linker.config.pb','/system/etc/public.libraries.txt','/vendor/etc/public.libraries.txt'):
   data=fs.read(path)
   if data is not None:put(path,data)
  info=ET.Element('apex-info-list')
  for prefix,origin in apexes:
   lazy=fs.mounts[prefix]
   for name in ('apex_manifest.pb','etc/linker.config.pb','etc/public.libraries.txt'):
    data=fs.read(prefix+'/'+name)
    if data is not None:put(prefix+'/'+name,data)
   for d in ('bin','lib','lib64'):
    q=fs.locate(prefix+'/'+d)
    if q and q[3]=='dir':(root/(prefix+'/'+d).lstrip('/')).mkdir(parents=True,exist_ok=True)
   # The generator reads active module metadata; no HAL or APEX code runs.
   ET.SubElement(info,'apex-info',moduleName=prefix.rsplit('/',1)[1],modulePath=origin,preinstalledModulePath=origin,versionCode='1',versionName='',isFactory='true',isActive='true',provideSharedApexLibs='false')
   materialized=fs.mounts[prefix]
   if callable(lazy) and isinstance(materialized,hal.Image):
    materialized.path.unlink();fs.mounts[prefix]=lazy
  put('/apex/apex-info-list.xml',ET.tostring(info))
  audit=hal.Audit(fs,out,[]);seen=set()
  def visit(path):
   if path in seen:return
   seen.add(path);row=audit.elf(path);assert row,path;put(path,fs.read(path))
   for name in row['needed']:
    dep=audit.platform(name,'lib64');assert dep,(path,name);visit(dep)
  visit('/apex/com.android.runtime/bin/linkerconfig')
  put('/system/bin/linker64',fs.read('/apex/com.android.runtime/bin/linker64'));(root/'system/bin/linker64').chmod(0o755)
  (root/'apex/com.android.runtime/bin/linkerconfig').chmod(0o755)
  properties=out/'properties.txt';properties.write_text(''.join(k+'='+v+'\n' for k,v in sorted(props.items())))
  source=out/'properties.c';source.write_text('''#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <fcntl.h>
#include <unistd.h>
#include <dlfcn.h>
#include <limits.h>
struct item{char key[256],value[4096];};static struct item entries[4096];static int count=-1;
static void init(void){if(count>=0)return;count=0;FILE *f=fopen(getenv("TEST_PROPERTIES"),"r");if(!f)return;char line[8192];while(count<4096 && fgets(line,sizeof(line),f)){char *p=strchr(line,'=');if(!p)continue;*p++=0;p[strcspn(p,"\\r\\n")]=0;snprintf(entries[count].key,256,"%s",line);snprintf(entries[count++].value,4096,"%s",p);}fclose(f);}
const void* __system_property_find(const char *key){init();for(int i=0;i<count;i++)if(!strcmp(entries[i].key,key))return entries+i;return NULL;}
void __system_property_read_callback(const void *p,void(*cb)(void*,const char*,const char*,uint32_t),void *cookie){const struct item *v=p;cb(cookie,v->key,v->value,0);}
uint32_t __system_property_serial(const void *p){(void)p;return 0;}
int __system_property_read(const void *p,char *name,char *value){const struct item *v=p;if(name)snprintf(name,32,"%s",v->key);if(value)snprintf(value,92,"%s",v->value);return strlen(v->value);}
/* QEMU user-mode faccessat fails to prefix absolute paths. The generator
 * uses F_OK only. Its realpath also returns host-prefixed /proc fd paths. */
int access(const char *p,int mode){(void)mode;int f=open(p,O_RDONLY|O_CLOEXEC|O_PATH);if(f<0)return -1;close(f);return 0;}
char *realpath(const char *p,char *out){char *(*next)(const char*,char*)=dlsym(RTLD_NEXT,"realpath");char tmp[PATH_MAX];if(!next(p,tmp))return NULL;const char *prefix=getenv("TEST_ROOT");const char *v=tmp;if(prefix && !strncmp(tmp,prefix,strlen(prefix)))v=tmp+strlen(prefix);if(!out)return strdup(v);strcpy(out,v);return out;}
int __system_property_get(const char *key,char *out){const struct item *p=__system_property_find(key);if(!p){*out=0;return 0;}snprintf(out,92,"%s",p->value);return strlen(out);}
''')
  helper=root/'system/lib64/config-properties.so';cc=hal.READELF.with_name('aarch64-linux-android30-clang')
  sp.run([cc,'-O2','-shared','-fPIC',source,'-ldl','-o',helper],check=True)
  target=root/'linkerconfig';target.mkdir();(root/'dev/__properties__').mkdir(parents=True)
  cmd=[QEMU,'-cpu','cortex-a53','-E','TEST_ROOT='+str(root),'-L',str(root),'-E','LD_LIBRARY_PATH=/system/lib64:/apex/com.android.runtime/lib64/bionic','-E','LD_PRELOAD=/system/lib64/config-properties.so','-E','TEST_PROPERTIES='+str(properties),str(root/'apex/com.android.runtime/bin/linkerconfig'),'--target',str(target)]
  r=sp.run(cmd,capture_output=True,timeout=30);(out/'generator.log').write_bytes(r.stdout+r.stderr);(out/'command.json').write_text(json.dumps(cmd,indent=2)+'\n')
  print('generator rc',r.returncode,(r.stdout+r.stderr).decode()[-2500:]);assert r.returncode==0
  result=dict(host_only=True,status='PASS',exact_generator_sha256=gate.hashlib.sha256(fs.read('/apex/com.android.runtime/bin/linkerconfig')).hexdigest(),system_image=str(system),vendor_image=str(vendor),properties_source='image build/default properties interposed for absent Android property area',apex_info='active image APEX list; factory=true, shared-library-provider=false fixture',generated_files=sorted(str(p.relative_to(target)) for p in target.rglob('*') if p.is_file()))
  (out/'generation.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
 finally:
  for source in fs.mounts.values():
   if isinstance(source,hal.Image) and source.path.parent==out:source.path.unlink()


if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__)
 for name in ('system','vendor','out'):ap.add_argument('--'+name,type=Path,required=True)
 a=ap.parse_args();run(a.system,a.vendor,a.out)

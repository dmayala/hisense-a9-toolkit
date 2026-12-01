#!/usr/bin/env python3
"""Run the exact boot client with controlled absent-HAL APIs under host QEMU.

Real client code/null handling, exact SYSTEM dependencies; only service-manager
queries are interposed. No Binder device, factory or GPT call is made.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess as sp
import time

HERE=Path(__file__).resolve().parent
QEMU='/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'


def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m


def run(system,out):
 out.mkdir(parents=True,exist_ok=False)
 gate=load('symbol_gate',HERE.parent/'android/check-vendor-symbols.py');rt=load('boot_runtime',HERE/'runtime.py');hal=gate.hal
 fs=hal.Files(out);fs.mount('/system',gate.Subimage(system,'/system'))
 for n in ('system_ext','product'):fs.mount('/'+n,gate.Subimage(system,'/system/'+n))
 root=out/'root';root.mkdir();audit=hal.Audit(fs,out,[]);seen=set()
 try:
  for d in ('/system/apex','/system_ext/apex','/product/apex'):
   for p in fs.walk(d):
    if p.endswith(('.apex','.capex')):fs.apex(fs.read(p),p,platform=True)
  def visit(p):
   if p in seen:return
   seen.add(p);r=audit.elf(p);assert r,p
   data=fs.read(p);dest=root/p.lstrip('/');dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
   for name in r['needed']:
    target=audit.platform(name,'lib64');assert target,(p,name);visit(target)
  visit('/system/lib64/libboot_control_client.so')
  linker=fs.read('/apex/com.android.runtime/bin/linker64');dest=root/'system/bin/linker64';dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(linker);dest.chmod(0o755)
  original=fs.read('/system/lib64/libboot_control_client.so');fixed,receipt=rt.optional_client(original,out)
  old=root/'system/lib64/libboot_control_client-old.so';new=root/'system/lib64/libboot_control_client-optional.so';old.write_bytes(original);new.write_bytes(fixed)
  # Loader input stays the actual image. Interposition supplies absent-service
  # answers (and deliberately blocking old APIs) without a Binder service.
  stub=out/'queries.cpp';stub.write_text('''#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
struct Sp {void *p; Sp():p(nullptr){} ~Sp(){} };
extern "C" bool AServiceManager_isDeclared(const char*){return getenv("TEST_AIDL")!=nullptr;}
extern "C" void* AServiceManager_waitForService(const char*){fputs("OLD_AIDL_WAIT\\n",stderr);for(;;)pause();}
extern "C" void* AServiceManager_checkService(const char*){fputs("NEW_AIDL_CHECK\\n",stderr);return nullptr;}
extern "C" Sp old_hidl(const void*,bool) asm("'''+rt.GET+'''");
extern "C" Sp new_hidl(const void*,bool) asm("'''+rt.TRY+'''");
extern "C" Sp old_hidl(const void*,bool){fputs("OLD_HIDL_WAIT\\n",stderr);for(;;)pause();}
extern "C" Sp new_hidl(const void*,bool){fputs("NEW_HIDL_TRY\\n",stderr);return Sp();}
''')
  probe=out/'probe.cpp';probe.write_text('''#include <stdio.h>
#include <dlfcn.h>
struct Result {void *p; ~Result(){} };
int main(int argc,char **argv){if(argc!=2 && argc!=3)return 2;void *h=dlopen(argv[1],RTLD_NOW|RTLD_LOCAL);if(!h){fprintf(stderr,"%s\\n",dlerror());return 2;}if(argc==3){puts("BOOT_CLIENT_LOAD_ONLY_PASS");return 0;}auto f=(Result(*)())dlsym(h,"_ZN7android3hal17BootControlClient14WaitForServiceEv");if(!f)return 2;Result r=f();if(r.p)return 3;puts("BOOT_CLIENT_ABSENT_RETURNED_NULL");return 0;}
''')
  cc=hal.READELF.with_name('aarch64-linux-android30-clang++');tests=root/'system/bin';tests.mkdir(parents=True,exist_ok=True)
  sp.run([cc,'-O2','-nostdlib++','-fno-exceptions','-fno-rtti','-shared','-fPIC',stub,'-o',tests/'queries.so'],check=True)
  sp.run([cc,'-O2','-nostdlib++','-fno-exceptions','-fno-rtti',probe,'-ldl','-o',tests/'client-probe'],check=True)
  for d in ('dev','dev/__properties__','linkerconfig','proc'):(root/d).mkdir(parents=True,exist_ok=True)
  paths='/system/lib64:/system_ext/lib64:/product/lib64:'+':'.join(a+'/lib64' for a in fs.platform_apexes)+':/apex/com.android.runtime/lib64/bionic'
  results=[]
  for name in ('old','optional'):
   cmd=[QEMU,'-cpu','cortex-a53','-L',str(root),'-E','LD_LIBRARY_PATH='+paths,'-U','LD_PRELOAD',str(tests/'client-probe'),'/system/lib64/libboot_control_client-'+name+'.so','load-only']
   r=sp.run(cmd,capture_output=True,timeout=5);data=r.stdout+r.stderr;(out/('load-only-'+name+'.log')).write_bytes(data);assert r.returncode==0 and b'BOOT_CLIENT_LOAD_ONLY_PASS' in data,data
   results.append(dict(case='uninterposed-load-'+name,returncode=r.returncode,passed=True))
  for aidl in (False,True):
   for patched in (False,True):
    name=('aidl' if aidl else 'hidl')+('-new' if patched else '-old');cmd=[QEMU,'-cpu','cortex-a53','-L',str(root),'-E','LD_LIBRARY_PATH='+paths,'-E','LD_PRELOAD=/system/bin/queries.so']
    if aidl:cmd+=['-E','TEST_AIDL=1']
    else:cmd+=['-U','TEST_AIDL']
    cmd += [str(tests/'client-probe'),'/system/lib64/libboot_control_client-'+('optional' if patched else 'old')+'.so']
    start=time.monotonic()
    try:
     r=sp.run(cmd,capture_output=True,timeout=3);data=r.stdout+r.stderr;timedout=False;rc=r.returncode
    except sp.TimeoutExpired as error:data=(error.stdout or b'')+(error.stderr or b'');timedout=True;rc=None
    (out/(name+'.log')).write_bytes(data)
    if patched:assert not timedout and rc==0 and b'BOOT_CLIENT_ABSENT_RETURNED_NULL' in data,(name,rc,data)
    else:assert timedout and (b'OLD_AIDL_WAIT' if aidl else b'OLD_HIDL_WAIT') in data,(name,rc,data)
    results.append(dict(case=name,expected_timeout=not patched,timed_out=timedout,returncode=rc,seconds=time.monotonic()-start))
  result=dict(status='PASS',host_only=True,phone_access=False,queries_interposed=True,actual_client_code=True,factory_or_gpt_called=False,patch=receipt,cases=results)
  (out/'checks.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
 finally:
  for source in fs.mounts.values():
   if isinstance(source,hal.Image) and source.path.parent==out:source.path.unlink()


if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--system',type=Path,required=True);ap.add_argument('--out',type=Path,required=True);a=ap.parse_args();run(a.system,a.out)

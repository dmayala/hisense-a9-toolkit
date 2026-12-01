#!/usr/bin/env python3
"""Actual Android linker startup under AT_SECURE=1; no constructors or HAL calls."""
import argparse,importlib.util,json,re,shutil,subprocess as sp
from pathlib import Path
HERE=Path(__file__).resolve().parent
QEMU='/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'
CC='/nix/store/ik128k4xm49sbm27i1nzxlr06aflixma-aarch64-unknown-linux-musl-gcc-wrapper-14.3.0/bin/aarch64-unknown-linux-musl-gcc'

def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def run(system,vendor,old_vendor,config,out,executable="boot"):
 out.mkdir(parents=True,exist_ok=False);gate=load('secure_gate',HERE.parent/'android/check-vendor-symbols.py');ns=load('secure_ns',HERE.parent/'android/linker-namespace.py');hal=gate.hal
 fs=hal.Files(out);fs.mount('/system',gate.Subimage(system,'/system'));fs.mount('/vendor',hal.Image(vendor))
 for n in ('system_ext','product'):fs.mount('/'+n,gate.Subimage(system,'/system/'+n))
 try:
  for d in ('/system/apex','/system_ext/apex','/product/apex'):
   for p in fs.walk(d):
    if p.endswith(('.apex','.capex')):fs.apex(fs.read(p),p,platform=True)
  audit=hal.Audit(fs,out,[]);service='/vendor/bin/hw/android.hardware.boot@1.1-service' if executable=='boot' else '/vendor/bin/a9ml-adbd';cfg=ns.Config((config/'ld.config.txt').read_text());closure=ns.check(audit,cfg,service,[],True);assert not closure['failures'],closure['failures']
  root=out/'root';root.mkdir();pins={}
  def put(path,data):
   dest=root/path.lstrip('/');dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data);dest.chmod(0o755);pins[path]=gate.hashlib.sha256(data).hexdigest()
  paths={service}|{edge['resolved'] for edge in closure['edges']}
  for p in paths:put(p,fs.read(p))
  put('/system/bin/linker64',fs.read('/apex/com.android.runtime/bin/linker64'))
  for d in ('dev','dev/__properties__','proc','linkerconfig'):(root/d).mkdir(parents=True,exist_ok=True)
  # QEMU realpath reports prefixed host paths. Apply the same reversible root
  # mapping to every absolute configuration path; namespace semantics unchanged.
  for source in config.rglob('ld.config.txt'):
   dest=root/'linkerconfig'/source.relative_to(config);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(re.sub(r'(?<=[ =:])/(?!/)',str(root)+'/',source.read_text()))
  helper=root/'vendor/bin/secure-list';sp.run([CC,'-O2','-static',HERE/'secure-list.c','-o',helper],check=True)
  command=[QEMU,'-cpu','cortex-a53','-L',str(root),'-E','LD_LIBRARY_PATH=/vendor/lib64/a9-boot:/vendor/lib64',str(helper),service]
  results=[];original=(root/service.lstrip('/')).read_bytes();old=hal.Image(old_vendor).read(service.removeprefix('/vendor'));assert old.startswith(b'\x7fELF')
  for name,data in [('dev9-secure-negative',old),('dev10-secure-fixed',original)]:
   (root/service.lstrip('/')).write_bytes(data);r=sp.run(command,capture_output=True,timeout=15);log=r.stdout+r.stderr;(out/(name+'.log')).write_bytes(log)
   if name.endswith('negative'):assert r.returncode!=0 and (b'android.hardware.boot@1.0.so' if executable=='boot' else b'libadbd_fs.so') in log and b'not found' in log,log
   else:
    assert r.returncode==0,log
    if executable=='boot':
     for n in ('libbase.so','libcutils.so','android.hardware.boot@1.0.so','android.hardware.boot@1.1.so'):assert ('/vendor/lib64/a9-boot/'+n).encode() in log,log
     assert b'/vendor/lib64/libc++.so' in log,log
    else:
     for n in ('libadbd_fs.so','libpcre2.so','libpackagelistparser.so'):assert ('/vendor/lib64/a9ml-adbd/'+n).encode() in log,log
   results.append(dict(case=name,returncode=r.returncode,passed=True))
  result=dict(executable=service,status='PASS',host_only=True,at_secure=1,constructors_run=False,factory_or_gpt_called=False,config_source=str(config),path_translation='uniform logical / -> fixture root for QEMU realpath; original configuration preserved',pins=pins,cases=results,command=command)
  (out/'checks.json').write_text(json.dumps(result,indent=2)+'\n');print('PASS exact Android secure service relocation and dev9 negative',flush=True)
 finally:
  for source in fs.mounts.values():
   if isinstance(source,hal.Image) and source.path.parent==out:source.path.unlink()

if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__)
 for n in ('system','vendor','old-vendor','config','out'):ap.add_argument('--'+n,type=Path,required=True)
 ap.add_argument('--executable',choices=('boot','early-adbd'),default='boot')
 a=ap.parse_args();run(a.system,a.vendor,a.old_vendor,a.config,a.out,a.executable)

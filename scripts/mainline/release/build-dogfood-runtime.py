#!/usr/bin/env python3
"""Build dev10 from immutable dev9 plus reviewed runtime and seven-file intake."""
import argparse,importlib.util,json,shutil,subprocess as sp
from pathlib import Path
HERE=Path(__file__).resolve().parent

def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def build(base,system,intake,out):
 r=load('release10',HERE/'build.py');p=load('policy10',HERE/'boot-policy.py');rt=load('runtime10',HERE.parent/'boot-control/runtime.py');meta=r.meta
 assert r.sha(base)=='dcebb173be011e6a47bffbfc8b49a5e074abbbfd6a8b7d10a667a092baf430b7'
 assert r.sha(system)=='14525f4852a3c56f816a6de15fd45b93bdf390503b5c8e01b47b2ff6331ef793'
 assert not out.exists();assert shutil.disk_usage(out.parent).free>15*1024**3+base.stat().st_size
 out.mkdir();payload,receipt=rt.payload(lambda n:r.read(base,n),lambda n:r.read(system,n),out)
 expected={'etc/a9-wifi/session/tools/coordinator-target.sh','etc/a9-wifi/session/tools/SHA256SUMS','etc/a9-wifi/session/manifest.json','lib/modules/snd-soc-a9-audio.ko','lib/modules/snd-soc-a9-aw87519.ko','lib/modules/q6asm.ko','lib/modules/q6asm-dai.ko'}
 files={str(f.relative_to(intake/'vendor-overlay')):f for f in (intake/'vendor-overlay').rglob('*') if f.is_file()};assert set(files)==expected
 pins={}
 for line in (intake/'SHA256SUMS').read_text().splitlines():
  digest,name=line.split(None,1);pins[name.removeprefix('vendor-overlay/').lstrip('*')]=digest
 modules=load('module10',HERE.parent/'pmic/battery/module-payload.py');symvers=Path('/home/user/A9-build/mainline/integ-20261027-43/Module.symvers');exports={s[1]:int(s[0],16) for line in symvers.read_text().splitlines() if len(s:=line.split())>=4};crcs={}
 for name,file in files.items():
  assert r.sha(file)==pins[name],name;payload[name]=file.read_bytes()
  if name.endswith('.ko'):
   imported=modules.imports(file);bad=[n for n,crc in imported.items() if exports.get(n)!=crc];assert imported and not bad,(name,bad);crcs[name]=dict(imports=len(imported),mismatches=0)
 payload.update(p.build_policy(system,base,out/'policy-build',rt.POLICY))
 overlay=out/'overlay'
 for name,data in payload.items():
  dest=overlay/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
 sp.run([p.TOOLS/'host_init_verifier',overlay/rt.BIND_RC],check=True)
 sp.run(['python3','-B',HERE.parent/'android/refresh-integrated-vendor.py','--base-vendor',base,'--overlay-only','--overlay',overlay,'--out',out/'image'],check=True)
 image=out/'image/vendor.img'
 label=out/'client-label';label.write_bytes(b'u:object_r:system_lib_file:s0\0')
 sp.run(['debugfs','-w','-R','ea_set -f '+str(label)+' /'+rt.CLIENT+' security.selinux',image],check=True,capture_output=True)
 assert meta.metadata(image,rt.CLIENT)['label']=='u:object_r:system_lib_file:s0'
 assert image.stat().st_size==base.stat().st_size
 for name,data in payload.items():assert r.read(image,name)==data,name
 before=set(meta.vendor_files(base));after=set(meta.vendor_files(image));assert after==before|set(payload)
 for name in sorted(before-set(payload)):assert r.read(base,name)==r.read(image,name),name
 replay=p.replay(system,image,out/'policy-replay');assert replay['selection']=='precompiled' and replay['selected_permissive_domains']==0
 sp.run(['python3','-B',HERE.parent/'boot-control/prepare-linkerconfig.py','--vendor',image,'--system',system,'--out',out/'linkerconfig'],check=True)
 sp.run(['python3','-B',HERE.parent/'android/check-vendor-symbols.py','--vendor',image,'--system',system,'--linkerconfig',out/'linkerconfig/root/linkerconfig','--out',out/'symbol-check'],check=True)
 sp.run(['python3','-B',HERE.parent/'boot-control/check-secure-start.py','--vendor',image,'--old-vendor',base,'--system',system,'--config',out/'linkerconfig/root/linkerconfig','--out',out/'secure-start'],check=True)
 sp.run(['python3','-B',HERE.parent/'boot-control/check-secure-start.py','--executable','early-adbd','--vendor',image,'--old-vendor',base,'--system',system,'--config',out/'linkerconfig/root/linkerconfig','--out',out/'secure-adbd'],check=True)
 image.rename(out/'vendor.img')
 result=dict(status='PASS',host_only=True,hardware_tested=False,source_commit=sp.check_output(['git','rev-parse','HEAD'],cwd=HERE,text=True).strip(),base_sha256=r.sha(base),system_sha256=r.sha(system),vendor_sha256=r.sha(out/'vendor.img'),runtime=receipt,payload_sha256={n:r.hashlib.sha256(d).hexdigest() for n,d in payload.items()},intake_readback_sha256={n:r.hashlib.sha256(r.read(out/'vendor.img',n)).hexdigest() for n in sorted(expected)},audio_module_crc=crcs,untouched_regular_files=len(before-set(payload)),all_untouched_identical=True,policy=replay)
 (out/'vendor-build.json').write_text(json.dumps(result,indent=2)+'\n');shutil.rmtree(out/'image/inputs');print('PASS dev10 vendor assembly and gates',flush=True);return result

if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__)
 for n in ('base','system','intake','out'):ap.add_argument('--'+n,type=Path,required=True)
 a=ap.parse_args();build(a.base,a.system,a.intake,a.out)

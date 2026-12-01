#!/usr/bin/env python3
"""Install the hash-pinned compatible boot bundle after dev8, with a symbol gate."""
import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess as sp

HERE=Path(__file__).resolve().parent

def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def build(base,system,bundle,out,stock_radio_prepare=None):
 if out.exists():raise ValueError('fresh output required')
 r=load('release',HERE/'build.py');p=load('policy',HERE/'boot-policy.py');meta=r.meta
 receipt=json.loads((bundle/'bundle.json').read_text())
 assert r.sha(base)==receipt['base_vendor_sha256'] and r.sha(system)==receipt['system_sha256']
 assert shutil.disk_usage(out.parent).free>15*1024**3+base.stat().st_size
 payload={n:(bundle/'vendor-overlay'/n).read_bytes() for n in receipt['payload_sha256']}
 for name,data in payload.items():
  assert r.hashlib.sha256(data).hexdigest()==receipt['payload_sha256'][name],name
 private={n for n in payload if n.startswith('lib64/a9-boot/')}
 assert private=={'lib64/a9-boot/'+n for n in ['libboot_control_qti.so','librecovery_updater.so','android.hardware.boot@1.0.so','android.hardware.boot@1.1.so','libbase.so','libcutils.so']}
 assert b'setenv LD_LIBRARY_PATH /vendor/lib64/a9-boot:/vendor/lib64' in payload['etc/init/android.hardware.boot@1.1-service.rc']
 out.mkdir(parents=True)
 overlay=bundle/'vendor-overlay';extra={}
 if stock_radio_prepare is not None:
  name='bin/a9ml-stock-radio-prepare.sh';data=stock_radio_prepare.read_bytes()
  assert data.startswith(b'#!/'), 'radio preparation must remain a shell script'
  payload[name]=data;extra[name]=r.hashlib.sha256(data).hexdigest()
  overlay=out/'overlay'
  for name,data in payload.items():
   target=overlay/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
 sp.run(['python3','-B',HERE.parent/'android/refresh-integrated-vendor.py','--base-vendor',base,'--overlay-only','--overlay',overlay,'--out',out/'image'],check=True)
 image=out/'image/vendor.img';assert image.stat().st_size==base.stat().st_size
 for name,data in payload.items():assert r.read(image,name)==data,name
 for name in ['libboot_control_qti.so','librecovery_updater.so','android.hardware.boot@1.0.so','android.hardware.boot@1.1.so']:
  assert 'Inode:' not in meta.debug(image,'stat /lib64/'+name),name
 assert meta.metadata(image,'bin/hw/android.hardware.boot@1.1-service')['label']=='u:object_r:hal_bootctl_default_exec:s0'
 for name in private:assert meta.metadata(image,name)['label']=='u:object_r:vendor_file:s0',name
 before=set(meta.vendor_files(base));after=set(meta.vendor_files(image));assert after==before|set(payload)
 untouched=before-set(payload)
 for name in sorted(untouched):assert r.read(base,name)==r.read(image,name),name
 policy=p.replay(system,image,out/'policy-replay');assert policy['selection']=='precompiled' and policy['selected_permissive_domains']==0
 # Candidate stays nested until the strict all-vendor symbol gate succeeds.
 sp.run(['python3','-B',HERE.parent/'android/check-vendor-symbols.py','--vendor',image,'--system',system,'--out',out/'symbol-check'],check=True)
 audit=json.loads((out/'symbol-check/vendor-symbols.json').read_text());assert audit['status']=='PASS' and not audit['failures']
 plugin=[row for row in audit['roots'] if row['root']=='/vendor/lib64/hw/android.hardware.boot@1.0-impl-1.1-qti.so']
 assert len(plugin)==1 and plugin[0]['ld_library_path']==['/vendor/lib64/a9-boot','/vendor/lib64'] and plugin[0]['unresolved_strong']==0
 image.rename(out/'vendor.img')
 result=dict(host_only=True,hardware_tested=False,source_commit=sp.check_output(['git','rev-parse','HEAD'],cwd=HERE,text=True).strip(),compatible_source_commit='9b9d8a3d9677bca930ae300c849b255330e70cbd',base_vendor_sha256=r.sha(base),vendor_sha256=r.sha(out/'vendor.img'),vendor_bytes=(out/'vendor.img').stat().st_size,bundle_manifest_sha256=r.sha(bundle/'bundle.json'),payload_sha256=receipt['payload_sha256'],extra_payload_sha256=extra,private_dsos=sorted(private),untouched_regular_files=len(untouched),all_untouched_bytes_identical=True,policy_replay=policy,symbol_gate='PASS',symbol_gate_inventory_elfs=audit['vendor_elfs'],boot_plugin_context=plugin[0])
 (out/'vendor-build.json').write_text(json.dumps(result,indent=2)+'\n');(out/'vendor.img.sha256').write_text(result['vendor_sha256']+'  vendor.img\n')
 shutil.rmtree(out/'image/inputs')
 if overlay==out/'overlay':shutil.rmtree(overlay)
 print('PASS dev9 private boot bundle, strict symbol gate, and',len(untouched),'unrelated files unchanged',flush=True)
 return result


if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__)
 for name in ('base-vendor','system','bundle','out'):ap.add_argument('--'+name,type=Path,required=True)
 ap.add_argument('--stock-radio-prepare',type=Path,help='separately reviewed Phone/netmgr preparation fix')
 a=ap.parse_args();build(a.base_vendor,a.system,a.bundle,a.out,a.stock_radio_prepare)

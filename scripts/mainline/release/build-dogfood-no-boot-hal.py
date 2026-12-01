#!/usr/bin/env python3
"""Dev8: remove the incompatible bc8fe58 payload from immutable dev7, host only."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess as sp

HERE=Path(__file__).resolve().parent
# Frozen original bc8fe58 payload. Do not consume a later compatible bundle's
# evolving asset list while building this deliberate no-HAL rollback.
REMOVE=('bin/hw/android.hardware.boot@1.1-service',
 'lib64/hw/android.hardware.boot@1.0-impl-1.1-qti.so',
 'lib64/libboot_control_qti.so','lib64/librecovery_updater.so',
 'lib64/android.hardware.boot@1.0.so','lib64/android.hardware.boot@1.1.so',
 'etc/init/android.hardware.boot@1.1-service.rc',
 'etc/vintf/manifest/android.hardware.boot@1.1.xml')
RESTORE=('etc/init/hw/init.hlte556n.rc','etc/fstab.hlte556n',
 'etc/selinux/vendor_file_contexts','etc/selinux/vendor_hwservice_contexts',
 'etc/selinux/vendor_sepolicy.cil')


def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m


def build(base,baseline,system,out):
 if out.exists():raise ValueError('fresh output required')
 if shutil.disk_usage(out.parent).free<15*1024**3+base.stat().st_size:raise ValueError('15GiB reserve required')
 r=load('release',HERE/'build.py');policy=load('policy',HERE/'boot-policy.py');meta=r.meta
 before=r.sha(base);out.mkdir(parents=True)
 def exists(img,path):return 'Inode:' in meta.debug(img,'stat /'+path)
 for p in REMOVE:
  assert exists(base,p),p
  assert not exists(baseline,p),'rollback baseline contains removed HAL member: '+p
 payload={p:r.read(baseline,p) for p in RESTORE}
 # These are precisely bc8fe58's changes, not a wholesale vendor rollback.
 assert r.read(base,RESTORE[0]).replace(b'    start vendor.boot-hal-1-1\n',b'')==payload[RESTORE[0]]
 assert r.read(base,RESTORE[1]).replace(b'/dev/block/by-name/misc /misc emmc defaults defaults\n',b'')==payload[RESTORE[1]]
 for p in RESTORE[2:]:
  old=set(payload[p].splitlines());added=set(r.read(base,p).splitlines())-old
  assert not old-set(r.read(base,p).splitlines()),p
  assert all(not x.strip() or b'a9_bootctrl_gpt_device' in x or b'hal_bootctl_default' in x or b'android.hardware.boot::IBootControl' in x for x in added),(p,added)
 sr=lambda p:policy.image_read(system,p);vr=lambda p:policy.image_read(base,p)
 inputs=policy.collect(sr,vr);inputs['etc/selinux/vendor_sepolicy.cil']=payload['etc/selinux/vendor_sepolicy.cil']
 binary,removed=policy.compile_policy(inputs,out/'policy',policy.TOOLS/'secilc',enforcing=True,disable_dontaudit=True)
 assert r.permissive_count(binary)==0
 payload['etc/selinux/precompiled_sepolicy']=binary
 image=out/'vendor.img';sp.run(['cp','--reflink=auto','--sparse=always',str(base),str(image)],check=True)
 scratch=out/'inputs';scratch.mkdir();commands=['rm /'+p for p in REMOVE];metadata={}
 for i,(p,data) in enumerate(payload.items()):
  info=meta.metadata(base,p);metadata[p]=info
  src=scratch/str(i);src.write_bytes(data);label=scratch/(str(i)+'.label');label.write_bytes(info['label'].encode()+b'\0')
  commands += ['rm /'+p,f'write {src} /{p}',f'sif /{p} mode 010{info["mode"]}',f'sif /{p} uid {info["uid"]}',f'sif /{p} gid {info["gid"]}']
  for f in ('atime','mtime','ctime','crtime'):commands.append(f'sif /{p} {f} @{int(info[f],16)}')
  commands.append(f'ea_set -f {label} /{p} security.selinux')
 script=out/'debugfs-remove-boot-hal.txt';script.write_text('\n'.join(commands)+'\n')
 with (out/'debugfs.log').open('w') as log:sp.run(['debugfs','-w','-f',str(script),str(image)],check=True,stdout=log,stderr=sp.STDOUT)
 for p in REMOVE:assert not exists(image,p),p
 for p,data in payload.items():assert r.read(image,p)==data and meta.metadata(image,p)==metadata[p],p
 # Every inherited regular file remains byte-identical. This includes E Ink
 # firmware/actions, Mesa, USB, Wi-Fi, time, logger support and all data helpers.
 originals=set(meta.vendor_files(base));final=set(meta.vendor_files(image));assert final==originals-set(REMOVE)
 untouched=originals-set(REMOVE)-set(payload)
 for p in sorted(untouched):assert r.read(base,p)==r.read(image,p),p
 rcs=[p for p in final if p.startswith('etc/init/') and p.endswith('.rc')]
 for p in rcs:assert b'vendor.boot-hal-1-1' not in r.read(image,p),p
 for p in final:
  if p.startswith('etc/vintf/') and p.endswith('.xml'):assert b'<name>android.hardware.boot</name>' not in r.read(image,p),p
 replay=policy.replay(system,image,out/'policy-replay');assert replay['selection']=='precompiled' and replay['selected_permissive_domains']==0
 assert image.stat().st_size==base.stat().st_size and r.sha(base)==before
 with (out/'fsck.log').open('w') as log:sp.run(['e2fsck','-fn',str(image)],check=True,stdout=log,stderr=sp.STDOUT)
 result=dict(host_only=True,hardware_tested=False,source_commit=sp.check_output(['git','rev-parse','HEAD'],cwd=HERE,text=True).strip(),base_vendor_sha256=before,baseline_sha256=r.sha(baseline),vendor_sha256=r.sha(image),vendor_bytes=image.stat().st_size,removed=list(REMOVE),restored_from_dev4=list(RESTORE),changed=list(payload),untouched_regular_files=len(untouched),all_untouched_bytes_identical=True,replacement_metadata_preserved=True,policy_replay=replay)
 (out/'vendor-build.json').write_text(json.dumps(result,indent=2)+'\n');(out/'vendor.img.sha256').write_text(result['vendor_sha256']+'  vendor.img\n')
 shutil.rmtree(scratch);print('PASS dev8: no boot HAL; all',len(untouched),'unrelated regular files unchanged',flush=True)
 return result


if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__)
 for n in ('base-vendor','baseline','system','out'):ap.add_argument('--'+n,type=Path,required=True)
 a=ap.parse_args();build(a.base_vendor,a.baseline,a.system,a.out)

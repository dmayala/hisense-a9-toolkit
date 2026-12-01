#!/usr/bin/env python3
"""Audit actual compiled R53 AIDL/GPT policy, labels, and client service context."""
import argparse
import json
from pathlib import Path
import setools
import audit_mark_successful as inherited
import make_a_ram as common
import aidl_bootctl as aidl

REQUIRED = [
 # R52's wrongly labeled fragment invalidated the whole device manifest.
 ('servicemanager','vendor_configs_file','file','read open getattr map'),
 ('hwservicemanager','vendor_configs_file','file','read open getattr map'),
 ('servicemanager','vendor_configs_file','dir','search read open getattr'),
 ('hwservicemanager','vendor_configs_file','dir','search read open getattr'),
 ('init','hal_bootctl_default','process','transition'),
 ('hal_bootctl_default','hal_bootctl_default_exec','file','entrypoint execute read open getattr map'),
 ('hal_bootctl_default','hal_bootctl_service','service_manager','add find'),
 ('hal_bootctl_default','binder_device','chr_file','read write open ioctl map'),
 ('hal_bootctl_default','servicemanager','binder','call transfer'),
 ('servicemanager','hal_bootctl_default','binder','call transfer'),
 ('a9ml_rootsh','hal_bootctl_service','service_manager','find'),
 ('a9ml_rootsh','hal_bootctl_default','binder','call transfer'),
 ('hal_bootctl_default','a9ml_rootsh','binder','transfer'),
 ('vold','hal_bootctl_service','service_manager','find'),
 ('vold','hal_bootctl_default','binder','call transfer'),
 ('hal_bootctl_default','vold','binder','transfer'),
 ('update_engine','hal_bootctl_service','service_manager','find'),
 ('update_engine','hal_bootctl_default','binder','call transfer'),
 ('hal_bootctl_default','update_engine','binder','transfer'),
 ('hal_bootctl_default','a9_bootctrl_gpt_device','blk_file','open read write getattr ioctl lock'),
 ('hal_bootctl_default','misc_block_device','blk_file','open read write getattr ioctl'),
 ('hal_bootctl_default','boot_block_device','blk_file','getattr'),
 ('hal_bootctl_default','block_device','dir','read open search getattr'),
 ('hal_bootctl_default','block_device','lnk_file','read getattr'),
 ('hal_bootctl_default','kmsg_device','chr_file','open write'),
]


def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--bundle',type=Path,required=True);ap.add_argument('--out',type=Path,required=True);a=ap.parse_args()
 result={}
 for profile,directory in [('mount-only','system-policy-check'),('initialize','initializer-policy-check')]:
  path=a.bundle/directory/'policy';p=setools.SELinuxPolicy(str(path));rows=[]
  for source,target,cls,perms in REQUIRED:
   rules=[r for r in setools.TERuleQuery(p,ruletype=['allow'],source=source,target=target,tclass=[cls]).results() if not getattr(r,'conditional',None)]
   got=set().union(*(set(r.perms) for r in rules))
   rows.append(dict(source=source,target=target,cls=cls,required=perms.split(),missing=sorted(set(perms.split())-got),rules=[str(r) for r in rules]))
  base=inherited.audit(path)
  meta=common.load('aidl_policy_meta_'+profile,common.REPO/'scripts/mainline/android/refresh-integrated-vendor.py')
  image=a.bundle/('vendor-los24-a-persistent.img' if profile=='mount-only' else 'vendor-los24-a-initialize.img')
  actual=meta.metadata(image,aidl.XML)
  result[profile]=dict(fragment_metadata=actual,rows=rows,missing_rows=sum(bool(r['missing']) for r in rows),inherited=base)
 manifest=json.loads((a.bundle/'MANIFEST.json').read_text());system=Path(manifest['system']['path'])
 contexts=common.read(system,'system/etc/selinux/plat_service_contexts').decode().splitlines()
 entry='android.hardware.boot.IBootControl/default u:object_r:hal_bootctl_service:s0'
 result['service_context']=dict(expected=entry,present=any(line.split()==entry.split() for line in contexts))
 a.out.write_text(json.dumps(result,indent=2)+'\n')
 ok=result['service_context']['present'] and all(result[k]['fragment_metadata']['label']=='u:object_r:vendor_configs_file:s0' and result[k]['fragment_metadata']['mode']=='0644' and result[k]['fragment_metadata']['uid']=='0' and result[k]['fragment_metadata']['gid']=='0' and not result[k]['missing_rows'] and not result[k]['inherited']['missing_rows'] and set(result[k]['inherited']['permissive']) <= {'su','backuptool'} for k in ('mount-only','initialize'))
 print(json.dumps(dict(status='PASS' if ok else 'FAIL',profiles={k:dict(missing_rows=result[k]['missing_rows'],inherited_missing=result[k]['inherited']['missing_rows'],permissive=result[k]['inherited']['permissive']) for k in ('mount-only','initialize')},service_context=result['service_context']),indent=2))
 return 0 if ok else 1

if __name__=='__main__': raise SystemExit(main())

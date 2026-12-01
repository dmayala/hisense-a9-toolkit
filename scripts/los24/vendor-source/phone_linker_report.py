#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Non-blocking actual-phone namespace/strong-symbol report of prepared vendor.

Reads the saved generated linkerconfig and exact comparison system image.
No linker policy is invented, no target executes, and no build/image is made.
Both secure modes are reported: observed auxv or SELinux transition evidence is
needed to choose one. Known init preloads and service dlopen contexts are used;
arbitrary later dlopen, interposition order and data ABI still need hardware.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import struct
import sys
sys.dont_write_bytecode=True
import assemble
import inventory
import prepared_abi

HERE=Path(__file__).resolve().parent

def module(path,name):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def report(profile,bindings,config_path,system_image,system_sha,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    prepared_abi.checked(system_image,system_sha,allow_symlink=True)
    ns=module(HERE.parents[1]/'mainline/android/linker-namespace.py','phone_namespaces')
    sym=module(HERE.parents[1]/'mainline/android/check-vendor-symbols.py','phone_symbols')
    config=ns.Config(Path(config_path).read_text());cat=assemble.load(HERE/'producer-catalog.json')
    tree=prepared_abi.VendorTree(assemble.load(profile['reference_inventory']),cat,bindings)
    fs=sym.hal.Files(out);fs.mount('/vendor',tree)
    for mount,prefix in [('/system','/system'),('/system_ext','/system/system_ext'),('/product','/system/product')]:fs.mount(mount,sym.Subimage(Path(system_image),prefix))
    configs,private,apexes=prepared_abi.contexts(fs,sym.hal,sym.ALIASES)
    audit=sym.Audit(fs,out,[],Path(profile['tools']['readelf']['path']))
    roots=set(fs.walk('/vendor'))
    for prefix in apexes:roots.update(fs.walk(prefix))
    rows=[];unclassified=[];excluded=[]
    # Wrapper contracts are public source. The wrapper execs each actual binary,
    # whose own path (not /system/bin/sh) selects the linkerconfig section.
    wrapper_paths={
        '/vendor/bin/hw/android.hardware.wifi-service':['/vendor/lib64/a9-wifi/hal','/vendor/lib64'],
        '/vendor/bin/hw/hostapd':['/vendor/lib64/a9-wifi/supplicant','/vendor/lib64'],
        '/vendor/bin/hw/wpa_supplicant':['/vendor/lib64/a9-wifi/supplicant','/vendor/lib64']}
    try:
        for root in sorted(roots):
            data=fs.read(root)
            if not data or data[:4]!=b'\x7fELF':continue
            if len(data)<64 or data[5]!=1:raise ValueError('unsupported ELF '+root)
            machine=struct.unpack_from('<H',data,18)[0];kind=struct.unpack_from('<H',data,16)[0]
            if machine not in (40,183) or kind==1:excluded.append(root);continue
            object_row=audit.elf(root)
            if root in sym.ALIASES:
                cfg=configs.get(sym.ALIASES[root]);candidates=[cfg] if cfg else []
            else:candidates=[c for c in configs.values() if c['exe']==root] or private.get(root,[]) or private.get(object_row['path'],[])
            if root in wrapper_paths:candidates=[dict(exe=root,paths=wrapper_paths[root],preloads=[],rc='published a9ml-wifi-android-start.sh contract')]
            if not candidates:
                if ns.interpreter(data):candidates=[dict(exe=root,paths=[],preloads=[],rc='ELF executable')]
                else:
                    unclassified.append(dict(root=root,reason='DSO without an observed/declared hosting process; no process namespace invented'));continue
            distinct={}
            for cfg in candidates:
                exe=cfg['exe']
                if not (fs.read(exe) or b'').startswith(b'\x7fELF'):exe=root
                paths=cfg['paths'];preloads=list(cfg.get('preloads',[]))
                if exe!=root:preloads.append(exe)
                key=(exe,tuple(paths),tuple(preloads));distinct[key]=cfg
            for (exe,paths,preloads),cfg in distinct.items():
                for secure in (True,False):
                    result=ns.check(audit,config,root,paths,secure,executable=exe,preloads=preloads)
                    result.update(ns.symbol_report(audit,result));result.update(executable=exe,init_rc=cfg['rc'],preloads=list(preloads))
                    rows.append(result)
        record={'schema':1,'status':'REPORT_ONLY','hardware_tested':False,'actual_generated_configuration':{'path':str(config_path),'sha256':inventory.sha(Path(config_path))},'comparison_system':{'path':str(system_image),'sha256':system_sha},'rows':rows,'unclassified':unclassified,'outside_process_scope':excluded,'scope':__doc__,'binding_hashes':tree.identities()}
        inventory.save(out/'report.json',record)
        return record
    finally:
        for source in fs.mounts.values():
            if isinstance(source,sym.hal.Image) and source.path.parent==out:source.path.unlink(missing_ok=True)
        for name in ('inspect.elf','symbols.elf'):(out/name).unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--profile',required=True,type=Path);p.add_argument('--prepared-inputs',required=True,type=Path);p.add_argument('--linkerconfig',required=True,type=Path);p.add_argument('--system-image',required=True,type=Path);p.add_argument('--system-sha256',required=True);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    result=report(assemble.load(a.profile),assemble.load(a.prepared_inputs)['bindings'],a.linkerconfig,a.system_image,a.system_sha256,a.out)
    print(json.dumps({'status':result['status'],'contexts':len(result['rows']),'missing_needed':sum(len(r['failures']) for r in result['rows']),'unresolved_strong':sum(r['unresolved_strong'] for r in result['rows']),'unclassified_dsos':len(result['unclassified'])}))
if __name__=='__main__':main()

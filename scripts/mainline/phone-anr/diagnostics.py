#!/usr/bin/env python3
"""Retain the server for fresh early-boot Phone ANRs in the pinned GSI.

Diagnostic change, not an ANR repair. Input images are copied, never changed.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess as sp
import zipfile

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('phone_startup',HERE/'build.py')
b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
PIN='4fabc43726c375f869cb96b055fb3a9aa5c1e73a5503009af54b988ed0086b58'

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    source=ap.add_mutually_exclusive_group(required=True)
    source.add_argument('--jar',type=Path);source.add_argument('--system',type=Path)
    ap.add_argument('--out',type=Path,required=True);a=ap.parse_args()
    if a.out.exists():ap.error('select a fresh --out')
    if a.system and shutil.disk_usage(a.out.parent).free < a.system.stat().st_size+15*1024**3:
        ap.error('system image copy would breach the 15 GiB free-space floor')
    a.out.mkdir(parents=True)
    original=a.out/'original-services.jar'
    if a.system:
        with original.open('wb') as f:
            sp.run(['debugfs','-R','cat /'+b.MEMBER,str(a.system)],stdout=f,stderr=sp.DEVNULL,check=True)
    else:shutil.copyfile(a.jar,original)
    source_jar=original
    if b.sha(original)==b.PIN:
        b.run(['python3','-B',HERE/'build.py','--jar',original,'--out',a.out/'startup'],a.out/'startup.log')
        source_jar=a.out/'startup/services.jar'
    if b.sha(source_jar)!=PIN:raise ValueError('unsupported services.jar; inspect framework before patching')
    dex=a.out/'classes.dex'
    b.run([b.JAVA,'-cp',b.CLASSPATH,HERE/'PatchEarlyServer.java',source_jar,dex],a.out/'patch.log')
    target=a.out/'services.jar'
    with zipfile.ZipFile(source_jar) as src,zipfile.ZipFile(target,'w') as dst:
        for item in src.infolist():dst.writestr(item,dex.read_bytes() if item.filename=='classes.dex' else src.read(item.filename))
    record=dict(input_jar_sha256=b.sha(original),output_jar_sha256=b.sha(target),host_only=True,
                phone_tested=False,anr_root_cause_fixed=False,cleared_messages=[82,83],
                phone_early_server_traces=True,expired_report_limit_ms=10000,early_boot_limit_ms=600000,
                sources={p.name:b.sha(p) for p in (HERE/'diagnostics.py',HERE/'PatchEarlyServer.java')})
    if a.system:
        image=a.out/'system.img';shutil.copyfile(a.system,image)
        b.install_system(image,target,a.out)
        record.update(input_system_sha256=b.sha(a.system),system_sha256=b.sha(image))
    (a.out/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    print(json.dumps(record,indent=2))

if __name__=='__main__':main()
